import os
import threading
import numpy as np
import scipy.io.wavfile as wavfile

_ENABLED = False
_recognizer = None
_current_model_dir = ""
_current_language = ""
_lock = threading.Lock()


def is_available() -> bool:
    global _ENABLED
    if _ENABLED:
        return True
    try:
        import sherpa_onnx
        _ENABLED = True
    except ImportError:
        _ENABLED = False
    return _ENABLED


def _lang_code(code: str) -> str:
    if not code or code in ("auto", ""):
        return "auto"
    from language_support import SENSEVOICE_LANGUAGES, language_code
    normalized = language_code(code)
    if normalized not in SENSEVOICE_LANGUAGES:
        raise ValueError(f"SenseVoice does not support '{code}'. Select Whisper for this language.")
    return normalized


def load_model(model_dir: str, language: str = "auto"):
    global _recognizer, _current_model_dir, _current_language
    import sherpa_onnx

    lang = _lang_code(language)
    with _lock:
        if _recognizer is not None and _current_model_dir == model_dir and _current_language == lang:
            return
        tokens_path = os.path.join(model_dir, "tokens.txt")
        if not os.path.exists(tokens_path):
            raise FileNotFoundError(f"SenseVoice tokens not found: {tokens_path}")
        onnx_files = [f for f in os.listdir(model_dir) if f.endswith(".onnx")]
        if not onnx_files:
            raise FileNotFoundError(f"No .onnx model found in {model_dir}")
        pref = "model.int8.onnx" if "model.int8.onnx" in onnx_files else onnx_files[0]
        model_path = os.path.join(model_dir, pref)

        threads = min(int(os.getenv("STUDIO_THREADS", "8")), 8, max(2, os.cpu_count() or 4))
        try:
            _recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=model_path,
                tokens=tokens_path,
                num_threads=threads,
                use_itn=True,
                sense_voice_language=lang,
            )
        except TypeError:
            _recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=model_path,
                tokens=tokens_path,
                num_threads=threads,
                use_itn=True,
            )
        _current_model_dir = model_dir
        _current_language = lang


_PUNCT_SPLIT = set("。！？?!;；\n")
_PUNCT_SOFT = set("，,…")


def _is_punct(tok: str) -> bool:
    return any(c in _PUNCT_SPLIT or c in _PUNCT_SOFT or c.isspace() for c in tok)


