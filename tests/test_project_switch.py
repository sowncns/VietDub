import os
import sys
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)




class TestProjectSwitch(unittest.TestCase):


    def test_sync_segments_empty_clears_subtitle_layers(self):
        """Verify sync_segments_to_dub_subtitle_layers clears TS1 layers when segments list is empty."""
        from app.layers.timeline import Timeline, Track
        from app.layers.base import LayerType
        from app.layers.dub_subtitle import DubSubtitleLayer
        from app.layers.sync_bridge import sync_segments_to_dub_subtitle_layers

        tl = Timeline(duration=10.0)
        track = Track(name="TS1", type=LayerType.DUB_SUBTITLE, height=80)
        layer = DubSubtitleLayer(id="sub-1", start=1.0, end=3.0, text="Hello")
        track.layers.append(layer)
        tl.tracks.append(track)

        self.assertEqual(len(track.layers), 1)

        result = sync_segments_to_dub_subtitle_layers(tl, [])
        self.assertEqual(result, [])
        self.assertEqual(len(track.layers), 0)


if __name__ == "__main__":
    unittest.main()
