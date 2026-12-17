from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from desktop_ui import worker


def test_channel_mark_requires_multiple_contexts_and_standalone_hits():
    texts = ["柒柒动画"] * 3 + ["柒柒动画 你好", "再见 柒柒动画", "柒染动画 我来了"]
    rows = [dict(text=t, start=i, end=i+1) for i,t in enumerate(texts)]
    assert worker.filter_channel_marks(rows[:4]) == rows[:4]
    result = worker.filter_channel_marks(rows)
    assert [(r["start"], r["text"]) for r in result] == [(3,"你好"),(4,"再见"),(5,"我来了")]
    dialogue = [dict(text="你好")]*6 + [dict(text="你好 朋友"),dict(text="你好 妈妈")]
    assert worker.filter_channel_marks(dialogue) == dialogue


def test_revoice_updates_only_requested_interval(tmp_path, monkeypatch):
    from services import workflow_runtime
    old, new, line = [tmp_path / name for name in ("old.wav","new.wav","line.wav")]
    sf.write(old, np.full(48000, .1), 16000)
    sf.write(line, np.full(8000, .3), 16000)
    def synth(**kw):
        assert kw["voice_name"] == "actor"
        assert [s["text"] for s in kw["segments"]] == ["Xin chào"]
        return {"segments":[{}], "voice_track":str(line)}
    monkeypatch.setattr(workflow_runtime, "WorkflowRuntime", lambda root: SimpleNamespace(run_voice=synth))
    monkeypatch.setattr(worker, "output_path", lambda *_: new)
    monkeypatch.setattr(worker, "voice_catalog", lambda: {"actor":"A"})
    job = dict(options=dict(index=0,caption="Xin chào",target="vi",speed=1,name="B"),
               workspace=dict(voicePath=str(old), profiles={"a":{"voice":"actor"}}),
               layers=[dict(kind=0,shown=True,begin=1000,finish=2000,speaker="a")])
    worker.revoice_caption(job,tmp_path)
    a,b = sf.read(old)[0],sf.read(new)[0]
    assert np.array_equal(a[:16000],b[:16000]) and np.array_equal(a[32000:],b[32000:])
    assert not np.array_equal(a[16000:32000],b[16000:32000])
    job["layers"].append(dict(kind=0,shown=True,begin=1900,finish=3000))
    with pytest.raises(ValueError, match="chồng"):
        worker.revoice_caption(job,tmp_path)
