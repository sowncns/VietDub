"""RIFE 4.25 Lite interpolation on a fixed output clock."""
import hashlib
import math
import os
import tempfile
from pathlib import Path

import numpy as np

URL = ("https://huggingface.co/t9749/rife-4.25-lite-onnx/resolve/"
       "8d1488a82e19fd2f2ca5b3ee1d1bfacd6787b9df/rife_v425lite.onnx")
SHA256 = "702802d0862ab78f2d72133c6bc3768e7e89b81756f7cd51d1055a2fe3d06577"


def weights(root, progress):
    path = Path(root) / "models/interpolation/rife_v425lite.onnx"
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256:
        return path
    import requests
    progress("Đang tải RIFE 4.25 Lite · 22,7 MB")
    path.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(URL, timeout=(10, 90)) as response:
        response.raise_for_status()
        data = response.content
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Tệp RIFE không đúng SHA-256. Hãy tải lại.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return path


class Rife:
    def __init__(self, root, device, progress):
        import onnxruntime as ort
        providers = ["CPUExecutionProvider"]
        if device != "cpu" and "CUDAExecutionProvider" in ort.get_available_providers():
            providers.insert(0, ("CUDAExecutionProvider", {"cudnn_conv_algo_search": "HEURISTIC"}))
        config = ort.SessionOptions()
        config.log_severity_level = 3
        self.session = ort.InferenceSession(str(weights(root, progress)), config, providers=providers)
        active = self.session.get_providers()[0]
        if device == "gpu" and active != "CUDAExecutionProvider":
            raise ValueError("RIFE không khởi tạo được CUDA. Kiểm tra thư viện NVIDIA.")
        progress(f"Nội suy AI · RIFE 4.25 Lite · {active}")

    def between(self, a, b, times):
        if not times:
            return
        # Avoid blending across hard scene changes or processing static frames.
        diff = np.abs(a[::8, ::8].astype(np.int16) - b[::8, ::8]).mean()
        if diff > 65 or np.array_equal(a, b):
            for _ in times:
                yield a
            return
        h, w = a.shape[:2]
        def tensor(image):
            padded = np.pad(image, ((0, -h % 64), (0, -w % 64), (0, 0)), mode="edge")
            return np.ascontiguousarray(padded.transpose(2, 0, 1)[None], dtype=np.float32) / 255
        feed = {"img0": tensor(a), "img1": tensor(b)}
        for t in times:
            feed["timestep"] = np.full((1, 1, 1, 1), t, dtype=np.float32)
            frame = self.session.run(["frame"], feed)[0][0, :, :h, :w]
            yield np.ascontiguousarray(np.clip(frame.transpose(1, 2, 0) * 255 + .5, 0, 255).astype(np.uint8))


def interpolate(frames, model, fps, start, end, source_rate=None):
    """Sample one clip on the project clock, holding its last frame up to the cut."""
    tick = math.ceil(start * fps - 1e-7)
    stop = math.ceil(end * fps - 1e-7)
    previous = None
    for stamp, image in frames:
        if previous is not None and stamp > left:
            limit = min(stop, math.ceil(stamp * fps - 1e-7))
            if tick < limit and tick / fps <= left + 1e-7:
                yield tick / fps, previous
                tick += 1
            times = [(i / fps - left) / (stamp - left) for i in range(tick, limit)]
            for middle in model.between(previous, image, times):
                yield tick / fps, middle
                tick += 1
        previous, left = image, stamp
    # Never extend an incomplete decode to an unknown or stale clip duration.
    if previous is not None:
        period = 1 / float(source_rate or 25)
        stop = min(stop, math.ceil((left + period) * fps - 1e-7))
    while previous is not None and tick < stop:
        yield tick / fps, previous
        tick += 1
