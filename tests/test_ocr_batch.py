import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import ocr_batch as batch


class BatchTests(unittest.TestCase):
    def test_parallel_windows_preserve_timestamps_and_partial_tail(self):
        import threading
        barrier = threading.Barrier(2, timeout=5)
        rows = [(3.5, "ocr", 1), (12.5, "repeat", None), (13.5, "ocr", 2),
                (18.5, "blank", None), (23.5, "ocr", 3)]
        def recognize(group):
            if group[0][0] < 23.5:
                barrier.wait()
            return group, {}
        result = list(batch.parallel_chunks(iter(rows), 3.5, recognize, 2, print, None, False))
        self.assertEqual([group for group, _ in result], [rows[:2], rows[2:4], rows[4:]])

    def test_parallel_cancel_before_dispatch(self):
        with self.assertRaises(InterruptedError):
            list(batch.parallel_chunks([(0, "ocr", 1)], 0, self.fail, 10, print, lambda: True, True))

    def test_limits(self):
        for gb, expected in [(4, 2), (6, 4), (8, 8), (12, 16), (24, 16)]:
            self.assertEqual(batch.batch_limit(gb*1024 - 1024, gb*1024, 8192, 224), expected)
        self.assertEqual(batch.batch_limit(700, 8192, 4096, 224), 1)
        self.assertEqual(batch.batch_limit(4096, 8192, 700, 224), 1)
        self.assertEqual(batch.batch_limit(1800, 4096, 4096, 736), 1)

    def test_prefetch_closes_on_cancel(self):
        read = []
        closed = []
        def source():
            try:
                for i in range(100):
                    read.append(i)
                    yield i
            finally:
                closed.append(True)
        it = batch.prefetch(source(), 4)
        self.assertEqual(next(it), 0)
        it.close()
        self.assertLessEqual(len(read), 8)
        self.assertEqual(closed, [True])

    def test_reader_failure_propagates(self):
        def broken():
            yield 1
            raise OSError("decode")
        with self.assertRaises(OSError):
            list(batch.prefetch(broken(), 1))

    def scan(self, trial, limit=2, count=13, budget=None):
        self.log = []
        source = [(i, "ocr", i) if i != 2 else (i, "repeat", None) for i in range(count)]
        with patch.object(batch.time, "perf_counter", side_effect=[0, 10, 10, 14, 14, 16]):
            rows = list(batch.calibrated_frames(source, limit, self.single, trial,
                                                self.log.append, budget or (lambda: limit)))
        self.assertEqual([row[:3] for row in rows], source)
        for _, _, crop, ready in rows:
            if ready is not None:
                self.assertEqual(ready, self.single(crop))
        return rows

    @staticmethod
    def single(i):
        return [str(i)], [.97]

    def test_order_skips_and_short_tail(self):
        rows = self.scan(lambda crops: list(map(self.single, crops)))
        self.assertIsNotNone(rows[4][-1])
        self.assertIsNone(rows[2][-1])
        self.assertIsNone(rows[-1][-1])

    def test_wrong_text_and_missing_outputs_disable_batches(self):
        for trial in (lambda crops: [], lambda crops: [(["x"], [.97])] * len(crops)):
            rows = self.scan(trial)
            self.assertIsNone(rows[4][-1])
        self.assertFalse(batch.equivalent([(["ok"], [.9599])], [(["ok"], [.96])]))

    def test_out_of_memory_retries_current_group(self):
        def trial(crops):
            if crops[0] >= 4:
                raise MemoryError()
            return list(map(self.single, crops))
        rows = self.scan(trial)
        self.assertIsNone(rows[4][-1])
        self.assertIn("MemoryError", self.log[-1])

    def test_runtime_memory_pressure(self):
        rows = self.scan(lambda crops: list(map(self.single, crops)), count=150, budget=lambda: 1)
        self.assertIsNotNone(rows[8][-1])
        self.assertIsNone(rows[140][-1])

    def test_recalibrate_when_another_worker_finishes(self):
        rows = self.scan(lambda crops: list(map(self.single, crops)), limit=1, count=150, budget=lambda: 2)
        self.assertIsNone(rows[8][-1])
        self.assertIsNotNone(rows[140][-1])


if __name__ == "__main__":
    unittest.main()
