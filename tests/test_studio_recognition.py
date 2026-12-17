from threading import Barrier
from unittest.mock import Mock

import numpy as np

from desktop_ui import worker
import ocr_processor as ocr
import sensevoice_processor


def test_speech_cache_is_raw_and_invalidates(tmp_path,monkeypatch):
    monkeypatch.setattr(worker,"ROOT",tmp_path)
    wav = tmp_path/"audio.wav"
    wav.write_bytes(b"first")
    model = tmp_path/"models/sensevoice"
    model.mkdir(parents=True)
    predict = Mock(side_effect=lambda *a,**k:[dict(start=0,end=1,text="Hello")])
    monkeypatch.setattr(sensevoice_processor,"transcribe_audio",predict)
    opts = dict(asr="sensevoice",source="en")
    first = worker.transcribe_cached(wav,opts)
    first[0]["speaker"]="A"
    assert "speaker" not in worker.transcribe_cached(wav,opts)[0]
    assert predict.call_count==1
    next((tmp_path/"temp/studio_stt").glob("*.json")).write_text("{")
    worker.transcribe_cached(wav,opts)
    worker.transcribe_cached(wav,dict(opts,rescan=True))
    worker.transcribe_cached(wav,dict(opts,source="zh"))
    wav.write_bytes(b"second")
    worker.transcribe_cached(wav,opts)
    (model/"tokens.txt").write_text("new tokens")
    worker.transcribe_cached(wav,opts)
    assert predict.call_count==6
    assert worker.speech_cache_path(wav,"base","en",model)!=worker.speech_cache_path(wav,"small","en",model)


def test_parallel_then_merge(tmp_path,monkeypatch):
    barrier = Barrier(2,timeout=5)
    row = dict(start=0,end=1,text="Hello")
    def speech(*args):
        barrier.wait()
        return [row.copy()]
    def scan(*args):
        barrier.wait()
        return [row.copy()],[]
    monkeypatch.setattr(worker,"ROOT",tmp_path)
    monkeypatch.setattr(worker,"device_settings",lambda: (None,"cpu"))
    monkeypatch.setenv("CAPCAP_DEVICE","cpu")
    monkeypatch.setattr(worker,"recognize_speech",speech)
    monkeypatch.setattr(worker,"read_ocr",scan)
    result = worker.run_task(dict(task="hybrid",video="test.mp4",options={}),tmp_path)
    assert [r["text"] for r in result["cues"]]==["Hello"]


def test_smart_scan_verifies_repeats_and_falls_back(monkeypatch):
    image = np.zeros((80,240,3),np.uint8)
    image[30:50,90:94] = 255
    changed = image.copy()
    changed[30:50,110:114] = 255
    assert not ocr._stable_subtitle_boxes(image[:,:,0],changed[:,:,0],[("hello",.5,.5,.5,.5)])
    def result(word):
        texts=ocr._LocatedLines()
        texts.append(word)
        texts.regions.append((word,.5,.5,.5,.5))
        return texts,[.99]
    read = Mock(side_effect=[result("hello"),result("hello"),result("other"),result("new line"),result("changed")])
    monkeypatch.setattr(ocr,"ocr_frame",read)
    samples = [(i*.5,"ocr",crop) for i,crop in enumerate((image,image,image,changed))]
    stats={}
    output=list(ocr._ordered_ocr_frames(samples,None,1,stats,736,"en",quality="standard",smart=True))
    assert [r[2][0][0] for r in output]==["hello","hello","new line","changed"]
    assert [c.kwargs["detector_size"] for c in read.call_args_list]==[736,224,224,736,736]
    assert stats["verified_repeats"]==1
