import json
from types import SimpleNamespace

import pytest

from desktop_ui import worker
from translation.dialogue_roles import suggest_roles


def test_roles_skip_uncertain_locked_and_confirmed():
    rows = [dict(caption=str(i),begin=i,finish=i+1,speaker="A") for i in range(8)]
    rows[0]["locked"] = True
    rows[1]["dialogueConfirmed"] = True
    profiles = {"A": {"relations": {"B": {"relationship": "Thầy"}}}, "B": {}}

    def generate(**params):
        assert json.loads(params["user_msg"])["targets"] == list(range(3,9))
        return json.dumps({"roles":[dict(id=n,speaker=a,listener=b,relationship="Bạn")
                                    for n,a,b in [(1,"A","B"),(2,"A","B"),(3,"A","A"),(4,"A","C"),
                                                  (5,"B","A"),(6,"A","B"),(7,"A","B"),(7,"A","B")]]})

    result = suggest_roles((rows,profiles,""), generate,progress=print,is_canceled=lambda:False)
    assert len(result) == 1 and result[0]["index"] == 5
    assert result[0]["relationship"] == "Thầy"


def test_listener_bypasses_unrelated_memory():
    opts = dict(source="zh",target="vi",ai=True,learnTranslation=True,pairs=[["你","bạn"]])
    cues = [dict(text="你", speaker="A",listener="B",relationship="Đệ tử"),dict(text="你")]

    def translate(**args):
        assert len(args["segments"]) == 1
        assert args["segments"][0]["metadata"]["speaker"] == "A → B | Đệ tử"
        return SimpleNamespace(success=True,stage="ai_direct",segments=[dict(text="sư phụ")])

    result = worker.translate_cues(dict(options=opts),cues,SimpleNamespace(translate_segments=translate))
    assert [c["text"] for c in result["cues"]] == ["sư phụ","bạn"]
    assert not result["learned"] and not result["cues"][0].get("memoryKey")


def test_ocr_custom_region_reaches_crop(monkeypatch, tmp_path):
    import ocr_processor
    video = tmp_path / "test.mp4"
    video.touch()
    monkeypatch.setattr(worker, "ROOT", tmp_path)
    monkeypatch.setenv("OCR_SUBTITLE_RECT", "")
    monkeypatch.setenv("OCR_SUBTITLE_REGION", "bottom")
    boxes = []
    def scan(*args,**kwargs):
        boxes.append(ocr_processor._compute_crop_box(1000,500,kwargs["region"]))
        return []
    monkeypatch.setattr(ocr_processor, "transcribe_video_ocr",scan)
    opts = dict(region="custom",source="zh",ocrRect=[.1,.2,.5,.4])
    job = dict(video=str(video),options=opts)
    worker._read_ocr(job)
    assert boxes == [(100,100,500,200)]
    opts["ocrRect"] = [.5,.1,.6,.3]
    with pytest.raises(ValueError):
        worker._read_ocr(job)
    opts["region"] = "full"
    worker._read_ocr(job)
    assert boxes[-1] == (0,0,1000,500)
