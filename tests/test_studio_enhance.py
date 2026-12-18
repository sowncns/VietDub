from unittest.mock import patch

import numpy as np
import pytest

from desktop_ui import worker
from services import studio_enhance as enhance


def test_ai_pipe_does_not_expose_seek():
    import io

    pipe = enhance._PipeReader(io.BytesIO(b"frame"))
    assert not pipe.seekable()
    assert not hasattr(pipe, "seek")
    assert pipe.read(5) == b"frame"


@pytest.mark.parametrize(
    "width,height,rotation,aspect,edge,expected",
    [
        (1280, 720, 0, "source", 1440, "2560:1440"),
        (1080, 1920, 0, "source", 2160, "2160:3840"),
        (1920, 1080, 90, "source", 1440, "1440:2560"),
        (1920, 1080, 0, "9:16", 2160, "2160:3840"),
        (1280, 720, 0, "4:5", 1080, "1080:1350"),
        (1280, 720, 0, "1:1", 720, "720:720"),
        (1280, 720, 0, "source", 4320, "7680:4320"),
        (720, 1280, 0, "source", 4320, "4320:7680"),
    ],
)
def test_layout_precedes_effects_and_text(
    tmp_path, width, height, rotation, aspect, edge, expected
):
    stream = dict(
        width=width,
        height=height,
        codec_type="video",
        disposition={"attached_pic": 0},
        side_data_list=[dict(rotation=rotation)],
    )
    opts = dict(height=edge, aspect=aspect, enhance="advanced", fit="blur")
    layers = [
        dict(
            kind=k,
            begin=0,
            finish=1000,
            shown=True,
            px=0.3,
            py=0.4,
            pw=0.4,
            ph=0.1,
            size=4,
            caption="Chào",
            strength=60,
            tint="#ffffff",
        )
        for k in (0, 1)
    ]
    with (
        patch.object(
            worker.subprocess,
            "check_output",
            return_value=worker.json.dumps(dict(streams=[stream], format={})),
        ),
        patch.object(
            worker,
            "run_encoder",
            return_value=worker.subprocess.CompletedProcess([], 0),
        ),
    ):
        worker.render(
            dict(video="test.mp4", options=opts, layers=layers, task="export"),
            tmp_path,
            "out.mp4",
        )
    graph = (tmp_path / "filters.txt").read_text()
    assert expected in graph
    assert (
        graph.index("hqdn3d")
        < graph.index("lanczos")
        < graph.index("unsharp")
        < graph.index("[part0]crop")
        < graph.index("drawtext")
    )


def test_corrupt_model_is_not_loaded(tmp_path):
    path = enhance.path_for(tmp_path, "anime")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"invalid")
    assert not enhance.verified(tmp_path, "anime")
    assert not next(enhance.resources(tmp_path))["installed"]


def test_temporal_does_not_mix_scene_cuts():
    a = np.zeros((64, 64, 3), dtype=np.uint8)
    b = a + 250
    assert np.array_equal(enhance.stabilize(a, b), b)
    assert np.array_equal(enhance.stabilize(None, b), b)
    assert np.all(enhance.stabilize(a, a + 8) == 6)


def test_tile_retry_and_no_cpu_fallback():
    class Session:
        def run(self, outputs, inputs):
            x = inputs["input"]
            if x.shape[2] > 80:
                raise RuntimeError("out of memory")
            return [np.zeros((1, 3, x.shape[2] * 4, x.shape[3] * 4), dtype=np.float32)]

    model = enhance.Restorer.__new__(enhance.Restorer)
    model.pad, model.tile, model.dtype = 4, 128, np.float32
    model.session, model.progress = Session(), print
    image = np.full((96, 96, 3), 127, dtype=np.uint8)
    assert np.array_equal(model.restore(image, (96, 96)), image)
    assert model.tile == 64


def test_unavailable_gpu_fails_before_ai_inference(tmp_path):
    import onnxruntime

    with (
        patch.object(enhance, "verified", return_value=b"model"),
        patch.object(
            onnxruntime,
            "get_available_providers",
            return_value=["CPUExecutionProvider"],
        ),
    ):
        with pytest.raises(ValueError, match="GPU"):
            enhance.Restorer(tmp_path, dict(enhance="anime", aiDevice="gpu"), print)


def test_bad_download_keeps_existing_file(tmp_path):
    path = enhance.path_for(tmp_path, "anime")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"existing")
    with patch("requests.get") as get:
        response = get.return_value.__enter__.return_value
        response.headers = {}
        response.iter_content.return_value = iter([b"bad weight"])
        with pytest.raises(ValueError, match="SHA-256"):
            enhance.download(tmp_path, "anime", lambda *_: None)
    assert path.read_bytes() == b"existing" and list(path.parent.iterdir()) == [path]


def test_gpu_detection_needs_real_provider_probe():
    import onnxruntime as ort

    with (
        patch.object(enhance, "nvidia_name", return_value="Example NVIDIA"),
        patch.object(
            ort,
            "get_available_providers",
            return_value=["CUDAExecutionProvider", "CPUExecutionProvider"],
        ),
        patch.object(enhance, "_probe_provider", side_effect=[False, True, False]),
    ):
        failed = enhance.ai_hardware()
        assert not failed["provider"] and "CUDA" in failed["reason"]
        usable = enhance.ai_hardware()
        assert usable["provider"] == "CUDAExecutionProvider" and not usable["fp16"]


@pytest.mark.parametrize(
    ("choice", "usable", "provider"),
    [
        ("auto", True, "CUDAExecutionProvider"),
        ("auto", False, "CPUExecutionProvider"),
        ("gpu", True, "CUDAExecutionProvider"),
        ("cpu", True, "CPUExecutionProvider"),
    ],
)
def test_provider_selection(tmp_path, choice, usable, provider):
    import onnxruntime as ort

    capabilities = dict(
        provider="CUDAExecutionProvider" if usable else "",
        gpu="Example",
        fp16=False,
        reason="no GPU",
    )
    with (
        patch.object(enhance, "verified", return_value=b"test"),
        patch.object(enhance, "network", return_value=b"test"),
        patch.object(enhance, "ai_hardware", return_value=capabilities) as probe,
        patch.object(ort, "InferenceSession") as session,
    ):
        session.return_value.get_providers.return_value = [provider]
        enhance.Restorer(tmp_path, dict(enhance="anime", aiDevice=choice), print)
        assert session.call_args.kwargs["providers"] == [provider]
        if choice == "cpu":
            probe.assert_not_called()
