import sys
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import unittest
for folder in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parents[1] / "app"):
    sys.path.insert(0, str(folder))
from app.output_geometry import resolve_output_dimensions, normalize_canvas


class OutputGeometryTests(unittest.TestCase):

    def test_subtitle_output_font_size_survives_fit_fill_transform(self):
        from app.subtitle_presentation import canvas_to_source
        for mode in ("fit", "fill"):
            for canvas in ((1080, 1920), (1080, 1080), (1280, 720)):
                scale = (min if mode == "fit" else max)(canvas[0] / 1920, canvas[1] / 1080)
                style = canvas_to_source(dict(font_size=61), (1920, 1080), canvas, mode)
                self.assertAlmostEqual(style["font_size"] * scale, 61, delta=scale / 2 + .01)
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.application = QApplication.instance() or QApplication([])


    def test_source_ratio_is_preserved_at_lower_quality(self):
        self.assertEqual(resolve_output_dimensions(2400, 1800, "720p"), (960, 720))
        self.assertEqual(resolve_output_dimensions(1800, 2400, "1080p"), (1080, 1440))
        self.assertEqual(resolve_output_dimensions(2000, 2000, "1080p"), (1080, 1080))
        self.assertEqual(resolve_output_dimensions(640, 480, "1080p"), (None, None))

    def test_custom_ratio_and_exact_size_have_distinct_quality_rules(self):
        self.assertEqual(resolve_output_dimensions(3840, 2160, "720p", "3:2"), (1080, 720))
        self.assertEqual(resolve_output_dimensions(3840, 2160, "source", "3:2"), (3240, 2160))
        self.assertEqual(resolve_output_dimensions(640, 480, "720p", "size:1200x1600"), (1200, 1600))
        self.assertEqual(normalize_canvas("1200 × 1600"), "size:1200x1600")
        for value in ("0:1", "NaN:2", "1:0", "1:1000", "1921x1080", "20000x20000"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_canvas(value)
