"""Opt-in PostgreSQL transport for cropped video subtitles."""
import os
import hashlib
import json
import time
import uuid
from itertools import islice
from pathlib import Path

import cv2
import numpy as np


def connect():
    import psycopg
    return psycopg.connect(os.environ["VIETDUB_PG_DSN"], autocommit=True,
                           connect_timeout=8, options="-c statement_timeout=15000")


def cache_key(image: bytes, quality: str, language: str) -> str:
    digest = hashlib.sha256()
    digest.update(b"vietdub-ocr-cache-v1\0")
    digest.update(str(quality).encode())
    digest.update(b"\0")
    digest.update(str(language).encode())
    digest.update(b"\0")
    digest.update(image)
    return digest.hexdigest()


def exchange(db, images, params, cancel):
    from psycopg.types.json import Jsonb
    size = sum(map(len, images))
    if size > 4194304:
        if len(images) == 1:
            raise ValueError("OCR crop exceeds 4 MiB. Select a smaller subtitle area.")
        mid = len(images) // 2
        return (exchange(db, images[:mid], params, cancel)
                + exchange(db, images[mid:], params, cancel))
    if cancel and cancel():
        raise InterruptedError("canceled")
    job = uuid.uuid4()
    db.execute("SELECT vietdub_reserve(%s,%s)", (job, size))
    try:
        db.execute("UPDATE vietdub_jobs SET images=%s,params=%s WHERE id=%s",
                   (images, Jsonb(params), job))
        deadline = time.monotonic() + 180
        delay = .15
        while time.monotonic() < deadline:
            if cancel and cancel():
                raise InterruptedError("canceled")
            row = db.execute("SELECT result FROM vietdub_jobs WHERE id=%s", (job,)).fetchone()
            if not row:
                raise RuntimeError("OCR job expired")
            if row[0] is not None:
                if "error" in row[0]:
                    raise RuntimeError(row[0]["error"])
                return row[0]["frames"]
            time.sleep(delay)
            delay = min(1, delay * 1.5)
        raise TimeoutError("VPS OCR timeout")
    finally:
        db.execute("DELETE FROM vietdub_jobs WHERE id=%s", (job,))


def remote_frames(samples, quality, language, stats, cancel):
    from ocr_processor import _LocatedLines
    source = iter(samples)
    with connect() as db:
        while group := list(islice(source, 8)):
            images = []
            for _, _, crop in group:
                if crop is not None:
                    ok, png = cv2.imencode(".png", crop, [cv2.IMWRITE_PNG_COMPRESSION, 3])
                    if not ok:
                        raise ValueError("PNG encoding failed")
                    images.append(png.tobytes())
            if images:
                started = time.monotonic()
                params = dict(quality=quality, language=language)
                keys = [cache_key(image, quality, language) for image in images]
                cached = {}
                if os.getenv("OCR_SERVER_CACHE", "1").strip().lower() not in ("0", "false", "no"):
                    try:
                        rows = db.execute(
                            "SELECT key,result FROM vietdub_ocr_cache WHERE key = ANY(%s)",
                            (keys,),
                        ).fetchall()
                        cached = {row[0]: row[1] for row in rows}
                    except Exception:
                        # Older VPS installations have no cache table yet.
                        cached = {}
                missing = [(index, image) for index, (key, image) in enumerate(zip(keys, images))
                           if key not in cached]
                generated = {}
                if missing:
                    generated_rows = exchange(db, [image for _, image in missing], params, cancel)
                    generated = {index: row for (index, _), row in zip(missing, generated_rows)}
                    if os.getenv("OCR_SERVER_CACHE", "1").strip().lower() not in ("0", "false", "no"):
                        try:
                            from psycopg.types.json import Jsonb
                            db.executemany(
                                "INSERT INTO vietdub_ocr_cache(key,result) VALUES(%s,%s) "
                                "ON CONFLICT (key) DO UPDATE SET result=EXCLUDED.result, created=now()",
                                [(keys[index], Jsonb(row)) for index, row in generated.items()],
                            )
                        except Exception:
                            pass
                data = [cached.get(key, generated[index]) for index, key in enumerate(keys)]
                if len(data) != len(images):
                    raise ValueError("Incomplete remote OCR")
                elapsed = time.monotonic() - started
                stats["ocr_inference"] += elapsed
                stats["ocr_inference_samples"].extend([elapsed / len(images)] * len(images))
                results = iter(data)
            for timestamp, kind, crop in group:
                result = None
                if crop is not None:
                    texts, scores, boxes = next(results)
                    lines = _LocatedLines()
                    lines.extend(texts)
                    lines.regions = [tuple(box) for box in boxes]
                    result = lines, scores
                yield timestamp, kind, result


def recognize(engine, images, params):
    from ocr_processor import ocr_frame
    from ocr_quality import DETECTOR_SIZES
    frames = []
    for image in images:
        crop = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
        if crop is None:
            raise ValueError("Invalid PNG")
        lines, scores = ocr_frame(engine, crop, detector_size=DETECTOR_SIZES[params["quality"]],
                                  language=params["language"], return_scores=True)
        frames.append((list(lines), scores, getattr(lines, "regions", [])))
    return frames


def work_one(db, engine):
    from psycopg.types.json import Jsonb
    import traceback
    with db.transaction():
        row = db.execute("""SELECT id,images,params FROM vietdub_jobs
            WHERE images IS NOT NULL AND created > now() - interval '5 minutes'
            ORDER BY created LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if not row:
            return False
        job, images, params = row
        try:
            result = {"frames": recognize(engine, images, params)}
        except Exception as exc:
            traceback.print_exc()
            result = {"error": "VPS OCR failed: " + type(exc).__name__}
        db.execute("UPDATE vietdub_jobs SET images=NULL,result=%s WHERE id=%s",
                   (Jsonb(result), job))
    return True


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    args = parser.parse_args()
    with connect() as db:
        if args.init:
            db.execute((Path(__file__).resolve().parents[1] / "scripts/ocr_queue.sql").read_text())
        else:
            from ocr_processor import _load_ocr_engine
            engine = _load_ocr_engine(backend="rapidocr")
            cleanup = 0
            while True:
                if time.monotonic() >= cleanup:
                    db.execute("DELETE FROM vietdub_jobs WHERE created < now() - interval '5 minutes'")
                    cleanup = time.monotonic() + 60
                if not work_one(db, engine):
                    time.sleep(.3)
