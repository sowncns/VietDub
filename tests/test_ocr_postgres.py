import os
import sys
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))


@unittest.skipUnless(os.getenv("VIETDUB_TEST_DSN"), "Requires isolated PostgreSQL")
class QueueTest(unittest.TestCase):
    def test_roundtrip_and_limit(self):
        import numpy as np
        import psycopg
        import ocr_postgres as pg
        from ocr_processor import _LocatedLines
        schema = "test_" + uuid.uuid4().hex
        dsn = os.environ["VIETDUB_TEST_DSN"]
        with psycopg.connect(dsn, autocommit=True) as db, psycopg.connect(dsn, autocommit=True) as worker:
            db.execute("CREATE SCHEMA " + schema)
            self.addCleanup(self.drop_schema, dsn, schema)
            for conn in (db, worker):
                conn.execute("SET search_path TO " + schema)
            db.execute((Path(__file__).resolve().parents[1] / "scripts/ocr_queue.sql").read_text())
            def serve():
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    if pg.work_one(worker, None):
                        return
                    time.sleep(.02)
                self.fail("no job")
            def fake(engine, crop, **kw):
                lines = _LocatedLines()
                lines.append(str(crop[0, 0, 0]))
                lines.regions = [("A", .5, .5, .3, .1)]
                return lines, [.98]
            samples = [(0, "ocr", np.zeros((10, 10, 3), np.uint8)), (1, "repeat", None),
                       (2, "ocr", np.ones((10, 10, 3), np.uint8))]
            stats = dict(ocr_inference=0, ocr_inference_samples=[])
            from contextlib import nullcontext
            with patch.object(pg, "connect", return_value=nullcontext(db)), patch("ocr_processor.ocr_frame", fake), ThreadPoolExecutor(1) as pool:
                task = pool.submit(serve)
                rows = list(pg.remote_frames(samples, "standard", "auto", stats, None))
                task.result()
            self.assertEqual([r[2][0][0] if r[2] else None for r in rows], ["0", None, "1"])
            self.assertEqual(rows[0][2][0].regions[0][1], .5)
            db.execute("UPDATE vietdub_usage SET bytes=20000000000")
            with self.assertRaisesRegex(psycopg.Error, "monthly"):
                pg.exchange(db, [b"image"], {}, None)
            self.assertEqual(db.execute("SELECT count(*) FROM vietdub_jobs").fetchone()[0], 0)

    @staticmethod
    def drop_schema(dsn, schema):
        import psycopg
        with psycopg.connect(dsn, autocommit=True) as db:
            db.execute("DROP SCHEMA " + schema + " CASCADE")
