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


def test_api_reports_small_batches_before_results(monkeypatch, capsys):
    from translation.orchestrator import TranslationOrchestrator

    monkeypatch.setenv("CAPCAP_AUTO_TRANSLATION_CONTEXT", "0")
    monkeypatch.setenv("CAPCAP_TRANSLATION_PARALLEL_BATCHES", "0")
    monkeypatch.delenv("CAPCAP_AI_TRANSLATION_MAX_SEGMENTS", raising=False)
    translator = TranslationOrchestrator()
    provider = Mock()
    provider.is_configured.return_value = True
    monkeypatch.setattr(translator, "_resolve_ai_provider", lambda *args, **kw: ("openai", provider))
    starts = []

    def fake_request(*, source_texts, start_offset, **kwargs):
        starts.append((start_offset, len(source_texts)))
        return ["dịch " + text for text in source_texts], [], "openai"

    monkeypatch.setattr(translator, "_translate_ai_batch", fake_request)
    cues = [dict(start=i, end=i+1, text=f"line {i}") for i in range(25)]
    job = {"options": {"source": "en", "target": "vi", "ai": True, "provider": "openai_api"}}
    result = worker.translate_cues(job, cues, translator)
    assert starts == [(0, 12), (12, 12), (24, 1)]
    log = capsys.readouterr().out
    assert log.index("Đang dịch câu 1–12") < log.index("Dịch [1/25]") < log.index("Đang dịch câu 13–24")
    assert "Đã dịch 25/25 câu (100%)" in log
    assert len(result["cues"]) == 25


def test_private_api_mode_excludes_memory_and_key():
    job = {"options": dict(provider="deepseek", key="dummy-only", ai=True,
                           source="en", target="vi", learnTranslation=True, pairs=[["Hello","Chào"]])}
    translator = Mock()
    translator.translate_segments.return_value = SimpleNamespace(
        success=True, stage="ai_direct", segments=[{"text":"Cảm ơn"}])
    result = worker.translate_cues(job, [{"text":"Hello"}, {"text":"Thanks"}], translator)
    assert not result["cues"][0].get("apiMode")
    assert result["cues"][1]["apiMode"]
    assert "dummy-only" not in repr(result)


def test_saved_key_scope_and_deletion(monkeypatch):
    import keyring

    class Vault:
        __module__ = "keyring.backends.SecretService"
        values = {}

        def set_password(self, service, account, key):
            self.values[service, account] = key

        def get_password(self, service, account):
            return self.values.get((service, account))

        def delete_password(self, service, account):
            del self.values[service, account]

    monkeypatch.setattr(keyring, "get_keyring", Vault)
    opts = dict(provider="openai", base="https://example.test/v1")
    assert worker.api_credential(dict(opts, key="dummy-only"), "save")
    assert not worker.api_credential(dict(opts, base="https://other.test"), "status")
    assert not worker.api_credential(dict(opts, provider="ollama"), "status")
    assert worker.api_credential(opts, "status") and "key" not in opts
    assert worker.api_credential(opts, "use") and opts["key"] == "dummy-only"
    assert not worker.api_credential(opts, "delete")
    assert not worker.api_credential(opts, "status")
