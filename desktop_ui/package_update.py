"""Package only native Release builds and the public catalog data."""
import hashlib
from pathlib import Path
import subprocess
import sys
import sysconfig
from xml.etree import ElementTree
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def package(build, output):
    cache = (build/"CMakeCache.txt").read_text(encoding="utf8")
    if "STUDIO_PROTECTED:BOOL=ON" not in cache or "CMAKE_BUILD_TYPE:STRING=Release" not in cache:
        raise ValueError("Build with STUDIO_PROTECTED=ON and CMAKE_BUILD_TYPE=Release")
    qrc = build/".qt/rcc/capcap_ui_raw_qml_0.qrc"
    entries = [f for f in ElementTree.parse(qrc).iter("file") if f.text.endswith(".qml")]
    if not entries or any(f.get("empty") != "true" for f in entries):
        raise ValueError("QML source is still embedded")
    subprocess.run([sys.executable, str(ROOT/"desktop_ui/build_accel.py"), str(build/"native/app")], check=True)
    subprocess.run([sys.executable, str(ROOT/"desktop_ui/compile_worker.py"), str(build)], check=True)
    binaries = ("capcap_ui.exe", "studio_edits.dll") if sys.platform == "win32" else ("capcap_ui", "libstudio_edits.so")
    files = {name: build/name for name in binaries}
    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    files["app/capcap_rust_accel"+suffix] = build/"native/app"/("capcap_rust_accel"+suffix)
    modules = [ROOT/"desktop_ui/worker.py", *sorted((ROOT/"app").rglob("*.py")),
               ROOT/"app/translation/_studio_prompts.py"]
    for module in modules:
        name = module.relative_to(ROOT).with_suffix(suffix).as_posix()
        files[name] = build/"native"/name
    for name in ("voice_download_catalog.json", "voice_preview_catalog.json",
                 "voice_preview_catalog.release.json", "translation/prompts/translation_prompt_presets.json"):
        files["app/"+name] = ROOT/"app"/name
    for path in files.values():
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Missing or invalid build artifact: {path}")
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as bundle:
        for name, path in files.items():
            bundle.write(path, name)
    with output.open("rb") as stream:
        print("SHA-256", hashlib.file_digest(stream, "sha256").hexdigest())


if __name__ == "__main__":
    package(*map(Path, sys.argv[1:]))
