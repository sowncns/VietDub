"""Resource budgets for a single Studio worker. Limits are scheduling hints."""
import os
import re
import shutil
import subprocess
import threading
import sys
from contextlib import suppress

try:
    import psutil
except ImportError:  # Older portable runtimes
    psutil = None

MB = 1024 ** 2
MODES = ("Tự động", "Tiết kiệm RAM", "Cân bằng", "Hiệu năng cao", "Tùy chỉnh")


def gpu_usage():
    tool = shutil.which("nvidia-smi")
    if tool:
        try:
            output = subprocess.check_output([tool, "-i", "0",
                "--query-gpu=utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits"], timeout=1, text=True,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            load, used, total = map(int, output.strip().split(","))
            return load, used, total
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return None


def cache_budget(root, limit):
    """Only evict generated OCR and speech results, never project files."""
    entries = []
    for name in ("studio_ocr", "studio_stt"):
        folder = root / "temp" / name
        if folder.is_symlink() or folder.parent.is_symlink():
            continue
        with suppress(OSError):
            for path in folder.glob("*.json"):
                if re.fullmatch(r"[0-9a-f]{64}\.json", path.name) and not path.is_symlink():
                    with suppress(OSError):
                        info = path.stat()
                        entries.append((info.st_mtime_ns, path, info.st_size))
    size = sum(e[2] for e in entries)
    for stamp, path, length in sorted(entries):
        if size <= limit * MB:
            break
        with suppress(OSError):
            if path.stat().st_mtime_ns == stamp:
                path.unlink()
                size -= length
    return size // MB


def ocr_budget(available, mode=0, custom_mb=None):
    # "available" already excludes applications and the OS working set.
    room = max(0, available - 1536)
    if mode == 1:
        room = min(room, 768)
    if mode == 4 and custom_mb is not None:
        room = min(room, custom_mb)
    return room


def plan(options, available, gpu):
    mode = max(0, min(4, int(options.get("mode", 0))))
    cores = os.cpu_count() or 2
    custom = mode == 4
    ram = min(available, max(1, int(options.get("ram", 4))) * 1024) if custom else available
    vram = gpu[2] - gpu[1] if gpu else None
    if custom:
        vram = min(vram if vram is not None else 65536, max(1, int(options.get("vram", 4))) * 1024)
    low = mode == 1 or ram < 4096
    fast = mode == 3 or (mode == 0 and ram >= 10240)
    threads = int(options.get("threads", 4)) if custom else (cores if fast else max(1, cores // 2))
    threads = max(1, min(cores, threads, 2 if low else 32))
    batch = 1 if low else 8 if fast else 4
    gpu_batch = min(batch, 4 if vram is None else 1 if vram < 3072 else 4 if vram < 5500 else 8)
    # SenseVoice streams short audio slices. Its CPU budget need not be
    # tied to the batch size of a resident Whisper model.
    if mode == 3 and 1536 <= ram < 4096:
        threads = min(cores, 4)
        batch = 2
    hybrid_cuda = mode == 3 and 2048 <= ram < 4096 and vram is not None and vram >= 3072
    # Keep CPU work serial on low-RAM laptops. A pair of Whisper chunks
    # can still fit in dedicated memory when GPU batching is enabled.
    if mode == 0 and 1536 <= ram < 4096 and vram is not None and vram >= 3072:
        gpu_batch = 2
    if mode == 0 and gpu is None:
        # Avoid overlapping OCR and ASR models on CPU-only laptops.
        return dict(mode=mode, threads=min(threads, 6), batch=min(batch, 2),
                    hybrid_cuda=False, parallel=False, gpu_batch=1,
                    buffer=32 if low else 64)
    return dict(mode=mode, threads=threads, batch=batch,
                hybrid_cuda=hybrid_cuda,
                parallel=not low and (fast or ram >= 6144),
                gpu_batch=gpu_batch,
                buffer=32 if low else 256 if fast else 128)


class Monitor:
    def __init__(self, root, options):
        self.root = root
        self.options = options
        self.limit = min(32768, max(64, int(options.get("cache", 1024))))
        self.stop = threading.Event()
        self.vram_peak = 0
        self.peak = 0
        self.stages = {}
        self.active = set()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.watch, daemon=True)

    def start(self):
        self.previous_ocr_limits = {key: os.environ.get(key) for key in (
            "STUDIO_OCR_ROOM_MB", "STUDIO_OCR_PREFETCH_MB", "STUDIO_OCR_RAM_MB", "STUDIO_OCR_VRAM_MB")}
        self.cached = cache_budget(self.root, self.limit)
        self.gpu = gpu_usage()
        available = psutil.virtual_memory().available // MB if psutil else 3072
        self.policy = plan(self.options, available, self.gpu)
        p = self.policy
        self.ocr_room = ocr_budget(available, p["mode"], int(self.options.get("ram", 4))*1024)
        os.environ["STUDIO_OCR_ROOM_MB"] = str(self.ocr_room)
        os.environ["STUDIO_OCR_PREFETCH_MB"] = str(max(4, min(64, self.ocr_room // 32)))
        if p["mode"] == 0 and available < 6144:
            p["buffer"] = 16 if available < 3072 else 32
        if p["mode"] == 4:
            os.environ["STUDIO_OCR_RAM_MB"] = str(max(1, int(self.options.get("ram", 4))) * 1024)
            os.environ["STUDIO_OCR_VRAM_MB"] = str(max(1, int(self.options.get("vram", 4))) * 1024)
        os.environ.update(STUDIO_PERFORMANCE_MODE=str(p["mode"]),
                          STUDIO_THREADS=str(p["threads"]), STUDIO_BATCH=str(p["batch"]),
                          STUDIO_BUFFER_MB=str(p["buffer"]), OMP_NUM_THREADS=str(p["threads"]),
                          OPENBLAS_NUM_THREADS=str(p["threads"]), MKL_NUM_THREADS=str(p["threads"]))
        if p["mode"] == 4 or p["gpu_batch"] < 4 or self.gpu:
            os.environ["CAPCAP_WHISPER_GPU_BATCH_SIZE"] = str(p["gpu_batch"])
        self.thread.start()
        return p

    def stage(self, name, active):
        with self.lock:
            if active:
                self.active.add(name)
            else:
                self.active.discard(name)

    def watch(self):
        if not psutil:
            return
        proc = psutil.Process()
        psutil.cpu_percent()
        tick = 0
        while not self.stop.is_set():
            with suppress(psutil.Error, OSError):
                ram = proc.memory_info().rss
                for child in proc.children(recursive=True):
                    with suppress(psutil.Error):
                        ram += child.memory_info().rss
                ram //= MB
                self.peak = max(self.peak, ram)
                with self.lock:
                    for name in self.active:
                        self.stages[name] = max(self.stages.get(name, 0), ram)
                free = psutil.virtual_memory().available // MB
                os.environ["STUDIO_OCR_ROOM_MB"] = str(min(self.ocr_room, max(0, free - 1536),
                    max(0, self.ocr_room - ram) if self.policy["mode"] == 4 else self.ocr_room))
                if free < 1536 or (self.policy["mode"] == 4 and ram >= int(self.options.get("ram", 4))*1024):
                    os.environ["STUDIO_BATCH"] = "1"
                    os.environ["STUDIO_BUFFER_MB"] = str(min(32, self.policy["buffer"]))
                if tick and tick % 2 == 0 and self.gpu:
                    self.gpu = gpu_usage()
                gpu = ""
                if self.gpu:
                    load, used, total = self.gpu
                    self.vram_peak = max(self.vram_peak, used)
                    gpu = f" · GPU {load}% · VRAM {used}/{total} MiB · Đỉnh GPU {self.vram_peak} MiB"
                text = (f"CPU {psutil.cpu_percent():.0f}% · RAM tác vụ {ram} MiB · Đỉnh {self.peak} MiB"
                        f" · RAM trống {free} MiB{gpu} · Cache {self.cached} MiB")
                print("STUDIO_METRICS " + text, flush=True)
            tick += 1
            self.stop.wait(1)

    def finish(self):
        self.stop.set()
        self.thread.join(timeout=2)
        for key, value in self.previous_ocr_limits.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        # Include short-lived worker allocations between periodic samples.
        with suppress(OSError, ImportError, AttributeError):
            if sys.platform == "win32" and psutil:
                self.peak = max(self.peak, psutil.Process().memory_info().peak_wset // MB)
            elif sys.platform.startswith("linux"):
                import resource
                self.peak = max(self.peak, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
        return cache_budget(self.root, self.limit)
