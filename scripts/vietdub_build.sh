#!/usr/bin/env bash
# Usage: VietDub -v1.0.1   (or: VietDub -v 1.0.1)
# Builds the protected update ZIP into $VIETDUB_OUT (default ~/CapCap/buildapp).
set -euo pipefail
SRC="${VIETDUB_SRC:-$HOME/projects/CapCap}"
OUT="${VIETDUB_OUT:-$HOME/projects/CapCap/buildapp}"
QT="${VIETDUB_QT:-$HOME/Qt/6.12.1/gcc_64}"

version=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        -v) version="${2:-}"; shift 2 ;;
        -v*) version="${1#-v}"; shift ;;
        *) echo "Cách dùng: VietDub -v1.0.1" >&2; exit 2 ;;
    esac
done
version="${version#v}"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Thiếu hoặc sai phiên bản. Ví dụ: VietDub -v1.0.1" >&2
    exit 2
fi

mkdir -p "$OUT"
build="$OUT/build-linux"
zip="$OUT/VietDub-$version-linux-x64.zip"
cd "$SRC"
# shellcheck disable=SC1091
source .venv/bin/activate
if python -m pip --version >/dev/null 2>&1; then
    python -m pip install -q -r desktop_ui/requirements-build.txt
else
    uv pip install --python .venv/bin/python -q -r desktop_ui/requirements-build.txt
fi
cmake -S desktop_ui -B "$build" -G Ninja -DCMAKE_PREFIX_PATH="$QT" \
    -DCMAKE_PROJECT_INCLUDE="$SRC/scripts/qt-preview-compat.cmake" \
    -DSTUDIO_PROTECTED=ON -DVIETDUB_VERSION="$version" -DCMAKE_BUILD_TYPE=Release
cmake --build "$build" --target capcap_ui
rm -f "$zip"
python desktop_ui/package_update.py "$build" "$zip"
echo
echo "Linux:   $zip"
echo "Windows: bỏ qua. Bản Windows phải build trên máy Windows (Qt MinGW + Python Windows)."
