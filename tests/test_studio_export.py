import json
import subprocess
from unittest.mock import patch

import pytest

from desktop_ui import worker


def test_encoder_selection():
    with patch.object(worker.subprocess, "run") as probe:
        assert worker.video_encoder({"encoder":"cpu"}, 640, 360, False)[1] == "libx264"
        probe.assert_not_called()
        probe.return_value.returncode = 0
        assert worker.video_encoder({"encoder":"auto"}, 3840, 2160, False)[1] == "h264_nvenc"
        assert "color=s=3840x2160" in probe.call_args.args[0]
        probe.return_value.returncode = 1
        assert worker.video_encoder({"encoder":"auto"}, 7680, 4320, True)[1] == "libx265"
        with pytest.raises(ValueError, match="NVENC"):
            worker.video_encoder({"encoder":"nvenc"}, 640, 360, False)
        probe.side_effect = subprocess.TimeoutExpired("ffmpeg", 12)
        assert worker.video_encoder({"encoder":"auto"}, 640, 360, False)[1] == "libx264"


@pytest.mark.parametrize("options,extras", [
    ({"fps":30}, {}), ({"height":720}, {}), ({"aspect":"1:1"}, {}),
    ({"enhance":"advanced"}, {}), ({"mirror":True}, {}),
    ({}, {"workspace":{"flipVertical":True}}),
    ({}, {"workspace":{"hiddenTracks":{"0":True}}}),
    ({}, {"clips":[{"start":0,"end":500}]}),
    ({}, {"layers":[dict(kind=2,shown=True,px=.1,py=.1,pw=.4,ph=.4,begin=0,
                         finish=500,tint="#ffffff",strength=50)]}),
    ({"keepVideo":False}, {}),
])
def test_video_edits_require_encoding(tmp_path, options, extras):
    stream = dict(codec_type="video", codec_name="h264", width=640, height=360,
                  disposition={"attached_pic":0})
    job = dict(task="export", video="source.mp4", options={"keepVideo":True, **options}, **extras)
    with patch.object(worker.subprocess, "check_output", return_value=json.dumps(
            dict(streams=[stream], format={"duration":"1"}))), patch.object(worker, "run_encoder") as run:
        run.return_value.returncode = 0
        worker.render(job, tmp_path, tmp_path/"out.mp4")
        assert "libx264" in run.call_args.args[0]


def test_replace_sound_preserves_h264(tmp_path):
    video, audio, result = (tmp_path/name for name in ("source.mp4","voice.wav","out.mp4"))
    subprocess.run([worker.FFMPEG,"-v","error","-f","lavfi","-i","testsrc2=s=320x180:r=24",
                    "-f","lavfi","-i","sine=frequency=300","-t","2","-c:v","libx264",str(video),
                    "-t","1",str(audio)], check=True)
    job = dict(task="export", video=str(video), options=dict(keepVideo=True, voice=str(audio),
                                                           originalVolume=0))
    worker.render(job, tmp_path, result)

    def digest(path, stream, copy=False):
        return subprocess.check_output([worker.FFMPEG,"-v","error","-i",str(path),"-map",stream,
                                        *(["-c","copy"] if copy else []),"-f","hash","-"])

    assert digest(video,"0:v",True) == digest(result,"0:v",True)
    assert digest(video,"0:v") == digest(result,"0:v")
    assert digest(video,"0:a") != digest(result,"0:a")
    info = json.loads(subprocess.check_output([worker.FFPROBE,"-v","error","-show_streams",
                                              "-of","json",str(result)]))
    assert [s["codec_name"] for s in info["streams"]] == ["h264","aac"]
    assert all(abs(float(s["duration"]) - 2) < .05 for s in info["streams"])


def test_read_ahead_preserves_order_and_decoder_failure():
    from concurrent.futures import ThreadPoolExecutor
    from services.studio_enhance import _read_ahead

    def frames():
        yield 1
        yield 2
        raise ValueError("decode")

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert list(_read_ahead(iter(range(20)), pool)) == list(range(20))
        items = _read_ahead(frames(), pool)
        assert next(items) == 1
        assert next(items) == 2
        with pytest.raises(ValueError, match="decode"):
            next(items)
