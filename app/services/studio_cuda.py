"""Optional CUDA 12 dependencies for Linux x64 Studio. No pip on client machines."""

import hashlib
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

# Pinned NVIDIA PyPI wheels. Keep the runtime aligned with onnxruntime-gpu 1.24.
WHEELS = (
    (
        "nvjitlink",
        "https://files.pythonhosted.org/packages/f6/74/86a07f1d0f42998ca31312f998bd3b9a7eff7f52378f4f270c8679c77fb9/nvidia_nvjitlink_cu12-12.8.93-py3-none-manylinux2010_x86_64.manylinux_2_12_x86_64.whl",
        "81ff63371a7ebd6e6451970684f916be2eab07321b73c9d244dc2b4da7f73b88",
        39254836,
    ),
    (
        "cuda_runtime",
        "https://files.pythonhosted.org/packages/0d/9b/a997b638fcd068ad6e4d53b8551a7d30fe8b404d6f1804abf1df69838932/nvidia_cuda_runtime_cu12-12.8.90-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        "adade8dcbd0edf427b7204d480d6066d33902cab2a4707dcfc48a2d0fd44ab90",
        954765,
    ),
    (
        "cublas",
        "https://files.pythonhosted.org/packages/dc/61/e24b560ab2e2eaeb3c839129175fb330dfcfc29e5203196e5541a4c44682/nvidia_cublas_cu12-12.8.4.1-py3-none-manylinux_2_27_x86_64.whl",
        "8ac4e771d5a348c551b2a426eda6193c19aa630236b418086020df5ba9667142",
        594346921,
    ),
    (
        "cufft",
        "https://files.pythonhosted.org/packages/1f/13/ee4e00f30e676b66ae65b4f08cb5bcbb8392c03f54f2d5413ea99a5d1c80/nvidia_cufft_cu12-11.3.3.83-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        "4d2dd21ec0b88cf61b62e6b43564355e5222e4a3fb394cac0db101f2dd0d4f74",
        193118695,
    ),
    (
        "curand",
        "https://files.pythonhosted.org/packages/fb/aa/6584b56dc84ebe9cf93226a5cde4d99080c8e90ab40f0c27bda7a0f29aa1/nvidia_curand_cu12-10.3.9.90-py3-none-manylinux_2_27_x86_64.whl",
        "b32331d4f4df5d6eefa0554c565b626c7216f87a06a4f56fab27c3b68a830ec9",
        63619976,
    ),
    (
        "cuda_nvrtc",
        "https://files.pythonhosted.org/packages/05/6b/32f747947df2da6994e999492ab306a903659555dddc0fbdeb9d71f75e52/nvidia_cuda_nvrtc_cu12-12.8.93-py3-none-manylinux2010_x86_64.manylinux_2_12_x86_64.whl",
        "a7756528852ef889772a84c6cd89d41dfa74667e24cca16bb31f8f061e3e9994",
        88040029,
    ),
    (
        "cudnn",
        "https://files.pythonhosted.org/packages/ba/51/e123d997aa098c61d029f76663dedbfb9bc8dcf8c60cbd6adbe42f76d049/nvidia_cudnn_cu12-9.10.2.21-py3-none-manylinux_2_27_x86_64.whl",
        "949452be657fa16687d0930933f032835951ef0892b37d2d53824d1a84dc97a8",
        706758467,
    ),
)
SIZE = sum(item[3] for item in WHEELS)
PACK_ID = "cuda:studio-linux"
DIRECTORY = "studio-cuda-12.8"


def resource(root):
    path = root / "bin" / DIRECTORY
    ready = (path / "complete").is_file()
    return dict(
        id=PACK_ID,
        group="gpu",
        kind="cuda",
        name="NVIDIA CUDA 12.8 + cuDNN · Linux",
        description=f"Tùy chọn cho GPU NVIDIA · {SIZE / 10**9:.2f} GB tải về · cần 6 GB trống. CPU không cần tải.",
        status="installed" if ready else "missing",
        statusLabel="Đã tải" if ready else "Chưa tải",
        installed=ready,
        available=True,
        downloadable=not ready,
        targetDir=str(path),
        reason="",
        url="",
    )


def _extract(wheel, stage, name):
    with zipfile.ZipFile(wheel) as archive:
        libraries = 0
        for member in archive.infolist():
            path = Path(member.filename)
            if path.parent.as_posix() == f"nvidia/{name}/lib" and ".so" in path.name:
                target = stage / path.name
                libraries += 1
            elif path.name.upper().startswith("LICENSE"):
                target = stage / (name + "-" + path.name)
            else:
                continue
            with archive.open(member) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        if not libraries:
            raise ValueError("Không tìm thấy thư viện GPU: " + name)


def install(root, report):
    import requests

    if sys.platform != "linux":
        raise ValueError("Gói chỉ dành cho Linux.")
    folder = root / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / DIRECTORY
    if (path / "complete").exists():
        return
    if shutil.disk_usage(folder).free < 6 * 10**9:
        raise ValueError("Cần 6 GB trống để cài CUDA.")
    done = 0
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / "runtime"
        stage.mkdir()
        for name, url, sha, size in WHEELS:
            wheel = Path(tmp) / "package.whl"
            digest = hashlib.sha256()
            with (
                requests.get(url, stream=True, timeout=(15, 90)) as response,
                wheel.open("wb") as out,
            ):
                response.raise_for_status()
                for block in response.iter_content(2**20):
                    if out.tell() + len(block) > size:
                        raise ValueError("Sai kích thước thư viện " + name)
                    digest.update(block)
                    out.write(block)
                    report(
                        min(99, (done + out.tell()) * 100 // SIZE), "NVIDIA · " + name
                    )
            if wheel.stat().st_size != size or digest.hexdigest() != sha:
                raise ValueError("Sai SHA-256 của thư viện " + name)
            _extract(wheel, stage, name)
            wheel.unlink()
            done += size
        (stage / "complete").write_text("12.8")
        stage.rename(path)
