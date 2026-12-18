"""Polyglot native accelerator bridge for CapCap (Rust PyO3 priority + C++/SIMD fallback).

Prioritizes the compiled Rust extension ``capcap_rust_accel`` (built from ``rust_accel/``)
for CPU-bound OCR subtitle fingerprinting, POPCNT Hamming distance, and ASR/TTS noise
filtering. Automatically falls back to an equivalent vectorized OpenCV/NumPy C-SIMD
implementation when the Rust extension is not compiled on the current host.
"""

from __future__ import annotations

import re
import numpy as np

try:
    import capcap_rust_accel as _rust_mod  # type: ignore[import-not-found]
    HAS_RUST_ACCEL = True
    ACCEL_BACKEND = "rust"
except Exception:
    _rust_mod = None
    HAS_RUST_ACCEL = False
    ACCEL_BACKEND = "cpp_simd"

_GRID_W = 160
_GRID_H = 48
_CJK_KANA_HANGUL_RE = re.compile(r"^[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]+$")
_TOPHAT_KERNEL_CACHE: dict[int, np.ndarray] = {}


def _vertical_kernel(ksize_y: int) -> np.ndarray:
    import cv2
    kern = _TOPHAT_KERNEL_CACHE.get(ksize_y)
    if kern is None:
        kern = cv2.getStructuringElement(cv2.MORPH_RECT, (1, ksize_y))
        _TOPHAT_KERNEL_CACHE[ksize_y] = kern
    return kern


