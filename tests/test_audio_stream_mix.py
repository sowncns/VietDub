"""Parity coverage for streaming audio through the timeline mixer."""
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import audio_mixer


class TestStreamingAudioMix(unittest.TestCase):
    def check_mix(self, sample_rate, channels, source_rate, source_channels, limited):
        if source_rate != sample_rate:
            try:
                from soxr import ResampleStream  # noqa: F401
            except ImportError:
                self.skipTest("stateful SoXR resampling is unavailable")
        samples = np.arange(source_rate * 2 + 37, dtype=np.float64) / source_rate
        left = (0.8 * np.sin(2 * np.pi * 337 * samples)).astype(np.float32)
        right = (0.6 * np.cos(2 * np.pi * 719 * samples)).astype(np.float32)
        wavs = {}
        values = left if source_channels == 1 else np.column_stack((left, right))
        for name, value in (("a.wav", values), ("b.wav", values[::-1])):
            encoded = io.BytesIO()
            sf.write(encoded, value, source_rate, format="WAV", subtype="PCM_16")
            wavs[name] = encoded.getvalue()

        original_open = sf.SoundFile
        original_exists = audio_mixer.os.path.exists
        def open_source(path, *args, **kwargs):
            if isinstance(path, str) and path in wavs:
                path = io.BytesIO(wavs[path])
            return original_open(path, *args, **kwargs)

        def render(data):
            encoded = io.BytesIO()
            sf.write(encoded, data, sample_rate, format="WAV", subtype="PCM_16")
            encoded.seek(0)
            return sf.read(encoded, dtype="int16")[0]

        tracks = [
            {"path": "a.wav", "start": 0.077, "source_start": 0.137, "volume": 165},
            {"path": "b.wav", "start": 0.289, "source_start": 0.016, "volume": 185},
        ]
        if limited:
            tracks[0]["end"] = 0.598
            tracks[1]["end"] = 0.961
        kwargs = dict(tracks=tracks, output_wav_path="result.wav", total_duration_ms=2119,
                      sample_rate=sample_rate, channels=channels, prevent_clipping=True)
        with (
            patch.object(sf, "SoundFile", side_effect=open_source),
            patch.object(audio_mixer.os.path, "exists", side_effect=lambda p: p in wavs or original_exists(p)),
            patch.object(audio_mixer, "_mix_buffer", side_effect=lambda shape: np.zeros(shape, dtype=np.float32)),
            patch.object(audio_mixer, "_atomic_write_wav", side_effect=lambda _, data, __: render(data)),
            patch.object(audio_mixer, "_MIX_READ_BLOCK", 4093),
        ):
            with patch.dict(audio_mixer.os.environ, {"STUDIO_BUFFER_MB": "128"}):
                expected = audio_mixer.mix_audio_tracks(**kwargs)
            with (
                patch.dict(audio_mixer.os.environ, {"STUDIO_BUFFER_MB": "0"}),
                patch.object(audio_mixer, "_read_mix_source", side_effect=AssertionError("whole-file decode")),
            ):
                actual = audio_mixer.mix_audio_tracks(**kwargs)
        np.testing.assert_array_equal(actual, expected)

    def test_remix_mono_to_stereo_at_actual_end_of_source(self):
        self.check_mix(48000, 2, 44100, 1, limited=False)

    def test_downmix_and_resample_to_a_timeline_window(self):
        self.check_mix(16000, 1, 48000, 2, limited=True)

    def test_downmix_without_resampling_after_a_seek(self):
        self.check_mix(48000, 1, 48000, 2, limited=True)


if __name__ == "__main__":
    unittest.main()
