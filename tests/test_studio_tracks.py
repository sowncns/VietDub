from desktop_ui import worker
from services.ocr_channels import classify


def test_speech_and_geometry_protect_dialogue():
    rows,frames = [],[]
    for i in range(6):
        mark = "River" if i<5 else "Rivcr"
        caption = f"episode {i}"
        frames.append((i,[(mark,.08+.04*i,.1,.1,.08),(caption,.5,.7,.3,.15)]))
        rows.append(dict(start=i,end=i+1,text=f"{mark} {caption}"))
    speech = [dict(start=2.3,end=2.6,text="River")]
    clean,extra,removed,moving = classify(rows,frames,speech)
    assert (removed,moving,extra)==(5,1,[])
    assert clean[2]==rows[2]
    assert clean[-1]["text"]=="episode 5"
    centered = [(t,[(word,.5,y,w,h) for word,x,y,w,h in boxes]) for t,boxes in frames]
    assert classify(rows,centered)[0]==rows


def test_fixed_channel_and_unspoken_screen_text():
    frames = [(i,[("Station",.1,.1,.1,.1),(str(i),.5,.8,.2,.2)]) for i in range(5)]
    frames[0][1].append(("Sign",.8,.2,.08,.08))
    rows = [dict(start=0,end=1,text="Station Sign 0")]
    assert classify(rows,frames)[0][0]["text"]=="Sign 0"
    cleaned,screen,removed,moving = classify(rows,frames,[])
    assert (removed,moving)==(1,0)
    assert screen[0]["text"]=="Sign" and cleaned[0]["text"]=="0"


def test_subtitle_tracks_are_independent():
    rows = [dict(kind=0,begin=0,caption=t,subtitleTrack=i) for t,i in [("Hello",1),("Chào",4),("Hola",5)]]
    hidden = {}
    job = dict(task="voice",workspace=dict(hiddenTracks=hidden),layers=rows)
    assert worker.subtitle_rows(job)==[rows[2]]
    hidden["5"]=True
    assert worker.subtitle_rows(job)==[rows[1]]
    hidden["1"]=True
    assert worker.subtitle_rows(dict(job,task="translate"))==[rows[0]]
    hidden["4"]=True
    assert worker.subtitle_rows(job)==[]
