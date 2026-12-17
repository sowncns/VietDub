"""Persistent Python OCR process. The Rust supervisor owns its lifetime."""
import json
import os
from pathlib import Path
import sys
import traceback


def main():
    # Keep model/FFmpeg diagnostics out of the JSON lines, even for native prints.
    output = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.stdin.reconfigure(encoding="utf-8")

    def emit(kind, **fields):
        body = json.dumps(dict(id=job["id"], type=kind, **fields), ensure_ascii=False, allow_nan=False)
        print(body, file=output, flush=True)

    def progress(*args):
        emit("progress", args=args)

    for line in sys.stdin:
        job = json.loads(line)
        try:
            # Only the per-request OCR settings may change in this process.
            for key in list(os.environ):
                if key.startswith(("OCR_", "CAPCAP_OCR_", "WINDOWS_OCR_")):
                    del os.environ[key]
            for key, value in job["settings"].items():
                if key.startswith(("OCR_", "CAPCAP_OCR_", "WINDOWS_OCR_")):
                    os.environ[key] = value
            import ocr_processor
            ocr_processor.EXACT_HASH_THRESHOLD = float(os.getenv("OCR_HASH_THRESHOLD", "0.10"))
            rows = ocr_processor.transcribe_video_ocr(job["path"], on_progress=progress, **job["options"])
            emit("result", segments=rows)
        except Exception as exc:
            traceback.print_exc()
            emit("error", message=str(exc) or type(exc).__name__)


if __name__ == "__main__":
    main()
