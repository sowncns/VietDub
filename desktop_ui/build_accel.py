"""Build the Studio PyO3 module for the interpreter running this script."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]


def build(directory):
    result = subprocess.run(
        ["cargo", "build", "--locked", "--release", "--message-format=json-render-diagnostics"],
        cwd=ROOT / "rust_accel", env=dict(os.environ, PYO3_PYTHON=sys.executable),
        check=True, stdout=subprocess.PIPE, text=True,
    )
    artifacts = [Path(file) for row in map(json.loads, result.stdout.splitlines())
                 if row["reason"] == "compiler-artifact" and row["target"]["name"] == "capcap_rust_accel"
                 for file in row["filenames"] if file.endswith((".dll", ".so", ".dylib"))]
    source, = artifacts
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / ("capcap_rust_accel" + sysconfig.get_config_var("EXT_SUFFIX"))
    shutil.copyfile(source, target)
    subprocess.run([sys.executable, "-c", "from capcap_rust_accel import SubtitleIndex; "
                    "assert SubtitleIndex([(0,1)]).best_turns([(0,1)]) == [0]"],
                   cwd=directory, check=True)
    return target


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "app"))
