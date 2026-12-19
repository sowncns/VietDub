from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import difflib
import math
import os
import re
import shutil
import subprocess
import threading
import time

import cv2
import numpy as np

from runtime_paths import bin_path, subprocess_hidden_kwargs, subprocess_text_kwargs
from ocr_quality import DETECTOR_SIZES, ocr_quality, windows_ocr_workers

try:
    from capcap_rust_accel import OcrFrames, ocr_crop_box, ocr_merge, ocr_noise
except (ImportError, OSError):
    OcrFrames = ocr_crop_box = ocr_merge = ocr_noise = None

if os.getenv("CAPCAP_RUST_OCR") == "0":
    OcrFrames = ocr_crop_box = ocr_merge = ocr_noise = None

try:
    from capcap_rust_accel import dim_ocr, blank_ocr
except (ImportError, OSError):
    dim_ocr = blank_ocr = None
if os.getenv("CAPCAP_RUST_OCR") == "0":
    dim_ocr = blank_ocr = None

_OCR_ENGINE = None
_OCR_ENGINE_LOCK = threading.Lock()


class _ReusableDetectorPreProcess:
    """Apply RapidOCR's exact per-channel normalization via 256-entry tables."""

    def __init__(self, target, shared_buffers):
        self._target = target
        self._shared_buffers = shared_buffers

    def __getattr__(self, name):
        return getattr(self._target, name)

    def __call__(self, image):
        if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
            return self._target(image)
        resized = self._target.resize(image)
        if resized is None:
            return None

        shape = tuple(resized.shape)
        # Different crops can create very large tensors. Keep only the most
        # recent shape; all calls for a given video normally share that shape.
        cache = self._shared_buffers
        if cache.get("shape") != shape:
            cache.clear()
            height, width, channels = shape
            cache.update(
                shape=shape,
                planes=tuple(np.empty((height, width), np.uint8) for _ in range(channels)),
                output=np.empty((1, channels, height, width), np.float32),
            )

        # Evaluate the same float32 -> float64 -> float32 expression as the
        # original detector, but only once per possible byte and channel.
        key = (self.scale, tuple(self.mean), tuple(self.std))
        if cache.get("normalization") != key:
            ramp = np.arange(256, dtype=np.float32)[:, None]
            values = (ramp * self.scale - self.mean) / self.std
            cache["tables"] = np.ascontiguousarray(values.T, dtype=np.float32)
            cache["normalization"] = key
        planes = cv2.split(resized, cache["planes"])
        for plane, table, dst in zip(planes, cache["tables"], cache["output"][0]):
            cv2.LUT(plane, table, dst=dst)
        return cache["output"]


def _enable_reusable_detector_preprocess(engine):
    """Install the validated detector-only optimization on one OCR engine."""
    detector = getattr(engine, "text_det", None)
    if detector is None or getattr(detector, "_capcap_reusable_preprocess", False):
        return engine
    original_get_preprocess = detector.get_preprocess
    shared_buffers = {}

    def get_preprocess(*args, **kwargs):
        target = original_get_preprocess(*args, **kwargs)
        return _ReusableDetectorPreProcess(target, shared_buffers)

    detector.get_preprocess = get_preprocess
    detector._capcap_reusable_preprocess = True
    return engine

MAX_CROP_WIDTH = 960
EMPTY_TOLERANCE = 2
EXACT_HASH_THRESHOLD = float(os.getenv("OCR_HASH_THRESHOLD", "0.10"))
_MAX_EXACT_CROP_BYTES = 2 * 1024 * 1024
_OCR_MODEL_SETS = (
    (
        "PP-OCRv4",
        (
            "ch_PP-OCRv4_det_mobile.onnx",
            "ch_PP-OCRv4_rec_mobile.onnx",
            "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
            "ppocr_keys_v1.txt",
        ),
    ),
    (
        "PP-OCRv6",
        (
            "PP-OCRv6_det_small.onnx",
            "PP-OCRv6_rec_small.onnx",
            "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
        ),
    ),
)
_OCR_HANDLE_RE = re.compile(r"@\s*[A-Za-z0-9_\-\u3400-\u9fff]{1,24}")
_OCR_WATERMARK_PATTERNS = [
    re.compile(r"[\u3400-\u9fff]{1,6}漫(?:剧|居|刷)"),
    re.compile(r"专店"),
]
_OCR_STRIP_PUNCTUATION = " -_.,;:!?|/\\[]{}()<>'\"`~，。！？；：、“”‘’（）【】《》…—·．、"
_OCR_HAS_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
_OCR_HAS_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_OCR_HAS_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_OCR_HAS_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")


def _normalize_ocr_lang(language: str) -> str:
    raw = str(language or "").strip().lower().replace("_", "-")
    if raw.startswith("zh") or raw == "chinese":
        return "zh"
    if raw.startswith("ja") or raw.startswith("jp") or raw == "japanese":
        return "ja"
    if raw.startswith("ko") or raw.startswith("kr") or raw == "korean":
        return "ko"
    return ""


def _matches_cjk_language(text: str, lang: str) -> bool:
    if lang == "zh":
        return bool(_OCR_HAS_HAN_RE.search(text))
    if lang == "ja":
        return bool(_OCR_HAS_CJK_RE.search(text))
    if lang == "ko":
        return bool(_OCR_HAS_HANGUL_RE.search(text) or _OCR_HAS_HAN_RE.search(text))
    return True


def _is_gibberish_ascii_spike(text: str) -> bool:
    compact = "".join(str(text or "").split())
    if len(compact) < 4 or not compact.isascii() or not compact.isalnum():
        return False
    if not any(ch.isalpha() for ch in compact) or compact != compact.upper():
        return False
    vowels = sum(1 for ch in compact if ch in "AEIOU")
    if vowels == 0:
        return True
    max_cons_run = 0
    cur_run = 0
    for ch in compact:
        if ch.isalpha() and ch not in "AEIOU":
            cur_run += 1
            if cur_run > max_cons_run:
                max_cons_run = cur_run
        else:
            cur_run = 0
    if max_cons_run >= 4:
        return True
    return len(compact) >= 5 and (vowels / float(len(compact))) < 0.20
_OCR_RADICAL_REPLACEMENTS = (
    ("亻尔", "你"),
    ("亻故", "做"),
    ("亻门", "们"),
    ("亻旦", "但"),
    ("亻也", "他"),
    ("亻义", "仪"),
    ("亻青", "倩"),
    ("彳亍", "行"),
    ("讠兑", "说"),
    ("讠青", "请"),
    ("讠讠", "计"),
)


def _onnx_cuda_provider_ready() -> tuple[bool, str]:
    """Return whether ONNX Runtime's CUDA provider can actually load.

    ``get_available_providers`` only reports that the provider was compiled
    into the installed package.  It does not verify dependent CUDA DLLs.
    RapidOCR otherwise tries every model with CUDA, emits repeated loader
    errors, then silently runs each one on CPU.
    """
    try:
        import onnxruntime
        if "CUDAExecutionProvider" not in onnxruntime.get_available_providers():
            return False, "CUDAExecutionProvider is not installed"
        if os.name == "nt":
            import ctypes
            provider_dll = os.path.join(
                os.path.dirname(onnxruntime.__file__), "capi", "onnxruntime_providers_cuda.dll"
            )
            if not os.path.isfile(provider_dll):
                return False, "onnxruntime CUDA provider DLL is not installed"
            try:
                ctypes.WinDLL(provider_dll)
            except OSError as exc:
                return False, str(exc)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def _get_lock():
    return _OCR_ENGINE_LOCK


def _media_tool(name):
    if os.name == "nt":
        return os.path.join(bin_path("ffmpeg"), name + ".exe")
    bundled = os.path.join(bin_path("ffmpeg"), name)
    return bundled if os.access(bundled, os.X_OK) else shutil.which(name) or name


def _ffmpeg_path():
    return _media_tool("ffmpeg")


def _probe_video_duration(video_path):
    """Read container metadata without decoding the entire video first."""
    try:
        result = subprocess.run(
            [_media_tool("ffprobe"), "-v", "error",
             "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
            capture_output=True, timeout=10, **subprocess_text_kwargs(),
        )
        duration = float(result.stdout.strip())
        if result.returncode == 0 and math.isfinite(duration) and duration > 0:
            return duration
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        pass

    # Source/portable installs may lack ffprobe. OpenCV reads header metadata;
    # it does not need a full decoding pass either.
    cap = _open_video(video_path)
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if math.isfinite(fps) and math.isfinite(frames) and fps > 0 and frames > 0:
            return frames / fps
    finally:
        cap.release()
    return 60.0  # Retain the previous fallback when no duration metadata exists.


class _OcrFrameReader:
    """Sample the same frame indices using the cheaper measured decode path.

    Random seeks can repeatedly decode the same GOP. grab() advances through
    intervening frames without converting each one to a BGR image. A short
    alternating calibration avoids forcing linear decoding on intra-frame
    videos or sparse sampling, where seeking can be cheaper.
    """

    def __init__(self, cap, mode="auto"):
        self.cap = cap
        self.mode = mode if mode in ("auto", "seek", "sequential") else "auto"
        self.next_frame = None
        self.strategy = None
        self.timings = {"seek": [], "sequential": []}
        self.calibration_gap = None

    def read(self, frame_index):
        gap = frame_index - self.next_frame if self.next_frame is not None else None
        calibrating = False
        if gap is None or gap < 0:
            method = "seek"
        elif gap == 0:
            method = "sequential"
        elif self.mode != "auto":
            method = self.mode
        elif gap > 120:
            method = "seek"
        else:
            if self.calibration_gap is None or abs(gap - self.calibration_gap) > 1:
                self.calibration_gap = gap
                self.timings = {"seek": [], "sequential": []}
                self.strategy = None
            if self.strategy is None:
                calibrating = True
                method = "seek" if len(self.timings["seek"]) <= len(self.timings["sequential"]) else "sequential"
            else:
                method = self.strategy

        started = time.perf_counter()
        if method == "seek":
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
        else:
            for _ in range(gap or 0):
                if not self.cap.grab():
                    return False, None
                self.next_frame += 1
        success, image = self.cap.read()
        elapsed = time.perf_counter() - started
        if success:
            self.next_frame = frame_index + 1
        if calibrating and success:
            self.timings[method].append(elapsed)
            if min(map(len, self.timings.values())) >= 3:
                seek_time = float(np.median(self.timings["seek"]))
                linear_time = float(np.median(self.timings["sequential"]))
                self.strategy = "sequential" if linear_time < seek_time * 0.95 else "seek"
        return success, image


def _ocr_model_variant(model_dir):
    """Return the complete PP-OCR model family installed in ``model_dir``."""
    for variant, required_files in _OCR_MODEL_SETS:
        if all(os.path.isfile(os.path.join(model_dir, name)) for name in required_files):
            return variant
    return ""


class WindowsMediaOcrResult:
    def __init__(self, txts=None):
        self.txts = txts or []


def get_windows_ocr_languages() -> list[str]:
    """Return a list of language tags installed and available for Windows Media OCR."""
    try:
        # Guarantee onnxruntime is loaded first if available to avoid DLL conflicts
        try:
            import onnxruntime  # noqa: F401
        except Exception:
            pass
        import winrt.windows.media.ocr as wmo
        return [str(lang.language_tag) for lang in wmo.OcrEngine.available_recognizer_languages]
    except Exception:
        return []


class WindowsMediaOcrEngine:
    """Wrapper around Windows Media OCR (winocr / WinRT) compatible with RapidOCR interface."""

    def __init__(self, lang: str = ""):
        # Guarantee onnxruntime is loaded first if available to prevent DLL conflicts
        try:
            import onnxruntime  # noqa: F401
        except Exception:
            pass
        try:
            import winocr
            self._winocr = winocr
        except ImportError:
            raise RuntimeError(
                "Windows OCR library 'winocr' is not installed. Please install it with: pip install winocr"
            )

        self._available_langs = get_windows_ocr_languages()
        self._target_lang = self._resolve_language_tag(lang)

    def _resolve_language_tag(self, lang: str) -> str:
        if not lang or lang.lower() == "auto":
            for tag in self._available_langs:
                if tag.lower().startswith("zh"):
                    return tag
            return self._available_langs[0] if self._available_langs else "en-US"

        target = lang.strip().lower()
        # Direct match
        for tag in self._available_langs:
            if tag.lower() == target:
                return tag

        # Prefix match (e.g. 'zh' matches 'zh-Hans-CN' or 'zh-CN', 'en' matches 'en-US', 'ja' matches 'ja')
        for tag in self._available_langs:
            if tag.lower().startswith(target) or target.startswith(tag.lower().split("-")[0]):
                return tag

        installed_str = ", ".join(self._available_langs) if self._available_langs else "None"
        raise RuntimeError(
            f"Windows Media OCR: Ngôn ngữ '{lang}' chưa có gói OCR trong Windows.\n"
            f"Các ngôn ngữ OCR hiện có trên máy: {installed_str}.\n"
            f"Vui lòng vào Windows Settings → Time & Language → Language để tải gói ngôn ngữ tương ứng, "
            f"hoặc chuyển sang dùng RapidOCR."
        )

    def __call__(self, image, **kwargs):
        if image is None or image.size == 0:
            return WindowsMediaOcrResult([])
        try:
            h, w = image.shape[:2]
            # WinRT OCR requires glyphs to have a minimum height (~30px) to be detected.
            # On video subtitle crops where height is often 80-140px, scaling up to
            # at least 220px height ensures small single-character subtitles (e.g. '嗯', '你')
            # are reliably detected instead of being dropped as noise.
            if h < 220:
                scale = 220.0 / float(h)
                image = cv2.resize(image, (int(w * scale), 220), interpolation=cv2.INTER_CUBIC)
            res = self._winocr.recognize_cv2_sync(image, lang=self._target_lang)
            raw_lines = [str(line.get("text", "")).strip() for line in res.get("lines", []) if str(line.get("text", "")).strip()]
            # Normalize whitespace between CJK characters (WinRT OCR inserts spaces between individual Chinese/Japanese characters)
            lines = [
                re.sub(r'(?<=[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff])\s+(?=[\u4e00-\u9fff\u3400-\u4dbf\u3040-\u30ff])', '', line)
                for line in raw_lines
            ]
            return WindowsMediaOcrResult(lines)
        except Exception as exc:
            msg = str(exc)
            if "Add-WindowsCapability" in msg or "Language.OCR" in msg:
                raise RuntimeError(
                    f"Windows Media OCR: Thiếu gói ngôn ngữ '{self._target_lang}' trong Windows.\n"
                    f"Cài đặt bằng lệnh PowerShell (Admin): {msg}\n"
                    f"Hoặc chuyển sang dùng RapidOCR trong Settings."
                )
            return WindowsMediaOcrResult([])


def _single_gpu():
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, timeout=2, check=True, **subprocess_text_kwargs(),
        )
        rows = result.stdout.strip().splitlines()
        if len(rows) != 1:
            return "", 0
        name, memory = rows[0].rsplit(",", 1)
        return name.strip(), int(memory)
    except (OSError, subprocess.SubprocessError, ValueError):
        return "", 0


