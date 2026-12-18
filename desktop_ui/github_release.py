"""Check Studio ZIPs locally and optionally attach them to a GitHub draft."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import zipfile


def inspect(path):
    match = re.fullmatch(r"VietDub-(\d+\.\d+\.\d+)-(linux-x64|windows-x64)\.zip", path.name)
    if not match or path.stat().st_size > 256 * 1024**2:
        raise ValueError(f"Tên hoặc kích thước ZIP không hợp lệ: {path}")
    version, platform = match.groups()
    windows = platform == "windows-x64"
    required = {"capcap_ui.exe", "studio_edits.dll"} if windows else {"capcap_ui", "libstudio_edits.so"}
    catalogs = {"app/voice_download_catalog.json", "app/voice_preview_catalog.json",
                "app/voice_preview_catalog.release.json", "app/translation/prompts/translation_prompt_presets.json"}
    suffix = ".pyd" if windows else ".so"
    with zipfile.ZipFile(path) as bundle:
        names = bundle.namelist()
        if len(names) > 3000 or sum(item.file_size for item in bundle.infolist()) > 512 * 1024**2:
            raise ValueError("Gói vượt giới hạn của trình cập nhật.")
        if len(set(names)) != len(names) or not (required | catalogs).issubset(names) or bundle.testzip():
            raise ValueError("ZIP hỏng hoặc thiếu thành phần.")
        workers = [n for n in names if n.startswith("desktop_ui/worker.") and n.endswith(suffix)]
        if len(workers) != 1:
            raise ValueError("Thiếu worker native.")
        abi = workers[0].removeprefix("desktop_ui/worker")
        native = re.compile(r"app/(?:[a-zA-Z_]\w*/)*[a-zA-Z_]\w*" + re.escape(abi))
        for name in names:
            if name not in required | catalogs | set(workers) and not native.fullmatch(name):
                raise ValueError(f"Tệp ngoài danh sách phát hành: {name}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return version, platform, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="OWNER/REPO công khai dành cho bản phát hành")
    parser.add_argument("--draft", action="store_true", help="Tạo bản nháp và tải ZIP lên GitHub")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[\w-]+/[\w.-]+", args.repo):
        parser.error("Cần tên repo dạng OWNER/REPO")
    assets = [inspect(path) for path in args.files]
    version = assets[0][0]
    if any(v != version for v, _, _ in assets) or len({p for _, p, _ in assets}) != len(assets):
        parser.error("Mỗi nền tảng chỉ nhận một ZIP cùng phiên bản.")
    tag = "v" + version
    if args.draft:
        visibility = subprocess.check_output(["gh", "repo", "view", args.repo, "--json",
                                              "visibility", "--jq", ".visibility"], text=True).strip()
        if visibility != "PUBLIC":
            parser.error("Máy khách cần tải ZIP từ repo public mà không đăng nhập.")
        subprocess.run(["gh", "release", "create", tag, "--repo", args.repo, "--draft",
                        "--title", "VietDub Studio " + version, "--notes", "Bản cập nhật cho VietDub Studio.",
                        *[str(path.resolve()) for path in args.files]], check=True)
    else:
        print("Chỉ kiểm tra tại máy. Chưa tải tệp lên GitHub.")
    for path, (_, platform, digest) in zip(args.files, assets):
        print(platform, version, f"https://github.com/{args.repo}/releases/download/{tag}/{path.name}",
              digest, sep="\n")


if __name__ == "__main__":
    main()
