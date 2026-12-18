"""Download a signed VietDub installer, verify it and request an OS upgrade."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import requests

from .studio_license import release

LIMIT = 2 * 1024**3
WINDOWS = sys.platform == "win32"
GITHUB = re.compile(r"/([\w.-]+/[\w.-]+)/releases/download/([\w.-]+)/([\w.-]+\.(?:exe|deb))")


@contextmanager
def download(url):
    source = urlsplit(url)
    if source.scheme != "https" or not source.hostname or source.username is not None:
        raise ValueError("Cần liên kết HTTPS hợp lệ.")
    options = dict(stream=True, timeout=(10, 90), allow_redirects=False)
    with requests.Session() as client:
        client.trust_env = False
        with client.get(url, **options) as first:
            if source.netloc != "github.com" or first.status_code not in (301, 302, 303, 307, 308):
                yield first
                return
            location = first.headers.get("Location", "")
            target = urlsplit(location)
            if target.scheme != "https" or target.netloc not in (
                "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                "github-releases.githubusercontent.com"
            ):
                raise ValueError("GitHub chuyển hướng đến địa chỉ không được hỗ trợ.")
        with client.get(location, **options) as reply:
            yield reply


def save_stream(chunks, path, size, progress):
    if size > LIMIT:
        raise ValueError("Bộ cài vượt giới hạn 2 GiB.")
    digest = hashlib.sha256()
    total = 0
    with path.open("xb") as output:
        for chunk in chunks:
            total += len(chunk)
            if total > LIMIT:
                raise ValueError("Bộ cài vượt giới hạn 2 GiB.")
            digest.update(chunk)
            output.write(chunk)
            progress(f"Đang tải · {total/1048576:.1f} MB" + (f" · {100*total//size}%" if size else ""))
    if size and total != size:
        raise ValueError("Tải bộ cài chưa hoàn tất.")
    return digest.hexdigest()


def private_asset(match, path, progress):
    gh = shutil.which("gh")
    error = "Repo riêng tư. Hãy đăng nhập GitHub CLI bằng tài khoản có quyền tải VietDub."
    if not gh:
        raise ValueError(error)
    repo, tag, name = match.groups()
    progress("Đang tải bằng GitHub CLI…")
    command = [gh, "release", "download", tag, "--repo", repo, "--pattern", name, "--output", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL, env=dict(os.environ, GH_PROMPT_DISABLED="1")) as proc:
        try:
            digest = save_stream(iter(lambda: proc.stdout.read(524288), b""), path, 0, progress)
        except BaseException:
            proc.kill()
            raise
        if proc.wait():
            raise ValueError(error)
        return digest


def stage(opts, progress):
    info = release(opts["version"])
    if not info or info["sha256"] != opts["sha256"] or info["version"] != opts["nextVersion"]:
        raise ValueError("Bản phát hành đã thay đổi. Hãy kiểm tra lại.")
    url = urlsplit(info["url"])
    extension = ".exe" if WINDOWS else ".deb"
    if not url.path.lower().endswith(extension):
        raise ValueError("Sai loại bộ cài. Cần tệp " + extension)
    asset = GITHUB.fullmatch(url.path) if url.netloc == "github.com" else None
    if url.netloc == "github.com" and (not asset or asset[2] not in (info["version"], "v"+info["version"])):
        raise ValueError("Liên kết GitHub Releases không khớp phiên bản.")
    root = Path(opts["updates"])
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = Path(tempfile.mkdtemp(prefix="installer-", dir=root))
    path = dest/("VietDub"+extension)
    try:
        with download(info["url"]) as reply:
            if reply.status_code == 200:
                digest = save_stream(reply.iter_content(524288), path, int(reply.headers.get("Content-Length", 0)), progress)
            elif asset and reply.status_code in (403, 404):
                digest = private_asset(asset, path, progress)
            else:
                raise ValueError(f"Không tải được bộ cài (HTTP {reply.status_code}).")
        if digest != info["sha256"]:
            raise ValueError("SHA-256 không khớp. Đã hủy cài đặt.")
        with path.open("rb") as stream:
            if not stream.read(8).startswith(b"MZ" if WINDOWS else b"!<arch>\n"):
                raise ValueError("Định dạng bộ cài không hợp lệ.")
        return path
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


# Inno Setup refuses to run while capcap_ui.exe is open. Wait outside the
# installation directory and relaunch as the original desktop user.
WINDOWS_INSTALL = r"""
$ErrorActionPreference = 'Stop'
try {
    $app = Get-Process -Id ([int]$env:VD_PID) -ErrorAction SilentlyContinue
    if ($app -and !$app.WaitForExit(60000)) { throw 'App still running' }
    if ((Get-FileHash -LiteralPath $env:VD_SETUP -Algorithm SHA256).Hash -ne $env:VD_HASH) { throw 'SHA-256' }
    $setup = Start-Process -FilePath $env:VD_SETUP -ArgumentList '/SILENT','/NORESTART' -Verb RunAs -Wait -PassThru
    if ($setup.ExitCode -ne 0) { throw 'Setup failed' }
} catch {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show('VietDub update cancelled or failed.')
} finally {
    Remove-Item -LiteralPath $env:VD_SETUP -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $env:VD_APP) { Start-Process -FilePath $env:VD_APP }
}
"""


def install(opts, progress):
    path = stage(opts, progress)
    cleanup = True
    try:
        progress("Đã xác minh bộ cài. Hãy xác nhận quyền cài đặt trên máy.")
        env = os.environ.copy()
        for key in ("VIETDUB_WORKSPACE", "LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            env.pop(key, None)
        if WINDOWS:
            shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
            env.update(VD_PID=str(os.getppid()), VD_SETUP=str(path), VD_HASH=opts["sha256"],
                       VD_APP=str(Path(opts["workspace"])/"capcap_ui.exe"))
            subprocess.Popen([str(shell), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_INSTALL],
                             cwd=path.parent, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            cleanup = False
            return {"installerStarted": True}
        if not Path("/usr/bin/pkexec").is_file():
            raise ValueError("Thiếu pkexec. Hãy cài pkexec để cập nhật tự động.")
        for field, expected in (("Package","vietdub"), ("Architecture","amd64"), ("Version",opts["nextVersion"])):
            check = subprocess.run(["/usr/bin/dpkg-deb","-f",str(path),field], capture_output=True, text=True, env=env)
            if check.returncode or check.stdout.strip() != expected:
                raise ValueError("Gói DEB không khớp VietDub, kiến trúc hoặc phiên bản.")
        result = subprocess.run(["/usr/bin/pkexec","/usr/bin/apt-get","install","--no-remove","-y",str(path)],
                                cwd="/", env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        if result.returncode:
            raise ValueError("Đã hủy hoặc không cài được DEB. Kiểm tra quyền và trình quản lý gói.")
        try:
            subprocess.Popen(["/usr/bin/vietdub"], cwd="/", env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return {"message":"Đã cập nhật. Hãy đóng và mở lại VietDub."}
        return {"installed":True}
    finally:
        if cleanup:
            shutil.rmtree(path.parent, ignore_errors=True)
