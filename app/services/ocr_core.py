"""Synchronous OCR API over a shared, per-application Rust supervisor."""
import atexit
from contextlib import ExitStack
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import threading
import time
from uuid import uuid4

from runtime_paths import subprocess_hidden_kwargs
from services.gpu_stage_scheduler import GPUStageScheduler


ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "rust_core" / "target" / "release" / ("capcap-core.exe" if os.name == "nt" else "capcap-core")
WORKER = ROOT / "app" / "ai_worker.py"


class CoreClient:
    def __init__(self, command, *, timeout=300):
        self.command = command
        self.timeout = timeout
        self.lock = threading.Lock()
        self.process = None
        self.pending = {}

    def _listen(self, proc):
        try:
            with proc.stdout:
                for line in proc.stdout:
                    event = json.loads(line)
                    with self.lock:
                        receiver = self.pending.get(event["id"])
                    if receiver is not None:
                        receiver.put(event)
        finally:
            with self.lock:
                if self.process is proc:
                    self.process = None
                    for receiver in self.pending.values():
                        receiver.put({"type": "error", "message": "Rust OCR core disconnected"})
            try:
                proc.stdin.close()
            finally:
                proc.wait()

    def _send(self, message, receiver=None):
        data = (json.dumps(message, ensure_ascii=False, allow_nan=False) + "\n").encode()
        with self.lock:
            if receiver is not None:
                if self.process is None:
                    self.process = subprocess.Popen(
                        self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=None if sys.stderr is not None else subprocess.DEVNULL,
                        **subprocess_hidden_kwargs(),
                    )
                    threading.Thread(target=self._listen, args=(self.process,),
                                     name="ocr-core-events", daemon=True).start()
                self.pending[message["id"]] = receiver
            if self.process is None:
                raise BrokenPipeError("Rust OCR core unavailable")
            self.process.stdin.write(data)
            self.process.stdin.flush()

    def close(self):
        with self.lock:
            proc = self.process
            if proc is None:
                return
            try:
                proc.stdin.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    def run(self, path, *, on_progress=None, is_canceled=None, ocr_quality=None, **options):
        job_id = uuid4().hex
        events = Queue()
        settings = {k: v for k, v in os.environ.items()
                    if k.startswith(("OCR_", "CAPCAP_OCR_", "WINDOWS_OCR_"))}
        if ocr_quality:
            settings["OCR_QUALITY"] = ocr_quality
        submit = dict(type="submit", id=job_id, path=os.path.abspath(path),
                      options=options, settings=settings)
        cancel_sent = finished = False
        deadline = None
        with ExitStack() as stage:
            try:
                self._send(submit, events)
                while True:
                    if not cancel_sent and is_canceled and is_canceled():
                        self._send(dict(type="cancel", id=job_id))
                        cancel_sent = True
                    try:
                        event = events.get(timeout=0.1)
                    except Empty:
                        if deadline is not None and time.monotonic() >= deadline:
                            raise RuntimeError("OCR worker stopped reporting progress")
                        continue
                    kind = event["type"]
                    if kind in ("error", "result", "canceled"):
                        finished = True
                        if cancel_sent or kind == "canceled":
                            raise InterruptedError("canceled")
                        if kind == "error":
                            raise RuntimeError(event["message"])
                        return event["segments"]
                    if cancel_sent:
                        continue
                    if kind == "ready":
                        stage.enter_context(GPUStageScheduler.stage("ocr", is_canceled=is_canceled))
                        if is_canceled and is_canceled():
                            raise InterruptedError("canceled")
                        self._send(dict(type="start", id=job_id))
                        deadline = time.monotonic() + self.timeout
                    elif kind == "started":
                        print(f"[OCR] Rust core - Python worker PID {event['pid']}")
                    elif kind == "progress":
                        deadline = time.monotonic() + self.timeout
                        if on_progress:
                            try:
                                on_progress(*event["args"])
                            except Exception:
                                pass  # Match the in-process progress callback contract.
            finally:
                with self.lock:
                    registered = self.pending.pop(job_id, None)
                if registered and not finished and not cancel_sent:
                    try:
                        self._send(dict(type="cancel", id=job_id))
                    except OSError:
                        pass


python = Path(sys.executable)
if python.name.lower() == "pythonw.exe":
    python = python.with_name("python.exe")
client = CoreClient([str(CORE), str(python), "-u", str(WORKER)])
atexit.register(client.close)


def available():
    return (not getattr(sys, "frozen", False) and CORE.is_file() and WORKER.is_file()
            and os.getenv("CAPCAP_RUST_CORE", "1").lower() not in ("0", "false", "off"))
