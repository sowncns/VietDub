"""Local Real-ESRGAN SRVGG restoration. Only pinned weight archives are accepted."""

import hashlib
import io
import os
import pickletools
import tempfile
import time
import zipfile
from pathlib import Path

MODELS = {
    "anime": (
        "realesr-animevideov3",
        "AI Anime",
        "b8a8376811077954d82ca3fcf476f1ac3da3e8a68a4f4d71363008000a18b75d",
    ),
    "general": (
        "realesr-general-x4v3",
        "AI người thật",
        "8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292",
    ),
}
BASE = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/"


def path_for(root, key):
    return Path(root) / "models" / "upscale" / (MODELS[key][0] + ".pth")


def verified(root, key):
    path = path_for(root, key)
    if not path.is_file() or path.stat().st_size > 8 << 20:
        return None
    data = path.read_bytes()
    return data if hashlib.sha256(data).hexdigest() == MODELS[key][2] else None


def resources(root):
    for key, (name, title, _) in MODELS.items():
        installed = bool(verified(root, key))
        yield dict(
            id="upscale:" + key,
            name=title + " · Real-ESRGAN ×4",
            group="upscale",
            kind="upscale",
            installed=installed,
            available=True,
            downloadable=True,
            description="Trọng số chính thức từ xinntao/Real-ESRGAN · Kiểm tra SHA-256",
            targetDir=str(path_for(root, key).parent),
            reason="",
            url=BASE + name + ".pth",
            status="installed" if installed else "missing",
            statusLabel="Đã tải" if installed else "Chưa tải",
        )


