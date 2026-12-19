from pathlib import Path
import os
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from services.studio_memory import cache_budget, plan


def test_memory_modes():
    for total in (6144, 8192, 12288, 16384, 24576, 32768):
        high = plan({"mode": 3}, 16000, (10, 256, total))
        assert high["parallel"] and high["gpu_batch"] == 8
        busy = plan({"mode": 3}, 16000, (95, total - 512, total))
        assert busy["gpu_batch"] == 1
    fast = plan({"mode": 3}, 2300, (0, 200, 4096))
    assert fast["hybrid_cuda"] and not fast["parallel"]
    assert fast["threads"] == min(4, os.cpu_count() or 2) and fast["batch"] == 2
    assert not plan({"mode": 3}, 1800, (0, 200, 4096))["hybrid_cuda"]
    assert not plan({"mode": 3}, 2300, (0, 1200, 4096))["hybrid_cuda"]
    assert not plan({"mode": 3}, 2300, None)["hybrid_cuda"]
    assert plan({"mode": 3}, 1000, (0, 200, 4096))["batch"] == 1
    laptop = plan({}, 1800, (0, 100, 4096))
    assert laptop["gpu_batch"] == 2 and laptop["batch"] == 1 and not laptop["parallel"]
    assert plan({}, 1200, (0, 100, 4096))["gpu_batch"] == 1
    assert plan({}, 1800, (0, 1400, 4096))["gpu_batch"] == 1
    assert plan({"mode": 1}, 1800, (0, 100, 4096))["gpu_batch"] == 1
    assert not plan({}, 2000, None)["parallel"]
    assert not plan({"mode": 1}, 20000, None)["parallel"]
    assert plan({"mode": 2}, 8000, None)["parallel"]
    assert plan({"mode": 3}, 8000, (70, 7200, 8192))["gpu_batch"] == 1
    low = plan({"mode": 4, "ram": 2, "threads": 1}, 16000, None)
    assert low["threads"] == low["batch"] == 1


def test_cache_evicts_only_generated_results(tmp_path):
    for n, name in enumerate(("studio_ocr", "studio_stt")):
        folder = tmp_path / "temp" / name
        folder.mkdir(parents=True)
        path = folder / ("a"*64 + ".json")
        path.write_bytes(bytes(700000))
        os.utime(path, (100+n, 100+n))
    keep = folder / "notes.json"
    keep.write_text("keep")
    cache_budget(tmp_path, 1)
    assert keep.exists() and path.exists()
    assert not (tmp_path / "temp/studio_ocr" / path.name).exists()


def test_disk_mix_matches_in_memory(tmp_path, monkeypatch):
    import audio_mixer as mixer
    monkeypatch.setenv("HOME", str(tmp_path))
    path = str(tmp_path / "input.wav")
    sf.write(path, np.random.default_rng(2).uniform(-1, 1, (50000, 2)), 16000)
    tracks = [{"path": path, "start": .25, "source_start": .1},
              {"path": path, "volume": 75, "end": 5, "loop": True}]
    def render(limit):
        monkeypatch.setenv("STUDIO_BUFFER_MB", str(limit))
        out = tmp_path / f"{limit}.wav"
        mixer.mix_audio_tracks(tracks=tracks, output_wav_path=str(out), channels=2, prevent_clipping=True)
        return out.read_bytes()
    assert render(128) == render(0)
    assert isinstance(mixer._mix_buffer(10), np.memmap)


def test_streamed_vad_handles_block_boundaries(monkeypatch):
    import vad_processor as vad
    from types import SimpleNamespace
    windows = []
    detector = SimpleNamespace(accept_waveform=lambda x: windows.append(x.copy()),
                               empty=lambda: True, flush=lambda: None)
    monkeypatch.setattr(vad, "_VAD", detector)
    monkeypatch.setattr(vad, "_VAD_CONFIG", None)
    monkeypatch.setattr(vad, "_WINDOW_SIZE", 512)
    audio = np.arange(160123, dtype="float32")
    assert vad.get_speech_segments(audio) == []
    assert np.array_equal(np.concatenate(windows)[:len(audio)], audio)
    assert not np.concatenate(windows)[len(audio):].any()


def test_monitor_pressure_and_cleanup(tmp_path, monkeypatch):
    from services import studio_memory as memory
    if memory.psutil is None:
        import pytest
        pytest.skip("Requires psutil")
    from types import SimpleNamespace
    for key in ("STUDIO_THREADS", "STUDIO_BATCH", "STUDIO_BUFFER_MB", "OMP_NUM_THREADS",
                "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "CAPCAP_WHISPER_GPU_BATCH_SIZE"):
        monkeypatch.setenv(key, "4")
    monkeypatch.setattr(memory, "gpu_usage", lambda: (60, 7000, 8192))
    monkeypatch.setattr(memory.psutil, "virtual_memory", lambda: SimpleNamespace(available=1024**3))
    monitor = memory.Monitor(tmp_path, {"mode": 3})
    monitor.stage("STT", True)
    policy = monitor.start()
    try:
        monitor.thread.join(.1)
        assert not policy["parallel"] and os.environ["STUDIO_BATCH"] == "1"
        assert os.environ["CAPCAP_WHISPER_GPU_BATCH_SIZE"] == "1"
    finally:
        monitor.finish()
    assert not monitor.thread.is_alive()
    assert monitor.peak > 0


def test_cpu_auto_limits_and_manual_modes():
    auto = plan({}, 16000, None)
    assert not auto["parallel"] and auto["batch"] == 2
    assert auto["threads"] <= 6 and auto["buffer"] == 64
    assert plan({}, 3000, None)["buffer"] == 32
    assert plan({"mode": 3}, 16000, None)["parallel"]
    assert plan({}, 16000, (0, 100, 8192))["parallel"]


def test_streamed_rms_matches_stereo_across_blocks(tmp_path):
    from services.hybrid_transcript import _window_rms
    from vad_processor import WaveSlices

    step = 480
    path = tmp_path / "stereo.wav"
    samples = np.random.default_rng(9).uniform(-1, 1, (step * 513 + 23, 2)).astype("float32")
    sf.write(path, samples, 16000, subtype="FLOAT")
    with sf.SoundFile(path) as source:
        source.seek(10)
        actual = _window_rms(source, len(source) - 10, step)
        assert source.tell() == 10 + 513 * step
        np.testing.assert_array_equal(WaveSlices(source)[3:90], samples[3:90].mean(axis=1))
        np.testing.assert_array_equal(WaveSlices(source, first_channel=True)[3:90], samples[3:90, 0])
    mono = samples[10:10 + step * 513].mean(axis=1)
    expected = np.sqrt(np.mean(mono.reshape(-1, step) ** 2, axis=1))
    np.testing.assert_array_equal(actual, expected)
