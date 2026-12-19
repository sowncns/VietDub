import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import ocr_processor


class TestMetadataProbe(unittest.TestCase):
    def test_reads_only_duration_metadata(self):
        with patch.object(ocr_processor.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "1651.2\n", "")) as run, patch.object(ocr_processor, "_open_video") as open_video:
            self.assertEqual(ocr_processor._probe_video_duration("movie.mp4"), 1651.2)
        command = run.call_args.args[0]
        self.assertEqual(Path(command[0]).name, "ffprobe.exe" if os.name == "nt" else "ffprobe")
        self.assertIn("format=duration", command)
        self.assertNotIn("null", command)
        self.assertEqual(run.call_args.kwargs["timeout"], 10)
        open_video.assert_not_called()

    def test_missing_probe_and_invalid_metadata_fall_back_without_decoding(self):
        failures = [FileNotFoundError(), subprocess.TimeoutExpired("ffprobe", 10)]
        invalid = [subprocess.CompletedProcess([], code, value, "") for code, value in
                   [(0, "N/A"), (0, "nan"), (0, "inf"), (0, "-5"), (1, "25")]]
        for outcome in failures + invalid:
            with self.subTest(outcome=outcome):
                cap = MagicMock()
                cap.get.side_effect = lambda key: 25 if key == cv2.CAP_PROP_FPS else 41280
                kwargs = {"side_effect": outcome} if isinstance(outcome, Exception) else {"return_value": outcome}
                with patch.object(ocr_processor.subprocess, "run", **kwargs), patch.object(ocr_processor, "_open_video", return_value=cap):
                    self.assertEqual(ocr_processor._probe_video_duration("movie.mp4"), 1651.2)
                cap.release.assert_called_once()
                cap.read.assert_not_called()
                cap.grab.assert_not_called()


class FakeCapture:
    def __init__(self, *, seek_cost=0.02, grab_cost=0.0001, total=400):
        self.position = 0
        self.total = total
        self.now = 0.0
        self.seek_cost = seek_cost
        self.grab_cost = grab_cost
        self.seeks = []

    def set(self, key, value):
        self.position = int(value)
        self.seeks.append(self.position)
        self.now += self.seek_cost
        return True

    def grab(self):
        self.now += self.grab_cost
        if self.position >= self.total:
            return False
        self.position += 1
        return True

    def read(self):
        self.now += 0.001
        if self.position >= self.total:
            return False, None
        frame = np.full((2, 2, 3), self.position % 256, dtype=np.uint8)
        self.position += 1
        return True, frame


class TestFrameReader(unittest.TestCase):
    def test_adapts_to_decode_cost_and_preserves_frame_indices(self):
        for seek_cost, grab_cost, expected in [(0.02, 0.0001, "sequential"), (0.0001, 0.002, "seek")]:
            with self.subTest(expected=expected):
                cap = FakeCapture(seek_cost=seek_cost, grab_cost=grab_cost)
                reader = ocr_processor._OcrFrameReader(cap)
                indices = [round(index * 12.5) for index in range(15)]
                with patch.object(ocr_processor.time, "perf_counter", side_effect=lambda: cap.now):
                    for index in indices:
                        success, frame = reader.read(index)
                        self.assertTrue(success)
                        self.assertEqual(int(frame[0, 0, 0]), index % 256)
                self.assertEqual(reader.strategy, expected)
                if expected == "sequential":
                    self.assertLess(len(cap.seeks), len(indices))

    def test_ranges_repeated_frames_reverse_seeks_sparse_sampling_and_eof(self):
        for mode in ("seek", "sequential", "auto"):
            with self.subTest(mode=mode):
                cap = FakeCapture()
                reader = ocr_processor._OcrFrameReader(cap, mode=mode)
                with patch.object(ocr_processor.time, "perf_counter", side_effect=lambda: cap.now):
                    for index in [27, 27, 28, 39, 180, 8, 10, 399]:
                        success, frame = reader.read(index)
                        self.assertTrue(success)
                        self.assertEqual(int(frame[0, 0, 0]), index % 256)
                    success, frame = reader.read(400)
                    self.assertFalse(success)
                    self.assertIsNone(frame)
                self.assertEqual(cap.seeks[0], 27)
                if mode == "auto":
                    self.assertIn(180, cap.seeks)

    def test_real_video_frames_match_random_seeks(self):
        with tempfile.TemporaryDirectory() as directory:
            video = os.path.join(directory, "frames.avi")
            writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), 25, (64, 48))
            if not writer.isOpened():
                self.skipTest("MJPG encoder unavailable")
            rng = np.random.default_rng(12)
            try:
                for _ in range(40):
                    writer.write(rng.integers(0, 256, (48, 64, 3), dtype=np.uint8))
            finally:
                writer.release()
            indices = [0, 3, 7, 11, 15, 19, 23, 27, 31, 35, 34, 39]
            reference = cv2.VideoCapture(video)
            expected = []
            try:
                for index in indices:
                    reference.set(cv2.CAP_PROP_POS_FRAMES, index)
                    success, frame = reference.read()
                    self.assertTrue(success)
                    expected.append(frame)
            finally:
                reference.release()
            for mode in ("auto", "sequential"):
                cap = cv2.VideoCapture(video)
                try:
                    reader = ocr_processor._OcrFrameReader(cap, mode=mode)
                    for index, frame in zip(indices, expected):
                        success, actual = reader.read(index)
                        self.assertTrue(success)
                        self.assertTrue(np.array_equal(actual, frame))
                finally:
                    cap.release()