def _use_cpu_recognition(variant, gpu=None):
    """Use mixed execution only on measured single-GPU configurations."""
    fast_v4 = variant == "PP-OCRv4" and os.getenv("STUDIO_PERFORMANCE_MODE") == "3"
    if not fast_v4 and variant != "PP-OCRv6":
        return False
    name, memory = gpu or _single_gpu()
    if fast_v4:
        return bool(re.search(r"\bGTX 1650 with Max-Q Design$", name, re.I)) and 3900 <= memory <= 4096
    return bool(re.search(r"\bRTX 2060$", name, re.I)) and 5900 <= memory <= 6144


def _configure_ocr_sessions(engine, variant):
    # RapidOCR lazily creates recognition only after a text box is found.
    # An empty warm-up frame initializes detection alone.
    if getattr(engine, "text_rec", None) is None:
        load_rec = getattr(engine, "_load_rec_model", None)
        if callable(load_rec):
            load_rec()
        else:
            engine(np.zeros((32, 128, 3), dtype=np.uint8), use_det=False, use_cls=False, use_rec=True)
    # Only recognition exhibited multi-second stalls. Keep text detection on
    # CUDA and switch the recognition session once before publishing the engine.
    detector = engine.text_det.session.session
    recognizer = engine.text_rec.session.session
    gpu = _single_gpu() if variant == "PP-OCRv6" else None
    mixed_card = _use_cpu_recognition(variant, gpu)
    # On the 5060 Ti, cuDNN heuristic selection stalls on every change of
    # text width. Keep the detector's fixed-shape kernels unchanged.
    if (gpu and gpu[0].endswith("RTX 5060 Ti")
            and recognizer.get_providers()[0] == "CUDAExecutionProvider"):
        import onnxruntime as ort
        ort.set_default_logger_severity(3)
        recognizer.set_providers([("CUDAExecutionProvider", {"cudnn_conv_algo_search": "DEFAULT"})])
    engine._studio_fast_strip = mixed_card and variant == "PP-OCRv4"
    # High performance prioritizes CUDA on both stages. The measured mixed
    # mode remains available with OCR_FORCE_CUDA_REC=0.
    force_cuda = os.getenv("OCR_FORCE_CUDA_REC", "1" if engine._studio_fast_strip else "0") == "1"
    if ("CUDAExecutionProvider" in recognizer.get_providers() and mixed_card and not force_cuda):
        try:
            recognizer.set_providers(["CPUExecutionProvider"])
        except Exception:
            # Never discard a working CUDA detector because of an optional tuning step.
            if not recognizer.get_providers():
                raise
    engine._studio_cuda_detector = detector.get_providers()[0] == "CUDAExecutionProvider"
    print(f"[OCR] RapidOCR engine loaded ({variant} ONNX, "
          f"detection={detector.get_providers()[0]}, recognition={recognizer.get_providers()[0]})")


def _openvino_engine(params, threads):
    from rapidocr import RapidOCR, EngineType
    engine = RapidOCR(params={
        **params,
        "Global.use_cls": False,
        "Det.engine_type": EngineType.OPENVINO,
        "Rec.engine_type": EngineType.OPENVINO,
        "EngineConfig.openvino.inference_num_threads": threads,
        "EngineConfig.openvino.num_streams": 1,
        "EngineConfig.openvino.performance_hint": "LATENCY",
    })
    engine._load_det_model()
    engine._load_rec_model()
    engine(np.zeros((48, 320, 3), dtype=np.uint8), use_cls=False, use_det=True, use_rec=True)
    engine._studio_openvino = True
    return engine


