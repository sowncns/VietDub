"""Local tests for bounded Studio pipelines. No external providers."""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))


def test_reader_order_and_shutdown():
    rust = pytest.importorskip("capcap_rust_accel")
    cmd = [sys.executable, "-c", "import sys;sys.stdout.buffer.write(bytes(range(256))*1024)"]
    reader = rust.OcrFrames(cmd, 1024, 2)
    first = reader.read()
    assert all(reader.read().tobytes() == bytes(range(256)) * 4 for _ in range(255))
    assert first.tobytes() == bytes(range(256)) * 4
    assert reader.read() is None
    reader.close()
    reader = rust.OcrFrames(cmd, 1024, 1)
    assert reader.read() is not None
    reader.close()
    reader.close()
    assert reader.read() is None


def test_resume_verifies_crop_and_detector(tmp_path):
    from ocr_batch import CropCheckpoint
    from ocr_processor import _LocatedLines

    calls = []
    def infer(engine, crop, **kwargs):
        calls.append(kwargs["detector_size"])
        lines = _LocatedLines()
        lines.append("same")
        lines.regions = [("same", .2, .3, .4, .5)]
        return lines, [.96]

    def open_window():
        cache = CropCheckpoint(tmp_path / "job.json", infer, _LocatedLines)
        cache.advance(9.9)
        return cache
    image = np.zeros((20, 30, 3), dtype=np.uint8)
    cache = open_window()
    expected = cache(None, image, detector_size=224, language="en")
    cache.advance(10)
    cache = open_window()
    actual = cache(None, image, detector_size=224, language="en")
    assert actual == expected and actual[0].regions == expected[0].regions
    cache(None, image, detector_size=736, language="en")
    image[0, 0] = 1
    cache(None, image, detector_size=224, language="en")
    assert calls == [224, 736, 224]


def test_bounded_voice_submission():
    from workflows.voice_workflow import _bounded_synthesis
    pending = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = _bounded_synthesis(pool, int, range(1000), 2, pending, lambda: False)
        results = []
        for future in tasks:
            assert len(pending) <= 4
            results.append(future.result())
    assert sorted(results) == list(range(1000))
    assert not pending


def test_optional_ocr_downloads_have_checksums(tmp_path, monkeypatch):
    from services.resource_download_service import ResourceDownloadService
    from ocr_quality import OCR_PACKS, ocr_pack_files

    service = ResourceDownloadService(str(tmp_path))
    requests = []
    def download(url, destination, *args, sha256):
        requests.append((Path(destination), sha256, url))
    monkeypatch.setattr(service, "_download_file", download)
    for key in OCR_PACKS:
        requests.clear()
        assert not service.is_resource_installed("ocr:" + key)
        service.download_resource("ocr:" + key)
        assert requests == list(ocr_pack_files(tmp_path, key))
        assert len(requests) == 2
        assert all(len(digest) == 64 for _, digest, _ in requests)


def test_optional_ocr_cpu_switch(monkeypatch):
    from ocr_quality import OCR_PACKS, ocr_pack_ready
    from runtime_paths import join_root
    import ocr_processor as ocr

    if not all(ocr_pack_ready(join_root(), key) for key in OCR_PACKS):
        pytest.skip("Optional RapidOCR packs are not installed")
    monkeypatch.setenv("CAPCAP_DEVICE", "cpu")
    monkeypatch.setenv("STUDIO_THREADS", "2")
    try:
        for key in OCR_PACKS:
            monkeypatch.setenv("OCR_MODEL_PACK", key)
            engine = ocr._load_ocr_engine()
            assert engine._studio_pack == key
            assert not ocr.ocr_frame(engine, np.zeros((100, 640, 3), dtype=np.uint8), detector_size=224)
    finally:
        ocr.unload_ocr_engine()


def test_automatic_ocr_translation_speech_overlap_and_exact_reuse(tmp_path, monkeypatch):
    from threading import Event
    from types import SimpleNamespace
    from unittest.mock import Mock
    from desktop_ui import worker
    from services.studio_pipeline import Pipeline
    from translation.orchestrator import TranslationOrchestrator

    translated, release = Event(), Event()
    job = dict(task="ocr", pipelineDir=str(tmp_path), options=dict(
        pipelineVoice=True, name="test", source="en", target="vi", ai=False))
    cues = [dict(start=i, end=i+1, text="hello") for i in range(2)]
    def translate(self, **kw):
        return SimpleNamespace(success=True, segments=[dict(text="translation")])
    def prime(self, start, rows):
        assert rows[0]["text"] == "translation"
        translated.set()
        release.wait(4)
    monkeypatch.setattr(TranslationOrchestrator, "translate_segments", translate)
    monkeypatch.setattr(Pipeline, "prime", prime)
    with Pipeline(job, tmp_path, worker.progress, worker.spoken_text) as pipe:
        pipe.scan(cues[:1])
        assert translated.wait(4)
        release.set()
    fallback = Mock()
    fallback.translate_segments.return_value = SimpleNamespace(
        success=True, segments=[dict(text="second")], stage="translation")
    result = worker.translate_cues(job, cues, fallback)
    assert [r["text"] for r in result["cues"]] == ["translation", "second"]
    assert fallback.translate_segments.call_args.kwargs["segments"] == cues[1:]


