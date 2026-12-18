#!/usr/bin/env bash
# Đăng bản cập nhật thẳng lên VPS qua SSH (không qua Cloudflare/Admin).
# Dùng: scripts/publish_update.sh VietDub-1.0.3-linux-x64.deb [VietDub-1.0.3-windows-x64-setup.exe ...]
set -euo pipefail
host="${VIETDUB_VPS:-ubuntu@140.245.32.109}"
origin="${VIETDUB_DOWNLOAD_ORIGIN:-https://tool.igourmet.io.vn}"
(($#)) || { echo "Dùng: $0 FILE.deb|FILE.exe ..." >&2; exit 2; }

for file in "$@"; do
  [[ -f $file ]] || { echo "Không thấy $file" >&2; exit 1; }
  base=$(basename "$file")
  case $base in
    *.deb) platform=linux-x64; ext=deb
           version=$(dpkg-deb -f "$file" Version)
           [[ $(dpkg-deb -f "$file" Package) == vietdub ]] || { echo "$base không phải gói vietdub" >&2; exit 1; } ;;
    *.exe) platform=windows-x64; ext=exe
           [[ $(head -c2 "$file") == MZ ]] || { echo "$base không phải file exe" >&2; exit 1; }
           version=$(sed -nE 's/^VietDub-([0-9]+\.[0-9]+\.[0-9]+)-.*/\1/p' <<<"$base") ;;
    *) echo "Chỉ nhận .deb hoặc .exe: $base" >&2; exit 1 ;;
  esac
  [[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Không đọc được phiên bản từ $base" >&2; exit 1; }
  sha=$(sha256sum "$file" | cut -d' ' -f1)
  name="VietDub-$version-$platform-$sha.$ext"
  url="$origin/installers/$name"
  echo "==> $base: $platform $version"
  echo "    sha256 $sha"
  tmp="/tmp/vietdub-upload-$sha.$ext"
  if command -v rsync >/dev/null; then
    rsync -h --progress --partial "$file" "$host:$tmp"
  else
    scp "$file" "$host:$tmp"
  fi
  ssh "$host" bash -s -- "$tmp" "$name" "$platform" "$version" "$url" "$sha" <<'REMOTE'
set -euo pipefail
tmp=$1 name=$2 platform=$3 version=$4 url=$5 sha=$6
[[ $(sha256sum "$tmp" | cut -d' ' -f1) == "$sha" ]] || { echo "SHA-256 trên VPS không khớp" >&2; exit 1; }
dest=/var/lib/vietdub/installers/$name
sudo install -o vietdub -g vietdub -m 0600 "$tmp" "$dest"
rm -f "$tmp"
if ! sudo -u vietdub env VIETDUB_DATA=/var/lib/vietdub /usr/local/bin/vietdub-server publish "$platform" "$version" "$url" "$sha"; then
  echo "Đăng thất bại (phiên bản phải cao hơn bản đang có)." >&2
  exit 1
fi
echo "    Đã đăng: $url"
REMOTE
done