def _load_ocr_engine(backend: str = "", lang: str = "", *, retry_pack=None, cpu_only=False):
    global _OCR_ENGINE
    backend = str(backend or os.getenv("OCR_BACKEND", "rapidocr") or "rapidocr").strip().lower()
    if backend in ("winocr", "windows", "windows_ocr"):
        return WindowsMediaOcrEngine(lang=lang or os.getenv("OCR_LANGUAGE", ""))

    with _get_lock():
        from ocr_quality import default_ocr_pack
        from runtime_paths import join_root
        pack = retry_pack or os.getenv("OCR_MODEL_PACK") or default_ocr_pack(join_root())
        runtime = os.getenv("OCR_RUNTIME", "auto")
        key = (pack, runtime, os.getenv("CAPCAP_DEVICE"), os.getenv("STUDIO_THREADS"))
        if not retry_pack and _OCR_ENGINE is not None and getattr(_OCR_ENGINE, "_studio_key", None) == key:
            return _OCR_ENGINE

        cuda_bin = join_root("bin", "cuda12_fw")
        if not os.path.isdir(cuda_bin):
            cuda_bin = join_root("bin", "cuda12_fw_new")
        if os.path.isdir(cuda_bin):
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(cuda_bin)
                except Exception:
                    pass
            os.environ["PATH"] = cuda_bin + os.pathsep + os.environ.get("PATH", "")

        # PyInstaller one-dir builds place collected data below _internal,
        # while source installs keep it beside rapidocr.__file__.  A user may
        # also download the model files into the writable application root.
        # Prefer a complete directory so an empty placeholder never shadows a
        # complete bundled copy.
        try:
            import rapidocr
            package_models_dir = os.path.join(os.path.dirname(rapidocr.__file__), "models")
        except Exception:
            package_models_dir = ""
        import sys
        candidates = []
        try:
            from runtime_paths import bundle_root, join_root
            candidates.append(join_root("rapidocr", "models"))
            candidates.append(join_root("models", "rapidocr", "models"))
        except Exception:
            pass
        candidates.append(package_models_dir)
        meipass = getattr(sys, "_MEIPASS", "") or ""
        if meipass:
            candidates.append(os.path.join(meipass, "rapidocr", "models"))
            candidates.append(os.path.join(meipass, "models", "rapidocr", "models"))
        try:
            candidates.append(os.path.join(bundle_root(), "rapidocr", "models"))
            candidates.append(os.path.join(bundle_root(), "models", "rapidocr", "models"))
        except Exception:
            pass
        candidates = [path for path in candidates if path]
        models_dir = next((path for path in candidates if _ocr_model_variant(path)), "")


        variant = _ocr_model_variant(models_dir) if models_dir else ""
        if pack != "auto":
            from ocr_quality import OCR_PACKS, ocr_pack_ready
            if pack not in OCR_PACKS:
                raise ValueError(f"Unknown OCR model: {pack}")
            variant, files = OCR_PACKS[pack]
            if not ocr_pack_ready(join_root(), pack):
                raise RuntimeError(f"Hãy tải {variant} trong Tài nguyên trước khi quét OCR.")
            models_dir = join_root("models", "rapidocr", "models")
        if not variant:
            raise RuntimeError(
                "RapidOCR model files were not found. Install a complete PP-OCRv4 "
                "or PP-OCRv6 model set, then open Settings → Manage Resources.\n\n"
                f"Looked in: {', '.join(candidates) or 'rapidocr package directory'}"
            )

        print(f"[OCR] Model directory: {models_dir}")
        from rapidocr import RapidOCR
        # Always pass the resolved directory explicitly.  RapidOCR otherwise
        # derives it from its installed-package path, which is unreliable in
        # a PyInstaller bundle and can surface as a generic "No such file or
        # directory" error in the OCR Translator worker.
        cpu_threads = min(int(os.getenv("STUDIO_THREADS", "8")), 8, max(2, (os.cpu_count() or 4) // 2))
        if os.getenv("STUDIO_PERFORMANCE_MODE") == "4":
            cpu_threads = max(1, min(int(os.getenv("STUDIO_THREADS", "4")), os.cpu_count() or 1))
        base_params = {
            "Global.log_level": "error",
            "Global.model_root_dir": models_dir,
            "EngineConfig.onnxruntime.enable_cpu_mem_arena": True,
            "EngineConfig.onnxruntime.intra_op_num_threads": cpu_threads,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
        if pack != "auto":
            from rapidocr import ModelType, OCRVersion
            version = OCRVersion.PPOCRV5 if pack == "v5-mobile" else OCRVersion.PPOCRV6
            model_type = ModelType(pack.split("-")[1])
            base_params["Global.use_cls"] = False
            for part, (name, _) in zip(("Det", "Rec"), files):
                base_params[f"{part}.model_path"] = os.path.join(models_dir, name)
                base_params[f"{part}.ocr_version"] = version
                base_params[f"{part}.model_type"] = model_type
        if variant == "PP-OCRv4":
            # RapidOCR 3.x defaults to PP-OCRv6.  Select the Baidu PP-OCRv4 model
            # files explicitly so Chinese OCR uses the faster, tuned v4 kernel.
            base_params.update({
                "Det.model_path": os.path.join(models_dir, "ch_PP-OCRv4_det_mobile.onnx"),
                "Rec.model_path": os.path.join(models_dir, "ch_PP-OCRv4_rec_mobile.onnx"),
                "Rec.rec_keys_path": os.path.join(models_dir, "ppocr_keys_v1.txt"),
                "Cls.model_path": os.path.join(models_dir, "ch_ppocr_mobile_v2.0_cls_mobile.onnx"),
            })
        cpu_only = cpu_only or runtime == "openvino" or os.getenv("CAPCAP_DEVICE", "").lower() == "cpu"
        cuda_ready, cuda_reason = (False, "CPU mode") if cpu_only else _onnx_cuda_provider_ready()
        loaded = None
        if not cuda_ready and runtime == "openvino":
            try:
                loaded = _openvino_engine(base_params, cpu_threads)
                print(f"[OCR] OpenVINO CPU ({variant})")
            except Exception as exc:
                print(f"[OCR] OpenVINO unavailable, using ONNX Runtime: {exc}")
        if cuda_ready:
            try:
                engine = RapidOCR(params={
                    **base_params,
                    "EngineConfig.onnxruntime.use_cuda": True,
                    # Subtitle crops change shape frequently. Avoid benchmarking
                    # every cuDNN convolution for each new input size.
                    "EngineConfig.onnxruntime.cuda_ep_cfg.cudnn_conv_algo_search": "HEURISTIC",
                })
                try:
                    engine(np.zeros((32, 128, 3), dtype=np.uint8), use_cls=False)
                except Exception:
                    pass
                _configure_ocr_sessions(engine, variant)
                loaded = engine
            except Exception as exc:
                # This covers a genuine RapidOCR initialization failure after
                # the provider itself loaded successfully.
                print(f"[OCR] GPU session setup failed; using CPU ({variant}): {exc}")
        if loaded is None:
            loaded = RapidOCR(params=base_params)
            detail = f" ({cuda_reason})" if cuda_reason else ""
            print(f"[OCR] CUDA unavailable; using CPU OCR ({variant}){detail}")
        if getattr(loaded, "text_det", None) is None:
            load_detector = getattr(loaded, "_load_det_model", None)
            if callable(load_detector):
                load_detector()
            else:
                loaded(np.zeros((32, 128, 3), dtype=np.uint8), use_cls=False)
        loaded._studio_pack = pack
        loaded._studio_key = key
        _enable_reusable_detector_preprocess(loaded)
        if not retry_pack:
            _OCR_ENGINE = loaded
        return loaded


def _open_video(video_path):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"[OCR] Cannot open video: {video_path}")
    return cap


def crop_subtitle_region(image, region="bottom"):
    h, w = image.shape[:2]
    rect_str = os.getenv("OCR_SUBTITLE_RECT", "")
    if rect_str:
        try:
            parts = [float(x) for x in rect_str.split(",")]
            if len(parts) == 4:
                rx, ry, rw_val, rh = parts
                x1 = int(rx * w)
                y1 = int(ry * h)
                x2 = int((rx + rw_val) * w)
                y2 = int((ry + rh) * h)
                return image[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
        except Exception:
            pass
    effective_region = (os.getenv("OCR_SUBTITLE_REGION") or region or "bottom").strip().lower()
    if effective_region == "bottom":
        ratio = float(os.getenv("OCR_CROP_RATIO", "0.25"))
        top = int(h * (1.0 - ratio))
        return image[top:h, 0:w]
    elif effective_region == "top":
        ratio = float(os.getenv("OCR_CROP_RATIO", "0.25"))
        return image[0:int(h * ratio), 0:w]
    else:
        return image


def preprocess_for_ocr(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
    return cv2.cvtColor(clahe.apply(gray), cv2.COLOR_GRAY2BGR)


def _crop_hash(image):
    """Generate a background-invariant binary subtitle stroke fingerprint.

    Uses the polyglot Rust/C-SIMD accelerator (``native_accel``) to suppress large
    smooth bright background objects (clothing, sky, walls) via vertical TopHat
    local contrast while preserving outlined horizontal subtitle strokes.
    """
    try:
        from native_accel import compute_subtitle_fingerprint
    except ImportError:
        from app.native_accel import compute_subtitle_fingerprint
    return compute_subtitle_fingerprint(image)


def _hamming_distance(h1, h2):
    """Compute the normalized shape difference between two text fingerprints."""
    try:
        from native_accel import hamming_distance
    except ImportError:
        from app.native_accel import hamming_distance
    return hamming_distance(h1, h2)


class _OcrSampleGate:
    """Reuse one exact BGR crop before the existing stroke/blank checks."""

    def __init__(self, profiling):
        self.profiling = profiling
        self.stroke_reference = None
        self.last_pixels = None
        self.last_shape = None
        self.repeat_kind = None
        self.exact_repeats = 0

    def classify(self, crop, pixels=None):
        started = time.perf_counter()
        if (EXACT_HASH_THRESHOLD > 0 and crop.dtype == np.uint8
                and 0 < crop.nbytes <= _MAX_EXACT_CROP_BYTES):
            # The Python FFmpeg reader already owns immutable packed bytes.
            # Snapshot other crops without pinning the full decoded frame or
            # retaining a buffer the OCR engine can mutate.
            if pixels is None:
                pixels = crop.tobytes()
            if self.last_shape == crop.shape and self.last_pixels == pixels:
                self.exact_repeats += 1
                self.profiling["change_detection"] += time.perf_counter() - started
                return self.repeat_kind
        else:
            pixels = None

        stroke = _crop_hash(crop)
        active = stroke is not None and np.count_nonzero(stroke) > 0
        unchanged = (self.stroke_reference is not None
                     and _hamming_distance(stroke, self.stroke_reference) < EXACT_HASH_THRESHOLD)
        self.last_pixels = pixels if stroke is not None else None
        self.last_shape = crop.shape if self.last_pixels is not None else None
        self.repeat_kind = "repeat" if active else "empty_repeat"
        self.profiling["change_detection"] += time.perf_counter() - started
        if unchanged:
            return self.repeat_kind

        self.stroke_reference = stroke
        started = time.perf_counter()
        blank = _is_blank_region(crop)
        self.profiling["blank_detection"] += time.perf_counter() - started
        return "blank" if blank else "ocr"


def _sanitize_ocr_line(text: str) -> str:
    cleaned = " ".join(str(text or "").replace("\n", " ").split()).strip()
    if not cleaned:
        return ""
    cleaned = _OCR_HANDLE_RE.sub(" ", cleaned)
    for pattern in _OCR_WATERMARK_PATTERNS:
        cleaned = pattern.sub(" ", cleaned)
    for r_from, r_to in _OCR_RADICAL_REPLACEMENTS:
        cleaned = cleaned.replace(r_from, r_to)
    cleaned = " ".join(cleaned.split()).strip(_OCR_STRIP_PUNCTUATION)
    if not cleaned or not any(ch.isalnum() for ch in cleaned):
        return ""

    # Preserve short and ASCII text. "OK", names, numbers, single-word
    # captions and one-character interjections can all be valid on-screen
    # subtitles. Watermark/handle patterns above remain the only explicit
    # OCR text suppression.
    return cleaned


def _dim_background_for_ocr(image):
    """Dim non-subtitle background pixels to make subtitles stand out against video scenery.

    Subtitles in videos are almost universally high-contrast:
    - White text (high value, low saturation)
    - Yellow/amber text (hue in [15, 40], high value, medium/high saturation)
    Dimming pixels outside these text ranges dramatically reduces background noise
    from moving scenery, actor clothing, and compression artifacts, preventing
    glyph split errors (such as '你' becoming '亻尔') and hallucinated noise characters.
    """
    if image is None or image.size == 0:
        return image
    if os.getenv("OCR_DIM_BACKGROUND", "1").strip().lower() in ("0", "false", "no", "off"):
        return image

    try:
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        dim_factor = max(0.05, min(0.9, float(os.getenv("OCR_BG_DIM_FACTOR", "0.20"))))
        if (dim_ocr is not None and image.dtype == np.uint8 and image.flags.c_contiguous
                and image.shape == hsv.shape):
            result = dim_ocr(image, hsv, dim_factor)
            return image if result is None else result.reshape(image.shape)
        h, s, v = cv2.split(hsv)

        # White subtitle mask: high brightness, low saturation
        white_mask = (v > 160) & (s < 60)
        # Yellow/amber subtitle mask: warm hue, high brightness, medium/high saturation
        yellow_mask = (h >= 15) & (h <= 40) & (s > 40) & (v > 130)
        text_mask = white_mask | yellow_mask

        active_count = np.count_nonzero(text_mask)
        ratio = float(active_count) / float(text_mask.size)
        if (ratio < 0.00005 and active_count < 20) or ratio > 0.50:
            return image

        dimmed = image.copy()
        bg_mask = ~text_mask
        dimmed[bg_mask] = (dimmed[bg_mask] * dim_factor).astype(np.uint8)
        return dimmed
    except Exception:
        return image


def _is_blank_region(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # NumPy is faster for this common path on subtitle crops.
    bright_pixels = np.count_nonzero(gray > 170)
    bright_ratio = float(bright_pixels) / gray.size
    has_strokes = bright_ratio > 0.0001 or bright_pixels >= 20

    # Only very bright backgrounds can override the stroke check below.
    if has_strokes and bright_ratio <= 0.40:
        return False

    # Only ambiguous crops need the Laplacian. Rust avoids a float64 image.
    if blank_ocr is not None and gray.dtype == np.uint8:
        decision = blank_ocr(gray, has_strokes)
        if decision is not None:
            return decision

    # Flat, untextured backgrounds (e.g. pitch black frames or flat overexposed sky)
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    lap_var = float(lap.var())
    if lap_var < 10.0 and (bright_pixels == 0 or bright_ratio > 0.40):
        return True

    # Single-character subtitles (e.g. '一', '人', '嗯') on high-res crops can have
    # as few as 20-50 bright pixels. Never drop frames that contain identifiable
    # glyph strokes.
    if has_strokes:
        return False
    return lap_var < 25.0


class _LocatedLines(list):
    """Filtered OCR lines with their normalized centers and extents in the crop."""
    def __init__(self):
        super().__init__()
        self.regions = []


def _filter_ocr_result_texts(
    result,
    crop_height: int,
    crop_width: int = 0,
    *,
    language: str = "auto",
    return_scores: bool = False,
):
    """Sanitize OCR texts and suppress edge-sliver noise using box geometry and scores."""
    txts = list(getattr(result, "txts", None) or [])
    if not txts:
        return ([], []) if return_scores else []

    lang = _normalize_ocr_lang(language)
    boxes = getattr(result, "boxes", None)
    scores = getattr(result, "scores", None)

    has_valid_boxes = isinstance(boxes, (list, tuple, np.ndarray)) and crop_height > 0
    if has_valid_boxes:
        try:
            has_valid_boxes = len(boxes) == len(txts)
        except TypeError:
            has_valid_boxes = False
    if not has_valid_boxes:
        kept_no_box = []
        for t in txts:
            cleaned = _sanitize_ocr_line(t)
            if not cleaned:
                continue
            if (
                lang == "zh"
                and _OCR_HAS_KANA_RE.search(cleaned)
                and not _OCR_HAS_HAN_RE.search(cleaned)
                and len(cleaned.replace(" ", "")) <= 2
            ):
                continue
            kept_no_box.append(cleaned)
        if return_scores:
            return (kept_no_box, [None] * len(kept_no_box))
        return kept_no_box

    scores_list = [None] * len(txts)
    if isinstance(scores, (list, tuple, np.ndarray)):
        try:
            if len(scores) == len(txts):
                parsed_scores = []
                for s in scores:
                    if isinstance(s, bool):
                        parsed_scores.append(None)
                    else:
                        try:
                            parsed_scores.append(float(s))
                        except (TypeError, ValueError):
                            parsed_scores.append(None)
                scores_list = parsed_scores
        except TypeError:
            pass

    items = []
    for raw_text, box, score in zip(txts, boxes, scores_list):
        cleaned = _sanitize_ocr_line(raw_text)
        x0 = x1 = bw = y0 = y1 = bh = None
        try:
            arr = np.asarray(box, dtype=np.float32)
            if arr.ndim == 2 and arr.shape[1] >= 2:
                x0 = float(arr[:, 0].min())
                x1 = float(arr[:, 0].max())
                bw = max(0.0, x1 - x0)
                y0 = float(arr[:, 1].min())
                y1 = float(arr[:, 1].max())
                bh = max(0.0, y1 - y0)
        except (TypeError, ValueError):
            pass
        items.append((cleaned, x0, x1, bw, y0, y1, bh, score))

    max_bh = max(
        (bh for cleaned, _x0, _x1, _bw, _y0, _y1, bh, _score in items if cleaned and bh is not None),
        default=0.0,
    )
    has_cjk_main = any(
        cleaned and bh is not None and bh >= 20.0 and _OCR_HAS_CJK_RE.search(cleaned)
        for cleaned, _x0, _x1, _bw, _y0, _y1, bh, _score in items
    )

    kept_texts = _LocatedLines()
    kept_scores = []
    for cleaned, x0, x1, bw, y0, y1, bh, score in items:
        if not cleaned:
            continue
        if bh is None:
            if (
                lang == "zh"
                and _OCR_HAS_KANA_RE.search(cleaned)
                and not _OCR_HAS_HAN_RE.search(cleaned)
                and len(cleaned.replace(" ", "")) <= 2
            ):
                continue
            kept_texts.append(cleaned)
            kept_scores.append(score)
            continue
        # Rule A: micro-sliver
        if bh < 10.0:
            continue
        touches_edge = (y0 <= 1.5) or (y1 >= crop_height - 1.5)
        # Rule B: edge-clipped sliver
        if touches_edge and crop_height >= 36 and bh < max(18.0, crop_height * 0.30):
            if (
                (score is not None and score < 0.85)
                or (max_bh >= bh * 1.8)
                or (len(cleaned) <= 2 and not _OCR_HAS_CJK_RE.search(cleaned) and not cleaned.isalpha())
            ):
                continue
        # Rule C: edge-touching low-confidence 1-2 char non-word
        if (
            touches_edge
            and len(cleaned) <= 2
            and score is not None
            and score < 0.72
            and not (cleaned.isalpha() and len(cleaned) >= 2)
        ):
            continue
        has_cjk = bool(_OCR_HAS_CJK_RE.search(cleaned))
        touches_both_v = (y0 <= 2.0) and (y1 >= crop_height - 2.0)
        compact = cleaned.replace(" ", "")
        width_per_char = (bw / max(1, len(compact))) if bw is not None else 0.0
        # Rule D: full-crop or absurdly sparse stretched non-CJK hallucination box
        if not has_cjk and bw is not None:
            if len(cleaned) <= 3 and (
                (crop_width > 0 and bw >= crop_width * 0.75)
                or (crop_height >= 50 and bh >= crop_height * 0.90 and bw >= bh * 1.8)
            ):
                continue
            if crop_height >= 50 and touches_both_v and width_per_char >= max(bh * 0.95, 85.0):
                if score is None or score < 0.85:
                    continue
            if crop_width > 0 and bw >= crop_width * 0.75 and width_per_char >= 75.0:
                if score is None or score < 0.85:
                    continue
        # Rule E: stray short non-CJK background noise alongside a real CJK subtitle line
        if has_cjk_main and not has_cjk and len(cleaned) <= 2:
            if (
                bh < max_bh * 0.65
                or touches_edge
                or (score is not None and score < 0.88)
                or (not cleaned.isdigit() and (len(cleaned) == 1 or not cleaned.isalpha()))
            ):
                continue
        if has_cjk_main and not has_cjk and 3 <= len(cleaned) <= 8:
            if (
                bh < max_bh * 0.65
                or touches_both_v
                or (score is not None and score < 0.85)
            ):
                continue
        # Rule F: tiny 1-2 char stray fragment next to a large main subtitle box
        if len(cleaned) <= 2 and max_bh >= 28.0 and bh < max_bh * 0.45:
            continue
        # Rule G: language-aware script/score gating for CJK videos
        if lang in ("zh", "ja", "ko") and not _matches_cjk_language(cleaned, lang):
            if lang == "zh" and _OCR_HAS_KANA_RE.search(cleaned) and len(compact) <= 2:
                if score is None or score < 0.95:
                    continue
            if score is not None and score < 0.88:
                continue
            if touches_edge and len(compact) == 1 and compact.isalpha() and (score is None or score < 0.92):
                continue
        kept_texts.append(cleaned)
        if crop_width > 0 and bw > 0:
            kept_texts.regions.append((cleaned, (x0+x1)/(2*crop_width), (y0+y1)/(2*crop_height),
                                       bw/crop_width, bh/crop_height))
        kept_scores.append(score)

    return (kept_texts, kept_scores) if return_scores else kept_texts


def _prepare_crop(image):
    h, w = image.shape[:2]
    if w > MAX_CROP_WIDTH:
        scale = MAX_CROP_WIDTH / w
        new_w = MAX_CROP_WIDTH
        new_h = int(h * scale)
        image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    if os.getenv("OCR_DIM_BACKGROUND", "0").strip().lower() in ("1", "true", "yes", "on"):
        image = _dim_background_for_ocr(image)
    return image


def ocr_frame(engine, image, profiling=None, *, detector_size=None, language="auto", return_scores=False, capture=None):
    """OCR one frame and optionally accumulate lightweight aggregate timings."""
    preprocess_started = time.perf_counter()
    image = _prepare_crop(image)
    if profiling is not None:
        profiling["crop_preprocess"] += time.perf_counter() - preprocess_started

    inference_started = time.perf_counter()
    box_thresh = float(os.getenv("OCR_BOX_THRESH", "0.5"))
    text_score = float(os.getenv("OCR_TEXT_SCORE", "0.6"))
    # winocr creates a fresh native OcrEngine for each call. Only the shared
    # RapidOCR detector needs serialization while its settings are overridden.
    with nullcontext() if isinstance(engine, WindowsMediaOcrEngine) or getattr(engine, "_chunk_private", False) is True else _get_lock():
        # The engine is also shared with the region finder and frame translator.
        # Neither should inherit the subtitle scan's temporary detector settings.
        detector = getattr(engine, "text_det", None)
        previous = getattr(detector, "limit_side_len", None)
        override = detector_size is not None and previous is not None and previous != detector_size
        if override:
            detector.limit_side_len = detector_size
        try:
            result = engine(image, use_cls=False, text_score=text_score, box_thresh=box_thresh)
        finally:
            if override:
                detector.limit_side_len = previous
    inference_elapsed = time.perf_counter() - inference_started
    if profiling is not None:
        profiling["ocr_inference"] += inference_elapsed
        profiling["ocr_inference_samples"].append(inference_elapsed)

    postprocess_started = time.perf_counter()
    if capture is not None:
        capture.append(result)
    filtered = _filter_ocr_result_texts(
        result,
        image.shape[0],
        image.shape[1],
        language=language,
        return_scores=return_scores,
    )
    if profiling is not None:
        profiling["postprocess"] += time.perf_counter() - postprocess_started
    return filtered


def extract_ocr_text_from_video_region(video_path, position_seconds, normalized_rect):
    """Read text from one explicitly requested video-frame region.

    This is intentionally separate from ``transcribe_video_ocr``: it never
    creates subtitle segments, reads no OCR environment settings, and only
    performs work when the caller explicitly requests a capture.
    """
    if not video_path or not os.path.isfile(video_path):
        raise RuntimeError("Please load a video before capturing text.")
    try:
        rx, ry, rw, rh = [float(value) for value in normalized_rect]
    except (TypeError, ValueError):
        raise RuntimeError("The OCR Translator selection is invalid.")
    rx, ry = max(0.0, min(1.0, rx)), max(0.0, min(1.0, ry))
    rw, rh = max(0.001, min(1.0 - rx, rw)), max(0.001, min(1.0 - ry, rh))

    cap = _open_video(video_path)
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(position_seconds)) * 1000.0)
        ok, frame = cap.read()
    finally:
        cap.release()
    if not ok or frame is None:
        raise RuntimeError("Could not capture the current video frame.")

    height, width = frame.shape[:2]
    left, top = int(rx * width), int(ry * height)
    right, bottom = int((rx + rw) * width), int((ry + rh) * height)
    crop = frame[max(0, top):min(height, bottom), max(0, left):min(width, right)]
    if crop.size == 0:
        raise RuntimeError("The OCR Translator selection is outside the video frame.")
    if crop.shape[1] > MAX_CROP_WIDTH:
        scale = MAX_CROP_WIDTH / float(crop.shape[1])
        crop = cv2.resize(crop, (MAX_CROP_WIDTH, max(1, int(crop.shape[0] * scale))), interpolation=cv2.INTER_LINEAR)

    engine = _load_ocr_engine()
    with _get_lock():
        result = engine(crop, use_cls=False, text_score=0.45, box_thresh=0.35)
    # Unlike subtitle OCR, retain short labels and UI text: this utility is
    # meant for any visible text rather than only spoken subtitles.
    lines = [" ".join(str(value or "").split()) for value in (getattr(result, "txts", []) or [])]
    return "\n".join(line for line in lines if line).strip()


def _texts_equal(current_texts, prev_texts):
    if len(current_texts) != len(prev_texts):
        return False
    return all(a == b for a, b in zip(current_texts, prev_texts))


class _AdaptiveOCR:
    """Keep a single verified line box local to one sequential scan."""

    def __init__(self, engine, profiling, language):
        self.engine = engine
        self.stats = profiling
        self.language = language
        self.anchor = None
        self.hits = self.retries = 0
        self.empty_reference = None
        self.saved_retries = 0

    def _still_empty(self, image, timestamp):
        """Only suppress a second pass after a recent full-resolution negative."""
        if self.empty_reference is None:
            return False
        when, previous = self.empty_reference
        if not 0 < timestamp - when < 2 or image.shape[:2] != previous:
            return False
        # Keep the high-resolution pass on dense light or dark strokes.
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
        strokes = cv2.max(cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel),
                          cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel))
        return np.count_nonzero(strokes > 60, axis=1).max() < min(36, gray.shape[1] * 0.04)

    def _track(self, image, timestamp):
        if self.anchor is None:
            return None
        when, reference, rect, text = self.anchor
        if timestamp - when >= 2 or image.shape[:2] != reference.shape:
            return None
        x, y, w, h = rect
        # Reject motion or new lines outside the original box. Compare against
        # the last detection, never a rolling reference that could drift.
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        diff = cv2.absdiff(gray, reference)
        if np.mean(diff[y:y+h, x:x+w]) > 18:
            return None
        diff[y:y+h, x:x+w] = 0
        # Moving scenery is common. Look for new thin, contrasting strokes
        # outside the line rather than requiring a static background.
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        strokes = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
        if np.count_nonzero((diff > 45) & (strokes > 120)) >= 15:
            return None
        start = time.perf_counter()
        try:
            with _get_lock():
                rec = self.engine.recognize_txt([image[y:y+h, x:x+w].copy()])
            score = float(rec.scores[0])
            if _sanitize_ocr_line(rec.txts[0]) == text and score >= max(0.94, float(os.getenv("OCR_TEXT_SCORE", "0.6"))):
                self.hits += 1
                return [text], [score]
        except Exception:
            # RapidOCR may raise its own RapidOCRError for an empty crop.
            # Run normal detection, whose errors still propagate.
            return None
        finally:
            elapsed = time.perf_counter() - start
            self.stats["ocr_inference"] += elapsed
            self.stats["ocr_inference_samples"].append(elapsed)

    def read(self, image, timestamp):
        if image.shape[1] > MAX_CROP_WIDTH:
            h = max(1, int(image.shape[0] * MAX_CROP_WIDTH / image.shape[1]))
            image = cv2.resize(image, (MAX_CROP_WIDTH, h))
        tracked = self._track(image, timestamp)
        if tracked is not None:
            return tracked
        self.anchor = None
        raw = []

        def scan(size):
            return ocr_frame(self.engine, image, profiling=self.stats, detector_size=size,
                             language=self.language, return_scores=True, capture=raw)

        texts, scores = scan(DETECTOR_SIZES["balanced"])
        if (not texts and self._still_empty(image, timestamp)
                and not scan(DETECTOR_SIZES["fast"])[0]):
            self.saved_retries += 1
            return texts, scores
        self.empty_reference = None
        if len(texts) != 1 or not scores or any(s is None or not (s >= 0.92) for s in scores):
            self.retries += 1
            texts, scores = scan(DETECTOR_SIZES["standard"])
            if not texts:
                self.empty_reference = timestamp, image.shape[:2]
        boxes = getattr(raw[-1], "boxes", None)
        if (len(texts) == 1 and scores and (scores[0] or 0) >= 0.94
                and boxes is not None and len(boxes) == 1):
            x, y, w, h = cv2.boundingRect(np.asarray(boxes[0], dtype=np.float32))
            if 0 <= x < x+w <= image.shape[1] and 0 <= y < y+h <= image.shape[0] and w >= h:
                self.anchor = timestamp, cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (x, y, w, h), texts[0]
        return texts, scores


def _stable_subtitle_boxes(previous, current, regions):
    """Check the text itself, ignoring movement of the surrounding scenery."""
    if current.shape != previous.shape:
        return False
    height, width = current.shape
    for _, cx, cy, w, h in regions:
        left, right = max(0, int((cx-w/2)*width)), min(width, math.ceil((cx+w/2)*width))
        top, bottom = max(0, int((cy-h/2)*height)), min(height, math.ceil((cy+h/2)*height))
        old = previous[top:bottom,left:right]
        new = current[top:bottom,left:right]
        if not old.size:
            return False
        # Compare high contrast strokes in both directions. Test local clusters
        # so a changed character in a long sentence still triggers detection.
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT,(7,7))
        delta = cv2.absdiff(old,new)
        if np.mean(delta) > 28:
            return False
        for image in (old,new):
            strokes = cv2.morphologyEx(image,cv2.MORPH_TOPHAT,kernel)
            changes = ((delta > 64) & (strokes > 115)).astype(np.uint8)
            if cv2.boxFilter(changes,cv2.CV_16U,(12,12),normalize=False).max() >= 12:
                return False
    return True


