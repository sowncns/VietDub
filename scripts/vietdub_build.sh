#!/usr/bin/env bash
# Cách dùng: VietDub -v1.0.4 [--no-upload] [--no-win]
#   1. Build bản Linux trên máy này -> buildapp/VietDub-X-linux-x64.deb
#   2. Nếu code đã push lên GitHub (main), nhờ GitHub Actions build bản Windows .exe song song
#   3. Đẩy thẳng .deb / .exe lên VPS để app của người dùng tự cập nhật
set -euo pipefail
SRC="${VIETDUB_SRC:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)}"
OUT="${VIETDUB_OUT:-$SRC/buildapp}"
QT_VERSION=6.12.1
QT="${VIETDUB_QT:-$HOME/Qt/$QT_VERSION/gcc_64}"
PYTHON_VERSION=3.14
SERVER="${VIETDUB_SERVER:-https://tool.igourmet.io.vn}"

version="" upload=1 win=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        -v) version="${2:-}"; shift 2 ;;
        -v*) version="${1#-v}"; shift ;;
        --no-upload) upload=0; shift ;;
        --no-win) win=0; shift ;;
        *) echo "Cách dùng: VietDub -v1.0.4 [--no-upload] [--no-win]" >&2; exit 2 ;;
    esac
done
version="${version#v}"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Thiếu hoặc sai phiên bản. Ví dụ: VietDub -v1.0.4" >&2
    exit 2
fi
cd "$SRC"

