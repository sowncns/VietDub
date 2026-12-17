import os
from pathlib import Path
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[1] / "app"))
from services.ocr_core import CORE, CoreClient


# Exercise the actual supervisor and pipes without requiring model downloads.
FAKE = """
import json, os, sys, time
for line in sys.stdin:
    j = json.loads(line)
    def send(kind, **kw):
        print(json.dumps(dict(type=kind, id=j['id'], **kw)), flush=True)
    mode = j['options'].get('mode')
    send('progress', args=[10, 'ready'])
    if mode == 'crash':
        os._exit(9)
    if mode == 'wait':
        time.sleep(10)
    send('result', segments=[os.getpid(),j['path'],j['settings'].get('OCR_QUALITY')])
"""


@unittest.skipUnless(CORE.is_file(), "Build rust_core --release before integration tests")
class TestOcrCore(unittest.TestCase):
    def setUp(self):
        self.client = CoreClient([str(CORE), sys.executable, "-u", "-c", FAKE], timeout=4)
        self.addCleanup(self.client.close)

    def test_unicode_settings_progress_and_warm_worker(self):
        path = "phim 中文 tập 1.mp4"
        events = []
        a = self.client.run(path, ocr_quality="fast", on_progress=lambda *a: events.append(a))
        b = self.client.run(path, ocr_quality="adaptive")
        self.assertEqual(events, [(10, "ready")])
        self.assertEqual(a, [b[0], os.path.abspath(path), "fast"])
        self.assertEqual(b[2], "adaptive")

    def test_worker_crash_does_not_break_next_job(self):
        pid = self.client.run("first")[0]
        with self.assertRaisesRegex(RuntimeError, "exited unexpectedly"):
            self.client.run("second", mode="crash")
        self.assertNotEqual(pid, self.client.run("third")[0])

    def test_timeout_releases_queue(self):
        self.client.timeout = 0.5
        with self.assertRaisesRegex(RuntimeError, "reporting progress"):
            self.client.run("blocked", mode="wait")
        self.client.timeout = 4
        self.assertTrue(self.client.run("next"))

    def test_fifo_cancel_queued_and_active_jobs(self):
        running = threading.Event()
        cancel = threading.Event()
        order = []
        def submit(name):
            return self.client.run(name, on_progress=lambda *_: order.append(name))

        with ThreadPoolExecutor(max_workers=4) as pool:
            active = pool.submit(self.client.run, "active", mode="wait",
                                 is_canceled=cancel.is_set, on_progress=lambda *_: running.set())
            self.assertTrue(running.wait(3))
            first = pool.submit(submit, "first")
            limit = time.monotonic() + 2
            while len(self.client.pending) < 2 and time.monotonic() < limit:
                time.sleep(0.01)
            self.assertEqual(len(self.client.pending), 2)
            second = pool.submit(submit, "second")
            with self.assertRaises(InterruptedError):
                self.client.run("skip", is_canceled=lambda: True)
            self.assertFalse(order)
            cancel.set()
            with self.assertRaises(InterruptedError):
                active.result(timeout=3)
            self.assertEqual(first.result(timeout=3)[0], second.result(timeout=3)[0])
            self.assertEqual(order, ["first", "second"])


class TestLocalFallback(unittest.TestCase):
    def test_disabled_core(self):
        from engines.ocr_adapter import OcrAdapter
        with patch.dict(os.environ, {"CAPCAP_RUST_CORE": "0"}), \
                patch("ocr_processor.transcribe_video_ocr", return_value=[]) as local:
            self.assertEqual(OcrAdapter().transcribe("movie.mp4"), [])
            local.assert_called_once()

    def test_linux_system_media_tools(self):
        import ocr_processor
        with patch.object(ocr_processor.os, "name", "posix"), \
                patch.object(ocr_processor, "bin_path", return_value="/absent"), \
                patch.object(ocr_processor.shutil, "which", side_effect=lambda name: "/usr/bin/" + name):
            self.assertEqual(ocr_processor._ffmpeg_path(), "/usr/bin/ffmpeg")
            self.assertEqual(ocr_processor._media_tool("ffprobe"), "/usr/bin/ffprobe")
