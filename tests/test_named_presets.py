import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
from pathlib import Path
import unittest
for directory in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parents[1] / "app"):
    sys.path.insert(0, str(directory))


class NamedPresetTests(unittest.TestCase):
    def test_custom_prompt_always_gets_output_language_and_numbered_contract(self):
        from app.translation.prompt_builder import build_translation_messages
        system, user = build_translation_messages(source_texts=["a", "b"], translated_texts=None,
            src_lang="en", target_lang="vi", custom_system_prompt="Use friendly language")
        self.assertIn("Use friendly language", system)
        self.assertIn("Output language: vi", system)
        self.assertIn("exactly 2 numbered lines", system)
        self.assertEqual(user, "1. a\n2. b")
