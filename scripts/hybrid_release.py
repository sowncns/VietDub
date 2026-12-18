"""Start the other platform on Actions and attach a locally built installer."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def read(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, encoding="utf-8").strip()


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["start", "attach"])
    parser.add_argument("version")
    parser.add_argument("installer", type=Path, nargs="?")
    args = parser.parse_args()
    version = args.version
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        parser.error("Ví dụ 1.0.2")
    if sys.platform not in ("linux", "win32"):
        parser.error("Chỉ hỗ trợ Linux và Windows.")
    linux = sys.platform == "linux"
    head = read("git", "rev-parse", "HEAD")
    if read("git", "status", "--porcelain", "--untracked-files=no"):
        parser.error("Còn thay đổi chưa commit.")
    if args.step == "start":
        if args.installer or read("git", "ls-remote", "origin", "refs/heads/main").split()[0] != head:
            parser.error("Dùng start VERSION trên đúng commit main đã push.")
        cloud = "windows" if linux else "linux"
        run("gh", "workflow", "run", "release.yml", "--ref", "main",
            "-f", "version="+version, "-f", "cloud_build="+cloud)
        print(f"GitHub đang build {cloud}. Build bộ cài trên máy từ {head}.")
        return

    deb = f"VietDub-{version}-linux-x64.deb"
    exe = f"VietDub-{version}-windows-x64-setup.exe"
    local, other = (deb, exe) if linux else (exe, deb)
    path = (args.installer or ROOT/"buildapp"/local).resolve()
    if path.name != local or not path.is_file() or not 0 < path.stat().st_size < 2**31:
        parser.error(f"Cần bộ cài {local} dưới 2 GiB.")
    with path.open("rb") as stream:
        magic = b"!<arch>\n" if linux else b"MZ"
        if stream.read(len(magic)) != magic:
            parser.error("Sai định dạng bộ cài.")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    release = json.loads(read("gh", "release", "view", version, "--json",
                              "isDraft,targetCommitish,assets,body"))
    if not release["isDraft"] or release["targetCommitish"] != head:
        parser.error("Bản nháp phải cùng commit với máy đang build.")
    assets = {item["name"] for item in release["assets"]}
    if assets != {other}:
        parser.error(f"Bản nháp cần có duy nhất {other}. Không ghi đè file.")
    run("gh", "release", "upload", version, str(path))
    notes = release["body"].rstrip() + f"\n| {local} | {digest} |\n"
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder)/"notes.md"
        file.write_text(notes, encoding="utf-8")
        run("gh", "release", "edit", version, "--notes-file", str(file))
    print("Đã ghép hai bộ cài vào bản nháp. Kiểm tra trước khi phát hành.")


if __name__ == "__main__":
    main()
