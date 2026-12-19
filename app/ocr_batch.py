"""Bounded frame read-ahead and per-scan calibration for RapidOCR."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby, islice
import json
import math
import os
import time


def chunk_capacity(side, fps):
    from services.studio_memory import gpu_usage, psutil, MB
    gpu = gpu_usage()
    if not gpu or not psutil:
        return 1
    free = gpu[2] - gpu[1]
    ram = psutil.virtual_memory().available // MB
    if os.getenv("STUDIO_PERFORMANCE_MODE") == "4":
        free = min(free, int(os.getenv("STUDIO_OCR_VRAM_MB", "4096")))
        ram = min(ram, int(os.getenv("STUDIO_OCR_RAM_MB", "4096")))
    # Allow for simultaneous detector tensors and a full 10s of BGR crops.
    cost = 288 if side <= 224 else 640 if side <= 416 else 1536
    ram = min(ram, int(os.getenv("STUDIO_OCR_ROOM_MB", ram)))
    # A 4 GiB display GPU shares its workspace with Windows and the decoder.
    ceiling = 2 if gpu[2] <= 4096 else 40
    return max(1, min(ceiling, (free-1024)//cost, (ram-512)//(64+math.ceil(30*fps))))


def parallel_chunks(samples, start, recognize, limit, report, cancel, automatic):
    """Decode once. Parallelize 10s windows, committing results in timeline order."""
    groups = groupby(samples, lambda row: math.floor((row[0]-start)/10 + 1e-8))
    trials = iter(n for n in (2, 5, 10, 20, 30, 40) if n <= limit)
    best, speed = min(limit, 10), 0
    width = next(trials, best) if automatic else limit
    with ThreadPoolExecutor(max_workers=limit, thread_name_prefix="OCR-10s") as pool:
        while True:
            jobs = []
            for _, group in islice(groups, width):
                if cancel and cancel():
                    raise InterruptedError("canceled")
                rows = list(group)
                def run(rows=rows):
                    began = time.perf_counter()
                    return recognize(rows), began, time.perf_counter()
                jobs.append(pool.submit(run))
            if not jobs:
                return
            completed = [job.result() for job in jobs]
            if automatic and len(jobs) == width:
                count = sum(row[1] == "ocr" for (results, _), _, _ in completed for row in results)
                elapsed = max(r[2] for r in completed) - min(r[1] for r in completed)
                rate = count / max(.001, elapsed)
                if rate > speed:
                    best, speed = width, rate
                report(f"OCR · {width} đoạn × 10 giây · {rate:.1f} ảnh/giây")
                width = next(trials, None)
                if width is None:
                    automatic = False
                    width = best
                    report(f"OCR · Chọn {best} đoạn song song")
            for result, _, _ in completed:
                yield result


def batch_limit(free_mb, total_mb, ram_mb, side):
    # Leave room for CUDA workspaces, the display, and the speech worker.
    if ram_mb < 768 or free_mb < 768:
        return 1
    cap = 2 if total_mb <= 4096 else 4 if total_mb <= 6144 else 8 if total_mb <= 8192 else 16
    cost = 256 if side <= 224 else 512 if side <= 416 else 1024
    room = min(cap, (free_mb - 512) // cost, ram_mb // 256)
    return max(n for n in (1, 2, 4, 8, 16) if n <= max(1, room))


def capacity(side):
    from services.studio_memory import gpu_usage, psutil, MB
    gpu = gpu_usage()
    if not gpu or psutil is None:
        return 1
    try:
        ram_mb = psutil.virtual_memory().available // MB
    except (OSError, psutil.Error):
        return 1
    free_mb = gpu[2] - gpu[1]
    if os.getenv("STUDIO_PERFORMANCE_MODE") == "4":
        ram_mb = min(ram_mb, int(os.getenv("STUDIO_OCR_RAM_MB", "4096")))
        free_mb = min(free_mb, int(os.getenv("STUDIO_OCR_VRAM_MB", "4096")))
    ram_mb = min(ram_mb, int(os.getenv("STUDIO_OCR_ROOM_MB", ram_mb)))
    return batch_limit(free_mb, gpu[2], ram_mb, side)


def prefetch(samples, depth):
    """Run the existing Rust OcrFrames reader and duplicate filter on one producer."""
    source = iter(samples)
    def read():
        return list(islice(source, depth))

    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="OCR-read") as pool:
            future = pool.submit(read)
            while True:
                group = future.result()
                if not group:
                    break
                future = pool.submit(read)
                yield from group
    finally:
        # The executor joins before closing the FFmpeg pipe, even on cancellation.
        if hasattr(source, "close"):
            source.close()


def equivalent(first, second):
    if len(first) != len(second):
        return False
    for (a, scores_a), (b, scores_b) in zip(first, second):
        if list(a) != list(b) or len(scores_a) != len(scores_b):
            return False
        if getattr(a, "regions", []) != getattr(b, "regions", []):
            return False
        for x, y in zip(scores_a, scores_b):
            if abs((x or 0) - (y or 0)) > .001 or any(
                ((x or 0) >= threshold) != ((y or 0) >= threshold) for threshold in (.90, .96)
            ):
                return False
    return True


def calibrated_frames(samples, limit, single, batch, report, budget):
    """Emit original samples plus optional OCR results, preserving skipped positions."""
    source = iter(samples)
    size = 1
    calibrated = False
    checked = 0
    rejected = None
    while True:
        if checked >= 128:
            checked = 0
            available = budget()
            if rejected is not None:
                available = min(available, rejected // 2)
            if available > limit:
                calibrated = False
                report(f"Bộ nhớ đã trống · Đo lại đến lô {available}")
            elif available < size:
                size = available
                report(f"Giảm lô OCR xuống {size} theo bộ nhớ trống")
            limit = available
        group = list(islice(source, size if calibrated or limit == 1 else max(4, limit)))
        if not group:
            return
        crops = [crop for _, _, crop in group if crop is not None]
        results = None
        checked += len(group)
        if limit > 1 and not calibrated and len(crops) >= 2:
            calibrated = True
            size = 1
            # Exclude the first CUDA kernel setup for each tested shape.
            single(crops[0])
            started = time.perf_counter()
            results = [single(crop) for crop in crops]
            best = time.perf_counter() - started
            candidate = 2
            while candidate <= min(len(crops), limit):
                try:
                    batch(crops[:candidate])
                    started = time.perf_counter()
                    trial = []
                    for i in range(0, len(crops), candidate):
                        trial.extend(batch(crops[i:i + candidate]))
                    elapsed = time.perf_counter() - started
                    if not equivalent(results, trial):
                        rejected = candidate
                        report(f"Lô {candidate} khác kết quả chuẩn, giữ lô {size}")
                        break
                    if elapsed < best * .95:
                        size, best = candidate, elapsed
                except Exception as exc:
                    rejected = candidate
                    report(f"Không dùng được lô {candidate} ({type(exc).__name__})")
                    break
                candidate *= 2
            report(f"Đã đo {len(crops)} ảnh · Lô OCR {size} · {1000*best/len(crops):.0f} ms/ảnh")
        elif size > 1 and len(crops) >= 2:
            while size > 1:
                try:
                    results = []
                    for i in range(0, len(crops), size):
                        results.extend(batch(crops[i:i + size]))
                    if len(results) != len(crops):
                        raise ValueError("Missing detector output")
                    break
                except Exception as exc:
                    results = None
                    rejected = size
                    size //= 2
                    report(f"Giảm lô OCR xuống {size} ({type(exc).__name__})")
        ready = iter(results) if results is not None else None
        for t, kind, crop in group:
            yield t, kind, crop, next(ready) if ready is not None and crop is not None else None


def frame_key(engine, crop, detector_size, language):
    import hashlib

    spec = ("frame-v2", getattr(engine, "_studio_pack", None), crop.shape, detector_size, language)
    digest = hashlib.sha256(str(spec).encode())
    digest.update(crop if crop.flags.c_contiguous else crop.tobytes())
    return digest.hexdigest()


def write_frame(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        content = json.dumps(data, ensure_ascii=False, default=float).encode("utf8")
        # Preserve the upload receipt when a forced scan confirms the same result.
        if path.exists() and path.read_bytes() == content:
            return
        temporary.write_bytes(content)
        temporary.replace(path)
    except (OSError, TypeError, ValueError):
        pass


class CropCheckpoint:
    """Cache CPU inference only. Replay the gate and timeline in source order."""

    def __init__(self, cache, infer, lines):
        self.cache, self.infer, self.lines = cache, infer, lines
        self.global_dir = cache.parent / "frame_cache"
        self.window = self.path = None
        self.entries = {}
        self.recent = OrderedDict()
        self.dirty = False

    def advance(self, timestamp):
        import hashlib
        import json

        window = math.floor(timestamp / 10)
        if self.window == window:
            return
        self.flush()
        self.window = window
        label = f"crop-v1:{self.cache.stem}:{window}"
        self.path = self.cache.with_name(hashlib.sha256(label.encode()).hexdigest() + ".json")
        self.entries = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf8"))
            if isinstance(data, dict):
                self.entries = data
        except (OSError, ValueError):
            pass

    def flush(self):
        import json
        import uuid
        from contextlib import suppress

        if not self.dirty:
            return
        self.dirty = False
        pending = self.path.with_suffix("." + uuid.uuid4().hex + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            pending.write_text(json.dumps(self.entries, ensure_ascii=False, default=float), encoding="utf8")
            pending.replace(self.path)
        except (OSError, TypeError, ValueError):
            with suppress(OSError):
                pending.unlink()

    def __call__(self, engine, crop, **kwargs):
        key = frame_key(engine, crop, kwargs["detector_size"], kwargs["language"])
        # Keep metadata only. Never retain full images between ten-second windows.
        room = int(os.getenv("STUDIO_OCR_ROOM_MB", "1024"))
        limit = min(8192, max(0, room - 256) * 2)
        while len(self.recent) > limit:
            self.recent.popitem(last=False)
        if key in self.entries or key in self.recent:
            try:
                if key in self.recent:
                    self.recent.move_to_end(key)
                    text, regions, scores = self.recent[key]
                else:
                    text, regions, scores = self.entries[key]
                if (isinstance(text, list) and isinstance(scores, list) and len(text) == len(scores)
                        and all(isinstance(t, str) for t in text)
                        and all(x is None or isinstance(x, (int, float)) for x in scores)
                        and all(isinstance(r, list) and len(r) == 5 and isinstance(r[0], str)
                                and all(isinstance(v, (int, float)) for v in r[1:]) for r in regions)):
                    lines = self.lines()
                    lines.extend(text)
                    lines.regions = [tuple(r) for r in regions]
                    return lines, scores
            except (TypeError, ValueError):
                pass
        # Share OCR results between episodes or videos from the same studio.
        # The image bytes and all inference settings are part of the key, so a
        # different subtitle crop, model, language, or detector size cannot
        # reuse an incompatible result.
        global_path = self.global_dir / f"{key}.json"
        if int(os.getenv("STUDIO_OCR_ROOM_MB", "1024")) > 0:
            try:
                payload = json.loads(global_path.read_text(encoding="utf8"))
                text, regions, scores = payload
                if (isinstance(text, list) and isinstance(scores, list)
                        and len(text) == len(scores)
                        and all(isinstance(item, str) for item in text)):
                    lines = self.lines()
                    lines.extend(text)
                    lines.regions = [tuple(item) for item in regions]
                    self.recent[key] = payload
                    return lines, scores
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                pass
        lines, scores = self.infer(engine, crop, **kwargs)
        self.entries[key] = [list(lines), [list(r) for r in getattr(lines, "regions", ())], list(scores)]
        if limit:
            self.recent[key] = self.entries[key]
        if int(os.getenv("STUDIO_OCR_ROOM_MB", "1024")) > 0:
            write_frame(global_path, self.entries[key])
        self.dirty = True
        return lines, scores
