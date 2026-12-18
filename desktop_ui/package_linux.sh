#!/usr/bin/env bash
# Assemble a Linux x64 test distribution from the protected update and a clean runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
update=$(realpath "$1")
out=$(realpath "$2")
name=$(basename "$update" .zip)
[[ "$name" =~ ^VietDub-[0-9]+\.[0-9]+\.[0-9]+-linux-x64$ ]]
dest="$out/$name"
mkdir "$dest"
.venv/bin/python desktop_ui/github_release.py --repo local/check "$update" >/dev/null
unzip -q "$update" -d "$dest"
version=$(.venv/bin/python -c 'import sys;print("python%d.%d"%sys.version_info[:2])')
stdlib=$(.venv/bin/python -c 'import sysconfig;print(sysconfig.get_path("stdlib"))')
qt=".venv/lib/$version/site-packages/PySide6/Qt"
test -f "$qt/lib/libQt6Quick.so.6"
mkdir -p "$dest/.venv/bin" "$dest/.venv/lib/$version/site-packages" "$dest/bin/ffmpeg"
install -m755 "$(readlink -f .venv/bin/python)" "$dest/.venv/bin/python"
# Relocatable builds (such as uv-managed Python) link libpython from ../lib.
pybin=$(readlink -f .venv/bin/python)
if ldd "$pybin" | grep -q "libpython"; then
    cp -a "$(dirname "$pybin")"/../lib/libpython3*.so* "$dest/.venv/lib/"
fi
filters=(--exclude='__pycache__' --exclude='*.pyc' --exclude='.env' --exclude='*.key' --exclude='direct_url.json')
rsync -rt "${filters[@]}" --exclude=sitecustomize.py --exclude=site-packages --exclude=dist-packages "$stdlib/" "$dest/.venv/lib/$version/"
# Debian Python uses dist-packages when the bundled interpreter is its own prefix.
mkdir -p "$dest/.venv/lib/$version/dist-packages"
printf '../site-packages\n' > "$dest/.venv/lib/$version/dist-packages/studio.pth"
.venv/bin/python desktop_ui/runtime_bundle.py "$dest" "$qt"
qt=qt
"$dest/.venv/bin/python" -I -c 'import pip, keyring, requests, psutil'
rsync -rt "${filters[@]}" assets "$dest/"
cp LICENSE THIRD_PARTY_LICENSES.md "$dest/"
cp bin/silero_vad.onnx "$dest/bin/"
for tool in ffmpeg ffprobe; do
    install -m755 "$(command -v "$tool")" "$dest/bin/ffmpeg/$tool"
done
cat >"$dest/VietDub" <<EOF
#!/bin/sh
cd "\$(dirname "\$0")" || exit 1
export LD_LIBRARY_PATH="\$PWD/$qt/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
export QT_PLUGIN_PATH="\$PWD/$qt/plugins"
export QML_IMPORT_PATH="\$PWD/$qt/qml"
exec "\$PWD/capcap_ui" "\$@"
EOF
chmod 755 "$dest/VietDub" "$dest/capcap_ui"
printf 'Giải nén toàn bộ thư mục vào nơi có quyền ghi. Tài nguyên AI tự tải khi dùng.\nGiữ kết nối mạng trong lần cài đầu. Khi có lỗi, chọn Thử lại hoặc Để sau.\n' > "$dest/README.txt"
if [[ "${SKIP_PORTABLE_ZIP:-0}" == 1 ]]; then exit 0; fi
cd "$out"
test ! -e "$name-portable.zip"
zip -1 -qr "$name-portable.zip" "$name"
