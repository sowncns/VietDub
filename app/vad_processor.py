import os
import time
import traceback

import numpy as np
from runtime_paths import workspace_root
from services.resource_download_service import ResourceDownloadService

_VAD = None
_VAD_CONFIG = None
_WINDOW_SIZE = 0
_VAD_ERROR = ""
_RETRY_AFTER = 0.0


def ensure_silero_model() -> str:
    global _RETRY_AFTER
    service = ResourceDownloadService(workspace_root())
    model = service.silero_model_path()
    if model:
        _RETRY_AFTER = 0.0
        return model
    if time.monotonic() < _RETRY_AFTER:
        raise RuntimeError(_VAD_ERROR or "Silero VAD download temporarily unavailable")
    try:
        service.download_resource("sensevoice:vad")
    except Exception:
        _RETRY_AFTER = time.monotonic() + 60
        raise
    _RETRY_AFTER = 0.0
    return os.path.join(service.workspace_root, "bin", "silero_vad.onnx")


def _ensure_vad():
    global _VAD, _VAD_CONFIG, _WINDOW_SIZE, _VAD_ERROR
    if _VAD is not None:
        return

    try:
        import sherpa_onnx

        model = ensure_silero_model()
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = model
        # Lower threshold from 0.5 -> 0.35 so soft/whispered dialogue under BGM is not dropped.
        config.silero_vad.threshold = float(os.getenv("CAPCAP_VAD_THRESHOLD", "0.35"))
        config.silero_vad.min_silence_duration = 0.28
        config.silero_vad.min_speech_duration = 0.08
        config.sample_rate = 16000
        # Each Silero call handles only a 32 ms window. Leave cores for OCR.
        config.num_threads = 1

        _WINDOW_SIZE = config.silero_vad.window_size

        _VAD = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=30)
        _VAD_CONFIG = config
        _VAD_ERROR = ""
        print(f"[VAD] initialized OK, window_size={_WINDOW_SIZE}")

    except Exception as exc:
        traceback.print_exc()
        _VAD = None
        _VAD_ERROR = str(exc)


class WaveSlices:
    """Expose a seekable sound file as mono slices for VAD and recognition."""
    def __init__(self, source, *, first_channel=False):
        self.source = source
        self.first_channel = first_channel

    def __len__(self):
        return len(self.source)

    def __getitem__(self, region):
        start, stop, _ = region.indices(len(self))
        self.source.seek(start)
        audio = self.source.read(max(0, stop - start), dtype="float32")
        if audio.ndim == 1:
            return audio
        return audio[:, 0] if self.first_channel else audio.mean(axis=1)


def get_speech_segments(audio: np.ndarray, sr: int = 16000, *, on_scan=None) -> list[dict]:
    _ensure_vad()

    if _VAD is None:
        detail = f" ({_VAD_ERROR})" if _VAD_ERROR else ""
        message = f"Silero VAD is unavailable{detail}; refusing unsafe full-audio fallback."
        print(f"[VAD] {message}")
        raise RuntimeError(message)

    if sr != 16000:
        message = f"Silero VAD requires 16000Hz audio, received {sr}Hz."
        print(f"[VAD] {message}")
        raise RuntimeError(message)

    if audio is None or len(audio) == 0:
        return []

    try:
        detector = _VAD
        if _VAD_CONFIG is not None:
            import sherpa_onnx as _sherpa
            detector = _sherpa.VoiceActivityDetector(_VAD_CONFIG, buffer_size_in_seconds=30)
        elif hasattr(detector, "reset"):
            detector.reset()

        segments = []
        buffer = np.array([], dtype=np.float32)
        offset = 0
        last_percent = 0

        while offset < len(audio):
            remaining = min(sr * 5, len(audio) - offset)
            chunk = audio[offset:offset + remaining]
            buffer = np.concatenate([buffer, chunk])
            offset += remaining

            while len(buffer) >= _WINDOW_SIZE:
                detector.accept_waveform(buffer[:_WINDOW_SIZE])
                buffer = buffer[_WINDOW_SIZE:]

            percent = offset * 100 // len(audio)
            if on_scan and (percent >= last_percent + 5 or offset == len(audio)):
                last_percent = percent
                on_scan(percent, offset / sr)

            while not detector.empty():
                seg = detector.front
                start_sample = seg.start
                samples = seg.samples

                if samples is not None and len(samples) > 0:
                    end_sample = start_sample + len(samples)
                else:
                    end_sample = start_sample

                start = start_sample / sr
                end = min(end_sample, len(audio)) / sr

                if end > start:
                    segments.append({
                        "start": round(start, 3),
                        "end": round(end, 3),
                    })

                detector.pop()

        if len(buffer):
            detector.accept_waveform(np.pad(buffer, (0, _WINDOW_SIZE - len(buffer))))
        detector.flush()

        while not detector.empty():
            seg = detector.front
            start_sample = seg.start
            samples = seg.samples

            if samples is not None and len(samples) > 0:
                end_sample = start_sample + len(samples)
            else:
                end_sample = start_sample

            start = start_sample / sr
            end = min(end_sample, len(audio)) / sr

            if end > start:
                segments.append({
                    "start": round(start, 3),
                    "end": round(end, 3),
                })

            detector.pop()

        print(f"[VAD] raw segments: {len(segments)}")

        if not segments:
            # An empty result is a valid "no speech" outcome.  Do not turn
            # it into a full-duration speech segment.
            return []

        return segments

    except Exception:
        traceback.print_exc()
        message = "Silero VAD failed; refusing unsafe full-audio fallback."
        print(f"[VAD] {message}")
        raise RuntimeError(message)