def compute_subtitle_fingerprint(image: np.ndarray | None) -> np.ndarray:
    """Compute a background-invariant subtitle stroke mask on a coarse spatial grid.

    Suppresses large smooth bright background objects (white clothing, walls, sky,
    moving scenery) via a 1D vertical morphological TopHat filter while preserving
    outlined/high-contrast horizontal subtitle strokes and ignoring outer 5% edge watermarks.
    """
    if image is None or getattr(image, "size", 0) == 0:
        return np.zeros((1, 1), dtype=bool)

    import cv2
    h, w = image.shape[:2]
    gw = min(_GRID_W, max(1, w))
    gh = min(_GRID_H, max(1, h))
    small = cv2.resize(image, (gw, gh), interpolation=cv2.INTER_AREA) if (w != gw or h != gh) else image

    if small.ndim == 3 and small.shape[2] >= 3:
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        val = cv2.extractChannel(hsv, 2)
        ry = max(2, gh // 4)
        tophat = cv2.morphologyEx(val, cv2.MORPH_TOPHAT, _vertical_kernel(2 * ry + 1))
        if hasattr(_rust_mod, "stroke_mask"):
            mask = _rust_mod.stroke_mask(hsv, tophat)
        else:
            hue, sat = hsv[:, :, 0], hsv[:, :, 1]
            white_strokes = (val >= 165) & (sat <= 65) & (tophat >= 48)
            yellow_strokes = (hue >= 15) & (hue <= 42) & (sat >= 40) & (val >= 135) & (tophat >= 36)
            mask = white_strokes | yellow_strokes
    else:
        gray = small if small.ndim == 2 else cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        ry = max(2, gh // 4)
        tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, _vertical_kernel(2 * ry + 1))
        mask = (gray >= 165) & (tophat >= 48)

    if gw >= 40:
        margin = gw // 20
        mask[:, :margin] = False
        mask[:, gw - margin :] = False
    return mask


def hamming_distance(h1: np.ndarray | None, h2: np.ndarray | None) -> float:
    """Normalized active-stroke XOR/OR distance in [0.0, 1.0]."""
    if h1 is None or h2 is None:
        return 1.0
    if getattr(h1, "shape", None) != getattr(h2, "shape", None):
        return 1.0

    if HAS_RUST_ACCEL and h1.dtype == np.bool_ and h2.dtype == np.bool_ and h1.ndim == 2:
        try:
            return float(_rust_mod.hamming_distance(h1, h2))
        except Exception:
            pass

    total = int(np.count_nonzero(h1 | h2))
    if total == 0:
        return 0.0
    diff = int(np.count_nonzero(h1 != h2))
    return float(diff) / float(total)


def is_speakable_tts_text(text: str | None, target_lang: str = "vi") -> bool:
    """Return True if ``text`` has speakable words/digits for the target TTS language."""
    raw = str(text or "").strip()
    if not raw:
        return False
    if HAS_RUST_ACCEL:
        try:
            return bool(_rust_mod.is_speakable_tts_text(raw, str(target_lang or "vi")))
        except Exception:
            pass

    alnum = "".join(ch for ch in raw if ch.isalnum())
    if not alnum:
        return False
    lang = str(target_lang or "vi").strip().lower()
    if lang.startswith(("vi", "en")) and _CJK_KANA_HANGUL_RE.match(alnum):
        return False
    return True


def clean_asr_segments(segments: list[dict] | None) -> list[dict]:
    """Drop pure-punctuation / zero-alphanumeric breath hallucinations from raw ASR output."""
    if not segments:
        return []
    if HAS_RUST_ACCEL:
        try:
            return list(_rust_mod.clean_asr_segments(list(segments)))
        except Exception:
            pass
    cleaned: list[dict] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        txt = str(seg.get("text") or "").strip()
        if txt and any(ch.isalnum() for ch in txt):
            cleaned.append(seg)
    return cleaned


def mix_gain(dst, src, gain):
    if (hasattr(_rust_mod, "mix_gain") and src.dtype == dst.dtype == np.float32
            and src.flags.c_contiguous and dst.flags.c_contiguous
            and src.shape == dst.shape and not np.shares_memory(src, dst)):
        _rust_mod.mix_gain(dst.reshape(-1), src.reshape(-1), gain)
    else:
        dst += src if gain == 1.0 else src * gain


def stretch_into(dst, src):
    """Resample one nonempty timeline span into an existing float32 buffer."""
    if not len(src) or not len(dst):
        return
    if len(src) == len(dst):
        dst[:] = src
    elif (hasattr(_rust_mod, "stretch_into") and src.dtype == dst.dtype == np.float32
          and dst.flags.c_contiguous and src.flags.c_contiguous
          and not np.shares_memory(src, dst)):
        channels = 1 if src.ndim == 1 else src.shape[1]
        _rust_mod.stretch_into(dst.reshape(-1), src.reshape(-1), channels)
    else:
        positions = np.linspace(0, len(src) - 1, len(dst))
        frames = np.arange(len(src))
        if src.ndim == 1:
            dst[:] = np.interp(positions, frames, src)
        else:
            for channel, samples in enumerate(src.T):
                dst[:, channel] = np.interp(positions, frames, samples)


def mix_loop(dst, src, gain):
    """Mix a repeated clip without materializing a full-length music track."""
    if not len(src):
        return
    if (hasattr(_rust_mod, "mix_loop") and src.dtype == dst.dtype == np.float32
            and src.flags.c_contiguous and dst.flags.c_contiguous
            and not np.shares_memory(src, dst)):
        _rust_mod.mix_loop(dst.reshape(-1), src.reshape(-1), gain)
        return
    for start in range(0, len(dst), len(src)):
        part = dst[start:start + len(src)]
        mix_gain(part, src[:len(part)], gain)


def duck_mono_16k(audio, ranges, db, attack, release):
    if (not hasattr(_rust_mod, "duck_mono_16k") or audio.frame_rate != 16000
            or audio.channels != 1 or audio.sample_width != 2
            or not np.little_endian):
        return None
    # The first PyDub slice rounds the track to a whole millisecond, padding
    # the last partial frame with silence or trimming it as needed.
    if len(audio.raw_data) != len(audio) * 32:
        audio = audio[:]
    pcm = np.frombuffer(audio.raw_data, dtype=np.int16).copy()
    _rust_mod.duck_mono_16k(pcm, ranges, 10.0 ** (float(db) / 20.0),
                            max(0, attack), max(0, release))
    return audio._spawn(pcm.tobytes())
