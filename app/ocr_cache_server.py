"""Optional shared OCR cache client for the VietDub server.

The desktop app keeps working when the server route is unavailable. The
backend contract is documented in docs/ocr-cache-api.md.
"""
from __future__ import annotations

import os
import time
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

    def store(self, items: dict[str, Any]) -> bool:
        if not self.enabled or not items:
            return False
        try:
            for attempt in range(2):
                response = self.session.post(
                    self.base_url + "/store",
                    json={"items": items},
                    timeout=(3, 10),
                    headers={"User-Agent": "VietDub-Studio/1.0"},
                    allow_redirects=False,
                )
                if response.status_code != 429 or attempt:
                    break
                time.sleep(61)
            if response.status_code != 200:
                return False
            result = response.json()
            return (isinstance(result, dict) and result.get("ok") is True
                    and result.get("stored") == len(items))
        except (OSError, requests.RequestException, ValueError):
            return False
