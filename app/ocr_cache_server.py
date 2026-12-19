"""Optional shared OCR cache client for the VietDub server.

The desktop app keeps working when the server route is unavailable. The
backend contract is documented in docs/ocr-cache-api.md.
"""
from __future__ import annotations

import os
from typing import Any

import requests


class SharedOcrCache:
    def __init__(self) -> None:
        self.base_url = os.getenv(
            "VIETDUB_OCR_CACHE_URL",
            "https://tool.igourmet.io.vn/v1/training/ocr-cache",
        ).rstrip("/")
        self.enabled = os.getenv("OCR_IGOURMET_CACHE", "0").strip().lower() in {
            "1", "true", "yes", "on"
        }
        self.session = requests.Session()

    def lookup(self, keys: list[str]) -> dict[str, Any]:
        if not self.enabled or not keys:
            return {}
        try:
            response = self.session.post(
                self.base_url + "/lookup",
                json={"keys": keys},
                timeout=(3, 10),
                headers={"User-Agent": "VietDub-Studio/1.0"},
            )
            if response.status_code in (404, 405):
                self.enabled = False
                return {}
            response.raise_for_status()
            items = response.json().get("items", {})
            return items if isinstance(items, dict) else {}
        except (OSError, requests.RequestException, ValueError):
            return {}

    def store(self, items: dict[str, Any]) -> None:
        if not self.enabled or not items:
            return
        try:
            response = self.session.post(
                self.base_url + "/store",
                json={"items": items},
                timeout=(3, 10),
                headers={"User-Agent": "VietDub-Studio/1.0"},
            )
            if response.status_code in (404, 405):
                self.enabled = False
                return
            response.raise_for_status()
        except (OSError, requests.RequestException, ValueError):
            return