def test_hybrid_audio_overlaps_ocr_and_releases_gate(tmp_path, monkeypatch):
    from desktop_ui import worker
    from threading import Barrier
    from concurrent.futures import CancelledError
    barrier = Barrier(2, timeout=4)
    row = dict(start=0, end=1, text="Hello")
    events = []
    def speech(job, work):
        barrier.wait()
        try:
            job["_model_gate"].result(timeout=4)
        except CancelledError:
            events.append("cancel")
            raise
        events.append("stt")
        return [row.copy()]
    def scan(*args):
        barrier.wait()
        events.append("ocr")
        if len(events) > 2:
            raise ValueError("scan failed")
        return [row.copy()], []
    monkeypatch.setattr(worker, "ROOT", tmp_path)
    monkeypatch.setattr(worker, "device_settings", lambda: (None, "cpu"))
    monkeypatch.setenv("STUDIO_THREADS", "4")
    monkeypatch.setenv("STUDIO_PERFORMANCE_MODE", "0")
    monkeypatch.setattr(worker, "recognize_speech", speech)
    monkeypatch.setattr(worker, "read_ocr", scan)
    job = dict(task="hybrid", parallel=False, video="test.mp4", options={}, pipelineDir=str(tmp_path))
    worker.run_task(job, tmp_path)
    assert events == ["ocr", "stt"]
    with pytest.raises(ValueError, match="scan failed"):
        worker.run_task(job, tmp_path)
    assert events[-1] == "cancel"


def test_pipeline_reuses_actual_voice_manifest(tmp_path, monkeypatch):
    import soundfile as sf
    from services.studio_pipeline import Pipeline
    from workflows.voice_workflow import VoiceWorkflow
    from unittest.mock import Mock
    from desktop_ui import worker
    import tts_processor

    name = "test_piper"
    path = tmp_path / "models/piper" / (name + ".onnx")
    path.parent.mkdir(parents=True)
    path.touch()
    monkeypatch.setattr(tts_processor, "validate_voice_language", lambda *a, **kw: None)
    def synthesize(**kwargs):
        sf.write(kwargs["wav_path"], np.sin(np.arange(8000)*.1), 16000)
        return kwargs["wav_path"]
    calls = Mock(side_effect=synthesize)
    job = dict(task="translate", pipelineDir=str(tmp_path),
               options=dict(name=name, speed=1, target="vi", pipelineVoice=True))
    rows = [dict(start=0, end=1, text="hello")]
    with Pipeline(job, tmp_path, worker.progress, worker.spoken_text) as pipe:
        pipe.workflow = VoiceWorkflow(str(tmp_path))
        pipe.workflow.engine_runtime.synthesize_segment = calls
        pipe.voice(0, rows)
    assert calls.call_count == 1 and not pipe.speech.failed
    restored = VoiceWorkflow(str(tmp_path))
    restored.engine_runtime.synthesize_segment = calls
    restored.prime_tts_cache(segments=rows, tmp_dir=str(tmp_path/"tts"), voice_name=name,
                             target_language="vi", normalizer_dictionary={})
    assert calls.call_count == 1


def test_ocr_retry_preserves_primary_and_spares_4gb_gpu(monkeypatch):
    import ocr_processor as ocr
    from services import studio_memory
    from types import SimpleNamespace
    from unittest.mock import Mock

    monkeypatch.setenv("OCR_RETRY_PACKS", "v6-small,v5-mobile,v6-medium")
    monkeypatch.setenv("STUDIO_OCR_ROOM_MB", "4096")
    monkeypatch.setattr(studio_memory, "psutil", None)
    monkeypatch.setattr(studio_memory, "gpu_usage", lambda: (1, 400, 4096))
    loader = Mock(return_value=object())
    monkeypatch.setattr(ocr, "_load_ocr_engine", loader)
    retry = ocr._RetryOCR(SimpleNamespace(_studio_cuda_detector=True), None)
    infer = Mock(return_value=(["read"], [.99]))
    good = (["ok"], [.97])
    assert retry.read(None, good, infer, {}, 224, "zh") == good
    loader.assert_not_called()
    assert retry.read(None, ([], []), infer, {}, 224, "zh") == infer.return_value
    loader.assert_called_once_with(retry_pack="v6-small", cpu_only=True)
    monkeypatch.setenv("STUDIO_OCR_ROOM_MB", "0")
    assert retry.read(None, ([], []), infer, {}, 224, "zh") == ([], [])
    assert not retry.loaded


def test_ocr_room_and_repeated_crops(tmp_path, monkeypatch):
    from services.studio_memory import ocr_budget
    from ocr_batch import CropCheckpoint
    from ocr_processor import _LocatedLines
    from unittest.mock import Mock
    from types import SimpleNamespace
    assert ocr_budget(1000) == 0
    assert ocr_budget(4096) == 2560
    assert ocr_budget(8192, 4, 2048) == 2048
    monkeypatch.setenv("STUDIO_OCR_ROOM_MB", "2048")
    infer = Mock(return_value=([], []))
    cache = CropCheckpoint(tmp_path/"scan.json", infer, _LocatedLines)
    image = np.zeros((10, 20, 3), np.uint8)
    for i, pack in enumerate(["v6-tiny", "v6-tiny", "v6-medium"]):
        cache.advance(i*10)
        cache(SimpleNamespace(_studio_pack=pack), image, language="zh", detector_size=224)
    assert infer.call_count == 2
    monkeypatch.setenv("STUDIO_OCR_ROOM_MB", "0")
    cache.advance(50)
    cache(SimpleNamespace(_studio_pack="v6-tiny"), image, language="zh", detector_size=224)
    assert infer.call_count == 3