def _smart_split_sensevoice_tokens(tokens: list, timestamps: list, chunk_start: float, chunk_end: float) -> list[dict]:
    """Split SenseVoice tokens into clean, semantically coherent subtitle segments.

    Uses punctuation marks (terminal vs clause) and actual spoken pauses (inter-token gaps)
    to prevent clumping rapid multi-speaker dialogue together while keeping words intact.
    """
    if not tokens or not timestamps or len(tokens) != len(timestamps):
        return []

    items = [(str(tok), chunk_start + float(t)) for tok, t in zip(tokens, timestamps)]
    subsegs = []
    cur_toks = []
    cur_times = []

    for i, (tok, t) in enumerate(items):
        cur_toks.append(tok)
        cur_times.append(t)

        should_split = False
        if i < len(items) - 1:
            next_word_t = None
            for j in range(i + 1, len(items)):
                if not _is_punct(items[j][0]):
                    next_word_t = items[j][1]
                    break

            last_word_t = t
            if _is_punct(tok):
                for j in range(i - 1, -1, -1):
                    if not _is_punct(items[j][0]):
                        last_word_t = items[j][1]
                        break

            spoken_gap = (next_word_t - last_word_t) if next_word_t is not None else 0.0
            dur = t - cur_times[0]
            words_count = len([c for c in cur_toks if not _is_punct(c)])

            # 1. Dấu kết thúc câu (chấm, hỏi, than): luôn ngắt câu
            if any(c in _PUNCT_SPLIT for c in tok) and words_count >= 1:
                should_split = True
            # 2. Dấu phẩy: ngắt khi vế câu có nghĩa (>= 3 chữ) VÀ (có khoảng nghỉ >= 0.10s hoặc câu đã dài >= 1.5s)
            elif any(c in _PUNCT_SOFT for c in tok) and words_count >= 3:
                if spoken_gap >= 0.10 or dur >= 1.5:
                    should_split = True
            # 3. Macro-pause: chỉ ngắt khi không có dấu câu nếu có khoảng lặng thực sự lớn (>= 0.65s)
            elif spoken_gap >= 0.65 and words_count >= 1:
                should_split = True

        if should_split or i == len(items) - 1:
            txt = "".join(cur_toks).strip()
            is_pure = all(_is_punct(c) for c in txt)
            if is_pure and subsegs:
                subsegs[-1]["text"] += txt
                subsegs[-1]["end"] = round(cur_times[-1] + 0.10, 3)
            elif txt and not is_pure:
                subsegs.append({
                    "start": round(cur_times[0], 3),
                    "end": round(cur_times[-1] + 0.12, 3),
                    "text": txt,
                })
            cur_toks = []
            cur_times = []

    # Hậu xử lý: Gộp các mẩu cảm thán 1 chữ (như "啊，", "嗯。") đứng quá sát câu kế tiếp (< 0.25s)
    refined = []
    for s in subsegs:
        if not refined:
            refined.append(s)
            continue
        prev = refined[-1]
        gap_to_prev = s["start"] - prev["end"]
        chars_prev = len([c for c in prev["text"] if not _is_punct(c)])

        if chars_prev == 1 and gap_to_prev <= 0.25:
            s["text"] = prev["text"] + s["text"]
            s["start"] = prev["start"]
            refined[-1] = s
        else:
            refined.append(s)

    for s in refined:
        s["end"] = min(s["end"], round(chunk_end + 0.20, 3))

    return refined


def _format_time_hms(seconds: float) -> str:
    secs = int(max(0, seconds))
    h = secs // 3600
    m = (secs % 3600) // 60
    s = secs % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


class _WaveSlices:
    """Read only the requested samples from Studio's mono 16 kHz WAV."""
    def __init__(self, source):
        self.source = source

    def __len__(self):
        return len(self.source)

    def __getitem__(self, region):
        start, stop, _ = region.indices(len(self))
        self.source.seek(start)
        return self.source.read(max(0, stop - start), dtype="float32")


def unload_model():
    global _recognizer, _current_model_dir, _current_language
    with _lock:
        _recognizer = None
        _current_model_dir = _current_language = ""


