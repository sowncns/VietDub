import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import vad_processor as vad
from services import resource_download_service as resources


class SileroTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "bin" / "silero_vad.onnx"
        self.path.parent.mkdir()
        self.service = resources.ResourceDownloadService(str(root))
        self.good = b"a" * 120000
        self.enterContext(patch.object(resources.ResourceDownloadService, "SILERO_VAD_SHA256",
                                       hashlib.sha256(self.good).hexdigest()))
        self.enterContext(patch.object(resources, "bin_path", return_value=str(self.path)))
        self.enterContext(patch.object(vad, "workspace_root", return_value=str(root)))
        self.enterContext(patch.object(vad, "_RETRY_AFTER", 0.0))
        self.request = self.enterContext(patch.object(resources.requests, "get"))
        self.response = self.request.return_value.__enter__.return_value
        self.response.headers = {}

    def test_corrupt_model_repaired(self):
        self.path.write_bytes(b"x" * len(self.good))
        self.assertFalse(self.service.is_resource_installed("sensevoice:vad"))
        self.response.iter_content.return_value = [self.good]
        self.assertEqual(vad.ensure_silero_model(), str(self.path))
        self.assertTrue(self.service.is_resource_installed("sensevoice:vad"))

    def test_bad_download_preserves_existing_model(self):
        self.path.write_bytes(self.good)
        self.response.iter_content.return_value = [b"broken"]
        with self.assertRaisesRegex(RuntimeError, "SHA-256"):
            self.service.download_resource("sensevoice:vad")
        self.assertEqual(self.path.read_bytes(), self.good)
        self.assertFalse(list(self.path.parent.glob("*.part")))

    def test_offline_retry_and_manual_recovery(self):
        self.request.side_effect = OSError("offline")
        with patch.object(vad.time, "monotonic", return_value=100) as clock:
            with self.assertRaises(OSError):
                vad.ensure_silero_model()
            attempts = self.request.call_count
            with self.assertRaises(RuntimeError):
                vad.ensure_silero_model()
            self.assertEqual(self.request.call_count, attempts)
            clock.return_value = 161
            with self.assertRaises(OSError):
                vad.ensure_silero_model()
            self.assertGreater(self.request.call_count, attempts)
            self.path.write_bytes(self.good)
            self.assertEqual(vad.ensure_silero_model(), str(self.path))