def _batch_ocr(engine, crops, size, language):
    """One ONNX detector call, then RapidOCR's ordinary per-image box mapping and recognition."""
    from rapidocr.main import TextDetOutput, TextClsOutput, TextRecOutput, apply_vertical_padding
    with _get_lock():
        detector = engine.text_det
        engine.update_params(use_cls=False, text_score=float(os.getenv("OCR_TEXT_SCORE", "0.6")),
                             box_thresh=float(os.getenv("OCR_BOX_THRESH", "0.5")))
        previous = detector.limit_side_len
        try:
            detector.limit_side_len = size
            transform = detector.get_preprocess()
        finally:
            detector.limit_side_len = previous
        images = []
        for index, crop in enumerate(crops):
            original = engine.load_img(_prepare_crop(crop))
            image, record = engine.preprocess_img(original)
            if engine.cfg.Global.use_vertical_padding:
                image, record = apply_vertical_padding(image, record, engine.width_height_ratio, engine.min_height)
            else:
                record["padding_1"] = {"top": 0, "left": 0}
            row = transform(image)
            if index == 0:
                tensor = np.empty((len(crops), *row.shape[1:]), dtype=row.dtype)
            if row.shape != (1, *tensor.shape[1:]):
                raise ValueError("Incompatible OCR frame dimensions")
            # The optimized preprocessor reuses its output array on every call.
            tensor[index] = row[0]
            images.append((original, image, record))
        maps = detector.session(tensor)
        if len(maps) != len(images):
            raise ValueError("Detector returned an incomplete batch")
        results = [([], []) for _ in images]
        pending = []
        all_regions = []
        for i, (original, image, record) in enumerate(images):
            boxes, scores = detector.postprocess_op(maps[i:i+1], image.shape[:2])
            if not len(boxes):
                continue
            boxes = detector.sorted_boxes(boxes)
            detected = TextDetOutput(image, boxes, scores, elapse=0.0)
            regions = engine.crop_text_regions(image, boxes)
            pending.append((i, detected, len(all_regions), len(regions)))
            all_regions.extend(regions)
        if not all_regions:
            return results
        # RapidOCR groups by aspect ratio internally and returns the original
        # region order. Slice every field before build_final_output mutates it.
        combined = engine.recognize_txt(all_regions)
        if len(combined.txts) != len(all_regions):
            raise ValueError("Incomplete recognition batch")
        for i, detected, start, count in pending:
            original, _, record = images[i]
            part = slice(start, start + count)
            recognized = TextRecOutput(combined.imgs[part], combined.txts[part], combined.scores[part],
                                       combined.word_results[part], combined.elapse, viser=combined.viser)
            result = engine.build_final_output(original, detected, TextClsOutput(), recognized, all_regions[part], record)
            results[i] = _filter_ocr_result_texts(result, *original.shape[:2], language=language, return_scores=True)
        return results


