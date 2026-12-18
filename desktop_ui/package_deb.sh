#!/usr/bin/env bash
# Turn the Linux portable folder from package_linux.sh into an installable .deb.
# Usage: package_deb.sh /path/VietDub-X.Y.Z-linux-x64 /output/dir
set -euo pipefail
src=$(realpath "$1")
out=$(realpath "$2")
name=$(basename "$src")
[[ "$name" =~ ^VietDub-([0-9]+\.[0-9]+\.[0-9]+)-linux-x64$ ]]
version="${BASH_REMATCH[1]}"
root="$(dirname "$0")/.."
deb="$out/VietDub-$version-linux-x64.deb"
test ! -e "$deb"

mkdir -p "$out"
stage=$(mktemp -d -p "$out")
trap 'rm -rf "$stage"' EXIT
app="$stage/opt/vietdub"
mkdir -p "$app" "$stage/usr/bin" "$stage/usr/share/applications" \
    "$stage/usr/share/icons/hicolor/256x256/apps" "$stage/DEBIAN"
# Hard links avoid a second copy of the multi-GB runtime on the same disk.
cp -al "$src/." "$app/" 2>/dev/null || cp -a "$src/." "$app/"
rm -f "$app/README.txt"

# Use the distribution's FFmpeg so its shared libraries always match.
rm -f "$app/bin/ffmpeg/ffmpeg" "$app/bin/ffmpeg/ffprobe"
ln -s /usr/bin/ffmpeg "$app/bin/ffmpeg/ffmpeg"
ln -s /usr/bin/ffprobe "$app/bin/ffmpeg/ffprobe"

cat > "$stage/usr/bin/vietdub" <<'EOF'
#!/bin/sh
exec /opt/vietdub/VietDub "$@"
EOF
chmod 755 "$stage/usr/bin/vietdub"

cp "$root/assets/capcap.png" "$stage/usr/share/icons/hicolor/256x256/apps/vietdub.png"
cat > "$stage/usr/share/applications/vietdub.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=VietDub Studio
Comment=Lồng tiếng và dịch phụ đề video
Exec=vietdub %F
Icon=vietdub
Terminal=false
Categories=AudioVideo;Video;
StartupWMClass=capcap_ui
EOF

size=$(du -sk --exclude=DEBIAN "$stage" | cut -f1)
cat > "$stage/DEBIAN/control" <<EOF
Package: vietdub
Version: $version
Section: video
Priority: optional
Architecture: amd64
Installed-Size: $size
Depends: ffmpeg, libegl1, libgl1, libfontconfig1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0
Maintainer: VietDub <noreply@users.noreply.github.com>
Description: VietDub Studio
 Lồng tiếng, dịch phụ đề và xuất video. AI models are downloaded on first start.
EOF

# The app stores models, caches and downloaded runtimes beside itself, like the
# Windows installer that grants users modify rights on its folder.
cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
mkdir -p /opt/vietdub/models /opt/vietdub/temp /opt/vietdub/output /opt/vietdub/projects
chmod -R a+rwX /opt/vietdub
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q || true; fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then gtk-update-icon-cache -q /usr/share/icons/hicolor || true; fi
EOF
cat > "$stage/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = purge ]; then rm -rf /opt/vietdub; fi
EOF
chmod 755 "$stage/DEBIAN/postinst" "$stage/DEBIAN/postrm"

mkdir -p "$out"
dpkg-deb --root-owner-group -Zzstd --build "$stage" "$deb"
echo "$deb"
