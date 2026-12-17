"""Run the Rust + Python OCR pipeline without Qt or a display server."""
import argparse
import json
from pathlib import Path
import sys

from services import ocr_core


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, nargs="?")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--language", default="auto")
    parser.add_argument("--quality", choices=("adaptive", "fast", "balanced", "standard"), default="adaptive")
    parser.add_argument("--region", choices=("top", "bottom", "full"), default="bottom")
    parser.add_argument("--fps", type=float)
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--end", type=float)
    args = parser.parse_args()
    if not ocr_core.available():
        parser.error("Build rust_core --release and enable CAPCAP_RUST_CORE.")
    if args.check:
        import ocr_processor
        import subprocess
        for tool in ("ffmpeg", "ffprobe"):
            subprocess.run([ocr_processor._media_tool(tool), "-version"], check=True, stdout=subprocess.DEVNULL)
        ocr_processor._load_ocr_engine(backend="rapidocr")
        print("FFmpeg, FFprobe and RapidOCR ready. Core:", ocr_core.CORE)
        return
    if not args.video or not args.video.is_file():
        parser.error("Provide a video file or --check.")
    if args.fps is not None and not 0.25 <= args.fps <= 10:
        parser.error("FPS must be between 0.25 and 10.")
    if args.start < 0 or (args.end is not None and args.end <= args.start):
        parser.error("Invalid time range.")
    target = args.output or args.video.with_suffix(".ocr.json")
    if target.exists():
        parser.error(f"{target} already exists. Choose another --output.")
    rows = ocr_core.client.run(
        args.video, language=args.language, region=args.region, fps=args.fps,
        start_seconds=args.start, end_seconds=args.end, ocr_backend="rapidocr",
        ocr_quality=args.quality,
        on_progress=lambda pct, msg, *_: print(msg, file=sys.stderr),
    )
    with target.open("x", encoding="utf-8") as output:
        json.dump(rows, output, ensure_ascii=False, indent=2)
    print(f"{len(rows)} segments saved to {target}")


if __name__ == "__main__":
    main()
