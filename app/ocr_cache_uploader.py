"""Background uploader for completed local OCR frame cache files."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ocr_cache_server import SharedOcrCache


def upload_directory(directory: str) -> int:
    cache = SharedOcrCache()
    cache.enabled = True
    root = Path(directory)
    items = {}
    for path in root.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf8"))
            if isinstance(payload, dict):
                items.update(payload)
        except (OSError, ValueError, TypeError):
            continue
        if len(items) >= 128:
            cache.store(items)
            items.clear()
    if items:
        cache.store(items)
    return 0


if __name__ == "__main__":
    raise SystemExit(upload_directory(sys.argv[1]) if len(sys.argv) > 1 else 2)
