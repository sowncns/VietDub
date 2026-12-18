"""Unit and synthetic audio alignment tests for Hybrid OCR + STT."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "app"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import soundfile as sf

from app.services.hybrid_transcript import (
    compare_ocr_and_stt,
    dedupe_ocr_segments,
    hybrid_backup_path,
    load_hybrid_backup,
    load_source_transcript,
    merge_hybrid_clusters,
    save_hybrid_backup,
    save_source_transcript,
    source_cache_path,
    text_similarity,
)


def _write_synthetic_speech_wav(path: Path, *, duration: float = 7.0, sr: int = 16000) -> Path:
    """Create a 16 kHz mono WAV with clear sine speech bursts on [1.0, 2.0] and [5.0, 6.0] and silence elsewhere."""
    n_samples = int(round(duration * sr))
    samples = np.zeros(n_samples, dtype=np.float32)
    t_axis = np.arange(n_samples, dtype=np.float32) / float(sr)
    sine = 0.25 * np.sin(2.0 * np.pi * 440.0 * t_axis)

    for start_s, end_s in ((1.0, 2.0), (5.0, 6.0)):
        i0 = int(round(start_s * sr))
        i1 = int(round(end_s * sr))
        samples[i0:i1] = sine[i0:i1]

    sf.write(str(path), samples, sr)
    return path


class TestTextSimilarityAndOcrDedupe:
    def test_text_similarity_cjk_and_latin(self):
        assert text_similarity("你好世界", "你好，世界！") == 1.0

        sim_close = text_similarity("你好世界", "你好世界啊")
        sim_diff = text_similarity("你好世界", "完全不同")
        assert sim_close > 0.75
        assert sim_diff < 0.3
        assert sim_close > sim_diff

        assert text_similarity("Hello, world!", "hello world") == 1.0
        assert text_similarity("Xin chào, thế giới!", "Xin chào thế giới") == 1.0
        assert text_similarity("Xin chào", "Tạm biệt") < 0.4
        assert text_similarity("", "hello") == 0.0

    def test_dedupe_ocr_segments_collapses_consecutive_duplicates(self):
        raw = [
            {"start": 0.5, "end": 1.0, "text": "你好世界"},
            {"start": 1.1, "end": 1.6, "text": "你好世界！"},
            {"start": 1.8, "end": 2.3, "text": "你好世界"},
            # Gap > 0.35s should not merge
            {"start": 3.0, "end": 3.5, "text": "你好世界"},
            # Different text within gap should not merge
            {"start": 3.6, "end": 4.2, "text": "完全不同的台词"},
        ]
        deduped = dedupe_ocr_segments(raw, max_gap=0.35)
        assert len(deduped) == 3
        assert deduped[0]["start"] == 0.5
        assert deduped[0]["end"] == 2.3
        # Longer variant preserved during merge
        assert deduped[0]["text"] == "你好世界！"
        assert deduped[1] == {"start": 3.0, "end": 3.5, "text": "你好世界"}
        assert deduped[2] == {"start": 3.6, "end": 4.2, "text": "完全不同的台词"}


class TestCompareOcrAndStt:
    def test_five_group_alignment_with_real_audio_bursts(self, tmp_path):
        wav = _write_synthetic_speech_wav(tmp_path / "audio.wav")

        ocr_segments = [
            # [1.0, 2.0]: 1 OCR cue aligned to 2 STT cues (1-to-2 split + agreement)
            {"start": 1.0, "end": 2.0, "text": "Hello world today"},
            # [3.0, 4.0]: silent region -> ocr_only_screen
            {"start": 3.0, "end": 4.0, "text": "CHAPTER 1"},
            # [5.0, 6.0]: speech burst in WAV, missed by STT -> ocr_only_speech
            {"start": 5.0, "end": 6.0, "text": "Hidden speech line"},
            # [7.5, 8.5]: conflicting text with STT
            {"start": 7.5, "end": 8.5, "text": "Buy the blue car"},
        ]
        stt_segments = [
            {"start": 1.0, "end": 1.45, "text": "Hello"},
            {"start": 1.5, "end": 2.0, "text": "world today"},
            {"start": 7.5, "end": 8.5, "text": "Where is the train"},
            {"start": 10.0, "end": 11.0, "text": "Wait for me"},
        ]

        result = compare_ocr_and_stt(
            ocr_segments,
            stt_segments,
            audio_path=str(wav),
            primary_source="ocr",
        )

        assert result["total_clusters"] == 5
        assert result["counts"] == {
            "conflict": 1,
            "stt_only": 1,
            "ocr_only_speech": 1,
            "ocr_only_screen": 1,
            "agreed": 1,
        }

        by_group = {c["group"]: c for c in result["clusters"]}

        agreed = by_group["agreed"]
        assert len(agreed["ocr_cues"]) == 1
        assert len(agreed["stt_cues"]) == 2
        assert agreed["similarity"] == 1.0
        assert agreed["default_choice"] == "ocr_text_stt_timing"
        assert agreed["needs_review"] is False

        screen = by_group["ocr_only_screen"]
        assert screen["ocr_text"] == "CHAPTER 1"
        assert screen["default_choice"] == "skip_screen_text"
        assert screen["needs_review"] is False

        ocr_speech = by_group["ocr_only_speech"]
        assert ocr_speech["ocr_text"] == "Hidden speech line"
        assert ocr_speech["default_choice"] == "use_ocr"
        assert ocr_speech["needs_review"] is True

        conflict = by_group["conflict"]
        assert conflict["default_choice"] == "use_ocr"
        assert conflict["needs_review"] is True

        stt_only = by_group["stt_only"]
        assert stt_only["stt_text"] == "Wait for me"
        assert stt_only["default_choice"] == "use_stt"
        assert stt_only["needs_review"] is True

    def test_back_to_back_sentences_do_not_snowball_and_preserve_splits(self):
        ocr_segments = [
            {"start": 0.0, "end": 2.0, "text": "First sentence"},
            # 0.15s boundary overlap with STT[0], 2-to-1 split on STT[1]
            {"start": 1.85, "end": 3.0, "text": "Second part one"},
            {"start": 3.0, "end": 4.0, "text": "part two"},
            # 0.0s gap to next sentence, 1-to-2 split on STT[2..3]
            {"start": 4.0, "end": 6.0, "text": "Third line split"},
            {"start": 6.0, "end": 8.0, "text": "Fourth sentence"},
        ]
        stt_segments = [
            {"start": 0.0, "end": 2.0, "text": "First sentence"},
            {"start": 2.0, "end": 4.0, "text": "Second part one part two"},
            # 0.15s boundary overlap with OCR[2]
            {"start": 3.85, "end": 5.0, "text": "Third line"},
            {"start": 5.0, "end": 6.0, "text": "split"},
            {"start": 6.0, "end": 8.0, "text": "Fourth sentence"},
        ]

        result = compare_ocr_and_stt(ocr_segments, stt_segments)

        assert result["total_clusters"] == 4
        assert result["counts"]["agreed"] == 4
        assert result["counts"]["conflict"] == 0

        clusters = result["clusters"]
        assert [(len(c["ocr_cues"]), len(c["stt_cues"])) for c in clusters] == [
            (1, 1),
            (2, 1),
            (1, 2),
            (1, 1),
        ]
        assert [c["ocr_text"] for c in clusters] == [
            "First sentence",
            "Second part one part two",
            "Third line split",
            "Fourth sentence",
        ]

    def test_unmatched_tolerance_fallback_aligns_one_to_one_without_chaining(self):
        ocr_segments = [
            {"start": 0.0, "end": 1.0, "text": "Alpha line"},
            # Shifted 0.20s before STT[1], zero overlap, within default tolerance=0.30
            {"start": 1.2, "end": 2.0, "text": "Beta line"},
            {"start": 3.0, "end": 4.0, "text": "Gamma line"},
        ]
        stt_segments = [
            {"start": 0.0, "end": 1.0, "text": "Alpha line"},
            {"start": 2.2, "end": 3.0, "text": "Beta line"},
            {"start": 3.0, "end": 4.0, "text": "Gamma line"},
        ]

        result = compare_ocr_and_stt(ocr_segments, stt_segments, tolerance=0.30)

        assert result["total_clusters"] == 3
        assert result["counts"]["agreed"] == 3
        for cluster in result["clusters"]:
            assert len(cluster["ocr_cues"]) == 1
            assert len(cluster["stt_cues"]) == 1
        assert [c["ocr_text"] for c in result["clusters"]] == [
            "Alpha line",
            "Beta line",
            "Gamma line",
        ]

    def test_cjk_dominant_drops_ocr_edge_garbage_but_keeps_title_cards(self):
        ocr_segments = [
            {"start": 0.0, "end": 1.0, "text": "你好世界"},
            {"start": 1.5, "end": 2.5, "text": "今天天气很好"},
            {"start": 3.0, "end": 4.0, "text": "我们出发吧"},
            # OCR edge garbage overlapping genuine CJK STT dialogue
            {"start": 5.0, "end": 6.0, "text": "1"},
            {"start": 6.5, "end": 7.5, "text": "11"},
            {"start": 8.0, "end": 9.0, "text": "€"},
            {"start": 9.5, "end": 10.5, "text": "「"},
            {"start": 11.0, "end": 12.0, "text": "WAN 4"},
            {"start": 12.5, "end": 13.5, "text": "FL-1 L1"},
            # Real English title card should still be kept
            {"start": 15.0, "end": 16.0, "text": "CHAPTER 1"},
        ]
        stt_segments = [
            {"start": 0.0, "end": 1.0, "text": "你好世界"},
            {"start": 1.5, "end": 2.5, "text": "今天天气很好"},
            {"start": 3.0, "end": 4.0, "text": "我们出发吧"},
            {"start": 5.0, "end": 6.0, "text": "第一句台词"},
            {"start": 6.5, "end": 7.5, "text": "第二句台词"},
            {"start": 8.0, "end": 9.0, "text": "第三句台词"},
            {"start": 9.5, "end": 10.5, "text": "第四句台词"},
            {"start": 11.0, "end": 12.0, "text": "第五句台词"},
            {"start": 12.5, "end": 13.5, "text": "第六句台词"},
        ]

        result = compare_ocr_and_stt(ocr_segments, stt_segments)

        assert result["counts"] == {
            "conflict": 0,
            "stt_only": 6,
            "ocr_only_speech": 0,
            "ocr_only_screen": 1,
            "agreed": 3,
        }
        screen_clusters = [c for c in result["clusters"] if c["group"] == "ocr_only_screen"]
        assert [c["ocr_text"] for c in screen_clusters] == ["CHAPTER 1"]

    def test_compare_skips_wav_when_no_ocr_only_clusters(self, tmp_path):
        wav = _write_synthetic_speech_wav(tmp_path / "audio.wav")
        ocr_segments = [
            {"start": 1.0, "end": 2.0, "text": "Hello world"},
            {"start": 3.0, "end": 4.0, "text": "Second line"},
        ]
        stt_segments = [
            {"start": 1.0, "end": 2.0, "text": "Hello world"},
            {"start": 3.0, "end": 4.0, "text": "Second line"},
        ]

        with (
            patch("app.services.hybrid_transcript._extract_audio_speech_intervals") as mock_full_wav,
            patch("app.services.hybrid_transcript._extract_audio_speech_intervals_for_spans") as mock_span_wav,
        ):
            result = compare_ocr_and_stt(ocr_segments, stt_segments, audio_path=str(wav))

        assert result["counts"]["agreed"] == 2
        mock_full_wav.assert_not_called()
        mock_span_wav.assert_not_called()

    def test_dialogue_dense_audio_does_not_misclassify_spoken_ocr_as_screen_text(self, tmp_path):
        sr = 16000
        duration = 6.0
        n_samples = int(round(duration * sr))
        samples = np.zeros(n_samples, dtype=np.float32)
        t_axis = np.arange(n_samples, dtype=np.float32) / float(sr)
        tone = np.sin(2.0 * np.pi * 440.0 * t_axis)

        for start_s, end_s, amp in ((0.2, 3.8, 0.20), (4.0, 4.6, 0.08)):
            i0 = int(round(start_s * sr))
            i1 = int(round(end_s * sr))
            samples[i0:i1] = amp * tone[i0:i1]

        wav = tmp_path / "dense_dialogue.wav"
        sf.write(str(wav), samples, sr)

        ocr_segments = [
            {"start": 0.2, "end": 3.8, "text": "今天大家都在这里"},
            {"start": 4.0, "end": 4.6, "text": "学长好"},
            {"start": 5.0, "end": 5.6, "text": "CHAPTER 1"},
        ]
        stt_segments = [
            {"start": 0.2, "end": 3.8, "text": "今天大家都在这里"},
        ]

        result = compare_ocr_and_stt(
            ocr_segments,
            stt_segments,
            audio_path=str(wav),
            primary_source="ocr",
        )

        by_text = {c["ocr_text"]: c for c in result["clusters"]}
        assert by_text["学长好"]["group"] == "ocr_only_speech"
        assert by_text["CHAPTER 1"]["group"] == "ocr_only_screen"


class TestMergeAndCacheHelpers:
    def _build_clusters(self, tmp_path):
        wav = _write_synthetic_speech_wav(tmp_path / "speech.wav")
        ocr_segments = [
            {"start": 1.0, "end": 2.0, "text": "Hello world today"},
            {"start": 3.0, "end": 4.0, "text": "TITLE CARD"},
            {"start": 5.0, "end": 6.0, "text": "Spoken OCR line"},
            {"start": 7.5, "end": 8.5, "text": "Buy the blue car"},
        ]
        stt_segments = [
            {"start": 1.0, "end": 1.45, "text": "Hello"},
            {"start": 1.5, "end": 2.0, "text": "world today"},
            {"start": 7.5, "end": 8.5, "text": "Where is the train"},
            {"start": 10.0, "end": 11.0, "text": "Missed by OCR"},
        ]
        return compare_ocr_and_stt(ocr_segments, stt_segments, audio_path=str(wav))["clusters"]

    def test_merge_presets_and_overrides(self, tmp_path):
        clusters = self._build_clusters(tmp_path)
        by_group = {c["group"]: c for c in clusters}

        balanced = merge_hybrid_clusters(clusters, preset="balanced", primary_source="ocr")
        assert balanced["summary"] == {"dialogue_count": 4, "screen_text_count": 1, "skipped_count": 1}
        assert [s["text"] for s in balanced["segments"]] == [
            "Hello world today",
            "Spoken OCR line",
            "Buy the blue car",
            "Missed by OCR",
        ]
        assert balanced["segments"][0]["source"] == "hybrid"
        assert balanced["screen_text_segments"][0]["text"] == "TITLE CARD"
        assert balanced["screen_text_segments"][0]["kind"] == "screen_text"

        prefer_ocr = merge_hybrid_clusters(clusters, preset="prefer_ocr", primary_source="stt")
        assert [s["text"] for s in prefer_ocr["segments"]] == [
            "Hello world today",
            "Spoken OCR line",
            "Buy the blue car",
            "Missed by OCR",
        ]

        prefer_stt = merge_hybrid_clusters(clusters, preset="prefer_stt", primary_source="ocr")
        assert [s["text"] for s in prefer_stt["segments"]] == [
            "Hello",
            "world today",
            "Spoken OCR line",
            "Where is the train",
            "Missed by OCR",
        ]

        # Per-cluster choice + custom text override + screen text included when explicitly chosen
        choices = {
            by_group["conflict"]["id"]: "use_stt",
            by_group["ocr_only_screen"]["id"]: "use_ocr",
        }
        custom_texts = {by_group["stt_only"]["id"]: "Manually edited line"}
        custom_merged = merge_hybrid_clusters(clusters, choices, custom_texts=custom_texts, preset="balanced")
        assert custom_merged["screen_text_segments"] == []
        assert [s["text"] for s in custom_merged["segments"]] == [
            "Hello world today",
            "TITLE CARD",
            "Spoken OCR line",
            "Where is the train",
            "Manually edited line",
        ]
        assert custom_merged["segments"][-1]["source"] == "manual"
        starts = [s["start"] for s in custom_merged["segments"]]
        assert starts == sorted(starts)

    def test_source_cache_and_hybrid_backup_round_trip(self, tmp_path):
        project_root = str(tmp_path / "proj")
        assert load_source_transcript(project_root, "ocr") is None
        assert load_hybrid_backup(project_root) is None

        ocr_cues = [{"start": 0.0, "end": 1.0, "text": "Line 1"}]
        saved_path = save_source_transcript(
            project_root,
            "ocr",
            ocr_cues,
            engine="ocr",
            signature="sig-ocr",
            extra={"fps": 2.0},
        )
        assert Path(saved_path) == source_cache_path(project_root, "ocr")
        loaded = load_source_transcript(project_root, "ocr")
        assert loaded is not None
        assert loaded["source"] == "ocr"
        assert loaded["engine"] == "ocr"
        assert loaded["signature"] == "sig-ocr"
        assert loaded["segments"] == ocr_cues
        assert loaded["extra"] == {"fps": 2.0}

        # Corrupt cache file returns None safely
        source_cache_path(project_root, "stt").parent.mkdir(parents=True, exist_ok=True)
        source_cache_path(project_root, "stt").write_text("{broken json", encoding="utf-8")
        assert load_source_transcript(project_root, "stt") is None

        backup_path = save_hybrid_backup(
            project_root,
            pre_segments=ocr_cues,
            pre_translated_segments=[{"start": 0.0, "end": 1.0, "text": "Dòng 1"}],
            pre_settings={"translation_signature": "t-sig", "voice_signature": "v-sig"},
        )
        assert Path(backup_path) == hybrid_backup_path(project_root)
        backup = load_hybrid_backup(project_root)
        assert backup is not None
        assert backup["pre_segments"] == ocr_cues
        assert backup["pre_translated_segments"] == [{"start": 0.0, "end": 1.0, "text": "Dòng 1"}]
        assert backup["pre_settings"] == {"translation_signature": "t-sig", "voice_signature": "v-sig"}
