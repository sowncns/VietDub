"""Background uploader for completed local OCR frame cache files.

Each file in frame_cache is named <sha256 key>.json and holds
[text, regions, scores] (written by ocr_batch.CropCheckpoint). Only this OCR
metadata is uploaded, never the crop images.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path


KEY = re.compile(r"[0-9a-f]{64}")
BATCH = 128


def upload_enabled():
    value = os.getenv("VIETDUB_OCR_UPLOAD", os.getenv("OCR_IGOURMET_CACHE"))
    if value is not None:
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return (Path.home() / ".config/VietDub/ocr-upload.enabled").is_file()


def valid_text(value):
    return isinstance(value, str) and chr(0) not in value and len(value.encode()) <= 1024


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def payload(data):
    """Convert a cache file entry to the server's {text, regions, scores} shape."""
    if not (isinstance(data, list) and len(data) == 3):
        return None
    text, regions, scores = data
    if not (isinstance(text, list) and isinstance(scores, list) and isinstance(regions, list)
            and len(text) == len(scores) and len(text) <= 64 and len(regions) <= 64
            and all(valid_text(t) for t in text)
            and all(s is None or number(s) for s in scores)
            and all(isinstance(r, list) and len(r) == 5 and valid_text(r[0])
                    and all(number(v) for v in r[1:]) for r in regions)):
        return None
    return {"text": text, "regions": regions, "scores": scores}


def upload_directory(directory: str) -> int:
    if not upload_enabled():
        return 0
    from ocr_cache_server import SharedOcrCache

    cache = SharedOcrCache()
    cache.enabled = True
    root = Path(directory)
    destination = hashlib.sha256(cache.base_url.encode()).hexdigest()
    receipt = root / (".uploaded-" + destination)
    try:
        sent = dict(line.split() for line in receipt.read_text(encoding="ascii").splitlines()
                    if len(line.split()) == 2)
    except FileNotFoundError:
        sent = {}

    versions = {}
    items = {}
    size = 0

    def flush():
        if not cache.store(items):
            return False
        with receipt.open("a", encoding="ascii") as stream:
            stream.write("".join(f"{key} {versions[key]}\n" for key in items))
        versions.clear()
        items.clear()
        return True

    for path in root.glob("*.json"):
        if not KEY.fullmatch(path.stem):
            continue
        try:
            version = str(path.stat().st_mtime_ns)
            if sent.get(path.stem) == version:
                continue
            item = payload(json.loads(path.read_text(encoding="utf8")))
        except (OSError, ValueError, TypeError, OverflowError):
            continue
        if item is None:
            continue
        # requests escapes non-ASCII text. Reserve room for the JSON envelope.
        length = len(json.dumps({path.stem: item}))
        if items and (len(items) >= BATCH or size + length > 1_000_000):
            if not flush():
                return 1
            size = 0
        versions[path.stem] = version
        items[path.stem] = item
        size += length
    return 1 if items and not flush() else 0


if __name__ == "__main__":
    raise SystemExit(upload_directory(sys.argv[1]) if len(sys.argv) > 1 else 2)