def download(root, key, report):
    import requests

    path = path_for(root, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        pending = Path(out.name)
    try:
        with (
            requests.get(BASE + path.name, stream=True, timeout=(10, 45)) as response,
            pending.open("wb") as out,
        ):
            response.raise_for_status()
            size = int(response.headers.get("Content-Length", 0))
            digest = hashlib.sha256()
            for block in response.iter_content(131072):
                if out.tell() + len(block) > 8 << 20:
                    raise ValueError("Tệp model quá lớn.")
                out.write(block)
                digest.update(block)
                report(min(99, int(100 * out.tell() / size)) if size else -1, path.name)
        if digest.hexdigest() != MODELS[key][2]:
            raise ValueError("SHA-256 của model không khớp.")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def network(data, half):
    # SRVGGNetCompact. Inspect storage IDs without executing pickle instructions.
    import numpy as np
    from onnx import helper as h, numpy_helper, TensorProto

    dtype = np.float16 if half else np.float32
    typ = TensorProto.FLOAT16 if half else TensorProto.FLOAT
    nodes, weights = [], []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        ids = iter(
            s
            for op, s, _ in pickletools.genops(z.read("archive/data.pkl"))
            if op.name == "BINUNICODE" and s.isdecimal()
        )

        def tensor(name, shape):
            raw = z.read("archive/data/" + next(ids))
            weights.append(
                numpy_helper.from_array(
                    np.frombuffer(raw, "<f4").reshape(shape).astype(dtype), name
                )
            )
            return name

        x = "input"
        depth = (len(z.namelist()) - 4) // 3
        for i in range(depth + 1):
            channels = 48 if i == depth else 64
            w = tensor(f"w{i}", (channels, 64 if i else 3, 3, 3))
            b = tensor(f"b{i}", (channels,))
            y = f"conv{i}"
            nodes.append(h.make_node("Conv", [x, w, b], [y], pads=[1, 1, 1, 1]))
            if i != depth:
                x = f"act{i}"
                nodes.append(
                    h.make_node("PRelu", [y, tensor(f"a{i}", (64, 1, 1))], [x])
                )
    nodes.append(h.make_node("DepthToSpace", [y], ["out"], blocksize=4, mode="CRD"))
    graph = h.make_graph(
        nodes,
        "SRVGG",
        [h.make_tensor_value_info("input", typ, [1, 3, "h", "w"])],
        [h.make_tensor_value_info("out", typ, [1, 3, "oh", "ow"])],
        weights,
    )
    return h.make_model(
        graph, opset_imports=[h.make_opsetid("", 13)], ir_version=9
    ).SerializeToString()


def stabilize(previous, current):
    """Align the previous frame and blend only motion-consistent pixels."""
    import cv2
    import numpy as np

    if previous is None:
        return current
    old, new = [
        cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) for frame in (previous, current)
    ]
    if cv2.absdiff(old, new).mean() > 24:
        return current
    flow = cv2.calcOpticalFlowFarneback(new, old, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    y, x = np.indices(old.shape, dtype=np.float32)
    aligned = cv2.remap(
        previous,
        x + flow[:, :, 0],
        y + flow[:, :, 1],
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    mask = cv2.absdiff(aligned, current).max(axis=2) < 12
    result = current.copy()
    result[mask] = cv2.addWeighted(current, 0.75, aligned, 0.25, 0)[mask]
    return result


class Restorer:
    def __init__(self, root, opts, progress):
        import numpy as np

        try:
            import onnxruntime as ort
            import onnx
        except ImportError as exc:
            raise ValueError("Cần bản cài đầy đủ có ONNX và ONNX Runtime.") from exc
        key = "general" if opts["enhance"] == "general" else "anime"
        data = verified(root, key)
        if not data:
            raise ValueError(
                "Thiếu model hoặc sai SHA-256. Vào Tài nguyên → Tăng nét để tải "
                + MODELS[key][1]
            )
        choice = opts.get("aiDevice", "auto")
        hardware = None if choice == "cpu" else ai_hardware()
        if choice == "gpu" and not hardware["provider"]:
            raise ValueError(
                "GPU không hỗ trợ ONNX. "
                + hardware["reason"]
                + " Chọn CPU để tiếp tục."
            )
        provider = (hardware and hardware["provider"]) or "CPUExecutionProvider"
        gpu = provider != "CPUExecutionProvider"
        if choice == "auto":
            progress(
                "Tự động ·", hardware["gpu"] if gpu else "CPU · " + hardware["reason"]
            )
        self.tile = 128
        self.progress = progress
        if gpu:
            from services.studio_memory import gpu_usage

            info = gpu_usage() if provider == "CUDAExecutionProvider" else None
            if info:
                free = info[2] - info[1]
                self.tile = 512 if free >= 8192 else 256 if free >= 3072 else 96
                progress(f"VRAM trống {free} MiB")
        half = gpu and hardware["fp16"] and opts.get("precision") == "fp16"
        self.dtype = np.float16 if half else np.float32
        config = ort.SessionOptions()
        config.intra_op_num_threads = min(8, int(os.getenv("STUDIO_THREADS", "4")))
        config.enable_mem_pattern = False
        config.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        if gpu:
            config.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
        try:
            self.session = ort.InferenceSession(
                network(data, half), config, providers=[provider]
            )
            if provider not in self.session.get_providers():
                raise RuntimeError(provider)
            self.session.disable_fallback()
        except Exception as exc:
            raise ValueError(
                "Không khởi tạo được AI. Thử FP32, CPU hoặc Nâng cao. " + str(exc)[:180]
            ) from exc
        self.pad = 34 if key == "general" else 18
        progress(MODELS[key][1], provider, "FP16" if half else "FP32", "· ô", self.tile)

    def restore(self, image, size):
        import cv2
        import numpy as np

        h, w = image.shape[:2]
        while True:
            try:
                dst = np.empty((size[1], size[0], 3), np.uint8)
                step = self.tile
                for y in range(0, h, step):
                    for x in range(0, w, step):
                        a, b = max(0, x - self.pad), max(0, y - self.pad)
                        block = image[b : y + step + self.pad, a : x + step + self.pad]
                        t = np.ascontiguousarray(
                            block.transpose(2, 0, 1)[None], dtype=self.dtype
                        ) / self.dtype(255)
                        delta = self.session.run(None, {"input": t})[0][0].transpose(
                            1, 2, 0
                        )
                        high = cv2.resize(
                            block, None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST
                        )
                        high = (
                            (high.astype(np.float32) + delta * 255)
                            .round()
                            .clip(0, 255)
                            .astype(np.uint8)
                        )
                        # Global pixel centres keep adjacent tiles on the same sampling grid.
                        l, r = (
                            round(x * size[0] / w),
                            round(min(w, x + step) * size[0] / w),
                        )
                        u, d = (
                            round(y * size[1] / h),
                            round(min(h, y + step) * size[1] / h),
                        )
                        if r <= l or d <= u:
                            continue
                        xx = ((np.arange(l, r) + 0.5) * w / size[0] - a) * 4 - 0.5
                        yy = ((np.arange(u, d) + 0.5) * h / size[1] - b) * 4 - 0.5
                        dst[u:d, l:r] = cv2.remap(
                            high,
                            *np.meshgrid(xx.astype("f"), yy.astype("f")),
                            cv2.INTER_LANCZOS4,
                            borderMode=cv2.BORDER_REPLICATE,
                        )
                return dst
            except Exception as exc:
                if not isinstance(exc, MemoryError) and not any(
                    s in str(exc).lower() for s in ("memory", "alloc", "oom")
                ):
                    raise
                if self.tile <= 32:
                    raise ValueError(
                        "Không đủ bộ nhớ AI. Chọn Nâng cao hoặc CPU."
                    ) from exc
                self.tile = max(32, self.tile // 2)
                self.progress("Thiếu bộ nhớ · giảm ô xuống", self.tile)


class _PipeReader:
    """Expose only sequential reads to PyAV, even on Windows pipe handles."""

    def __init__(self, pipe):
        self.read = pipe.read

    def seekable(self):
        return False


def _read_ahead(frames, executor):
    """Decode just one future frame while the current one is being processed."""
    pending = executor.submit(next, frames, None)
    while (item := pending.result()) is not None:
        pending = executor.submit(next, frames, None)
        yield item


def pipe_video(ffmpeg, job, restorer, size, progress, sink, duration, source_rate=None, rife=None):
    """Use timestamps from FFmpeg's rotated, trimmed stream, with bounded buffering."""
    import av
    from concurrent.futures import ThreadPoolExecutor
    import subprocess
    from fractions import Fraction

    opts = job["options"]
    preview = job["task"] in ("preview", "frame")
    start = max(0, opts.get("position", 0) / 1000) if preview else 0
    stop = start + (5 if preview else 1e10)
    clips = job.get("clips") or [
        dict(start=0, end=duration * 1000 or opts.get("duration") or 10**12)
    ]
    cursor = 0
    count = 0
    began = last = time.monotonic()
    total = sum(c["end"] - c["start"] for c in clips) / 1000
    with av.open(sink, "w", format="nut") as output:
        stream = None
        for clip in clips:
            length = (clip["end"] - clip["start"]) / 1000
            left, right = max(cursor, start), min(cursor + length, stop)
            if right <= left:
                cursor += length
                continue
            cmd = [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-ss",
                str(clip["start"] / 1000 + left - cursor),
                "-i",
                job["video"],
                "-vf",
                "setpts=PTS-STARTPTS",
                "-t",
                str(right - left),
                "-map",
                "0:V:0",
                "-an",
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "rgb24",
                "-c:v",
                "rawvideo",
                "-f",
                "nut",
                "pipe:1",
            ]
            previous = None
            with subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            ) as proc:
                try:
                    with (
                        av.open(_PipeReader(proc.stdout), format="nut") as source,
                        ThreadPoolExecutor(max_workers=1) as reader,
                    ):
                        frames = ((left - start + float(f.pts * f.time_base), f.to_ndarray(format="rgb24"))
                                  for f in source.decode(video=0))
                        video = source.streams.video[0]
                        decoded_rate = video.average_rate
                        budget = int(os.getenv("STUDIO_BUFFER_MB", "32")) * 1024**2
                        if not preview and video.width * video.height * 3 <= budget:
                            frames = _read_ahead(frames, reader)
                        if rife is not None:
                            from services.studio_rife import interpolate
                            frames = interpolate(frames, rife, int(opts["fps"]), left-start, right-start, source_rate)
                        for stamp, image in frames:
                            if stream is None:
                                # The pipe contains source frames. FFmpeg converts
                                # to the requested output rate after restoration.
                                try:
                                    rate = Fraction(source_rate or 0)
                                except (ValueError, ZeroDivisionError):
                                    rate = 0
                                if rate <= 0:
                                    rate = decoded_rate or Fraction(25)
                                if rife is not None:
                                    rate = Fraction(int(opts["fps"]))
                                stream = output.add_stream("rawvideo", rate=rate)
                                (
                                    stream.codec_context.width,
                                    stream.codec_context.height,
                                ) = size
                                stream.codec_context.pix_fmt = "rgb24"
                                stream.codec_context.time_base = Fraction(1, 90000)
                            if opts.get("enhance") == "temporal":
                                image, previous = stabilize(previous, image), image
                            out = av.VideoFrame.from_ndarray(
                                restorer.restore(image, size) if restorer else image, format="rgb24"
                            )
                            out.pts = round(stamp * 90000)
                            out.time_base = Fraction(1, 90000)
                            output.mux(stream.encode(out))
                            count += 1
                            now = time.monotonic()
                            if now - last >= 1:
                                last = now
                                remaining = max(0, min(total, stop) - start - stamp)
                                eta = (
                                    remaining
                                    * (now - began)
                                    / max(0.001, stamp + float(1 / rate))
                                )
                                pct = min(
                                    99,
                                    int(
                                        100
                                        * stamp
                                        / max(0.001, min(total, stop) - start)
                                    ),
                                )
                                progress(
                                    f"AI · {pct}% · {count / (now - began):.2f} FPS · còn khoảng {eta:.0f} giây"
                                )
                            if job["task"] == "frame":
                                return
                finally:
                    proc.stdout.close()
                    if proc.poll() is None and job["task"] == "frame":
                        proc.terminate()
                if proc.wait():
                    raise ValueError("Lỗi giải mã video cho AI.")
            cursor += length
        if not count:
            raise ValueError("Không có khung hình tại vị trí đã chọn.")
        output.mux(stream.encode())
    progress(f"AI · {count} khung · {count / (time.monotonic() - began):.2f} FPS")


def _probe_provider(provider, half=False):
    """Require actual execution, not just a provider listed by the runtime."""
    try:
        import numpy as np
        from onnx import helper as h, numpy_helper, TensorProto
        import onnxruntime as ort

        dtype = np.float16 if half else np.float32
        typ = TensorProto.FLOAT16 if half else TensorProto.FLOAT
        graph = h.make_graph(
            [
                h.make_node("Conv", ["x", "kernel"], ["y"], pads=[1, 1, 1, 1]),
                h.make_node("PRelu", ["y", "slope"], ["z"]),
                h.make_node("DepthToSpace", ["z"], ["out"], blocksize=4, mode="CRD"),
            ],
            "StudioProbe",
            [h.make_tensor_value_info("x", typ, [1, 3, 8, 8])],
            [h.make_tensor_value_info("out", typ, [1, 3, 32, 32])],
            [
                numpy_helper.from_array(np.ones((48, 3, 3, 3), dtype), "kernel"),
                numpy_helper.from_array(np.ones((48, 1, 1), dtype), "slope"),
            ],
        )
        model = h.make_model(
            graph, opset_imports=[h.make_opsetid("", 13)], ir_version=9
        )
        config = ort.SessionOptions()
        config.enable_mem_pattern = False
        config.intra_op_num_threads = 1
        config.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
        session = ort.InferenceSession(
            model.SerializeToString(), config, providers=[provider]
        )
        session.disable_fallback()
        if provider not in session.get_providers():
            return False
        out = session.run(None, {"x": np.ones((1, 3, 8, 8), dtype)})[0]
        return bool(out.shape == (1, 3, 32, 32) and np.isfinite(out).all())
    except Exception:
        return False


def nvidia_name():
    import subprocess

    try:
        return subprocess.check_output(
            [
                "nvidia-smi",
                "-i",
                "0",
                "--query-gpu=name,memory.free",
                "--format=csv,noheader",
            ],
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "NVIDIA" if Path("/dev/nvidia0").exists() else ""


def ai_hardware():
    result = dict(
        gpu="", provider="", fp16=False, reason="Không tìm thấy GPU AI tương thích."
    )
    try:
        import onnxruntime as ort

        providers = ort.get_available_providers()
    except (ImportError, OSError):
        result["reason"] = "Thiếu ONNX Runtime. Cần bản cài đầy đủ."
        return result
    name = nvidia_name()
    if name:
        result["reason"] = name + " · Kiểm tra driver và tải CUDA tại Tài nguyên → GPU."
        if "CUDAExecutionProvider" not in providers:
            result["reason"] = name + " · Cần bản cài hỗ trợ CUDA."
    for provider, label in (
        ("CUDAExecutionProvider", (name or "NVIDIA") + " · CUDA"),
        ("ROCMExecutionProvider", "AMD ROCm"),
        ("DmlExecutionProvider", "DirectML"),
    ):
        if provider not in providers:
            continue
        if provider == "CUDAExecutionProvider" and not name and os.name != "nt":
            continue
        if _probe_provider(provider):
            result.update(
                gpu=label,
                provider=provider,
                reason="",
                fp16=provider == "CUDAExecutionProvider"
                and _probe_provider(provider, True),
            )
            break
    return result


def devices(ffmpeg):
    import subprocess

    result = ai_hardware()
    result["nvenc"] = False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result["nvenc"] = (
            subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=s=256x256",
                    "-frames:v",
                    "1",
                    "-c:v",
                    "h264_nvenc",
                    "-f",
                    "null",
                    "-",
                ],
                timeout=5,
                capture_output=True,
                creationflags=flags,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        pass
    return result
