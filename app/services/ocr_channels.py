"""Separate recurring channel marks from dialogue using per-video OCR boxes."""
from bisect import bisect_left
from collections import defaultdict
from statistics import median
import re


def normalized(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def classify(rows, frames, speech=None):
    sightings = defaultdict(list)
    contexts = defaultdict(set)
    for time, boxes in frames:
        for text, x, y, width, height in boxes:
            key = normalized(text)
            if len(key) >= 3 and abs(x-.5) >= .16 and width <= .38:
                sightings[key].append((time,x,y,width,height))
                contexts[key].update(normalized(b[0]) for b in boxes if abs(b[1]-.5)<.12)
    marks = {}
    for key, samples in sightings.items():
        if len(samples)<4 or samples[-1][0]-samples[0][0]<3 or len(contexts[key])<2:
            continue
        w,h = (median(s[i] for s in samples) for i in (3,4))
        stable = [s for s in samples if .65*w<=s[3]<=1.35*w and .6*h<=s[4]<=1.4*h]
        if len(stable)>=max(4,len(samples)*.75):
            marks[key] = stable

    def logo(key,x,y,w,h):
        if abs(x-.5)<.15:
            return False
        for mark, samples in marks.items():
            if key != mark and not (len(key)==len(mark)>=4 and sum(a!=b for a,b in zip(key,mark))==1):
                continue
            if any(abs(x-a)<.13 and abs(y-b)<.26 and .6*c<=w<=1.5*c and .55*d<=h<=1.5*d
                   for _,a,b,c,d in samples):
                return True
        return False

    times = [frame[0] for frame in frames]
    speech = None if speech is None else sorted(speech,key=lambda r:r["start"])
    cursor = 0
    cleaned, screen = [], []
    removed = 0
    for row in rows:
        start,end = row["start"],row["end"]
        spoken = []
        if speech:
            while cursor<len(speech) and speech[cursor]["end"]<=start-.15:
                cursor+=1
            for i in range(cursor,len(speech)):
                if speech[i]["start"]>=end+.15:
                    break
                spoken.append(normalized(speech[i]["text"]))
        text = row["text"]
        seen = {}
        for _,boxes in frames[bisect_left(times,start-.01):bisect_left(times,end)]:
            for word,x,y,w,h in boxes:
                key = normalized(word)
                if not key or any(key in line for line in spoken):
                    continue
                if logo(key,x,y,w,h):
                    seen[word] = "logo"
                elif speech is not None and abs(x-.5)>.16 and any(
                    abs(b[1]-.5)<.1 and abs(y-b[2])>max(.2,h) and h<.85*b[4] for b in boxes):
                    seen.setdefault(word,"screen")
        for word,kind in seen.items():
            text,n = re.subn(r"(?<!\S)"+re.escape(word)+r"(?!\S)", "", text,count=1)
            if n and kind=="screen":
                screen.append(dict(row,text=word))
            elif n:
                removed+=1
        if text.strip():
            cleaned.append(dict(row,text=" ".join(text.split())) if text!=row["text"] else row)
    moving = sum(any(max(s[i] for s in samples)-min(s[i] for s in samples)>.12
                     for i in (1,2)) for samples in marks.values())
    return cleaned,screen,removed,moving
