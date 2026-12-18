"""Stage a signed VietDub desktop release in a new, private directory."""
from contextlib import contextmanager
from urllib.parse import urlsplit
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import sysconfig
import tempfile
import zipfile

import requests

from .studio_license import release

LIMIT = 256 * 1024 * 1024


def unpack(archive, dest):
    binary, library = ("capcap_ui.exe", "studio_edits.dll") if sys.platform == "win32" else ("capcap_ui", "libstudio_edits.so")
    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    required = {binary, library, "app/translation/prompts/translation_prompt_presets.json",
                "app/voice_download_catalog.json", "app/voice_preview_catalog.json",
                "app/voice_preview_catalog.release.json"}
    required.update(module + suffix for module in (
        "desktop_ui/worker", "app/services/studio_license", "app/services/studio_update",
        "app/runtime_paths", "app/translation/_studio_prompts"))
    native = re.compile(r"app/(?:[A-Za-z_]\w*/)*[A-Za-z_]\w*" + re.escape(suffix))
    seen = set()
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if len(entries) > 3000 or sum(e.file_size for e in entries) > 512 * 1024**2:
            raise ValueError("Gói cập nhật quá lớn.")
        for entry in entries:
            name = entry.filename
            if (name not in required and not native.fullmatch(name)
                    or stat.S_ISLNK(entry.external_attr >> 16) or name.casefold() in seen):
                raise ValueError("Cấu trúc ZIP không hợp lệ.")
            seen.add(name.casefold())
            target = dest/name
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(entry) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
        if not {name.casefold() for name in required} <= seen:
            raise ValueError("Thiếu thành phần trong gói VietDub.")
    (dest/binary).chmod(0o700)


@contextmanager
def download(url):
    """Allow a single CDN hop only for a signed GitHub release asset URL."""
    source = urlsplit(url)
    if source.scheme != "https" or not source.hostname or source.username is not None:
        raise ValueError("Cần liên kết HTTPS hợp lệ.")
    options = dict(stream=True, timeout=(8, 30), allow_redirects=False)
    if source.netloc != "github.com":
        with requests.get(url, **options) as reply:
            yield reply
        return
    if not re.fullmatch(r"/[\w.-]+/[\w.-]+/releases/download/[^/]+/[^/]+\.zip", source.path):
        raise ValueError("Cần liên kết tệp ZIP trong GitHub Releases.")
    with requests.Session() as client:
        # Public assets must also work without the user's GitHub credentials.
        client.trust_env = False
        with client.get(url, **options) as first:
            if first.status_code not in (301, 302, 303, 307, 308):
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


def stage(opts, progress):
    info = release(opts["version"])
    if not info or info["sha256"] != opts["sha256"] or info["version"] != opts["nextVersion"]:
        raise ValueError("Bản phát hành đã thay đổi. Hãy kiểm tra lại.")
    root = Path(opts["updates"])
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = Path(tempfile.mkdtemp(prefix="build-", dir=root))
    try:
        archive = dest/"download.zip"
        digest = hashlib.sha256()
        with download(info["url"]) as reply:
            if reply.status_code != 200:
                raise ValueError(f"Không tải được ZIP (HTTP {reply.status_code}). Kiểm tra quyền tải công khai.")
            size = int(reply.headers.get("Content-Length",0))
            if size > LIMIT:
                raise ValueError("Gói tải vượt giới hạn 256 MB.")
            total = 0
            with archive.open("xb") as out:
                for chunk in reply.iter_content(512*1024):
                    total += len(chunk)
                    if total > LIMIT:
                        raise ValueError("Gói tải vượt giới hạn 256 MB.")
                    digest.update(chunk)
                    out.write(chunk)
                    progress(f"Đang tải · {total/1048576:.1f} MB" + (f" · {100*total//size}%" if size else ""))
        if digest.hexdigest() != info["sha256"]:
            raise ValueError("SHA-256 không khớp. Đã hủy cài đặt.")
        progress("Đã xác minh · Đang giải nén…")
        unpack(archive, dest)
        archive.unlink()
        return {"build":dest.name, "version":info["version"], "message":"Đang mở phiên bản mới…"}
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def install(opts, progress):
    import json
    import subprocess
    import time

    root = Path(opts["updates"])
    result = stage(opts,progress)
    dest = root/result["build"]
    exe = dest/("capcap_ui.exe" if sys.platform == "win32" else "capcap_ui")
    env = dict(os.environ,VIETDUB_WORKSPACE=opts["workspace"],VIETDUB_EXPECTED=result["version"])
    progress(result["message"])
    child = None
    try:
        flags = {"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS} if os.name == "nt" else {"start_new_session":True}
        child = subprocess.Popen([str(exe)],cwd=dest,env=env,stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,**flags)
        deadline = time.monotonic()+25
        while time.monotonic()<deadline:
            if child.poll() is not None:
                break
            ready = dest/".ready"
            if ready.exists() and ready.read_text() == result["version"]:
                ready.unlink()
                pending = dest/".current"
                pending.write_text(json.dumps(result),encoding="utf8")
                pending.replace(root/"current.json")
                return {"installed":True,"message":"Đã cài VietDub Studio "+result["version"]}
            time.sleep(.15)
        raise ValueError("Bản mới không khởi động được. Đã giữ nguyên bản hiện tại.")
    except Exception:
        if child is not None and child.poll() is None:
            child.kill()
            child.wait()
        shutil.rmtree(dest,ignore_errors=True)
        raise
