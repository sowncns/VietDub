#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_preview_transport.py

Unit tests for preview transport, exact/keyframe seeking, timeline clock,
and TimeWarpService synchronization.
"""

from __future__ import annotations

import os
import sys
import unittest

# Ensure project root and app are in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.services.time_warp_service import TimeWarpService


class TestPreviewTransport(unittest.TestCase):
    """Test transport synchronization, freeze mapping, and seek flags."""


    def test_time_warp_freeze_mapping(self):
        """Verify timeline-to-media time mapping with freeze frame warps."""
        warps = [{"time": 2.0, "duration": 1.0}]
        # Within the freeze interval (2.0s to 3.0s on timeline), media stays locked at anchor 2.0s
        self.assertEqual(TimeWarpService.timeline_to_media_time(2.5, warps), 2.0)
        # After the freeze interval, media resumes (3.5s timeline - 1.0s freeze = 2.5s media)
        self.assertEqual(TimeWarpService.timeline_to_media_time(3.5, warps), 2.5)

    def test_time_warp_multiple_freezes(self):
        """Verify mapping with multiple sequential freeze intervals."""
        warps = [
            {"time": 1.0, "duration": 0.5},  # Timeline [1.0, 1.5] -> Media 1.0
            {"time": 3.0, "duration": 1.0},  # Timeline [3.5, 4.5] -> Media 3.0
        ]
        self.assertEqual(TimeWarpService.timeline_to_media_time(0.5, warps), 0.5)
        self.assertEqual(TimeWarpService.timeline_to_media_time(1.2, warps), 1.0)
        self.assertEqual(TimeWarpService.timeline_to_media_time(2.0, warps), 1.5)
        self.assertEqual(TimeWarpService.timeline_to_media_time(4.0, warps), 3.0)
        self.assertEqual(TimeWarpService.timeline_to_media_time(5.0, warps), 3.5)


if __name__ == "__main__":
    unittest.main()
