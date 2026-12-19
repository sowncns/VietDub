"""OCR runtime settings shared by settings, workers and transcript caching."""
import os


WINDOWS_OCR_CHOICES = tuple(str(i) for i in range(1, 9))


def windows_ocr_setting():
    value = os.getenv("WINDOWS_OCR_WORKERS", "auto").strip()
    return value if value in WINDOWS_OCR_CHOICES else "auto"


def windows_ocr_workers(setting=None):
    value = windows_ocr_setting() if setting is None else str(setting)
    if value in WINDOWS_OCR_CHOICES:
        return int(value)
    cpus = os.cpu_count() or 1
    if cpus <= 4:
        return min(cpus, 2)
    if cpus <= 8:
        return 3
    if cpus <= 16:
        return 4
    return 6 if cpus < 24 else 8


DETECTOR_SIZES = {"fast": 224, "balanced": 416, "standard": 736, "adaptive": 416}


def ocr_quality(value=None):
    if value is None:
        value = os.getenv("OCR_QUALITY", "")
    key = str(value).strip().lower()
    return key if key in DETECTOR_SIZES else "standard"


# Official RapidOCR v3.10.0 ONNX manifest. Detector first, recognizer second.
OCR_PACKS = {
    "v6-medium": ("PP-OCRv6 Medium", (
        ("PP-OCRv6_det_medium.onnx", "92078b7355007ccfffcd4c8cd441a3afd4538904d06881b29a155e1e679907c2"),
        ("PP-OCRv6_rec_medium.onnx", "eef444829dbbe18d7fea59a3f6eb75647518d2b3a9568d27c92e42940204894b"),
    )),
    "v6-small": ("PP-OCRv6 Small", (
        ("PP-OCRv6_det_small.onnx", "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f"),
        ("PP-OCRv6_rec_small.onnx", "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"),
    )),
    "v6-tiny": ("PP-OCRv6 Tiny", (
        ("PP-OCRv6_det_tiny.onnx", "f42c0fbd294d95eac1a550e131b277dac97462c8025fa4b6c3cec1b7894bd3d5"),
        ("PP-OCRv6_rec_tiny.onnx", "e16e242de5937ad92609223f19bc2aff3727ee40b095f996907c24749bad251b"),
    )),
    "v5-mobile": ("PP-OCRv5 Mobile", (
        ("ch_PP-OCRv5_det_mobile.onnx", "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae"),
        ("ch_PP-OCRv5_rec_mobile.onnx", "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5"),
    )),
}


def ocr_pack_files(root, key):
    from pathlib import Path
    label, files = OCR_PACKS[key]
    base = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx"
    for part, (name, digest) in zip(("det", "rec"), files):
        yield Path(root) / "models" / "rapidocr" / "models" / name, digest, f"{base}/{label.split()[0]}/{part}/{name}"


def default_ocr_pack(root):
    """Keep existing offline installations usable before Tiny is downloaded."""
    return "v6-tiny" if ocr_pack_ready(root, "v6-tiny") else "auto"


def ocr_pack_ready(root, key):
    import hashlib
    try:
        for path, expected, _ in ocr_pack_files(root, key):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    return False
        return True
    except OSError:
        return False
