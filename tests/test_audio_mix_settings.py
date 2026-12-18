import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "app"):
    sys.path.insert(0, str(directory))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class AudioMixSettingsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / "settings.ini")


    def test_new_track_uses_default_and_existing_project_volume_is_preserved(self):
        from app.layers.timeline import Timeline
        from app.layers.sync_bridge import ensure_v1_a1_tracks
        timeline = Timeline(duration=5)
        ensure_v1_a1_tracks(timeline, "video.mp4", 5, original_volume=23)
        track = next(t for t in timeline.tracks if t.name == "A1 Audio")
        self.assertEqual(track.metadata["_volume"], 23)
        track.metadata["_volume"] = 77
        ensure_v1_a1_tracks(timeline, "video.mp4", 5, original_volume=23)
        self.assertEqual(track.metadata["_volume"], 77)