def _fast_strip(engine, smart, size, crop):
    return (smart and size == DETECTOR_SIZES["standard"]
            and getattr(engine, "_studio_fast_strip", False) is True
            and crop.shape[1] >= 4 * crop.shape[0])


def _scan_inputs(samples, engine, stats, size, language, smart, progress):
    from ocr_batch import calibrated_frames, capacity, prefetch
    from itertools import chain
    source = iter(samples)
    for item in source:
        if item[2] is not None:
            break
        yield (*item, None)
    else:
        return
    side = DETECTOR_SIZES["fast"] if _fast_strip(engine, smart, size, item[2]) else size
    def report(text):
        if progress:
            progress(0, text, "")
        else:
            print(f"[OCR] {text}")

    def single(crop):
        return ocr_frame(engine, crop, profiling=stats, detector_size=side, language=language, return_scores=True)

    def batch(crops):
        started = time.perf_counter()
        values = _batch_ocr(engine, crops, side, language)
        elapsed = time.perf_counter() - started
        stats["ocr_inference"] += elapsed
        stats["ocr_inference_samples"].extend([elapsed / len(crops)] * len(crops))
        return values

    limit = capacity(side)
    depth = min(16, limit * 2)
    report(f"OCR · Đọc trước {depth} khung · Thử tối đa {limit} ảnh/lô")
    frames = prefetch(chain([item], source), depth)
    try:
        yield from calibrated_frames(frames, limit, single, batch, report, lambda: capacity(side))
    finally:
        frames.close()
        if hasattr(source, "close"):
            source.close()


def _chunk_engine(engine):
    # Share the initialized ONNX sessions only. RapidOCR mutates its parameters,
    # preprocessing buffers and model locks, so each worker owns those objects.
    import copy
    memo = {id(m.session.session): m.session.session for m in (engine.text_det, engine.text_rec)}
    memo.update({id(v): threading.Lock() for v in vars(engine).values()
                 if isinstance(v, type(threading.Lock()))})
    local = copy.deepcopy(engine, memo)
    if getattr(local.text_det, "_capcap_reusable_preprocess", False):
        del local.text_det.get_preprocess
        del local.text_det._capcap_reusable_preprocess
        _enable_reusable_detector_preprocess(local)
    local._chunk_private = True
    return local


def _parallel_ocr(samples, engine, profiling, size, language, quality, smart,
                  start, limit, report, cancel, automatic):
    from ocr_batch import parallel_chunks
    state = threading.local()

    def recognize(rows):
        if not hasattr(state, "engine"):
            state.engine = _chunk_engine(engine)
        stats = dict(crop_preprocess=0., ocr_inference=0., ocr_inference_samples=[], postprocess=0.)
        results = list(_ordered_ocr_frames(iter(rows), state.engine, 1, stats, size, language,
                                            quality=quality, smart=smart))
        return results, stats

    for rows, stats in parallel_chunks(samples, start, recognize, limit, report, cancel, automatic):
        for key, value in stats.items():
            profiling[key] += value
        yield from rows