# ---- Chuẩn bị máy build (chỉ chạy lần đầu sau khi clone) ----
missing=()
for tool in git curl cargo cmake uv dpkg-deb rsync unzip ffmpeg ffprobe ssh; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
if ((${#missing[@]})); then
    echo "Thiếu: ${missing[*]}" >&2
    echo "Cài: sudo apt install -y build-essential cmake curl rsync unzip ffmpeg openssh-client libgl1-mesa-dev libegl1-mesa-dev libvulkan-dev libxkbcommon-dev libxkbcommon-x11-0 libxcb-cursor0 libfontconfig1-dev" >&2
    echo "     curl -LsSf https://astral.sh/uv/install.sh | sh      # uv" >&2
    echo "     curl --proto '=https' -sSf https://sh.rustup.rs | sh  # cargo" >&2
    exit 1
fi
if [[ ! -f $QT/lib/cmake/Qt6/Qt6Config.cmake ]]; then
    echo "==> Tải Qt $QT_VERSION vào ~/Qt (lần đầu)"
    uvx --from aqtinstall aqt install-qt linux desktop "$QT_VERSION" linux_gcc_64 -m qtmultimedia -O "$HOME/Qt"
fi
if [[ ! -x .venv/bin/python ]]; then
    echo "==> Tạo .venv Python $PYTHON_VERSION (lần đầu)"
    uv venv --python "$PYTHON_VERSION" --managed-python .venv
    uv pip install --python .venv/bin/python -r desktop_ui/requirements-build.txt numpy ninja "PySide6==$QT_VERSION"
fi
if [[ ! -f bin/silero_vad.onnx ]]; then
    mkdir -p bin
    curl -fsSL -o bin/silero_vad.onnx https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx
fi
echo "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6  bin/silero_vad.onnx" | sha256sum -c --quiet -

# Phiên bản đang phát hành trên VPS (rỗng nếu chưa có).
latest() {
    curl -fsS "$SERVER/v1/updates/latest?platform=$1" 2>/dev/null | python3 -c '
import sys, json, base64
try:
    p = json.load(sys.stdin)["payload"]
    print(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["version"])
except Exception:
    pass'
}
newer() { [[ -z $2 ]] || python3 -c 'import sys;a,b=(tuple(map(int,x.split("."))) for x in sys.argv[1:]);sys.exit(a<=b)' "$1" "$2"; }

if ((upload)); then
    cur=$(latest linux-x64)
    if ! newer "$version" "$cur"; then
        echo "VPS đang có bản Linux $cur. Hãy dùng phiên bản cao hơn (hoặc thêm --no-upload)." >&2
        exit 1
    fi
fi

# ---- Windows: nhờ GitHub Actions build (chạy song song trong lúc build Linux) ----
run_id=""
if ((win)); then
    if ! git rev-parse --git-dir >/dev/null 2>&1; then
        echo "!! Bỏ qua bản Windows: thư mục này không phải git clone (tải ZIP thì không build được .exe)."
        win=0
    elif ! git fetch -q origin main; then
        echo "!! Bỏ qua bản Windows: không kết nối được GitHub (git fetch lỗi)."
        win=0
    elif [[ -n $(git status --porcelain --untracked-files=no) ]]; then
        echo "!! Bỏ qua bản Windows: còn thay đổi chưa commit (GitHub chỉ build được code đã push)."
        win=0
    elif [[ $(git rev-parse HEAD) != $(git rev-parse origin/main) ]]; then
        echo "!! Bỏ qua bản Windows: commit hiện tại chưa push lên origin/main."
        win=0
    elif ! command -v gh >/dev/null; then
        echo "!! Bỏ qua bản Windows: chưa cài gh (GitHub CLI)."
        win=0
    else
        since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
        gh workflow run release.yml --ref main -f version="$version" -f cloud_build=windows
        for _ in $(seq 30); do
            sleep 4
            run_id=$(gh run list --workflow release.yml --event workflow_dispatch --limit 5 \
                --json databaseId,createdAt -q "[.[] | select(.createdAt >= \"$since\")][0].databaseId")
            [[ -n $run_id ]] && break
        done
        if [[ -z $run_id ]]; then
            echo "!! Không tìm thấy lượt build Windows trên GitHub."; win=0
        else
            echo "==> GitHub đang build Windows (run $run_id), song song với Linux."
        fi
    fi
fi

# ---- Linux ----
mkdir -p "$OUT"
build="$OUT/build-linux"
zip="$OUT/VietDub-$version-linux-x64.zip"
stage="$OUT/stage-linux"
# shellcheck disable=SC1091
source .venv/bin/activate
uv pip install --python .venv/bin/python -q -r desktop_ui/requirements-build.txt
cmake -S desktop_ui -B "$build" -G Ninja -DCMAKE_PREFIX_PATH="$QT" \
    -DCMAKE_PROJECT_INCLUDE="$SRC/scripts/qt-preview-compat.cmake" \
    -DSTUDIO_PROTECTED=ON -DVIETDUB_VERSION="$version" -DCMAKE_BUILD_TYPE=Release
cmake --build "$build" --target capcap_ui
rm -f "$zip"
python desktop_ui/package_update.py "$build" "$zip"
rm -rf "$stage"; mkdir -p "$stage"
SKIP_PORTABLE_ZIP=1 bash desktop_ui/package_linux.sh "$zip" "$stage"
bash desktop_ui/package_deb.sh "$stage/VietDub-$version-linux-x64" "$OUT"
rm -rf "$stage" "$zip"
deb="$OUT/VietDub-$version-linux-x64.deb"
echo "==> Linux: $deb ($(du -h "$deb" | cut -f1))"
((upload)) && bash scripts/publish_update.sh "$deb"

# ---- Chờ bản Windows ----
if ((win)); then
    echo "==> Đang chờ GitHub build Windows (thường 20-30 phút)..."
    if gh run watch "$run_id" --exit-status --interval 30 >/dev/null; then
        rm -rf "$OUT/windows-dl"
        gh run download "$run_id" -n windows-x64 -D "$OUT/windows-dl"
        exe="$OUT/VietDub-$version-windows-x64-setup.exe"
        mv "$OUT/windows-dl/VietDub-$version-windows-x64-setup.exe" "$exe"
        rm -rf "$OUT/windows-dl"
        echo "==> Windows: $exe ($(du -h "$exe" | cut -f1))"
        ((upload)) && bash scripts/publish_update.sh "$exe"
    else
        echo "!! Build Windows trên GitHub lỗi: gh run view $run_id --log-failed" >&2
        exit 1
    fi
fi
echo "Xong $version."
