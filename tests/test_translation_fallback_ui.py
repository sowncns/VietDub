import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "app"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx2 as httpx
from openai import APIStatusError

from translation.errors import (
    BrowserBridgeConnectionError, BrowserExtensionDisconnectedError,
    TranslationConfigError, TranslationProviderError, TranslationValidationError, translation_failure_reason,
)


class TestTranslationFallbackUI(unittest.TestCase):
    @staticmethod
    def api_error(status):
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.test/v1/chat/completions"))
        error = TranslationProviderError("AI request failed; private API details stay in logs")
        error.__cause__ = APIStatusError("Server response", response=response, body=None)
        return error

    def test_failure_reason_uses_underlying_api_error_without_exposing_details(self):
        cases = [
            (self.api_error(401), "AI API authentication failed (HTTP 401)."),
            (self.api_error(403), "AI API access was denied (HTTP 403)."),
            (self.api_error(429), "AI API request or quota limit reached (HTTP 429)."),
            (self.api_error(503), "AI service is temporarily overloaded or unavailable (HTTP 503)."),
            (self.api_error(504), "AI service did not respond in time (HTTP 504)."),
            (self.api_error(500), "AI service returned a server error."),
            (TimeoutError("Read timed out"), "AI service did not respond within the time limit."),
            (TranslationConfigError("Missing secret API key"), "AI API key or model is not configured."),
            (TranslationValidationError("Missing ID 14"), "AI returned incomplete or invalid subtitles."),
            (RuntimeError("secret-key-123"), "AI translation failed for an unknown reason."),
            (BrowserBridgeConnectionError("Internal connection details"), "Could not connect the translation worker to Browser Bridge."),
            (BrowserExtensionDisconnectedError("No heartbeat"), "Browser Bridge is running, but the browser extension is not connected."),
        ]
        for error, expected in cases:
            with self.subTest(error=type(error).__name__, expected=expected):
                self.assertEqual(translation_failure_reason(error), expected)


    def test_remote_adapter_reports_reason_and_accepts_older_server_responses(self):
        from engines.remote_translator_adapter import RemoteTranslatorAdapter

        notice = translation_failure_reason(self.api_error(429))
        status = MagicMock()
        response = {"segments": [{"text": "Xin chào"}],
                    "translation_status": [["Google Translate", notice]]}
        with patch("engines.remote_translator_adapter.remote_api_post", return_value=response):
            segments = RemoteTranslatorAdapter().translate_segments([{"text": "你好"}], status_callback=status)
        self.assertEqual(segments, response["segments"])
        status.assert_called_once_with("Google Translate", notice)
        with patch("engines.remote_translator_adapter.remote_api_post", return_value={"segments": []}):
            self.assertEqual(RemoteTranslatorAdapter().translate_segments([], status_callback=status), [])


    def test_remote_server_preserves_reason_for_client_ui(self):
        from remote_api_server import CapCapRemoteHandler

        notice = translation_failure_reason(self.api_error(503))

        def translate(segments, **kwargs):
            kwargs["status_callback"]("Google Translate", notice)
            return [{"start": 0, "end": 1, "text": "Xin chào"}]

        handler = CapCapRemoteHandler.__new__(CapCapRemoteHandler)
        with patch("remote_api_server.translate_segments", side_effect=translate):
            response = handler._handle_translate_segments({"segments": [{"text": "你好"}]})
        self.assertEqual(response["translation_status"], [("Google Translate", notice)])
        self.assertEqual(response["segments"][0]["text"], "Xin chào")


if __name__ == "__main__":
    unittest.main()