class _RetryOCR:
    """One lazy fallback set per scan, outside the primary engine cache."""
    def __init__(self, engine, progress):
        self.available = set(os.getenv("OCR_RETRY_PACKS", "").split(","))
        self.loaded = {}
        self.progress = progress
        self.gpu = getattr(engine, "_studio_cuda_detector", False) is True
        self.retries = self.replaced = 0

    def report(self, message):
        if self.progress:
            self.progress(0, message, "")
        else:
            print("[OCR]", message)

    @staticmethod
    def score(result):
        lines, scores = result
        if not lines or len(scores) != len(lines):
            return 0.0
        return min(float(s or 0) for s in scores)

    def read(self, crop, result, infer, stats, size, language):
        room = int(os.getenv("STUDIO_OCR_ROOM_MB", "2048"))
        if room < 128 and self.loaded:
            self.loaded.clear()
            self.available.clear()
            self.report("OCR · Giải phóng model phụ vì RAM thấp")
        if self.score(result) >= .92:
            return result
        # A cascade is a fallback for difficult frames. Running every larger
        # model on the same frame makes a single OCR decision several times
        # slower. Try one suitable fallback and only use Medium when the first
        # fallback produced no usable text at all.
        packs = ["v6-small", "v6-medium"]
        if "v6-small" not in self.available or (room < 1024 and "v6-small" not in self.loaded):
            packs[0] = "v5-mobile"
        for pack in packs:
            if pack not in self.available:
                continue
            if pack not in self.loaded:
                needed = {"v5-mobile": 512, "v6-small": 1024, "v6-medium": 3072}[pack]
                # Check again after loading a preceding model in this same frame.
                from services.studio_memory import psutil, MB
                if psutil:
                    room = min(room, max(0, psutil.virtual_memory().available // MB - 1536))
                if room < needed:
                    continue
                cpu = True
                if self.gpu:
                    from services.studio_memory import gpu_usage
                    gpu = gpu_usage()
                    cpu = not gpu or gpu[2] <= 4096 or gpu[2] - gpu[1] < needed + 1024
                try:
                    secondary = _load_ocr_engine(retry_pack=pack, cpu_only=cpu)
                    self.loaded[pack] = secondary
                    device = "CUDA" if getattr(secondary, "_studio_cuda_detector", False) else "CPU"
                    self.report(f"OCR · Đọc lại bằng {pack} · {device}")
                except Exception as exc:
                    self.available.discard(pack)
                    self.report(f"OCR · Bỏ qua {pack} ({type(exc).__name__})")
                    continue
            self.retries += 1
            try:
                candidate = infer(self.loaded[pack], crop, profiling=stats, detector_size=size,
                                  language=language, return_scores=True)
            except Exception as exc:
                self.loaded.pop(pack, None)
                self.available.discard(pack)
                self.report(f"OCR · Dừng đọc lại bằng {pack} ({type(exc).__name__})")
                continue
            # Preserve existing lines if the retry found only part of the subtitle.
            previous_score = self.score(result)
            candidate_score = self.score(candidate)
            if (len(candidate[0]) >= len(result[0]) and candidate_score >= .7
                    and candidate_score > previous_score + .02):
                result = candidate
                self.replaced += 1
            if self.score(result) >= .92:
                break
            # Once a fallback returned text, keep its result. Medium is only
            # useful when the first fallback was empty or unusable.
            if candidate[0] and candidate_score >= .7:
                break
        return result


def _ordered_ocr_frames(samples, engine, workers, profiling, detector_size, language, *, quality=None, smart=False, progress=None, checkpoint=None):
    """Bound lookahead and deliver all frames, including skips, in source order."""
    if workers == 1:
        adaptive = (_AdaptiveOCR(engine, profiling, language)
                    if detector_size == DETECTOR_SIZES["adaptive"] and ocr_quality(quality) == "adaptive"
                    else None)
        anchor = None
        retry = _RetryOCR(engine, progress) if os.getenv("OCR_CASCADE") == "1" else None
        infer = ocr_frame
        if checkpoint and not adaptive and getattr(engine, "_studio_cuda_detector", False) is not True:
            from ocr_batch import CropCheckpoint
            journal = CropCheckpoint(checkpoint, ocr_frame, _LocatedLines)
            infer = journal
        else:
            journal = None
        tune = (not adaptive and detector_size and os.getenv("STUDIO_PERFORMANCE_MODE") in ("3", "4")
                and getattr(engine, "_chunk_private", False) is not True
                and os.getenv("OCR_AUTO_BATCH", "1") != "0"
                and getattr(engine, "_studio_cuda_detector", False) is True)
        frames = (_scan_inputs(samples, engine, profiling, detector_size, language, smart, progress)
                  if tune else ((*sample, None) for sample in samples))
        for timestamp, kind, crop, prepared in frames:
            if journal is not None:
                journal.advance(timestamp)
            result = None
            if kind in ("blank","empty_repeat"):
                anchor = None
            if not retry and crop is not None and anchor is not None and prepared is None:
                when, reference, lines = anchor
                if 0 < timestamp-when < 2 and _stable_subtitle_boxes(
                        reference, cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), lines.regions):
                    # A quick pass over the entire crop catches additional lines.
                    # Reuse only on exact agreement. Keep the new box positions.
                    check, scores = infer(engine,crop,profiling=profiling,
                        detector_size=DETECTOR_SIZES["fast"],language=language,return_scores=True)
                    if (check == lines and len(getattr(check,"regions",())) == len(lines)
                            and len(scores) == len(lines) and all((v or 0) >= .90 for v in scores)):
                        profiling["verified_repeats"] = profiling.get("verified_repeats",0)+1
                        yield timestamp,kind,(check,scores)
                        continue
                anchor = None
            if adaptive and kind in ("blank", "empty_repeat"):
                adaptive.anchor = None
                adaptive.empty_reference = None
            if adaptive and crop is not None:
                result = adaptive.read(crop, timestamp)
            elif crop is not None:
                # Only accelerate wide subtitle strips in the measured high-performance
                # profile. Empty, ambiguous and multi-line crops get the full scan.
                if _fast_strip(engine, smart, detector_size, crop):
                    lines, scores = prepared or infer(engine, crop, profiling=profiling,
                        detector_size=DETECTOR_SIZES["fast"], language=language, return_scores=True)
                    if (len(lines) == len(scores) == 1 and (scores[0] or 0) >= .96
                            and len(getattr(lines, "regions", ())) == 1):
                        result = lines, scores
                elif prepared is not None:
                    result = prepared
                if result is None:
                    result = infer(engine, crop, profiling=profiling, detector_size=detector_size,
                                       language=language, return_scores=True)
                if smart and detector_size in (DETECTOR_SIZES["standard"], DETECTOR_SIZES["balanced"]):
                    lines, scores = result
                    regions = getattr(lines,"regions",None)
                    if (regions and len(regions)==len(lines)==len(scores)
                            and all(score is not None and score >= .9 for score in scores)):
                        anchor = timestamp, cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY), lines
            if retry and crop is not None and result is not None:
                result = retry.read(crop, result, infer, profiling, detector_size, language)
            yield timestamp, kind, result
        if retry:
            retry.report(f"OCR · {retry.retries} lượt đọc lại · {retry.replaced} lần chọn kết quả mới")
        if journal is not None:
            journal.flush()
        if adaptive:
            print(f"[OCR] Adaptive: tracked={adaptive.hits}, retries={adaptive.retries}, saved={adaptive.saved_retries}")
        return

    def recognize(crop):
        stats = {"crop_preprocess": 0.0, "ocr_inference": 0.0,
                 "ocr_inference_samples": [], "postprocess": 0.0}
        result = ocr_frame(engine, crop, profiling=stats, detector_size=detector_size,
                           language=language, return_scores=True)
        return result, stats

    def unpack(item):
        timestamp, kind, job = item
        if job is None:
            return timestamp, kind, None
        result, stats = job.result()
        for key in ("crop_preprocess", "ocr_inference", "postprocess"):
            profiling[key] += stats[key]
        profiling["ocr_inference_samples"].extend(stats["ocr_inference_samples"])
        return timestamp, kind, result

    pending = deque()
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="WinOCR") as pool:
        for timestamp, kind, crop in samples:
            job = None
            if crop is not None:
                # A sliced region otherwise holds the entire decoded frame alive.
                job = pool.submit(recognize, crop if crop.flags.owndata else crop.copy())
            pending.append((timestamp, kind, job))
            if len(pending) >= workers * 2:
                yield unpack(pending.popleft())
        while pending:
            yield unpack(pending.popleft())


def _compute_crop_box(width: int, height: int, region: str = "bottom") -> tuple[int, int, int, int]:
    """Return (x, y, w, h) pixel crop coordinates matching ``crop_subtitle_region``."""
    rect_str = os.getenv("OCR_SUBTITLE_RECT", "")
    if rect_str:
        try:
            parts = [float(x) for x in rect_str.split(",")]
            if len(parts) == 4:
                rx, ry, rw_val, rh = parts
                if ocr_crop_box is not None and width > 0 and height > 0:
                    return ocr_crop_box(width, height, "", 0.0, tuple(parts))
                x1 = max(0, min(width - 1, int(rx * width)))
                y1 = max(0, min(height - 1, int(ry * height)))
                x2 = max(x1 + 1, min(width, int((rx + rw_val) * width)))
                y2 = max(y1 + 1, min(height, int((ry + rh) * height)))
                return x1, y1, x2 - x1, y2 - y1
        except Exception:
            pass
    effective_region = (os.getenv("OCR_SUBTITLE_REGION") or region or "bottom").strip().lower()
    if ocr_crop_box is not None and width > 0 and height > 0 and effective_region in ("bottom", "top"):
        return ocr_crop_box(width, height, effective_region, float(os.getenv("OCR_CROP_RATIO", "0.25")))
    if effective_region == "bottom":
        ratio = float(os.getenv("OCR_CROP_RATIO", "0.25"))
        top = max(0, min(height - 1, int(height * (1.0 - ratio))))
        return 0, top, width, max(1, height - top)
    if effective_region == "top":
        ratio = float(os.getenv("OCR_CROP_RATIO", "0.25"))
        ch = max(1, min(height, int(height * ratio)))
        return 0, 0, width, ch
    return 0, 0, width, height


