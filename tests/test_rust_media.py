import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "app"))
import media_decode as media
import video_processor as video


@unittest.skipUnless(media._native_waveform is not None, "Build the native media extension")
class RustMediaTests(unittest.TestCase):
    def test_project_json_matches_python(self):
        from services.project_service import ProjectService, project_bytes, _read_json
        self.assertIsNotNone(project_bytes)
        payload = {"字幕": ['Tiếng Việt "\\\n{},:[]', {}, [], None, False, 1e-10, {"x": [1]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.json"
            for compact in (False, True):
                ProjectService._write_json_atomically(path, payload, compact=compact)
                kwargs = {"separators": (",", ":")} if compact else {"indent": 2}
                self.assertEqual(path.read_text(encoding="utf-8"),
                                 json.dumps(payload, ensure_ascii=False, **kwargs))
                self.assertEqual(_read_json(path), payload)
                native_bytes = path.read_bytes()
                with patch("services.project_service.project_bytes", None):
                    ProjectService._write_json_atomically(path, payload, compact=compact)
                self.assertEqual(path.read_bytes(), native_bytes)

    def test_subtitle_boundaries_match_python(self):
        from app.services.time_warp_service import TimeWarpService as service
        from capcap_rust_accel import map_cue_times
        plan = service.compile_plan([
            dict(type="slow", media_start=1, media_end=3, duration=2, speed=.5),
            dict(type="freeze", time=4, duration=1),
        ])
        self.assertEqual(len(plan), 2)
        times = [-1, 0, 9] + [v + delta for s in plan for v in
                               (s.timeline_start, s.timeline_end) for delta in (-.001, 0, .001)]
        words = [dict(start=t, end=t+.25) for t in reversed(times)]
        cues = [dict(start=1, end=9, words=words + [{"start": None}])]
        with patch("capcap_rust_accel.map_cue_times", wraps=map_cue_times) as native:
            result = service.map_segments_to_media_time(cues, plan)
            native.assert_called_once()
        with patch("capcap_rust_accel.map_cue_times", None):
            self.assertEqual(result, service.map_segments_to_media_time(cues, plan))
        self.assertEqual(result[0]["words"][-1], {"start": None})
        self.assertEqual(words[0]["start"], times[-1])

    def test_waveform_crosses_blocks_and_handles_subsample_bins(self):
        samples = np.random.default_rng(42).normal(size=66891).astype(np.float32)
        for count, scale, span in [(17, 1, 3935), (700, 700, len(samples)), (33, 33, 9)]:
            def compute():
                buffers = [np.zeros(count, dt) for dt in (np.float32, np.float64, np.int64)]
                for i in range(0, len(samples), 16384):
                    media._accumulate_waveform(samples[i:i+16384], i, scale, span, *buffers)
                return buffers
            actual = compute()
            with patch.object(media, "_native_waveform", None):
                expected = compute()
            for x, y in zip(actual, expected):
                np.testing.assert_array_equal(x, y)

    def test_cache_isolation_invalidation_and_partial_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mp4"
            path.write_bytes(b"a")
            def read():
                return media.iter_video_thumbnails(str(path), [0, 1])
            def frames(*args):
                for i in range(2):
                    yield i, np.full((4, 4, 3), 73, dtype=np.uint8)
            with patch.object(media, "av", object()), patch.object(
                    media, "_decode_thumbnails", side_effect=frames) as decode:
                partial = read()
                next(partial)
                partial.close()
                first = list(read())
                first[0][1].fill(0)
                self.assertTrue((list(read())[0][1] == 73).all())
                self.assertEqual(decode.call_count, 2)
                path.write_bytes(b"modified")
                list(read())
                self.assertEqual(decode.call_count, 3)

    def test_eviction(self):
        from capcap_rust_accel import ThumbnailCache
        cache = ThumbnailCache(6)
        frame = [(1., 1, 1, b"rgb")]
        for key in ("a", "b"):
            cache.put(key, frame)
        self.assertEqual(cache.get("a"), frame)
        cache.put("c", frame)
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), frame)

    def test_ffmpeg_diagnostics_and_failure(self):
        from capcap_rust_accel import run_ffmpeg
        script = (
            "import sys; print('fontselect: sample',file=sys.stderr);"
            "print('long line here\\n'*10000,file=sys.stderr);"
            "print('out_time_us=N/A'); print('speed=2x'); print('out_time_us=500000');"
            "print('failed',file=sys.stderr);sys.exit(3)"
        )
        events = []
        code, _, log = run_ffmpeg([sys.executable, "-c", script], 1, lambda *a: events.append(a))
        self.assertEqual(code, 3)
        self.assertIn("fontselect: sample", log)
        self.assertIn("failed", log)
        self.assertLessEqual(len(log.splitlines()), 401)
        self.assertEqual(events, [(50, "Encoding video: 50% (00:00:00 / 00:00:01) [2x]")])

    @unittest.skipUnless((ROOT / "bin/ffmpeg/ffmpeg.exe").is_file(), "Bundled FFmpeg")
    def test_identical_export_and_failure_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "dự án 01.mp4"
            cmd = [video._ffmpeg_path(), "-y", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=15",
                   "-t", "1", "-c:v", "libx264", "-threads", "1", str(output)]
            for mode in ("0", "1"):
                with patch.dict(os.environ, {"CAPCAP_RUST_FFMPEG": mode}):
                    events = []
                    video._run_ffmpeg_command_with_progress(cmd, 1, lambda p, _: events.append(p))
                    self.assertEqual(events[-1], 100)
                    if mode == "0":
                        expected = output.read_bytes()
                    else:
                        self.assertEqual(output.read_bytes(), expected)
                    with self.assertRaises(subprocess.CalledProcessError) as error:
                        video._run_ffmpeg_command_with_progress([cmd[0], "-invalid-capcap-option"])
                    self.assertIn("invalid-capcap-option", error.exception.stderr)
