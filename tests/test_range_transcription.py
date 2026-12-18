import os
import sys
import unittest
from unittest.mock import MagicMock, patch


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)



import ocr_processor


class TestOcrProcessorBackendSelection(unittest.TestCase):
    @patch("ocr_processor.subprocess.run")
    @patch("ocr_processor._open_video")
    @patch("ocr_processor._load_ocr_engine")
    def test_transcribe_video_ocr_passes_backend(self, mock_load, mock_open, mock_subp):
        mock_subp.return_value = MagicMock(stderr="Duration: 00:00:10.00, start: 0.000000")
        mock_cap_obj = MagicMock()
        mock_cap_obj.get.return_value = 25.0
        mock_cap_obj.isOpened.return_value = True
        mock_cap_obj.read.return_value = (False, None)
        mock_open.return_value = mock_cap_obj
        mock_load.return_value = MagicMock()

        # Test with ocr_backend
        ocr_processor.transcribe_video_ocr("dummy.mp4", ocr_backend="winocr", language="zh", fps=1.0)
        mock_load.assert_called_with(backend="winocr", lang="zh")

        # Test with backend alias
        ocr_processor.transcribe_video_ocr("dummy.mp4", backend="rapidocr", language="en", fps=1.0)
        mock_load.assert_called_with(backend="rapidocr", lang="en")


if __name__ == "__main__":
    unittest.main()
