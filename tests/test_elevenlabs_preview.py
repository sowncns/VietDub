"""ElevenLabs voices do not require local Piper downloads."""


from __future__ import annotations

import os
import sys
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")



from app.services.resource_download_service import ResourceDownloadService


class TestElevenLabsPreview(unittest.TestCase):
    def setUp(self):
        self.service = ResourceDownloadService(workspace_root=PROJECT_ROOT)

    def test_resource_download_service_recognizes_elevenlabs(self):
        # 1. is_resource_installed recognition
        self.assertTrue(self.service.is_resource_installed("voice:elevenlabs"))
        self.assertTrue(self.service.is_resource_installed("voice:elevenlabs:voice_123"))
        self.assertTrue(self.service.is_resource_installed("voice:elevenlabs:rachel"))

        # 2. validate_piper_voice_runtime exemption
        self.assertEqual(self.service.validate_piper_voice_runtime("elevenlabs:voice_123"), [])
        self.assertEqual(self.service.validate_piper_voice_runtime("elevenlabs:rachel"), [])


if __name__ == "__main__":
    unittest.main()
