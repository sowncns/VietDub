#!/usr/bin/env bash
# Use the project's clean release runtime and keep the incremental build cache.
set -euo pipefail
cd "$(dirname "$0")/.."
version=${1:-}
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 2
out="$PWD/buildapp"
name="VietDub-$version-linux-x64"
mkdir -p "$out"
test ! -e "$out/$name.deb"
test -s bin/silero_vad.onnx
VIETDUB_SRC="$PWD" VIETDUB_OUT="$out" bash scripts/vietdub_build.sh -v "$version"
stage=$(mktemp -d -p "$out")
trap 'rm -rf "$stage"' EXIT
SKIP_PORTABLE_ZIP=1 bash desktop_ui/package_linux.sh "$out/$name.zip" "$stage"
bash desktop_ui/package_deb.sh "$stage/$name" "$out"
