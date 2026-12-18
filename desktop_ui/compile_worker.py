"""Build Studio extensions in a private build tree using the runtime Python ABI."""
import io
import os
from pathlib import Path
import sys
import zipfile

from Cython.Build import cythonize
from Cython.Compiler import Options
from setuptools import Extension, setup

ROOT = Path(__file__).resolve().parents[1]


def write_changed(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)


def main():
    build = Path(sys.argv[1]).resolve()
    src = build/"native-src"
    src.mkdir(parents=True, exist_ok=True)
    os.chdir(src)
    inputs = [ROOT/"desktop_ui/worker.py", *sorted((ROOT/"app").rglob("*.py"))]
    sources = []
    for source in inputs:
        rel = source.relative_to(ROOT)
        write_changed(rel, source.read_bytes())
        sources.append(rel)
    prompts = ROOT/"app/translation/prompts"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(prompts.rglob("*")):
            if path.suffix in (".md", ".json") and path.name != "README.md":
                archive.write(path, path.relative_to(prompts).as_posix())
    embedded = Path("app/translation/_studio_prompts.py")
    write_changed(embedded, (f"import io, zipfile\nfrom functools import lru_cache\n"
        f"@lru_cache(maxsize=1)\ndef directory():\n    return zipfile.Path(zipfile.ZipFile(io.BytesIO({buffer.getvalue()!r})))\n").encode())
    sources.append(embedded)
    Options.docstrings = False
    jobs = os.environ.get("STUDIO_BUILD_JOBS", "4")
    flags = [] if os.name == "nt" else ["-O1", "-g0", "-fvisibility=hidden"]
    extensions = []
    for source in sources:
        name = ".".join(source.with_suffix("").parts)
        extensions.append(Extension(name, [str(source)], extra_compile_args=flags,
                                    extra_link_args=[] if os.name == "nt" else ["-s"]))
    setup(name="studio-worker", packages=[], script_args=["build_ext", "-j", jobs,
          "--build-lib", str(build/"native"), "--build-temp", str(build/"objects")],
          ext_modules=cythonize(extensions, nthreads=int(jobs), compiler_directives={
              "language_level": 3, "annotation_typing": False, "binding": True,
              "embedsignature": False, "emit_code_comments": False}))


if __name__ == "__main__":
    main()
