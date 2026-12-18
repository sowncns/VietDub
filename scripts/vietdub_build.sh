#!/usr/bin/env bash
# Cách dùng: VietDub -v1.0.5 [--no-upload] [--no-release]
#   Chạy trên Linux   -> build VietDub-X-linux-x64.deb
#   Chạy trên Windows (Git Bash) -> build VietDub-X-windows-x64-setup.exe
#   Sau đó đưa bộ cài lên GitHub Release (tag = phiên bản) và lên VPS để app tự cập nhật.
#   --no-upload   không đẩy lên VPS
#   --no-release  không đưa lên GitHub Release
set -euo pipefail
SRC="${VIETDUB_SRC:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)}"
OUT="${VIETDUB_OUT:-$SRC/buildapp}"
SERVER="${VIETDUB_SERVER:-https://tool.igourmet.io.vn}"
PYTHON_VERSION=3.14
SILERO_URL=https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx
SILERO_SHA=9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6

# VietDub run: build bản phát triển (dùng thẳng code, mô hình và .venv trong thư mục dự án) rồi mở app.
if [[ ${1:-} == run ]]; then
    shift
    cd "$SRC"
    if [[ $(uname -s) == Linux ]]; then
        qt="${VIETDUB_QT:-$HOME/Qt/6.12.1/gcc_64}" exe=build-dev/capcap_ui
        extra=(-DCMAKE_PROJECT_INCLUDE="$SRC/scripts/qt-preview-compat.cmake")
        # shellcheck disable=SC1091
        source .venv/bin/activate
    else
        qt="${VIETDUB_QT:-/c/Qt/6.8.3/mingw_64}" exe=build-dev/capcap_ui.exe extra=()
        [[ -d $qt ]] || qt="$HOME/Qt/6.8.3/mingw_64"
        export PATH="$(dirname "$(dirname "$qt")")/Tools/mingw1310_64/bin:$qt/bin:$PATH"
        # shellcheck disable=SC1091
        source .venv/Scripts/activate
    fi
    cmake -S desktop_ui -B build-dev -G Ninja -DCMAKE_PREFIX_PATH="$qt" "${extra[@]}" \
        -DSTUDIO_PROTECTED=OFF -DCMAKE_BUILD_TYPE=Release -DQT_NO_PRIVATE_MODULE_WARNING=ON >/dev/null
    cmake --build build-dev --target capcap_ui
    exec "$exe" "$@"
fi

version="" upload=1 release=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        -v) version="${2:-}"; shift 2 ;;
        -v*) version="${1#-v}"; shift ;;
        --no-upload) upload=0; shift ;;
        --no-release) release=0; shift ;;
        *) echo "Cách dùng: VietDub -v1.0.5 [--no-upload] [--no-release]" >&2; exit 2 ;;
    esac
done
version="${version#v}"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Thiếu hoặc sai phiên bản. Ví dụ: VietDub -v1.0.5" >&2
    exit 2
fi
case "$(uname -s)" in
    Linux) os=linux; platform=linux-x64 ;;
    MINGW*|MSYS*|CYGWIN*) os=windows; platform=windows-x64 ;;
    *) echo "Chỉ hỗ trợ Linux và Windows (Git Bash)." >&2; exit 1 ;;
esac
cd "$SRC"
step() { echo; echo "==> $*"; }

# ---- Kiểm tra công cụ ----
tools=(git curl rustc uv ssh)
((release)) && tools+=(gh)
if [[ $os == linux ]]; then tools+=(cmake dpkg-deb rsync unzip ffmpeg ffprobe); else tools+=(rustup cygpath scp); fi
missing=()
for tool in "${tools[@]}"; do command -v "$tool" >/dev/null || missing+=("$tool"); done
if [[ $os == windows ]]; then
    iscc=""
    for c in "/c/Program Files (x86)/Inno Setup 6/ISCC.exe" "${LOCALAPPDATA:-}/Programs/Inno Setup 6/ISCC.exe"; do
        [[ -f $c ]] && iscc=$c && break
    done
    [[ -n $iscc ]] || missing+=("Inno Setup 6")