class TestExactCropDedup(unittest.TestCase):
    def test_transcription_parity_in_opencv_and_ffmpeg_readers(self):
        blank = np.zeros((48, 144, 3), dtype=np.uint8)
        first, second = blank.copy(), blank.copy()
        for text, crop in (("A1", first), ("A8", second)):
            cv2.putText(crop, text, (15, 36), cv2.FONT_HERSHEY_SIMPLEX, .95, (255, 255, 255), 2)
        crops = [first] * 4 + [blank] * 4 + [second] + [blank] * 3

        class Capture(FakeCapture):
            def get(self, key):
                return {cv2.CAP_PROP_FPS: 4, cv2.CAP_PROP_FRAME_COUNT: len(crops),
                        cv2.CAP_PROP_FRAME_WIDTH: 192, cv2.CAP_PROP_FRAME_HEIGHT: 64}[key]

            def read(self):
                if self.position >= len(crops):
                    return False, None
                frame = np.full((64, 192, 3), self.position, dtype=np.uint8)
                frame[8:56, 24:168] = crops[self.position]
                self.position += 1
                return True, frame

            def release(self):
                pass

        def recognize(_engine, crop, **_):
            if np.array_equal(crop, first):
                text = "A1"
            elif np.array_equal(crop, second):
                text = "A8"
            else:
                self.fail("Unexpected OCR input")
            lines = ocr_processor._LocatedLines()
            lines.append(text)
            lines.regions.append((text, .3, .6, .2, .3))
            return lines, [.99]

        def run(reader, limit):
            proc = MagicMock()
            proc.stdout = io.BytesIO(b"".join(c.tobytes() for c in crops))
            regions = []
            with (tempfile.TemporaryDirectory() as spool,
                  patch.dict(os.environ, OCR_SUBTITLE_RECT=".125,.125,.75,.75", CAPCAP_OCR_FFMPEG_PIPE="1"),
                  patch.object(ocr_processor, "EXACT_HASH_THRESHOLD", .1),
                  patch.object(ocr_processor, "_MAX_EXACT_CROP_BYTES", limit),
                  patch.object(ocr_processor, "_open_video", return_value=Capture()),
                  patch.object(cv2, "VideoCapture", Capture),
                  patch.object(ocr_processor, "_iter_ffmpeg_cropped_frames",
                               return_value=(proc, 144, 48, blank.nbytes)) as pipe,
                  patch.object(ocr_processor, "ocr_frame", side_effect=recognize) as recognize_frame,
                  patch.object(ocr_processor, "_crop_hash", wraps=ocr_processor._crop_hash) as fingerprint):
                options = {"frame_read_mode": "sequential"} if reader == "opencv" else {}
                cues = ocr_processor.transcribe_video_ocr(
                    "synthetic.mp4", fps=4, ocr_engine=object(), language="en", upload_frames=Path(spool),
                    on_regions=lambda ts, boxes: regions.append((ts, tuple(boxes))), **options)
                frames = [json.loads(p.read_text()) for p in Path(spool).glob("*.json")]
                self.assertEqual(sorted(f[0] for f in frames), [["A1"], ["A8"]])
            self.assertEqual(pipe.call_count, int(reader == "ffmpeg"))
            return cues, regions, recognize_frame.call_count, fingerprint.call_count

        for reader in ("opencv", "ffmpeg"):
            with self.subTest(reader=reader):
                baseline = run(reader, 0)
                optimized = run(reader, ocr_processor._MAX_EXACT_CROP_BYTES)
                self.assertEqual(optimized[:3], baseline[:3])
                cues, regions, calls, hashes = optimized
                self.assertEqual([(c["text"], c["start"], c["end"]) for c in cues],
                                 [("A1", 0., .875), ("A8", 1.875, 2.125)])
                self.assertEqual([ts for ts, _ in regions], [0., .25, .5, .75, 2.])
                self.assertEqual(calls, 2)
                self.assertEqual((baseline[3], hashes), (12, 4))

    def test_reuse_requires_identical_pixels_and_enabled_fingerprint_gate(self):
        image = np.zeros((48, 144, 3), dtype=np.uint8)
        cv2.putText(image, "A1", (15, 36), cv2.FONT_HERSHEY_SIMPLEX, .95, (255, 255, 255), 2)
        profiling = {"change_detection": 0., "blank_detection": 0.}
        gate = ocr_processor._OcrSampleGate(profiling)
        with (patch.object(ocr_processor, "EXACT_HASH_THRESHOLD", .1),
              patch.object(ocr_processor, "_crop_hash", wraps=ocr_processor._crop_hash) as fingerprint):
            self.assertEqual(gate.classify(image), "ocr")
            self.assertEqual(gate.classify(image), "repeat")
            image[0, 0, 0] = 1
            self.assertEqual(gate.classify(image), "repeat")  # Existing near-match, not exact reuse.
            self.assertEqual(fingerprint.call_count, 2)
            self.assertEqual(gate.exact_repeats, 1)
        with patch.object(ocr_processor, "EXACT_HASH_THRESHOLD", 0.):
            self.assertEqual(gate.classify(image), "ocr")
            self.assertEqual(gate.classify(image), "ocr")
            self.assertIsNone(gate.last_pixels)


if __name__ == "__main__":
    unittest.main()
