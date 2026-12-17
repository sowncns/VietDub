import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import native_accel as accel
import vocal_processor as vocal


class NativeTransforms(unittest.TestCase):
    def test_timeline_interpolation_and_partial_loops(self):
        rng = np.random.default_rng(9)
        for channels in (1, 2):
            for n, size in [(1, 31), (31, 1), (51, 51), (101, 75), (23, 1081)]:
                shape = (channels,) if channels == 2 else ()
                src = rng.normal(size=(n, *shape)).astype(np.float32)
                dst = np.empty((size, *shape), dtype=np.float32)
                positions = np.linspace(0, n - 1, size)
                reference = np.stack([np.interp(positions, np.arange(n), x)
                                      for x in src.reshape(n, channels).T], axis=1)
                accel.stretch_into(dst, src)
                np.testing.assert_array_equal(dst, reference.reshape(dst.shape).astype(np.float32))
                expected = dst + np.resize(src, dst.shape) * 0.73
                accel.mix_loop(dst, src, 0.73)
                np.testing.assert_array_equal(dst, expected)

    def test_ducking_matches_pydub_exactly(self):
        import audio_mixer
        from pydub import AudioSegment
        pcm = np.random.default_rng(1).integers(-32768, 32768, 16000, dtype=np.int16)
        sound = AudioSegment(pcm.tobytes(), sample_width=2, frame_rate=16000, channels=1)
        for attack, release, db in [(0, 0, -6), (50, 220, -12), (150, 100, -7.2), (80, 120, 2)]:
            options = dict(background_audio=sound, ducking_ranges=[(0, 14), (19, 401), (440, 1000)],
                           duck_amount_db=db, attack_ms=attack, release_ms=release)
            with patch.object(accel, "_rust_mod", None):
                reference = audio_mixer._apply_timeline_ducking(**options)
            actual = audio_mixer._apply_timeline_ducking(**options)
            np.testing.assert_array_equal(np.frombuffer(actual.raw_data, dtype=np.int16),
                                          np.frombuffer(reference.raw_data, dtype=np.int16))
            self.assertEqual(sound.raw_data, pcm.tobytes())

        # Real tracks can have a partial millisecond at either rounding boundary.
        for samples in (15999, 16001):
            options["background_audio"] = AudioSegment(
                np.resize(pcm, samples).tobytes(), sample_width=2, frame_rate=16000, channels=1)
            with patch.object(accel, "_rust_mod", None):
                reference = audio_mixer._apply_timeline_ducking(**options)
            actual = audio_mixer._apply_timeline_ducking(**options)
            self.assertEqual(actual.raw_data, reference.raw_data)

    def test_streamed_mono_matches_batched_stereo_with_margins(self):
        model = vocal._STFT()
        trim = model.n_fft // 2
        stride = model.chunk_size - 2 * trim
        rng = np.random.default_rng(7)

        class Session:
            def run(self, _, inputs):
                spec = inputs["input"]
                # Mix in the right channel so dropping it before inference fails.
                return [spec + 0.25 * np.roll(spec, 2, axis=1)]

        for length, margin in [(12000, 0), (stride, 0), (2 * stride + 100, 44100)]:
            mix = rng.normal(0, 0.1, (2, length)).astype(np.float32)
            padded = np.pad(mix, ((0, 0), (trim, trim + (-length) % stride)))
            windows = np.stack([padded[:, i:i+model.chunk_size] for i in range(0, length, stride)])
            predicted = Session().run(None, {"input": model.stft(windows)})[0]
            expected = model.istft(predicted)[:, 0, trim:-trim].flatten()
            actual = vocal._instrumental_mono(Session(), model, mix, margin, length - margin)
            np.testing.assert_allclose(actual, expected[margin:length-margin], atol=1e-6)

    def test_mdx_fft_and_overlap_add(self):
        model = vocal._STFT()
        rng = np.random.default_rng(43)
        data = rng.normal(0, 0.1, (1, 2, model.chunk_size)).astype(np.float32)
        spec = model.stft(data)
        self.assertEqual(spec.shape, (1, 4, 3072, 256))
        for ch in range(2):
            padded = np.pad(data[0, ch], 3072)
            for t in (0, 1, 128, 255):
                frame = padded[t*1024:t*1024+6144] * model.window_stft
                expected = np.fft.rfft(frame.astype(np.float64))[:-1]
                actual = spec[0, ch*2, :, t] + 1j * spec[0, ch*2+1, :, t]
                np.testing.assert_allclose(actual, expected, atol=1e-5)
        restored = model.istft(spec)
        # Restore the Nyquist component dropped by the MDX input layout.
        pad = np.zeros((1, 4, 1, 256), dtype=np.float32)
        for ch in range(2):
            frames = np.lib.stride_tricks.sliding_window_view(np.pad(data[0, ch], 3072), 6144)[::1024]
            pad[0, 2*ch, 0] = (frames * model.window_stft * (-1.)**np.arange(6144)).sum(axis=1)
        np.testing.assert_allclose(model.istft(spec, pad), data, atol=1e-6)
        with patch.object(vocal, "_rust_mod", None):
            np.testing.assert_allclose(restored, model.istft(spec), atol=1e-6)

    def test_fingerprint_matches_opencv(self):
        rng = np.random.default_rng(17)
        for shape in [(135, 960, 3), (48, 160, 3), (27, 39, 3)]:
            crop = rng.integers(0, 256, shape, dtype=np.uint8)
            mask = accel.compute_subtitle_fingerprint(crop)
            with patch.object(accel, "_rust_mod", None):
                np.testing.assert_array_equal(mask, accel.compute_subtitle_fingerprint(crop))

    def test_timeline_gain(self):
        for channels in (1, 2):
            src = np.linspace(-1, 1, 128, dtype=np.float32).reshape(-1, channels)
            dst = np.full_like(src, 0.4)
            expected = dst + src * 0.72
            accel.mix_gain(dst, src, 0.72)
            np.testing.assert_allclose(dst, expected, atol=1e-7)
