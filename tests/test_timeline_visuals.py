#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_timeline_visuals.py

Unit tests for in-process thumbnail decoding and O(1) streaming waveform generation.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

# Ensure project root and app are in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import av
from app.media_decode import build_waveform, iter_video_thumbnails


class TestTimelineVisuals(unittest.TestCase):
    """Test native in-process video thumbnail and waveform generation."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_timeline_visuals_")

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_synthetic_video(self, filename: str = "synth_test.mp4", pts_offset: int = 0) -> str:
        """Create a 2-second synthetic video: first second RED, second second BLUE."""
        video_path = os.path.join(self.temp_dir, filename)
        container = av.open(video_path, mode="w", format="mp4")
        stream = container.add_stream("h264", rate=25)
        stream.width = 320
        stream.height = 240
        stream.pix_fmt = "yuv420p"

        # 50 frames: 25 red (0.0s - 0.96s), 25 blue (1.0s - 1.96s)
        for i in range(50):
            frame_arr = np.zeros((240, 320, 3), dtype=np.uint8)
            if i < 25:
                frame_arr[:, :, 0] = 240  # Red
            else:
                frame_arr[:, :, 2] = 240  # Blue
            frame = av.VideoFrame.from_ndarray(frame_arr, format="rgb24")
            frame.pts = pts_offset + i
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
        container.close()
        return video_path

    def _create_synthetic_audio(self, filename: str = "synth_audio.wav", duration_s: float = 3.0) -> str:
        """Create a synthetic multi-tone audio file."""
        audio_path = os.path.join(self.temp_dir, filename)
        sr = 16000
        t = np.linspace(0, duration_s, int(duration_s * sr), endpoint=False)
        audio = (0.5 * np.sin(2 * np.pi * 440 * t) + 0.3 * np.sin(2 * np.pi * 880 * t)).astype(np.float32)
        sf.write(audio_path, audio, sr, format="WAV", subtype="PCM_16")
        return audio_path

    def test_iter_video_thumbnails_pts_and_colors(self):
        """Ensure iter_video_thumbnails decodes frames with accurate PTS and colors with 0 subprocess calls."""
        video_path = self._create_synthetic_video()

        with patch("subprocess.Popen", side_effect=AssertionError("CLI invoked")), \
             patch("subprocess.run", side_effect=AssertionError("CLI invoked")):
            thumbnails = list(iter_video_thumbnails(video_path, [0.0, 1.2], width=180))

        self.assertEqual(len(thumbnails), 2)

        # First thumbnail at t=0.0s (Red)
        pts_0, rgb_0 = thumbnails[0]
        self.assertAlmostEqual(pts_0, 0.0, delta=0.08)
        self.assertEqual(rgb_0.shape[1], 180)  # Width
        self.assertEqual(rgb_0.shape[2], 3)    # RGB channels
        self.assertEqual(rgb_0.dtype, np.uint8)
        # Verify dominant red color
        self.assertGreater(rgb_0[:, :, 0].mean(), 180)
        self.assertLess(rgb_0[:, :, 2].mean(), 60)

        # Second thumbnail at t=1.2s (Blue)
        pts_1, rgb_1 = thumbnails[1]
        self.assertAlmostEqual(pts_1, 1.2, delta=0.08)
        self.assertEqual(rgb_1.shape[1], 180)
        self.assertEqual(rgb_1.shape[2], 3)
        self.assertEqual(rgb_1.dtype, np.uint8)
        # Verify dominant blue color
        self.assertGreater(rgb_1[:, :, 2].mean(), 180)
        self.assertLess(rgb_1[:, :, 0].mean(), 60)

    def test_iter_video_thumbnails_empty_and_invalid(self):
        """Ensure iter_video_thumbnails gracefully handles empty or invalid inputs."""
        video_path = self._create_synthetic_video()

        # Empty timestamps
        self.assertEqual(list(iter_video_thumbnails(video_path, [])), [])

        # Non-existent file
        self.assertEqual(list(iter_video_thumbnails("non_existent_file.mp4", [0.0, 1.0])), [])

        # Audio-only file
        audio_path = self._create_synthetic_audio()
        self.assertEqual(list(iter_video_thumbnails(audio_path, [0.0, 1.0])), [])

    def test_build_waveform_matches_batch(self):
        """Ensure streaming build_waveform matches the batch envelope algorithm with 0 subprocess calls."""
        audio_path = self._create_synthetic_audio(duration_s=4.0)

        with patch("subprocess.Popen", side_effect=AssertionError("CLI invoked")), \
             patch("subprocess.run", side_effect=AssertionError("CLI invoked")):
            waveform, duration_s = build_waveform(audio_path, bucket_count=300)

        self.assertAlmostEqual(duration_s, 4.0, delta=0.05)
        self.assertGreater(len(waveform), 0)
        self.assertTrue(all(0.0 <= x <= 1.0 for x in waveform))

        # Compute batch reference
        data, sr = sf.read(audio_path, dtype="float32")
        peak = float(np.max(np.abs(data)))
        norm_samples = data / peak
        actual_buckets = int(min(300, max(240, round(duration_s * 12.0))))
        chunk_size = max(256, int(np.ceil(norm_samples.size / max(1, actual_buckets))))
        batch_wf = []
        for start in range(0, norm_samples.size, chunk_size):
            chunk = norm_samples[start:start + chunk_size]
            abs_chunk = np.abs(chunk)
            pv = float(np.max(abs_chunk)) if abs_chunk.size else 0.0
            rv = float(np.sqrt(np.mean(np.square(chunk)))) if chunk.size else 0.0
            val = max(pv, rv * 1.15)
            batch_wf.append(min(1.0, max(0.03, val ** 0.85)))

        self.assertEqual(len(waveform), len(batch_wf))
        np.testing.assert_allclose(waveform, batch_wf, atol=1e-4)

    def test_build_waveform_silence_and_no_audio(self):
        """Ensure build_waveform returns zeros for silence and empty for no-audio without raising."""
        # 1. Pure silence
        silence_path = os.path.join(self.temp_dir, "silence.wav")
        sf.write(silence_path, np.zeros(32000, dtype=np.float32), 16000, format="WAV", subtype="PCM_16")
        wf_silence, dur_silence = build_waveform(silence_path)
        self.assertAlmostEqual(dur_silence, 2.0, delta=0.05)
        self.assertTrue(all(x == 0.0 for x in wf_silence))

        # 2. Video without audio stream
        video_path = self._create_synthetic_video()
        wf_no_audio, dur_video = build_waveform(video_path)
        self.assertEqual(wf_no_audio, [])
        self.assertAlmostEqual(dur_video, 2.0, delta=0.1)

        # 3. Non-existent path
        wf_none, dur_none = build_waveform("does_not_exist.wav")
        self.assertEqual(wf_none, [])
        self.assertEqual(dur_none, 0.0)

    def test_build_waveform_video_with_audio(self):
        """Ensure build_waveform decodes video audio via linear streaming fast path."""
        from fractions import Fraction
        video_path = os.path.join(self.temp_dir, "video_audio.mp4")
        container = av.open(video_path, mode="w", format="mp4")
        astream = container.add_stream("aac", rate=48000)
        astream.time_base = Fraction(1, 48000)
        t = np.linspace(0, 1.0, 1024, endpoint=False, dtype=np.float32)
        frame_data = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        pts = 0
        for _ in range(94):
            frame = av.AudioFrame.from_ndarray(frame_data.reshape(1, -1), format="fltp", layout="mono")
            frame.rate = 48000
            frame.pts = pts
            pts += 1024
            for p in astream.encode(frame):
                container.mux(p)
        for p in astream.encode(None):
            container.mux(p)
        container.close()

        with patch("subprocess.Popen", side_effect=AssertionError("CLI invoked")), \
             patch("subprocess.run", side_effect=AssertionError("CLI invoked")):
            wf, dur = build_waveform(video_path, bucket_count=300)

        self.assertAlmostEqual(dur, 2.0, delta=0.1)
        self.assertGreater(len(wf), 0)
        self.assertTrue(all(0.0 <= x <= 1.0 for x in wf))


    def test_bounded_waveform_cache_lru_and_fingerprint(self):
        """Ensure BoundedWaveformCache respects LRU eviction, byte budget, and fingerprint."""
        from app.media_decode import BoundedWaveformCache, WAVEFORM_ALGO_VERSION

        cache = BoundedWaveformCache(max_bytes=1000, max_entries=3)
        audio_path = self._create_synthetic_audio(duration_s=1.0)
        stat = os.stat(audio_path)

        fp = cache.compute_fingerprint(audio_path, stat, 100, stream_index=0)
        self.assertEqual(fp[0], WAVEFORM_ALGO_VERSION)
        self.assertEqual(fp[1], os.path.abspath(audio_path))
        self.assertEqual(fp[2], stat.st_size)
        self.assertEqual(fp[3], getattr(stat, "st_mtime_ns", 0))
        self.assertEqual(fp[4], 0)
        self.assertEqual(fp[5], 100)

        # Put entries
        cache.put(("key1",), ([0.1] * 10, 1.0))
        cache.put(("key2",), ([0.2] * 10, 1.0))
        cache.put(("key3",), ([0.3] * 10, 1.0))
        self.assertIsNotNone(cache.get(("key1",)))
        self.assertIsNotNone(cache.get(("key2",)))
        self.assertIsNotNone(cache.get(("key3",)))

        # 4th entry should evict key1 (least recently used)
        cache.put(("key4",), ([0.4] * 10, 1.0))
        self.assertIsNone(cache.get(("key1",)))
        self.assertIsNotNone(cache.get(("key4",)))


    def test_iter_video_thumbnails_nonzero_stream_start_time(self):
        """Ensure iter_video_thumbnails accurately seeks and yields relative presentation times for start_time != 0."""
        # Video with 2.0s PTS offset (start_time != 0)
        video_path = self._create_synthetic_video(filename="offset_test.mp4", pts_offset=50)

        with patch("subprocess.Popen", side_effect=AssertionError("CLI invoked")), \
             patch("subprocess.run", side_effect=AssertionError("CLI invoked")):
            thumbs = list(iter_video_thumbnails(video_path, [0.0, 1.2], width=180))

        self.assertEqual(len(thumbs), 2)
        pts_0, rgb_0 = thumbs[0]
        pts_1, rgb_1 = thumbs[1]

        # First frame should be near 0.0s (relative presentation start) and RED
        self.assertAlmostEqual(pts_0, 0.0, delta=0.08)
        self.assertGreater(rgb_0[:, :, 0].mean(), 180)
        self.assertLess(rgb_0[:, :, 2].mean(), 60)

        # Second frame should be near 1.2s and BLUE
        self.assertAlmostEqual(pts_1, 1.2, delta=0.1)
        self.assertGreater(rgb_1[:, :, 2].mean(), 180)
        self.assertLess(rgb_1[:, :, 0].mean(), 60)

    def test_iter_video_thumbnails_memory_and_count_budget(self):
        """Ensure iter_video_thumbnails enforces max_thumbnails downsampling and max_bytes memory budget."""
        video_path = self._create_synthetic_video()

        # Request 100 timestamps with max_thumbnails=10
        timestamps = [i * 0.02 for i in range(100)]
        thumbs = list(iter_video_thumbnails(video_path, timestamps, width=180, max_thumbnails=10))
        self.assertLessEqual(len(thumbs), 10)

        # Request with small byte budget
        max_bytes_budget = 150_000
        thumbs_budget = list(iter_video_thumbnails(video_path, timestamps, width=180, max_bytes=max_bytes_budget))
        total_bytes = sum(arr.nbytes for _, arr in thumbs_budget)
        self.assertLessEqual(total_bytes, max_bytes_budget)


if __name__ == "__main__":
    unittest.main()
