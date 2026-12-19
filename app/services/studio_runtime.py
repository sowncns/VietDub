"""Lazy, hash-verified dependency groups for the packaged desktop worker."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def groups(task, opts, gpu):
    needed = set()
    if task == "ocr" and opts.get("pipelineTranslate") and not opts.get("ai"):
        needed.add("translate")
    if task in ("ocr", "translate") and opts.get("pipelineVoice") and opts.get("pipelineTranslate"):
        needed.update(("voice", "audio"))
    if task in ("check_api","translate","context","summary","shorten","hooks","recap"):
        needed.add("translate")
    if task in ("review","identity","speakers","stt","hybrid","voice","revoice","clone"):
        needed.add("audio")
    if task in ("voice","revoice","clone","download_resource"):
        needed.add("downloads")
    if task in ("ocr", "hybrid", "region"):
        needed.add("ocr")
        if opts.get("ocrRuntime") == "openvino" or (
                opts.get("ocrRuntime", "auto") == "auto" and not gpu
                and "intel" in os.getenv("PROCESSOR_IDENTIFIER", "").lower()
                and int(os.getenv("STUDIO_OCR_ROOM_MB", "0")) >= 2048):
            needed.add("openvino")
    if task in ("stt", "hybrid", "speakers"):
        needed.add("speech" if opts.get("asr","sensevoice") == "sensevoice" else "whisper")
    if task in ("voice","clone","revoice"):
        needed.add("voice")
    if task in ("identity","speakers") or opts.get("diarize") and task in ("stt","hybrid"):
        needed.add("speech")
    if task in ("preview","export","frame","draft") and opts.get("enhance") in ("anime","general","temporal"):
        needed.add("enhance")
    if needed & {"ocr","whisper","voice","enhance"}:
        needed.add("gpu" if gpu else "cpu")
    return needed


def activate(root, needed, progress, gpu=False):
    manifest = root/"runtime-lock.json"
    if not manifest.is_file():
        return
    cache = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")
    cache = cache/"VietDub"/"runtime"/sys.implementation.cache_tag
    for group, lines in json.loads(manifest.read_text(encoding="utf8")).items():
        labels = set(group.split(","))
        if labels == ({"cpu"} if gpu else {"gpu"}):
            continue
        lock = "\n".join(lines)+"\n"
        target = cache/hashlib.sha256(lock.encode()).hexdigest()[:24]
        if not target.is_dir() and labels & needed:
            cache.mkdir(parents=True,exist_ok=True)
            progress("Đang tải thư viện lần đầu · "+", ".join(line.split("==")[0] for line in lines[:4]))
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                req = Path(tmp)/"requirements.txt"
                req.write_text(lock, encoding="utf8")
                stage = Path(tmp)/"site"
                process = subprocess.run([sys.executable,"-I","-m","pip","--isolated","--disable-pip-version-check",
                    "install","--no-input","--only-binary=:all:","--require-hashes","--no-deps",
                    "--no-compile","--target",str(stage),"-r",str(req)],cwd=tmp,stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                if process.returncode:
                    raise ValueError("Không tải được thư viện "+group+". Kiểm tra kết nối tới PyPI và dung lượng ổ đĩa, sau đó thử lại.")
                try:
                    stage.rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
        if target.is_dir() and str(target) not in sys.path:
            sys.path.insert(0,str(target))


def prepare(job, root, gpu, progress):
    if not (root/"runtime-lock.json").is_file():
        return
    task, opts = job["task"], job["options"]
    features = groups(task, opts, gpu)
    activate(root, features, progress, gpu)
    if not features:
        return
    from services.resource_download_service import ResourceDownloadService
    service = ResourceDownloadService(str(root))
    models = set()
    if task in ("ocr","hybrid"):
        from ocr_quality import OCR_PACKS
        selected = opts.get("ocrModel", "default")
        if selected in ("cascade", "default"):
            selected = "v6-tiny"
        models.add("ocr:" + selected if selected in OCR_PACKS else "ocr:engine")
    if task in ("stt","hybrid") and opts.get("asr","sensevoice")=="sensevoice":
        models.add("sensevoice:model")
    if task=="speakers" or task=="stt" and opts.get("diarize"):
        models.add("diarization:model")
    if task in ("voice","revoice"):
        ws = job.get("workspace", {})
        voices = {opts.get("name") or ws.get("voiceSettings",{}).get("name")}
        voices.update(p.get("voice") for p in ws.get("profiles",{}).values())
        piper = {v["id"] for v in service._read_catalog()["voices"] if v.get("provider")=="piper"}
        for name in filter(None, voices):
            if name in piper:
                models.add("voice:"+name)
            elif name.startswith(("vieneu:", "vieneu_clone:")):
                models.add("voice:vieneu")
    for rid in sorted(models):
        if not service.is_resource_installed(rid):
            progress("Đang tải tài nguyên lần đầu · "+rid)
            service.download_resource(rid, progress_cb=lambda pct,msg: progress(f"{rid} · {pct}% · {msg}"))


def ensure_ffmpeg(directory, report):
    """Fetch the exact Windows tools used by the previous full installer."""
    import requests
    import zipfile
    expected = {
        "ffmpeg.exe": "5af82a0d4fe2b9eae211b967332ea97edfc51c6b328ca35b827e73eac560dc0d",
        "ffprobe.exe": "192a1d6899059765ac8c39764fc3148d4e6049955956dc2029f81f4bd6a8972d",
    }
    def valid(file):
        if not file.is_file():
            return False
        with file.open("rb") as stream:
            return hashlib.file_digest(stream,"sha256").hexdigest()==expected[file.name]

    directory.mkdir(exist_ok=True,parents=True)
    if all(valid(directory/name) for name in expected):
        return
    url="https://github.com/GyanD/codexffmpeg/releases/download/8.0.1/ffmpeg-8.0.1-essentials_build.zip"
    with tempfile.TemporaryDirectory(dir=directory) as work:
        archive=Path(work)/"tools.zip"
        sha=hashlib.sha256()
        report(0,"Đang tải FFmpeg cho Windows…")
        with requests.get(url,stream=True,timeout=(10,90)) as reply, archive.open("wb") as out:
            reply.raise_for_status()
            for data in reply.iter_content(1024*512):
                if out.tell()+len(data)>106259850:
                    raise ValueError("Gói FFmpeg vượt dung lượng dự kiến.")
                out.write(data)
                sha.update(data)
                report(int(out.tell()*98/106259850),"Đang tải FFmpeg cho Windows…")
        if sha.hexdigest()!="e2aaeaa0fdbc397d4794828086424d4aaa2102cef1fb6874f6ffd29c0b88b673":
            raise ValueError("Gói FFmpeg không khớp SHA-256.")
        with zipfile.ZipFile(archive) as bundle:
            for name in expected:
                member=next(item for item in bundle.namelist() if item.endswith("/bin/"+name))
                with bundle.open(member) as source,(Path(work)/name).open("wb") as output:
                    shutil.copyfileobj(source,output)
                if not valid(Path(work)/name):
                    raise ValueError("Không xác minh được "+name)
        for name in expected:
            (Path(work)/name).replace(directory/name)
        report(100,"FFmpeg đã sẵn sàng")
