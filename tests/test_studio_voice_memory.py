import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from desktop_ui import worker
from services.speaker_identity import DIMENSION, MODEL_ID


class StudioVoiceMemory(unittest.TestCase):
    def test_pronunciation_is_project_local_and_non_cascading(self):
        ws = {"pronunciations": [{"key": "AI", "value": "ây ai"}, {"key": "ây", "value": "A"}]}
        self.assertEqual(worker.spoken_text(ws, "AI!"), "ây ai!")
        self.assertEqual(worker.spoken_text({}, "AI!"), "AI!")

    def test_cross_episode_requires_confirmation_and_isolates_series(self):
        sample = dict(model=MODEL_ID, vector=[1.] + [0.] * (DIMENSION - 1),
                      seconds=5, fingerprint="a" * 64)
        with TemporaryDirectory() as tmp, patch.object(worker, "ROOT", Path(tmp)):
            opts = {"series": "Phim A"}
            worker.series_voices(opts, {"S1": sample})
            self.assertFalse(list(Path(tmp).iterdir()))
            worker.series_voices(dict(opts, confirm={"S1": "Lan"}), {"S1": sample})
            match = worker.series_voices({"series": " phim a "}, {"S2": sample})
            self.assertEqual(match["matches"]["S2"]["character"], "Lan")
            other = worker.series_voices({"series": "Phim B"}, {"S2": sample})
            self.assertEqual(other["matches"]["S2"]["status"], "no_reference")
