from types import SimpleNamespace
from unittest.mock import Mock

from desktop_ui import worker


def test_translation_log_tracks_original_numbers_and_streams_before_completion(capsys):
    cues = [{"text": text, "start": i, "end": i + 1}
            for i, text in enumerate(["Good\nmorning", "Hello", "Thanks"])]
    job = {"options": {"source": "en", "target": "vi", "ai": True,
                       "learnTranslation": True, "pairs": [["Hello", "Xin chào"]]}}
    rows = [{"text": "Chào buổi sáng"}, {"text": "Cảm ơn"}]

    def translate(*, batch_callback, **kwargs):
        batch_callback(1, rows[1:])
        first = capsys.readouterr().out
        assert "Bộ nhớ [2/3] Hello → Xin chào" in first
        assert "Dịch [3/3] Thanks → Cảm ơn" in first
        assert "Đã dịch 2/3" in first
        batch_callback(0, rows[:1])
        return SimpleNamespace(success=True, segments=rows, stage="ai_direct")

    worker.translate_cues(job, cues, SimpleNamespace(translate_segments=translate))
    last = capsys.readouterr().out
    assert last.count(" → ") == 1
    assert "Dịch [1/3] Good morning → Chào buổi sáng" in last
    assert "Đã dịch 3/3" in last


def test_translation_log_all_reused_without_api(capsys):
    translator = Mock()
    job = {"options": {"source": "en", "target": "vi", "ai": True,
                       "learnTranslation": True, "pairs": [["Hello", "Xin chào"]]}}
    worker.translate_cues(job, [{"text": "Hello"}], translator)
    translator.translate_segments.assert_not_called()
    assert "STUDIO Bộ nhớ [1/1] Hello → Xin chào" in capsys.readouterr().out
