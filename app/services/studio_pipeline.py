"""Bounded look-ahead within a single automatic Studio run."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os


class Lane:
    """One worker and at most one pending group. Busy lanes defer to the final pass."""
    def __init__(self, name, progress):
        self.name, self.progress = name, progress
        self.pool = ThreadPoolExecutor(1, thread_name_prefix=name)
        self.pending = deque()
        self.failed = False

    def submit(self, fn, *args):
        while self.pending and self.pending[0].done():
            self.collect()
        if not self.failed and len(self.pending) < 2:
            self.pending.append(self.pool.submit(fn, *args))

    def collect(self):
        try:
            self.pending.popleft().result()
        except Exception as error:
            self.failed = True
            self.progress(self.name, type(error).__name__, "· xử lý lại ở bước chính")

    def finish(self, cancel):
        self.pool.shutdown(wait=True, cancel_futures=cancel)
        while self.pending and not cancel:
            self.collect()


class Pipeline:
    def __init__(self, job, root, progress, pronounce):
        self.options = job["options"]
        self.workspace = job.get("workspace", {})
        self.path = Path(job["pipelineDir"])
        self.root, self.progress, self.pronounce = root, progress, pronounce
        self.translation = Lane("OCR → Dịch", progress)
        self.speech = Lane("Dịch → TTS", progress)
        self.cache = {}
        self.voice_offset = 0
        self.workflow = None
        self.translator = None
        self.memory = dict(self.options.get("pairs", [])) if job["task"] == "ocr" else {}
        self.can_voice = (self.options.get("pipelineVoice") and self.options.get("name")
                          and not self.workspace.get("lockedTracks", {}).get("3")
                          and job.get("performance", {}).get("mode", 0) != 1)

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        self.translation.finish(kind is not None)
        self.speech.finish(kind is not None)
        if kind is None and self.cache:
            try:
                (self.path / "google.json").write_text(json.dumps(self.cache), encoding="utf8")
            except OSError:
                self.progress("Không lưu được bản dịch tạm · dịch lại ở bước chính")

    def scan(self, rows):
        batch = [dict(row, text=self.memory.get(row["text"].strip(), row["text"])) for row in rows]
        if batch:
            self.translation.submit(self.translate, batch)

    def translate(self, rows):
        if self.translator is None:
            from translation.orchestrator import TranslationOrchestrator
            self.translator = TranslationOrchestrator()
        opts = self.options
        result = self.translator.translate_segments(
            segments=rows, src_lang=opts["source"], target_lang=opts["target"],
            enable_polish=False, override_provider="google")
        if not result.success or len(result.segments) != len(rows):
            raise ValueError("Incomplete batch")
        ready = []
        for row, item in zip(rows, result.segments):
            text = item["text"].strip()
            if text:
                self.cache[cue_key(opts, row)] = text
                ready.append(dict(row, text=text))
        self.progress("OCR → Dịch ·", len(ready), "câu")
        self.voice(self.voice_offset, ready)
        self.voice_offset += len(ready)

    def voice(self, start, rows):
        if self.can_voice and rows and int(os.getenv("STUDIO_OCR_ROOM_MB", "4096")) >= 768:
            self.speech.submit(self.prime, start, [dict(row) for row in rows])

    def prime(self, start, rows):
        from utils.voice_preview_utils import voice_provider
        opts = self.options
        name = opts["name"]
        # Never speculate on metered services, assigned voices or large local models.
        if voice_provider(name) != "piper" or not (self.root / "models/piper" / (name + ".onnx")).is_file():
            return
        if self.workflow is None:
            from workflows.voice_workflow import VoiceWorkflow
            self.workflow = VoiceWorkflow(str(self.root))
        for row in rows:
            row["text"] = self.pronounce(self.workspace, row["text"])
        self.workflow.prime_tts_cache(
            segments=rows, tmp_dir=str(self.path / "tts"), voice_name=name,
            voice_speed=float(opts["speed"]), target_language=opts["target"],
            normalizer_dictionary={}, index_offset=start, quiet=True)
        self.progress("Dịch → TTS ·", len(rows), "câu")


def cue_key(opts, cue):
    return json.dumps([opts["source"], opts["target"], round(cue["start"] * 1000),
                       round(cue["end"] * 1000), cue["text"].strip()])


def previous_translations(job, cues):
    if not job.get("pipelineDir") or job["options"].get("ai"):
        return {}
    try:
        data = json.loads((Path(job["pipelineDir"]) / "google.json").read_text(encoding="utf8"))
        if not isinstance(data, dict):
            return {}
        return {i: data[key] for i, cue in enumerate(cues)
                if (key := cue_key(job["options"], cue)) in data and isinstance(data[key], str)}
    except (OSError, ValueError):
        return {}
