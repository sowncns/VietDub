#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for tool in python3 cargo ffmpeg ffprobe; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
python3 -m venv .venv-ocr-linux
python=.venv-ocr-linux/bin/python
"$python" -m pip install 'rapidocr==3.10.1' 'onnxruntime>=1.20,<2' 'opencv-python-headless>=4.8' 'numpy>=1.24,<3'
cargo build --release --locked --manifest-path rust_core/Cargo.toml
"$python" -m unittest discover -s tests -p test_ocr_core.py
"$python" app/ocr_cli.py --check
