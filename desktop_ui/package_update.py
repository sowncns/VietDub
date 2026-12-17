"""Create a Studio update ZIP from a native build on the target platform."""
import hashlib
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
build, output = map(Path,sys.argv[1:])
files = ["capcap_ui.exe","studio_edits.dll"] if sys.platform=="win32" else ["capcap_ui","libstudio_edits.so"]
with zipfile.ZipFile(output,"x",zipfile.ZIP_DEFLATED) as bundle:
    for name in files:
        bundle.write(build/name,name)
    bundle.write(root/"desktop_ui/worker.py","desktop_ui/worker.py")
    for path in sorted((root/"app").rglob("*")):
        if path.is_file() and path.suffix in {".py",".json",".md"}:
            bundle.write(path,path.relative_to(root).as_posix())
print("SHA-256",hashlib.sha256(output.read_bytes()).hexdigest())
