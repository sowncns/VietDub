"""Bounded frame read-ahead and per-scan calibration for RapidOCR."""
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
import time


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
    return batch_limit(gpu[2] - gpu[1], gpu[2], ram_mb, side)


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