def _iter_ffmpeg_cropped_frames(
    video_path: str,
    *,
    width: int,
    height: int,
    region: str,
    fps: float,
    start_seconds: float,
    end_seconds: float | None,
    total_steps: int,
):
    """Stream sequential pre-cropped & width-capped BGR24 frames directly from FFmpeg C pipe.

    Eliminates per-frame OpenCV random seeks and avoids transferring full 1080p frames
    into Python memory when only the 25% subtitle strip is needed.
    """
    ffmpeg_exe = _ffmpeg_path()
    if not os.path.isfile(ffmpeg_exe) or not os.path.isfile(video_path) or width <= 0 or height <= 0:
        return None

    cx, cy, cw, ch = _compute_crop_box(width, height, region=region)
    if cw <= 0 or ch <= 0:
        return None
    out_w, out_h = cw, ch
    if out_w > MAX_CROP_WIDTH:
        scale = MAX_CROP_WIDTH / float(out_w)
        out_w = MAX_CROP_WIDTH
        out_h = max(1, int(out_h * scale))

    # Subsampled inputs otherwise round odd regions down, breaking frame boundaries.
    vf_parts = [f"fps={fps:.6f}:round=near", f"crop={cw}:{ch}:{cx}:{cy}:exact=1"]
    if out_w != cw or out_h != ch:
        vf_parts.append(f"scale={out_w}:{out_h}:flags=bilinear")

    cmd = [ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start_seconds > 0.0:
        cmd.extend(["-ss", f"{start_seconds:.3f}"])
    if end_seconds is not None and end_seconds > start_seconds:
        cmd.extend(["-t", f"{(float(end_seconds) - start_seconds):.3f}"])
    budget = int(os.getenv("STUDIO_THREADS", "0"))
    decode_threads = min(2, max(1, budget // 4)) if budget else 0
    if budget:
        cmd.extend(["-filter_threads", "1"])
    cmd.extend([
        "-threads", str(decode_threads),
        "-i", video_path,
        "-an", "-sn",
        "-vf", ",".join(vf_parts),
        "-frames:v", str(max(1, total_steps)),
        "-f", "rawvideo",
        "-pix_fmt", "bgr24",
        "-",
    ])
    frame_bytes = out_w * out_h * 3
    if OcrFrames is not None:
        try:
            budget_bytes = int(os.getenv("STUDIO_OCR_PREFETCH_MB", "16")) * 1024**2
            depth = min(16, max(0, budget_bytes // frame_bytes - 1))
            try:
                reader = OcrFrames(cmd, frame_bytes, depth)
            except TypeError:  # Older extension with a synchronous reader.
                reader = OcrFrames(cmd, frame_bytes)
            return reader, out_w, out_h, frame_bytes
        except (OSError, ValueError, TypeError):
            pass
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=max(frame_bytes * 4, 1024 * 1024),
            **subprocess_hidden_kwargs(),
        )
    except OSError:
        return None
    return proc, out_w, out_h, frame_bytes


def transcribe_video_ocr(video_path, *, region="bottom", fps=None, ocr_engine=None, start_seconds=0.0, end_seconds=None, on_progress=None, language="auto", **kwargs):
    workflow_started = time.perf_counter()
    profiling = {
        "metadata_probe": 0.0,
        "engine_init": 0.0,
        "seek_decode": 0.0,
        "crop_preprocess": 0.0,
        "change_detection": 0.0,
        "blank_detection": 0.0,
        "ocr_inference": 0.0,
        "ocr_inference_samples": [],
        "postprocess": 0.0,
        "temporal": 0.0,
    }
    duration = 0
    if fps is None:
        probe_started = time.perf_counter()
        duration = _probe_video_duration(video_path)
        profiling["metadata_probe"] = time.perf_counter() - probe_started
        configured_fps = str(os.getenv("OCR_SAMPLING_FPS", "auto") or "auto").strip().lower()
        if configured_fps not in {"", "auto", "default"}:
            try:
                requested_fps = float(configured_fps)
            except ValueError:
                requested_fps = 0.0
            if 0.25 <= requested_fps <= 10.0:
                fps = requested_fps
                print(f"[OCR] Video duration: {duration:.0f}s, configured fps: {fps}")
            else:
                print(f"[OCR] Ignoring invalid OCR_SAMPLING_FPS={configured_fps!r}; using auto.")

        if fps is None:
            # Very short clips often contain title cards or subtitle flashes that
            # last well below one second.  At 1.5 FPS a two-second clip is sampled
            # only at 0.00, 0.67, and 1.33 seconds, which can miss all of them.
            # Four FPS adds only a few frames for these clips while giving a
            # 250 ms sampling interval.
            sampling_duration = duration
            if end_seconds is not None:
                sampling_duration = max(0.0, float(end_seconds) - max(0.0, float(start_seconds or 0.0)))
            if sampling_duration <= 15:
                fps = 4.0
            elif sampling_duration <= 180:
                fps = 1.5
            elif sampling_duration <= 360:
                fps = 1.0
            elif sampling_duration <= 600:
                fps = 0.75
            else:
                fps = 0.5
            range_label = f", selected range: {sampling_duration:.0f}s" if end_seconds is not None else ""
            print(f"[OCR] Video duration: {duration:.0f}s{range_label}, auto fps: {fps}")

    start_seconds = max(0.0, float(start_seconds or 0.0))
    end_seconds = min(float(duration or 0.0), float(end_seconds)) if end_seconds is not None and duration else end_seconds
    frame_interval = 1.0 / fps
    cap = _open_video(video_path)
    frame_reader = _OcrFrameReader(cap, mode=kwargs.get("frame_read_mode", "auto"))
    video_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    effective_end = float(end_seconds) if end_seconds is not None else (duration if duration > 0 else (total_frames / video_fps if total_frames and video_fps else 0.0))
    if effective_end > start_seconds:
        total_steps = max(1, int(round((effective_end - start_seconds) * fps)) + 1)
    else:
        total_steps = max(1, int(round(duration * fps))) if duration > 0 else 300
    print(f"[OCR] Seeking {total_steps} frames at {fps} fps from video directly...")
    ahead = None
    output_frames = None
    try:
        remote = ocr_engine is None and os.getenv("OCR_POSTGRES") == "1"
        if remote and on_progress:
            on_progress(0, "RapidOCR VPS (PostgreSQL)", "")
        if ocr_engine is None and not remote:
            engine_started = time.perf_counter()
            backend = str(kwargs.get("ocr_backend") or kwargs.get("backend") or "").strip().lower()
            ocr_engine = _load_ocr_engine(backend=backend, lang=language)
            profiling["engine_init"] = time.perf_counter() - engine_started
            if on_progress and backend == "rapidocr":
                def provider(component):
                    session = getattr(getattr(component, "session", None), "session", None)
                    if not hasattr(session, "get_providers"):
                        return "?"
                    return session.get_providers()[0].removesuffix("ExecutionProvider")
                det = provider(getattr(ocr_engine, "text_det", None))
                rec = provider(getattr(ocr_engine, "text_rec", None))
                if getattr(ocr_engine, "_studio_openvino", False) is True:
                    det = rec = "OpenVINO CPU"
                on_progress(0, f"RapidOCR · Phát hiện chữ: {det} · Nhận dạng chữ: {rec}", "")

        detector_size = None
        quality = ocr_quality(kwargs.get("ocr_quality"))
        if getattr(ocr_engine, "text_det", None) is not None:
            detector_size = DETECTOR_SIZES[quality]
            print(f"[OCR] RapidOCR quality={quality}, detector short side={detector_size}px")

        segments = []
        last_frame_texts = []
        last_frame_scores = []
        seg_start = None
        seg_text_lines = []
        seg_frame_count = 0
        seg_score_sum = 0.0
        seg_score_count = 0
        last_text_ts = None
        empty_streak = 0
        ocr_count = 0
        skip_count = 0
        unchanged_skip_count = 0
        blank_skip_count = 0
        sampled_count = 0

        workers = 1
        if isinstance(ocr_engine, WindowsMediaOcrEngine):
            workers = min(windows_ocr_workers(), int(os.getenv("STUDIO_THREADS", "64")))
            print(f"[OCR] Windows OCR workers={workers}")

        gate = _OcrSampleGate(profiling)

        def raw_samples():
            read_count = 0
            pipe_info = None
            use_ffmpeg_pipe = (
                "frame_read_mode" not in kwargs
                and isinstance(cap, cv2.VideoCapture)
                and total_steps >= 8
                and os.getenv("CAPCAP_OCR_FFMPEG_PIPE", "1").strip().lower() not in ("0", "false", "no", "off")
            )
            if use_ffmpeg_pipe:
                vid_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                vid_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                pipe_info = _iter_ffmpeg_cropped_frames(
                    video_path,
                    width=vid_w,
                    height=vid_h,
                    region=region,
                    fps=fps,
                    start_seconds=start_seconds,
                    end_seconds=end_seconds,
                    total_steps=total_steps,
                )

            if pipe_info is not None:
                proc, out_w, out_h, frame_bytes = pipe_info
                frame_reader.strategy = "ffmpeg_cropped_pipe"
                try:
                    native = OcrFrames is not None and isinstance(proc, OcrFrames)
                    while True:
                        timestamp = start_seconds + read_count * frame_interval
                        if end_seconds is not None and timestamp > float(end_seconds):
                            break
                        if duration > 0 and timestamp > float(duration):
                            break
                        decode_started = time.perf_counter()
                        buf = proc.read() if native else proc.stdout.read(frame_bytes)
                        profiling["seek_decode"] += time.perf_counter() - decode_started
                        if buf is None or len(buf) < frame_bytes:
                            break
                        read_count += 1
                        cropped = (buf if native else np.frombuffer(buf, dtype=np.uint8)).reshape((out_h, out_w, 3))
                        kind = gate.classify(cropped, None if native else buf)
                        if kind == "ocr" and not native and workers == 1:
                            cropped = cropped.copy()
                        yield timestamp, kind, cropped if kind == "ocr" else None
                finally:
                    if native:
                        proc.close()
                    else:
                        try:
                            proc.stdout.close()
                            proc.terminate()
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
                if read_count > 0:
                    return
                frame_reader.strategy = None

            while True:
                timestamp = start_seconds + read_count * frame_interval
                if end_seconds is not None and timestamp > float(end_seconds):
                    break
                if duration > 0 and timestamp > float(duration):
                    break
                frame_idx = int(round(timestamp * video_fps))
                if total_frames and frame_idx >= total_frames:
                    break
                decode_started = time.perf_counter()
                ret, img = frame_reader.read(frame_idx)
                profiling["seek_decode"] += time.perf_counter() - decode_started
                if not ret or img is None:
                    break
                read_count += 1
                crop_started = time.perf_counter()
                cropped = crop_subtitle_region(img, region=region)
                profiling["crop_preprocess"] += time.perf_counter() - crop_started
                kind = gate.classify(cropped)
                yield timestamp, kind, cropped if kind == "ocr" else None

        # GPU, multi-worker and forced scans bypass CropCheckpoint. Keep only
        # digests while frames are in flight, never references to the crops.
        upload_dir = kwargs.get("upload_frames")
        journal_active = (kwargs.get("checkpoint") and workers == 1
                          and getattr(ocr_engine, "_studio_cuda_detector", False) is not True
                          and quality != "adaptive" and not remote
                          and int(os.getenv("STUDIO_OCR_ROOM_MB", "1024")) > 0)
        pending_keys = {}
        if upload_dir is not None and not journal_active:
            from ocr_batch import frame_key, write_frame

            def samples():
                for t, kind, crop in raw_samples():
                    if crop is not None:
                        pending_keys[t] = frame_key(ocr_engine, crop, detector_size, language)
                    yield t, kind, crop
        else:
            samples = raw_samples

        chunks = int(kwargs.get("ocr_chunks", 1))
        limit = 1
        if (chunks != 1 and os.getenv("OCR_CASCADE") != "1" and detector_size and effective_end-start_seconds > 10
                and getattr(ocr_engine, "_studio_cuda_detector", False) is True):
            from ocr_batch import chunk_capacity
            limit = min(chunks or 40, chunk_capacity(detector_size, fps),
                        math.ceil((effective_end-start_seconds)/10))
        if remote:
            from ocr_postgres import remote_frames
            output_frames = remote_frames(samples(), quality, language, profiling, kwargs.get("is_canceled"))
        elif limit > 1:
            def report(text):
                if on_progress:
                    on_progress(0, text, "")
                else:
                    print(text)
            report(f"OCR · Tối đa {limit} đoạn song song × 10 giây")
            output_frames = _parallel_ocr(samples(), ocr_engine, profiling, detector_size, language,
                                          quality, kwargs.get("smart_ocr", False), start_seconds,
                                          limit, report, kwargs.get("is_canceled"), chunks == 0)
        else:
            source = samples()
            if (workers == 1 and detector_size and total_steps >= 8
                    and getattr(ocr_engine, "_studio_cuda_detector", False) is not True
                    and int(os.getenv("STUDIO_THREADS", "1")) >= 2
                    and "frame_read_mode" not in kwargs):
                # Only one thread touches the sequential gate. Overlap it with ONNX.
                from ocr_batch import prefetch
                ahead = prefetch(source, 1)
                source = ahead
            output_frames = _ordered_ocr_frames(
                source, ocr_engine, workers, profiling, detector_size, language, quality=quality,
                smart=kwargs.get("smart_ocr",False), progress=on_progress,
                checkpoint=kwargs.get("checkpoint"))
        on_closed = kwargs.get("on_closed")
        sent = 0
        next_check = 16
        for timestamp, kind, result in output_frames:
            # Only emit groups separated from the open subtitle by the merge gap.
            if on_closed and len(segments) >= next_check:
                next_check = len(segments) + 16
                boundary = seg_start if seg_start is not None else timestamp - frame_interval
                if boundary - segments[-1]["end"] > 0.5:
                    closed = _drop_temporal_noise_segments(segments[sent:], language=language)
                    on_closed(_merge_adjacent(closed))
                    sent = len(segments)
                elif len(segments) - sent >= 32:
                    # Long uninterrupted dialogue: hold back the last merge group.
                    closed = _drop_temporal_noise_segments(segments[sent:], language=language)
                    grouped = _merge_adjacent(closed)
                    if len(grouped) > 1:
                        on_closed(grouped[:-1])
                        cutoff = grouped[-1]["start"]
                        while sent < len(segments) and segments[sent]["start"] < cutoff:
                            sent += 1
            if kwargs.get("is_canceled") and kwargs["is_canceled"]():
                raise InterruptedError("canceled")
            sampled_count += 1
            if kind == "ocr":
                texts, frame_scores = result
                key = pending_keys.pop(timestamp, None)
                if key is not None:
                    write_frame(upload_dir / f"{key}.json",
                                [list(texts), getattr(texts, "regions", ()), list(frame_scores)])
                ocr_count += 1
            else:
                skip_count += 1
                if kind == "blank":
                    blank_skip_count += 1
                else:
                    unchanged_skip_count += 1
                if kind == "repeat" and last_frame_texts:
                    texts, frame_scores = last_frame_texts, last_frame_scores
                else:
                    texts, frame_scores = [], []

            regions = getattr(texts, "regions", None)
            if regions and kwargs.get("on_regions"):
                kwargs["on_regions"](timestamp, regions)
            last_frame_texts = texts
            last_frame_scores = frame_scores

            if sampled_count % 15 == 0 or sampled_count == total_steps:
                pct = min(99, max(1, int(sampled_count * 100 / total_steps))) if total_steps > 0 else 0
                log_line = f"[OCR Progress] Frame {sampled_count}/{total_steps} ({pct}%, OCR: {ocr_count}, skip: {skip_count})"
                print(log_line, flush=True)
                if on_progress:
                    try:
                        on_progress(pct, f"OCR: {pct}% ({sampled_count}/{total_steps} frames)", log_line)
                    except Exception:
                        pass

            temporal_started = time.perf_counter()
            valid_scores = [s for s in frame_scores if s is not None]
            frame_mean = (sum(valid_scores) / len(valid_scores)) if valid_scores else None
            if not texts:
                empty_streak += 1
                if empty_streak >= EMPTY_TOLERANCE and seg_start is not None:
                    # Subtitle segment ended. Close promptly at the time text was last seen
                    # + half frame interval, avoiding subtitle lingering across blank frames.
                    end_ts = max(seg_start + frame_interval, (last_text_ts or timestamp) + frame_interval * 0.5)
                    combined = " ".join(seg_text_lines).strip()
                    if combined:
                        segments.append({
                            "start": seg_start,
                            "end": end_ts,
                            "text": combined,
                            "words": [],
                            "_frame_count": seg_frame_count,
                            "_avg_score": (seg_score_sum / seg_score_count) if seg_score_count > 0 else None,
                        })
                    seg_start = None
                    seg_text_lines = []
                    seg_frame_count = 0
                    seg_score_sum = 0.0
                    seg_score_count = 0
                    last_text_ts = None
                profiling["temporal"] += time.perf_counter() - temporal_started
                continue

            empty_streak = 0
            if seg_text_lines and _texts_equal(texts, seg_text_lines):
                last_text_ts = timestamp
                seg_frame_count += 1
                if frame_mean is not None:
                    seg_score_sum += frame_mean
                    seg_score_count += 1
                profiling["temporal"] += time.perf_counter() - temporal_started
                continue
            if seg_start is not None and seg_text_lines:
                end_ts = max(seg_start + frame_interval, timestamp - frame_interval * 0.5)
                combined = " ".join(seg_text_lines).strip()
                if combined:
                    segments.append({
                        "start": seg_start,
                        "end": end_ts,
                        "text": combined,
                        "words": [],
                        "_frame_count": seg_frame_count,
                        "_avg_score": (seg_score_sum / seg_score_count) if seg_score_count > 0 else None,
                    })
            seg_start = 0.0 if (sampled_count == 1 and start_seconds == 0.0) else max(0.0, timestamp - frame_interval * 0.5)
            seg_text_lines = texts
            last_text_ts = timestamp
            seg_frame_count = 1
            if frame_mean is not None:
                seg_score_sum = frame_mean
                seg_score_count = 1
            else:
                seg_score_sum = 0.0
                seg_score_count = 0
            profiling["temporal"] += time.perf_counter() - temporal_started
    finally:
        try:
            if hasattr(output_frames, "close"):
                output_frames.close()
        finally:
            try:
                if ahead is not None:
                    ahead.close()
            finally:
                cap.release()

    final_temporal_started = time.perf_counter()
    if seg_start is not None and seg_text_lines:
        combined = " ".join(seg_text_lines).strip()
        if combined:
            video_duration = total_frames / video_fps if total_frames and video_fps else (total_steps * frame_interval)
            if end_seconds is not None:
                video_duration = min(video_duration, float(end_seconds))
            end_ts = max(seg_start + frame_interval, (last_text_ts or timestamp) + frame_interval * 0.5)
            end_ts = min(end_ts, video_duration)
            if end_seconds is not None:
                end_ts = min(end_ts, float(end_seconds))
            segments.append({
                "start": seg_start,
                "end": end_ts,
                "text": combined,
                "words": [],
                "_frame_count": seg_frame_count,
                "_avg_score": (seg_score_sum / seg_score_count) if seg_score_count > 0 else None,
            })

    # Filter transient noise before matching neighboring subtitles.
    segments = _drop_temporal_noise_segments(segments, language=language)
    merged = _merge_adjacent(segments)
    for seg in merged:
        seg.pop("_frame_count", None)
        seg.pop("_avg_score", None)
    profiling["temporal"] += time.perf_counter() - final_temporal_started
    if profiling.get("verified_repeats"):
        print(f"[OCR] Verified repeats: {profiling['verified_repeats']}")
    print(f"[OCR] Extracted {len(merged)} subtitle segments from {total_steps} frames (OCR: {ocr_count}, skip: {skip_count})")
    inference_samples = profiling["ocr_inference_samples"]
    inference_avg_ms = (sum(inference_samples) / len(inference_samples) * 1000.0) if inference_samples else 0.0
    inference_p95_ms = float(np.percentile(inference_samples, 95) * 1000.0) if inference_samples else 0.0
    sampled_frames = sampled_count
    decode_preprocess_avg_ms = (
        (profiling["seek_decode"] + profiling["crop_preprocess"]) / sampled_frames * 1000.0
        if sampled_frames else 0.0
    )
    print("[OCR Profiling]")
    print(f"Metadata probe: {profiling['metadata_probe']:.2f}s")
    print(f"Engine initialization: {profiling['engine_init']:.2f}s")
    print(f"Seek/decode: {profiling['seek_decode']:.2f}s")
    print(f"Crop/preprocess: {profiling['crop_preprocess']:.2f}s")
    print(f"Change detection: {profiling['change_detection']:.2f}s")
    print(f"Blank detection: {profiling['blank_detection']:.2f}s")
    inference_label = "Windows OCR inference (summed)" if isinstance(ocr_engine, WindowsMediaOcrEngine) else "RapidOCR inference"
    print(f"{inference_label}: {profiling['ocr_inference']:.2f}s")
    print(f"Post-processing: {profiling['postprocess']:.2f}s")
    print(f"Temporal segments/merge: {profiling['temporal']:.2f}s")
    print(f"Total: {time.perf_counter() - workflow_started:.2f}s")
    print(
        "Frames: "
        f"sampled={sampled_frames}, OCR={ocr_count}, unchanged_skip={unchanged_skip_count}, blank_skip={blank_skip_count}"
    )
    if gate.exact_repeats:
        print(f"[OCR] Exact crop repeats: {gate.exact_repeats}")
    print(f"OCR inference: avg={inference_avg_ms:.0f}ms, p95={inference_p95_ms:.0f}ms")
    print(f"Frame decode/preprocess: avg={decode_preprocess_avg_ms:.0f}ms")
    print(f"Frame reader: {frame_reader.strategy or frame_reader.mode}")
    print(f"[OCR Progress] 100% completed: {total_steps} frames scanned, {len(merged)} subtitles found", flush=True)
    if on_progress:
        try:
            on_progress(100, f"OCR: 100% ({len(merged)} subtitles)")
        except Exception:
            pass
    return merged


def _drop_temporal_noise_segments(segments, language="auto"):
    if not segments:
        return []
    lang = _normalize_ocr_lang(language)
    kept = []
    for seg in segments:
        text = str(seg.get("text") or "").strip()
        frame_count = int(seg.get("_frame_count", 2) or 0)
        avg_score = seg.get("_avg_score")
        if frame_count <= 1:
            if ocr_noise is not None:
                if not ocr_noise(text, lang, avg_score):
                    kept.append(seg)
                continue
            if lang in ("zh", "ja", "ko") and not _matches_cjk_language(text, lang):
                if avg_score is not None and avg_score < 0.92:
                    continue
                if avg_score is None and (len(text.replace(" ", "")) <= 1 or _is_gibberish_ascii_spike(text)):
                    continue
            elif not _OCR_HAS_CJK_RE.search(text) and _is_gibberish_ascii_spike(text):
                if avg_score is not None and avg_score < 0.80:
                    continue
        kept.append(seg)
    return kept


def _merge_adjacent(segments, max_gap=0.5):
    if not segments:
        return []
    if ocr_merge is not None:
        try:
            rows = [(_sanitize_ocr_line(s.get("text", "")), s["start"], s["end"],
                     int(s.get("_frame_count") or 1), s.get("_avg_score"),
                     "_frame_count" in s or "_avg_score" in s) for s in segments]
            groups = ocr_merge(rows, max_gap)
        except (KeyError, TypeError, ValueError, OverflowError):
            # Legacy data and long lines need difflib's autojunk behavior.
            pass
        else:
            result = []
            for first, chosen, end, count, score, meta in groups:
                cue = dict(segments[first], text=rows[chosen][0], end=end)
                if meta and count > rows[first][3]:
                    cue["_frame_count"] = count
                    if score is not None:
                        cue["_avg_score"] = score
                result.append(cue)
            return result
    merged = []
    current = dict(segments[0])
    current["text"] = _sanitize_ocr_line(current.get("text", ""))
    for seg in segments[1:]:
        seg = dict(seg)
        seg["text"] = _sanitize_ocr_line(seg.get("text", ""))
        if not seg["text"]:
            continue
        gap = seg["start"] - current["end"]
        # Extend identical or high-similarity subtitle frames within max_gap.
        # This handles minor OCR flickering / single-character differences between successive frames.
        is_match = False
        if gap <= max_gap:
            if seg["text"] == current["text"]:
                is_match = True
            elif len(seg["text"]) > 3 and len(current["text"]) > 3:
                sim = difflib.SequenceMatcher(None, current["text"], seg["text"]).ratio()
                if sim >= 0.85:
                    is_match = True
                elif (
                    len(seg["text"]) == len(current["text"])
                    and len(seg["text"]) >= 5
                    and sum(1 for a, b in zip(current["text"], seg["text"]) if a != b) == 1
                ):
                    is_match = True
            elif len(current["text"]) > 3 and len(seg["text"]) <= len(current["text"]) and seg["text"] in current["text"]:
                is_match = True

        if is_match:
            cur_has_meta = "_frame_count" in current or "_avg_score" in current
            seg_has_meta = "_frame_count" in seg or "_avg_score" in seg
            cur_frames = int(current.get("_frame_count") or 1)
            seg_frames = int(seg.get("_frame_count") or 1)
            cur_score = current.get("_avg_score")
            seg_score = seg.get("_avg_score")

            current["end"] = max(current["end"], seg["end"])
            if len(seg["text"]) > len(current["text"]):
                current["text"] = seg["text"]
            elif len(seg["text"]) == len(current["text"]) and seg["text"] != current["text"]:
                prefer_seg = (seg_frames > cur_frames) or (
                    seg_frames == cur_frames
                    and seg_score is not None
                    and (cur_score is None or seg_score > cur_score)
                )
                if prefer_seg:
                    current["text"] = seg["text"]

            if cur_has_meta or seg_has_meta:
                total_frames = cur_frames + seg_frames
                current["_frame_count"] = total_frames
                if cur_score is not None and seg_score is not None:
                    current["_avg_score"] = ((cur_score * cur_frames) + (seg_score * seg_frames)) / total_frames
                elif seg_score is not None:
                    current["_avg_score"] = seg_score
        else:
            if current.get("text"):
                merged.append(current)
            current = dict(seg)
    if current.get("text"):
        merged.append(current)
    return merged


def unload_ocr_engine():
    global _OCR_ENGINE
    with _get_lock():
        _OCR_ENGINE = None
        print("[OCR] Engine unloaded")
