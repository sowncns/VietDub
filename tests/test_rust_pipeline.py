import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "app"))
import ocr_processor as ocr
from app.layers import visibility


@unittest.skipUnless(ocr.OcrFrames, "Requires the Rust OCR extension")
class RustPipelineTests(unittest.TestCase):
    def test_ocr_color_and_blank_parity(self):
        import cv2
        self.assertIsNotNone(ocr.dim_ocr)
        self.assertIsNotNone(ocr.blank_ocr)
        rng = np.random.default_rng(2026)
        images = [rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
                  for h, w in [(1, 1), (1, 17), (4080, 1), (17, 241), (135, 960)]]
        for value in (0, 170, 171, 255):
            for n in (0, 1, 19, 20, 80000, 80001):
                image = np.full((200, 1000, 3), value, np.uint8)
                image.reshape(-1, 3)[:n] = 255 - value
                images.append(image)
        for level in (20, 180):
            for delta in (1, 2, 3, 4, 8):
                gray = rng.integers(level, level + delta, (39, 51), dtype=np.uint8)
                images.append(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
        with patch.dict(os.environ, OCR_DIM_BACKGROUND="1", OCR_BG_DIM_FACTOR="0.31"):
            for image in images:
                before = image.copy()
                actual = ocr._dim_background_for_ocr(image)
                blank = ocr._is_blank_region(image)
                with patch.multiple(ocr, dim_ocr=None, blank_ocr=None):
                    np.testing.assert_array_equal(actual, ocr._dim_background_for_ocr(image))
                    self.assertEqual(blank, ocr._is_blank_region(image))
                np.testing.assert_array_equal(image, before)

    def test_native_region_candidates_match_python(self):
        from services import subtitle_region as region
        self.assertIsNotNone(region.subtitle_bands)
        rng = random.Random(14)
        for _ in range(30):
            lines = []
            for frame in range(12):
                for base in (.15, .54, .88):
                    y = base + rng.uniform(-.018, .018)
                    width = rng.uniform(.10, .42)
                    lines.append(region.Line(frame, .5-width, y, .5+width, y+.045))
            def find():
                return region.choose_region(lines, 12), region.choose_region_candidates(lines, 12)
            result = find()
            with patch.object(region, "subtitle_bands", None):
                self.assertEqual(result, find())

    def test_ass_parser_overlap_and_word_mapping(self):
        import video_processor as v
        from translation.srt_utils import to_srt
        content = to_srt([dict(start=a, end=b, text="Xin chào\n字幕 🎵")
                          for a,b in [(0, 2), (1.05, 3), (1.5, 1.8), (2, 4)]], 0)
        actual = v.ass_cues(content)
        self.assertEqual([r[-1] for r in actual], [0, 1, 2, 0])
        with patch.object(v, "ass_cues", None):
            self.assertEqual(actual, v._ass_cue_rows(content))
        self.assertIsNone(v.ass_cues(content.replace(" --> ", "-->")))
        self.assertEqual(v._ass_cue_rows(content.replace(" --> ", "-->")), actual)
        for count in (0, 1, 4, 7, 100):
            words = [dict(start_rel=i/count, end_rel=(i+1)/count, weight=i+1)
                     for i in range(count)]
            def mapped():
                return v._map_target_word_timings("Xin chào\n字幕 🎵", words, 1.)
            result = mapped()
            with patch.object(v, "word_times", None):
                self.assertEqual(result, mapped())

    def test_atomic_replace_and_cache_validity(self):
        from services.project_service import save_compact, valid_visual_cache
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "dự án.json"
            p.write_text("original")
            collision = p.with_name(".project-" + "0"*32 + ".tmp")
            collision.write_text("unrelated")
            with self.assertRaises(FileExistsError):
                save_compact(p, 0, "new")
            self.assertEqual(p.read_text(), "original")
            self.assertEqual(collision.read_text(), "unrelated")
            save_compact(p, 1, "replaced")
            stat = p.stat()
            data = dict(source=str(p), size=stat.st_size, mtime_ns=stat.st_mtime_ns,
                        visual_version=4, thumbnails=[[0, str(p)]])
            self.assertTrue(valid_visual_cache(data, str(p), stat, check_thumbnails=True))
            data["thumbnails"] = [[0, str(p.with_suffix(".jpg"))]]
            self.assertFalse(valid_visual_cache(data, str(p), stat, check_thumbnails=True))
            os.utime(p, ns=(stat.st_atime_ns, stat.st_mtime_ns+1000000000))
            self.assertFalse(valid_visual_cache(data, str(p), p.stat()))
            directory = Path(tmp) / "folder"
            directory.mkdir()
            with self.assertRaises(OSError):
                save_compact(directory, 2, "cannot replace directory")
            self.assertFalse(Path(tmp).joinpath(f".project-{2:032x}.tmp").exists())

    def test_queue_filters_and_reset(self):
        from capcap_rust_accel import QueuePlan, queue_indices
        jobs = [dict(id=i, status="pending") for i in "abc"]
        jobs[1]["status"] = "running"
        self.assertEqual(queue_indices(jobs, "pending", ["c","b"]), [2])
        self.assertEqual(queue_indices(jobs, "pending", []), [])
        plan = QueuePlan()
        for _ in range(2):
            plan.next_job(jobs)
            self.assertEqual(plan.progress("  tiến độ\n"), "tiến độ")
            self.assertIsNone(plan.progress("new"))
            self.assertTrue(plan.diagnostics().endswith("new"))

    def test_srt_and_karaoke_match_reference(self):
        import subtitle_builder as builder
        import video_processor as video
        from translation import srt_utils
        rows = [dict(start=0.0005, end=1.01, text=" Xin chào\n世界! "),
                dict(start=1.07, end=3600.9999, text="café 🎵")]
        expected = srt_utils.to_srt(rows)
        with patch.object(srt_utils, "render_srt", None):
            self.assertEqual(expected, srt_utils.to_srt(rows))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "sub.srt"
            self.assertTrue(builder.generate_srt(rows, file))
            data = file.read_bytes()
            with patch.object(builder, "render_srt", None):
                self.assertTrue(builder.generate_srt(rows, file))
                self.assertEqual(data, file.read_bytes())
        def events():
            return video._build_karaoke_dialogue_events(
                start_seconds=1.235, end_seconds=4.562, start_ass="0:00:01.24", end_ass="0:00:04.56",
                text="Đi 🎵\n字幕 mới", highlight_color="", custom_position_enabled=True)
        actual = events()
        self.assertGreater(len(actual), 1)
        with patch.object(video, "karaoke_events", None):
            self.assertEqual(actual, events())

    def test_queue_order_and_bounded_diagnostics(self):
        from capcap_rust_accel import QueuePlan
        plan = QueuePlan(["b", "c", "d"])
        jobs = [dict(id=i, status="pending") for i in "abcd"]
        self.assertEqual(plan.next_job(jobs)["id"], "b")
        plan.record("Đ" * 3500 + "end")
        self.assertEqual(plan.diagnostics(), "Đ" * 2997 + "end")
        jobs.reverse()
        self.assertEqual(plan.next_job(jobs)["id"], "d")
        self.assertEqual(plan.diagnostics(), "")
        jobs[1]["status"] = "completed"
        self.assertIsNone(plan.next_job(jobs))

    def test_cache_budget_and_preview_selection(self):
        from capcap_rust_accel import WaveCache, stale_previews
        cache = WaveCache(280, 3)
        cache.put("a", [1.0], 3.)
        cache.put("b", [2.0], 3.)
        cache.get("a")[0][0] = 9.
        cache.put("c", [3.0], 3.)
        cache.put("oversized", [0.] * 50, 3.)
        self.assertEqual(cache.get("a"), ([1.], 3.))
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.used, 272)
        cache.clear()
        self.assertEqual(cache.used, 0)
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / f"preview_vi_voice_{i}.mp4" for i in range(4)]
            for i, path in enumerate(paths):
                path.touch()
                os.utime(path, (100+i,100+i))
            (Path(tmp) / "source.mp4").touch()
            self.assertEqual(list(map(Path, stale_previews(tmp))), paths[1::-1])
            self.assertTrue(all(p.exists() for p in paths))

    def test_mono_and_resampling_match_numpy_scipy(self):
        import media_decode as audio
        from scipy.signal import resample_poly
        self.assertIsNotNone(audio.downmix)
        self.assertIsNotNone(audio.resample_fir)
        rng = np.random.default_rng(2026)
        for channels in (1, 2, 3, 6, 7, 8):
            pcm = rng.normal(size=(3107, channels)).astype(np.float32)
            for axis, data in ((1, pcm), (0, pcm.T.copy()), (1, pcm[::2])):
                np.testing.assert_array_equal(audio.mean_channels(data, axis), data.mean(axis=axis))
        for length in (1, 5, 167, 16007):
            mono = rng.normal(size=length).astype(np.float32)
            for up, down in ((1, 3), (3, 1), (160, 441), (147, 160), (2, 3)):
                np.testing.assert_allclose(audio._polyphase_audio(mono, up, down),
                                           resample_poly(mono, up, down), rtol=1e-6, atol=1e-6)

    def test_crop_and_stream(self):
        ffmpeg = ocr._ffmpeg_path()
        if not Path(ffmpeg).is_file():
            self.skipTest("FFmpeg unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "video.mp4")
            subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=320x180:rate=10:duration=1", "-c:v", "libx264", path], check=True)
            for rect in ("", "0.1,0.25,0.5,0.25"):
                with patch.dict(os.environ, OCR_SUBTITLE_RECT=rect, OCR_SUBTITLE_REGION="bottom", OCR_CROP_RATIO="0.25"):
                    def stream():
                        return ocr._iter_ffmpeg_cropped_frames(path, width=320, height=180,
                            region="bottom", fps=10, start_seconds=0, end_seconds=1, total_steps=10)
                    reader, w, h, size = stream()
                    self.assertIsInstance(reader, ocr.OcrFrames)
                    try:
                        frames = [reader.read() for _ in range(10)]
                        self.assertIsNone(reader.read())
                    finally:
                        reader.close()
                    with patch.multiple(ocr, OcrFrames=None, ocr_crop_box=None):
                        proc, pw, ph, ps = stream()
                        with proc:
                            raw = proc.stdout.read()
                    self.assertEqual((w,h,size), (pw,ph,ps))
                    self.assertEqual(h, 45)
                    self.assertEqual(len(raw), size*10)
                    self.assertEqual(b"".join(f.tobytes() for f in frames), raw)
                    self.assertFalse(np.shares_memory(frames[0], frames[1]))

    def test_partial_frame_and_close(self):
        reader = ocr.OcrFrames([sys.executable, "-c", "print('abc')"], 128)
        self.assertIsNone(reader.read())
        reader.close()
        reader.close()
        self.assertIsNone(reader.read())

    def test_filter_merge_matches_reference(self):
        rng = random.Random(93)
        words = ["", "OK", "ZZXQ", "1234", "A", "字幕示例", "Xin chào", "한글", "カナ",
                 "字幕示例一", "字幕示例二", "hello world", "hello wor1d", "hello", "world"]
        rows = []
        for i in range(1200):
            row = dict(start=i*.2, end=i*.2+.18, text=rng.choice(words), tag=i)
            if rng.random() < .8:
                row.update(_frame_count=rng.choice([1,2,3]), _avg_score=rng.choice([None,.6,.8,.92]))
            rows.append(row)
        for language in ("zh", "ja", "ko", "auto", "en"):
            filtered = ocr._drop_temporal_noise_segments(rows, language)
            merged = ocr._merge_adjacent(filtered)
            with patch.multiple(ocr, ocr_merge=None, ocr_noise=None):
                self.assertEqual(filtered, ocr._drop_temporal_noise_segments(rows, language))
                self.assertEqual(merged, ocr._merge_adjacent(filtered))
        long = [dict(text="ab"*105, start=i, end=i+1) for i in range(2)]
        self.assertEqual(ocr._merge_adjacent(long)[0]["end"], 2)

    def test_layer_boundaries_match_reference(self):
        self.assertIsNotNone(visibility.active_layers)
        layers = [SimpleNamespace(start=a, end=b, visible=v) for a,b,v in
                  [(-1,2,True),(2,3,True),(0,0,True),(1,4,False),(3,2,True)]]
        def query(t):
            return visibility.layer_window(layers, t, lambda l, s: l.visible and
                (l.end <= max(0,l.start) or max(0,l.start) <= s < l.end))
        for t in (0,1,1.999,2,3,4,9):
            actual = query(t)
            with patch.object(visibility,"active_layers",None):
                self.assertEqual(actual,query(t))


def test_stroke_mask_layout_parity():
    if not ocr.OcrFrames:
        raise unittest.SkipTest("Requires the Rust OCR extension")
    from capcap_rust_accel import stroke_mask
    rng = np.random.default_rng(91)
    hsv = rng.integers(0, 256, (48, 160, 3), dtype=np.uint8)
    top = rng.integers(0, 256, (48, 160), dtype=np.uint8)
    h, s, v = hsv.transpose(2, 0, 1)
    expected = ((v >= 165) & (s <= 65) & (top >= 48)) | (
        (h >= 15) & (h <= 42) & (s >= 40) & (v >= 135) & (top >= 36))
    for step in (1, 2, -1):
        np.testing.assert_array_equal(stroke_mask(hsv[:, ::step], top[:, ::step]), expected[:, ::step])