fi
if ((${#missing[@]})); then
    echo "Thiếu: ${missing[*]}" >&2
    if [[ $os == linux ]]; then
        echo "Cài: sudo apt install -y git gh build-essential cmake curl rsync unzip ffmpeg openssh-client libgl1-mesa-dev libegl1-mesa-dev libvulkan-dev libxkbcommon-dev libxkbcommon-x11-0 libxcb-cursor0 libfontconfig1-dev" >&2
        echo "     curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
        echo "     curl --proto '=https' -sSf https://sh.rustup.rs | sh -s -- -y" >&2
    else
        echo "Cài (PowerShell): winget install Git.Git GitHub.cli astral-sh.uv Rustlang.Rustup JRSoftware.InnoSetup" >&2
        echo "rồi đóng và mở lại Git Bash." >&2
    fi
    exit 1
fi

# ---- Kiểm tra GitHub trước khi build (Release phải trỏ tới code đã push) ----
if ((release)); then
    git rev-parse --git-dir >/dev/null 2>&1 || { echo "Thư mục này không phải git clone. Clone bằng git hoặc thêm --no-release." >&2; exit 1; }
    gh auth status >/dev/null 2>&1 || { echo "Chưa đăng nhập GitHub: chạy gh auth login" >&2; exit 1; }
    git fetch -q origin main
    if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
        echo "Còn thay đổi chưa commit. Hãy commit và push trước (hoặc thêm --no-release)." >&2; exit 1
    fi
    if [[ $(git rev-parse HEAD) != $(git rev-parse origin/main) ]]; then
        echo "Code trên máy khác origin/main. Hãy git push (hoặc git pull) trước (hoặc thêm --no-release)." >&2; exit 1
    fi
fi

# ---- Chuẩn bị máy build (tự làm ở lần đầu) ----
if [[ $os == linux ]]; then
    QT_VERSION=6.12.1
    QT="${VIETDUB_QT:-$HOME/Qt/$QT_VERSION/gcc_64}"
    PY=.venv/bin/python
    if [[ ! -f $QT/lib/cmake/Qt6/Qt6Config.cmake ]]; then
        step "Tải Qt $QT_VERSION vào ~/Qt (lần đầu)"
        uvx --from aqtinstall aqt install-qt linux desktop "$QT_VERSION" linux_gcc_64 -m qtmultimedia -O "$HOME/Qt"
    fi
    if [[ ! -x $PY ]]; then
        step "Tạo .venv Python $PYTHON_VERSION (lần đầu)"
        uv venv --python "$PYTHON_VERSION" --managed-python .venv
        uv pip install --python "$PY" -r desktop_ui/requirements-build.txt numpy ninja "PySide6==$QT_VERSION"
    fi
else
    # Bản Windows dùng Qt 6.8.3 MinGW, giống bản đã phát hành trước đây.
    QT_VERSION=6.8.3
    QTBASE="$HOME/Qt"
    [[ -f /c/Qt/$QT_VERSION/mingw_64/lib/cmake/Qt6/Qt6Config.cmake ]] && QTBASE=/c/Qt
    QT="${VIETDUB_QT:-$QTBASE/$QT_VERSION/mingw_64}"
    MINGW="$(dirname "$(dirname "$QT")")/Tools/mingw1310_64/bin"
    PY=.venv/Scripts/python.exe
    if [[ ! -f $QT/lib/cmake/Qt6/Qt6Config.cmake ]]; then
        step "Tải Qt $QT_VERSION MinGW vào ~/Qt (lần đầu)"
        uvx --from aqtinstall aqt install-qt windows desktop "$QT_VERSION" win64_mingw -m qtmultimedia -O "$(cygpath -w "$QTBASE")"
    fi
    if [[ ! -f $MINGW/g++.exe ]]; then
        step "Tải trình biên dịch MinGW 13.1 (lần đầu)"
        uvx --from aqtinstall aqt install-tool windows desktop tools_mingw1310 qt.tools.win64_mingw1310 -O "$(cygpath -w "$(dirname "$(dirname "$QT")")")"
    fi
    export PATH="$MINGW:$PATH"
    rustup target add x86_64-pc-windows-gnu >/dev/null 2>&1 || rustup target add x86_64-pc-windows-gnu
    uv python install "$PYTHON_VERSION" >/dev/null
    PYROOT=$(dirname "$(cygpath -u "$(uv python find --managed-python "$PYTHON_VERSION")")")
    if [[ ! -x $PY ]]; then
        step "Tạo .venv Python $PYTHON_VERSION (lần đầu)"
        uv venv --python "$PYROOT/python.exe" .venv
    fi
fi
uv pip install --python "$PY" -q -r desktop_ui/requirements-build.txt numpy ninja cmake
if [[ ! -f bin/silero_vad.onnx ]]; then
    mkdir -p bin
    curl -fsSL -o bin/silero_vad.onnx "$SILERO_URL"
fi
echo "$SILERO_SHA  bin/silero_vad.onnx" | sha256sum -c --quiet -

# ---- Phiên bản phải cao hơn bản đang có trên VPS ----
if ((upload)); then
    cur=$(curl -fsS "$SERVER/v1/updates/latest?platform=$platform" 2>/dev/null | "$PY" -c '
import sys, json, base64
try:
    p = json.load(sys.stdin)["payload"]
    print(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["version"])
except Exception:
    pass' || true)
    if [[ -n $cur ]] && ! "$PY" -c 'import sys;a,b=(tuple(map(int,x.split("."))) for x in sys.argv[1:]);sys.exit(a<=b)' "$version" "$cur"; then
        echo "VPS đang có bản $platform $cur. Hãy dùng phiên bản cao hơn (hoặc thêm --no-upload)." >&2
        exit 1
    fi
fi

# ---- Build ----
mkdir -p "$OUT"
build="$OUT/build-$os"
zip="$OUT/VietDub-$version-$platform.zip"
stage="$OUT/stage-$os"
rm -rf "$stage" "$zip"; mkdir -p "$stage"
if [[ $os == linux ]]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
    step "Build Linux $version"
    cmake -S desktop_ui -B "$build" -G Ninja -DCMAKE_PREFIX_PATH="$QT" \
        -DCMAKE_PROJECT_INCLUDE="$SRC/scripts/qt-preview-compat.cmake" \
        -DSTUDIO_PROTECTED=ON -DVIETDUB_VERSION="$version" -DCMAKE_BUILD_TYPE=Release
    cmake --build "$build" --target capcap_ui
    python desktop_ui/package_update.py "$build" "$zip"
    step "Đóng gói .deb"
    SKIP_PORTABLE_ZIP=1 bash desktop_ui/package_linux.sh "$zip" "$stage"
    bash desktop_ui/package_deb.sh "$stage/VietDub-$version-linux-x64" "$OUT"
    installer="$OUT/VietDub-$version-linux-x64.deb"
else
    # shellcheck disable=SC1091
    source .venv/Scripts/activate
    step "Build Windows $version"
    g++ --version | head -n 1
    cmake -S desktop_ui -B "$build" -G Ninja -DCMAKE_PREFIX_PATH="$(cygpath -m "$QT")" \
        -DSTUDIO_PROTECTED=ON -DVIETDUB_VERSION="$version" -DCMAKE_BUILD_TYPE=Release
    cmake --build "$build" --target capcap_ui
    python desktop_ui/package_update.py "$build" "$zip"
    step "Gom thư mục app"
    app="$stage/VietDub"
    mkdir -p "$app"
    python -m zipfile -e "$zip" "$app"
    "$QT/bin/windeployqt.exe" --release --compiler-runtime --no-translations \
        --qmldir desktop_ui/qml "$app/capcap_ui.exe"
    # App chạy .venv/Scripts/python.exe; Python tìm Lib/ từ thư mục cha nên bản sao trong Scripts vẫn chạy.
    cp -r "$PYROOT" "$app/.venv"
    rm -rf "$app/.venv/Lib/site-packages" "$app/.venv/Lib/test" "$app/.venv/Lib/idlelib"
    python desktop_ui/runtime_bundle.py "$app"
    mkdir -p "$app/.venv/Scripts"
    cp "$app"/.venv/python*.exe "$app"/.venv/python*.dll "$app"/.venv/vcruntime140*.dll "$app/.venv/Scripts/"
    mkdir -p "$app/bin/ffmpeg" "$app/models" "$app/temp" "$app/output" "$app/projects"
    cp bin/silero_vad.onnx "$app/bin/"
    cp -r assets "$app/"
    cp LICENSE THIRD_PARTY_LICENSES.md "$app/"
    "$app/.venv/Scripts/python.exe" -I -c "import pip, keyring, requests, psutil"
    step "Đóng gói .exe"
    curl -fsSL -o installer/vc_redist.x64.exe https://aka.ms/vs/17/release/vc_redist.x64.exe
    "$iscc" -Q "-DMyAppVersion=$version" "-DSourceDir=$(cygpath -w "$app")" \
        "-DOutputName=VietDub-$version-windows-x64-setup" "-O$(cygpath -w "$OUT")" installer/CapCap_Setup.iss
    git checkout -q -- installer/vc_redist.x64.exe 2>/dev/null || true
    installer="$OUT/VietDub-$version-windows-x64-setup.exe"
fi
rm -rf "$stage" "$zip"
[[ -f $installer ]]
step "Bộ cài: $installer ($(du -h "$installer" | cut -f1))"

# ---- GitHub Release ----
if ((release)); then
    step "Đưa lên GitHub Release $version"
    if gh release view "$version" >/dev/null 2>&1; then
        gh release upload "$version" "$installer" --clobber
    else
        notes="**Windows:** tải \`VietDub-$version-windows-x64-setup.exe\` rồi chạy để cài.

**Linux (Ubuntu/Debian):** tải \`VietDub-$version-linux-x64.deb\` rồi mở để cài."
        gh release create "$version" "$installer" --target "$(git rev-parse HEAD)" \
            --title "VietDub Studio $version" --notes "$notes"
    fi
    gh release view "$version" --json url -q .url
fi

# ---- VPS ----
if ((upload)); then
    step "Đẩy lên VPS"
    bash scripts/publish_update.sh "$installer"
fi
echo
echo "Xong $version ($platform)."