def transcribe_audio(audio_path: str, model_dir: str, *, language: str = "auto", on_progress=None) -> list[dict]:
    import soundfile as sf

    load_model(model_dir, language=language)
    with sf.SoundFile(audio_path) as source:
        if source.samplerate == 16000 and source.channels == 1:
            return _decode(_WaveSlices(source), on_progress)
    # Compatibility for external inputs requiring rate conversion.
    sr, audio = wavfile.read(audio_path)
    if getattr(audio, "ndim", 1) > 1:
        audio = audio.mean(axis=1)
    if audio.dtype != np.float32:
        audio = audio.astype(np.float32) / 32768.0
    if sr != 16000:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(int(sr), 16000)
        audio = resample_poly(audio, 16000 // g, int(sr) // g).astype(np.float32)

    return _decode(audio, on_progress)


def _decode(audio, on_progress):
    from vad_processor import get_speech_segments
    try:
        from native_accel import clean_asr_segments
    except ImportError:
        from app.native_accel import clean_asr_segments

    total_samples = len(audio)
    total_duration = float(total_samples) / 16000.0
    def report_scan(percent, seconds):
        try:
            on_progress(0, f"Silero VAD · Tìm giọng nói {percent}% "
                           f"({_format_time_hms(seconds)} / {_format_time_hms(total_duration)})")
        except Exception:
            pass  # Progress reporting must not interrupt transcription.

    segments = get_speech_segments(audio, 16000, on_scan=report_scan if on_progress else None)
    total_segs = len(segments)
    results = []
    pad_samples = int(0.18 * 16000)  # 180ms speech pad to protect initial/final consonants
    batch_size = int(os.getenv("STUDIO_BATCH", "8"))
    has_batch_decode = hasattr(_recognizer, "decode_streams")

    padded_bounds = []
    for idx, seg in enumerate(segments):
        raw_start = int(seg["start"] * 16000)
        raw_end = int(seg["end"] * 16000)
        min_start = 0
        if idx > 0:
            prev_end = int(segments[idx - 1]["end"] * 16000)
            min_start = max(0, (prev_end + raw_start) // 2)
        max_end = total_samples
        if idx + 1 < total_segs:
            next_start = int(segments[idx + 1]["start"] * 16000)
            max_end = min(total_samples, (raw_end + next_start) // 2)
        start_s = max(min_start, raw_start - pad_samples)
        end_s = min(max_end, raw_end + pad_samples)
        padded_bounds.append((idx, seg, start_s, end_s))

    b_start = 0
    while b_start < len(padded_bounds):
        batch_size = max(1, min(batch_size, int(os.getenv("STUDIO_BATCH", "8"))))
        batch_items = padded_bounds[b_start : b_start + batch_size]
        b_start += len(batch_items)
        active_streams = []
        active_meta = []
        for idx, seg, start_s, end_s in batch_items:
            chunk = audio[start_s:end_s]
            if len(chunk) == 0:
                continue
            stream = _recognizer.create_stream()
            stream.accept_waveform(16000, chunk)
            active_streams.append(stream)
            active_meta.append((idx, seg, start_s / 16000.0, end_s / 16000.0))

        if not active_streams:
            continue

        if has_batch_decode and len(active_streams) > 1:
            _recognizer.decode_streams(active_streams)
        else:
            for stream in active_streams:
                _recognizer.decode_stream(stream)

        for stream, (idx, seg, chunk_start_sec, chunk_end_sec) in zip(active_streams, active_meta):
            res = stream.result
            text = res.text.strip()
            if text:
                subsegs = _smart_split_sensevoice_tokens(res.tokens, res.timestamps, chunk_start_sec, chunk_end_sec)
                if subsegs:
                    results.extend(subsegs)
                else:
                    results.append({
                        "start": round(seg["start"], 3),
                        "end": round(seg["end"], 3),
                        "text": text,
                    })

        last_idx, last_seg, _, _ = batch_items[-1]
        pct = min(99, max(1, int((last_idx + 1) * 100 / total_segs))) if total_segs > 0 else 50
        cur_hms = _format_time_hms(last_seg["end"])
        tot_hms = _format_time_hms(total_duration) if total_duration > 0 else "--:--"
        log_line = f"[SenseVoice Progress] {last_idx + 1}/{total_segs} segments ({pct}%) - {cur_hms} / {tot_hms}"
        print(log_line, flush=True)
        if on_progress:
            try:
                on_progress(pct, f"SenseVoice: {pct}% ({last_idx + 1}/{total_segs})", log_line)
            except Exception:
                pass

    if not results:
        # Even the no-VAD fallback must not pass an entire movie to ONNX.
        for start in range(0, total_samples, 30 * 16000):
            end = min(total_samples, start + 30 * 16000)
            stream = _recognizer.create_stream()
            stream.accept_waveform(16000, audio[start:end])
            _recognizer.decode_stream(stream)
            res = stream.result
            if res.text.strip():
                subsegs = _smart_split_sensevoice_tokens(res.tokens, res.timestamps, start / 16000, end / 16000)
                results.extend(subsegs or [{"start": start / 16000, "end": end / 16000, "text": res.text.strip()}])

    results = clean_asr_segments(results)
    tot_hms = _format_time_hms(total_duration) if total_duration > 0 else "--:--"
    print(f"[SenseVoice Progress] 100% ({tot_hms}) - {len(results)} segments completed", flush=True)
    if on_progress:
        try:
            on_progress(100, f"SenseVoice completed: {len(results)} segments")
        except Exception:
            pass
    return results
