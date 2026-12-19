"""Build a minimal offline core and platform-specific, hash-locked AI downloads."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

GROUPS = {
    "core": "pip requests python-dotenv pydub python-mpv cryptography>=43 keyring>=25 packaging>=24 psutil>=5.9",
    "translate": "openai",
    "downloads": "huggingface_hub",
    "audio": "numpy soundfile",
    "ocr": "rapidocr>=3.10.0 opencv-python-headless av",
    "openvino": "openvino>=2026.0",
    "speech": "sherpa-onnx scipy av",
    "whisper": "sherpa-onnx scipy faster-whisper ctranslate2>=4.6.3,<5",
    "voice": "av edge-tts vietnormalizer sea-g2p==0.11.0 piper-tts librosa scipy",
    "enhance": "av onnx>=1.17,<2 opencv-python-headless",
    "cpu": "onnxruntime==1.24.4",
    "gpu": "onnxruntime-gpu==1.24.4",
}


def resolve(tmp, specs, constraints=None):
    req = tmp/"deps.in"
    req.write_text("\n".join(specs.split()))
    lock = tmp/"pylock.toml"
    args = ["uv","pip","compile","--python",sys.executable,"--only-binary",":all:",
            "--format","pylock.toml","-o",str(lock),str(req)]
    if constraints:
        args += ["-c",str(constraints)]
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
    return {p["name"]:p for p in tomllib.loads(lock.read_text())["packages"]}


def build(site, out):
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        packages = resolve(tmp, " ".join(GROUPS.values()))
        pins = tmp/"pins.txt"
        pins.write_text("".join(f"{n}=={p['version']}\n" for n,p in packages.items()))
        groups = {k:set(resolve(tmp,v,pins)) for k,v in GROUPS.items()}
        buckets = {}
        for name,pkg in packages.items():
            users = [g for g,names in groups.items() if name in names]
            if "core" in users:
                users = ["core"]
            elif name == "onnxruntime":
                users = ["cpu"]
            elif name == "opencv-python" and "opencv-python-headless" in packages:
                continue
            hashes = ["--hash=sha256:"+w["hashes"]["sha256"] for w in pkg["wheels"]]
            if not hashes or not users:
                raise ValueError(name)
            buckets.setdefault(",".join(users),[]).append(" ".join([name+"=="+pkg["version"],*hashes]))
        pins.write_text("\n".join(buckets.pop("core"))+"\n")
        subprocess.run(["uv","pip","install","--python",sys.executable,"--target",str(site),
                        "--only-binary",":all:","--no-deps","--require-hashes","-r",str(pins)],check=True)
        out.write_text(json.dumps(buckets,sort_keys=True),encoding="utf8")


def qt_linux(qt, target, app):
    plugins = ("platforms","platformthemes","platforminputcontexts","imageformats","iconengines",
               "networkinformation","tls","multimedia","egldeviceintegrations","xcbglintegrations",
               "wayland-decoration-client","wayland-graphics-integration-client","wayland-shell-integration")
    for path in ["qml/"+x for x in ("Qt","QtCore","QtQml","QtQuick","QtMultimedia")] + ["plugins/"+x for x in plugins]:
        if (qt/path).is_dir():
            shutil.copytree(qt/path,target/path,ignore=shutil.ignore_patterns("*.debug","*.qmltypes"))
    lib = target/"lib"
    lib.mkdir(parents=True)
    pending = [app,*target.rglob("*.so")]
    while pending:
        data=subprocess.check_output(["readelf","-d",str(pending.pop())],text=True,env=dict(os.environ,LC_ALL="C"))
        for name in re.findall(r"NEEDED.*?\[(.*?)\]",data):
            if (qt/"lib"/name).is_file() and not (lib/name).exists():
                shutil.copy2(qt/"lib"/name,lib/name)
                pending.append(lib/name)


if __name__=="__main__":
    dest=Path(sys.argv[1])
    if os.name=="nt":
        site=dest/".venv/Lib/site-packages"
    else:
        site=dest/f".venv/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
        qt_linux(Path(sys.argv[2]),dest/"qt",dest/"capcap_ui")
    build(site,dest/"runtime-lock.json")
