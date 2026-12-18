import os
import sys
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")



from app.translation.orchestrator import TranslationOrchestrator


class TestOrchestratorContextGuidanceHandling(unittest.TestCase):
    def test_automatic_context_is_available_before_translate_batches(self):
        orch = TranslationOrchestrator()
        polisher = MagicMock()
        polisher.is_configured.return_value = True
        context = "A calls B em."
        callback = MagicMock()

        def polish(*args, **kwargs):
            callback.assert_called_once_with(context)
            return ["Xin chào"], [], "test_model"

        polisher.polish_batch.side_effect = polish

        with patch.dict(os.environ, {"CAPCAP_AUTO_TRANSLATION_CONTEXT": "1"}), \
             patch.object(orch, "_resolve_ai_provider", return_value=("google_ai_studio", polisher)), \
             patch("app.translation.orchestrator.learn_dialogue_context", return_value=context):
            result = orch.translate_segments(
                segments=[{"start": 0.0, "end": 1.0, "text": "你好"}],
                src_lang="zh",
                target_lang="vi",
                dialogue_context_callback=callback,
            )

        self.assertTrue(result.success)
        callback.assert_called_once_with(context)

    def test_skip_sentinel_bypasses_learning(self):
        orch = TranslationOrchestrator()
        # Mock _resolve_ai_provider
        mock_polisher = MagicMock()
        mock_polisher.is_configured.return_value = True
        mock_polisher.polish_batch.return_value = (["Xin chào"], [], "test_model")

        with patch.object(orch, "_resolve_ai_provider", return_value=("google_ai_studio", mock_polisher)), \
             patch("app.translation.orchestrator.learn_dialogue_context") as mock_learn:
            segments = [{"start": 0.0, "end": 1.0, "text": "你好"}]
            # With context_guidance="__SKIP__", learn_dialogue_context must NOT be called
            res = orch.translate_segments(
                segments=segments,
                src_lang="zh",
                target_lang="vi",
                context_guidance="__SKIP__",
            )
            mock_learn.assert_not_called()
            self.assertTrue(res.success)


class TestCleanDialogueContext(unittest.TestCase):
    def test_replaces_latex_arrows(self):
        from app.translation.context_analyzer import clean_dialogue_context
        raw = "- Triều Tịch $\\leftrightarrow$ Kẻ bám đuôi: gọi Anh $\\rightarrow$ xưng Tôi."
        cleaned = clean_dialogue_context(raw)
        self.assertNotIn("leftrightarrow", cleaned)
        self.assertNotIn("rightarrow", cleaned)
        self.assertNotIn("$", cleaned)
        self.assertIn("↔", cleaned)
        self.assertIn("→", cleaned)


class TestLearnDialogueContextWithUserGuidance(unittest.TestCase):
    def test_short_dialogue_is_analyzed(self):
        from app.translation.context_analyzer import learn_dialogue_context
        polisher = MagicMock()
        polisher.generate_text.return_value = "A addresses B formally."
        result = learn_dialogue_context(
            source_segments=[{"text": "Hello, sir."}, {"text": "Hello."}],
            polisher=polisher,
        )
        polisher.generate_text.assert_called_once()
        self.assertEqual(result, "A addresses B formally.")

    def test_explicit_analysis_reports_provider_failure(self):
        from app.translation.errors import TranslationProviderError
        polisher = MagicMock()
        polisher.generate_text.side_effect = TranslationProviderError("ChatGPT send button unavailable")
        orch = TranslationOrchestrator()
        with patch.object(orch, "_resolve_ai_provider", return_value=("browser_ai", polisher)):
            with self.assertRaisesRegex(TranslationProviderError, "send button unavailable"):
                orch.extract_dialogue_context(segments=[{"text": "Hello."}], override_provider="browser_ai")

    def test_explicit_analysis_reports_empty_response(self):
        from app.translation.errors import TranslationProviderError
        polisher = MagicMock()
        polisher.generate_text.return_value = "   "
        orch = TranslationOrchestrator()
        with patch.object(orch, "_resolve_ai_provider", return_value=("browser_ai", polisher)):
            with self.assertRaisesRegex(TranslationProviderError, "empty character profiles"):
                orch.extract_dialogue_context(segments=[{"text": "Hello."}])

    def test_optional_analysis_still_allows_translation_after_failure(self):
        from app.translation.context_analyzer import learn_dialogue_context
        polisher = MagicMock()
        polisher.generate_text.side_effect = RuntimeError("offline")
        self.assertEqual(learn_dialogue_context(source_segments=[{"text": "Hello."}], polisher=polisher), "")

    def test_user_guidance_injected_into_prompt(self):
        from app.translation.context_analyzer import learn_dialogue_context

        mock_polisher = MagicMock()
        mock_polisher.generate_text.return_value = "### Hồ sơ nhân vật & Quy tắc xưng hô bắt buộc:\n- A ↔ B: mày - tao"

        segments = [
            {"text": "Line 1"},
            {"text": "Line 2"},
            {"text": "Line 3"},
        ]
        result = learn_dialogue_context(
            source_segments=segments,
            polisher=mock_polisher,
            src_lang="zh-Hans",
            target_lang="vi",
            user_guidance="A và B là kẻ thù, xưng mày-tao",
        )

        mock_polisher.generate_text.assert_called_once()
        _, kwargs = mock_polisher.generate_text.call_args
        system_msg = kwargs.get("system_msg", "")
        self.assertIn("CRITICAL USER CORRECTIONS & GUIDANCE", system_msg)
        self.assertIn("A và B là kẻ thù, xưng mày-tao", system_msg)
        self.assertIn("mày - tao", result)

    def test_existing_context_injected_into_prompt(self):
        from app.translation.context_analyzer import learn_dialogue_context

        mock_polisher = MagicMock()
        mock_polisher.generate_text.return_value = "### Hồ sơ nhân vật & Quy tắc xưng hô bắt buộc:\n- Triều Tịch ↔ Lưu Giai Ngọc: anh - em"

        segments = [{"text": "Line 1"}, {"text": "Line 2"}, {"text": "Line 3"}]
        result = learn_dialogue_context(
            source_segments=segments,
            polisher=mock_polisher,
            src_lang="zh-Hans",
            target_lang="vi",
            user_guidance="Ngược 2 nhân vật Triều Tịch và Lưu Giai Ngọc rồi, đảo lại",
            existing_context="Triều Tịch: Nữ; Lưu Giai Ngọc: Nam",
        )

        mock_polisher.generate_text.assert_called_once()
        _, kwargs = mock_polisher.generate_text.call_args
        system_msg = kwargs.get("system_msg", "")
        self.assertIn("PREVIOUS DRAFT OF CHARACTER PROFILES", system_msg)
        self.assertIn("Triều Tịch: Nữ; Lưu Giai Ngọc: Nam", system_msg)
        self.assertIn("Ngược 2 nhân vật Triều Tịch và Lưu Giai Ngọc rồi, đảo lại", system_msg)
        self.assertIn("SWAP their roles, genders, and addressing rules", system_msg)


class TestRollingBatchesMultiBatch(unittest.TestCase):
    @patch("app.translation.orchestrator.time.sleep")
    def test_multi_batch_calls_sleep_without_name_error(self, mock_sleep):
        orchestrator = TranslationOrchestrator()
        mock_polisher = MagicMock()
        mock_polisher.polish_batch.side_effect = [
            (["Dòng 1"], [], "gemini-3.5-flash"),
            (["Dòng 2"], [], "gemini-3.5-flash"),
        ]

        batches = [
            (["Line 1"], None, 100, None),
            (["Line 2"], None, 100, None),
        ]
        texts, providers, warnings = orchestrator._run_ai_batches_sequential(
            polisher=mock_polisher,
            batches=batches,
            src_lang="zh-Hans",
            target_lang="vi",
            style_instruction="",
            custom_system_prompt="",
            context_guidance="",
        )

        self.assertEqual(texts, ["Dòng 1", "Dòng 2"])
        mock_sleep.assert_called_once_with(0.25)


class TestTranslationCancellation(unittest.TestCase):
    def test_orchestrator_immediate_cancel(self):
        orchestrator = TranslationOrchestrator()
        result = orchestrator.translate_segments(
            segments=[{"start": "00:00:01,000", "end": "00:00:02,000", "text": "你好"}],
            is_canceled=lambda: True,
        )
        self.assertFalse(result.success)
        self.assertEqual(result.errors, ["canceled"])

    def test_orchestrator_cancel_during_sequential_batches(self):
        orchestrator = TranslationOrchestrator()
        mock_polisher = MagicMock()
        batches = [(["Line 1"], None, 100, None), (["Line 2"], None, 100, None)]
        with self.assertRaises(InterruptedError):
            orchestrator._run_ai_batches_sequential(
                polisher=mock_polisher,
                batches=batches,
                src_lang="zh-Hans",
                target_lang="vi",
                style_instruction="",
                is_canceled=lambda: True,
            )

    def test_orchestrator_cancel_during_google_translate(self):
        orchestrator = TranslationOrchestrator()
        with self.assertRaises(InterruptedError):
            orchestrator._run_google_translate(
                segments=[{"start": 1, "end": 2, "text": "test"}],
                source_texts=["test"],
                normalized_src="zh-Hans",
                target_lang="vi",
                ms_batch_size=50,
                batch_callback=None,
                warnings=[],
                is_canceled=lambda: True,
            )


    def test_polisher_sliced_sleep_cancels_promptly(self):
        import threading
        import time
        from app.translation.providers.gemini_polisher import OpenAICompatiblePolisherProvider

        polisher = OpenAICompatiblePolisherProvider(
            provider_id="test",
            display_name="Test Polisher",
            env_prefix="TEST",
            default_base_url="http://localhost",
            default_model="test-model",
        )
        polisher.api_key = "test_key"
        polisher.model_name = "test_model"

        # 1. Immediate cancel
        with self.assertRaises(InterruptedError):
            polisher.polish_batch(
                source_texts=["Hello"],
                src_lang="en",
                target_lang="vi",
                is_canceled=lambda: True,
            )

        # 2. Cancel during retry backoff sleep cancels promptly (<1.0s vs 2.0s normal sleep)
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = Exception("503 Service Unavailable")
        polisher._client = mock_client

        canceled = False
        def cancel_check():
            return canceled

        def trigger_cancel_later():
            time.sleep(0.05)
            nonlocal canceled
            canceled = True

        t = threading.Thread(target=trigger_cancel_later)
        t.start()

        start_time = time.monotonic()
        with self.assertRaises(InterruptedError):
            polisher.polish_batch(
                source_texts=["Hello"],
                src_lang="en",
                target_lang="vi",
                is_canceled=cancel_check,
            )
        elapsed = time.monotonic() - start_time
        t.join()
        self.assertLess(elapsed, 1.0)


class TestOllamaBatchingAndContext(unittest.TestCase):
    def test_ollama_completion_kwargs_includes_num_ctx(self):
        from app.translation.providers.gemini_polisher import OpenAICompatiblePolisherProvider

        polisher = OpenAICompatiblePolisherProvider(
            provider_id="ollama",
            display_name="Ollama",
            env_prefix="OPENAI",
            default_base_url="http://localhost:11434/v1",
            default_model="gemma4:31b-cloud",
        )
        kwargs = polisher._build_completion_kwargs(
            system_msg="system message",
            user_msg="user message",
            max_tokens=4096,
            timeout=60,
        )
        self.assertIn("extra_body", kwargs)
        self.assertEqual(kwargs["extra_body"], {"options": {"num_ctx": 16384}})

    def test_ollama_completion_kwargs_custom_num_ctx(self):
        from app.translation.providers.gemini_polisher import OpenAICompatiblePolisherProvider

        polisher = OpenAICompatiblePolisherProvider(
            provider_id="custom",
            display_name="Custom Ollama",
            env_prefix="OPENAI",
            default_base_url="http://localhost:11434/v1",
            default_model="custom-model",
        )
        with patch.dict(os.environ, {"CAPCAP_OLLAMA_NUM_CTX": "8192"}):
            kwargs = polisher._build_completion_kwargs(
                system_msg="sys",
                user_msg="usr",
                max_tokens=4096,
                timeout=60,
            )
            self.assertIn("extra_body", kwargs)
            self.assertEqual(kwargs["extra_body"], {"options": {"num_ctx": 8192}})

    def test_ollama_extra_body_fallback_on_unsupported_endpoint(self):
        from app.translation.providers.gemini_polisher import OpenAICompatiblePolisherProvider

        polisher = OpenAICompatiblePolisherProvider(
            provider_id="ollama",
            display_name="Ollama",
            env_prefix="OPENAI",
            default_base_url="http://localhost:11434/v1",
            default_model="gemma4:31b-cloud",
        )
        polisher.api_key = "test"
        mock_client = MagicMock()
        first_call = True

        def fake_create(**kwargs):
            nonlocal first_call
            if first_call and "extra_body" in kwargs:
                first_call = False
                raise Exception("unexpected keyword extra_body or options")
            mock_resp = MagicMock()
            mock_resp.choices = [MagicMock(message=MagicMock(content="1. Line 1"))]
            return mock_resp

        mock_client.chat.completions.create.side_effect = fake_create
        polisher._client = mock_client

        lines, _, _ = polisher.polish_batch(
            source_texts=["Line 1"],
            src_lang="zh",
            target_lang="vi",
        )
        self.assertEqual(lines, ["Line 1"])
        self.assertEqual(mock_client.chat.completions.create.call_count, 2)

    def test_ollama_build_ai_batches_caps_at_25_segments(self):
        source_texts = [f"Segment {i}" for i in range(1, 61)]
        batches, is_single_pass = TranslationOrchestrator._build_ai_batches(
            source_texts=source_texts,
            translated_texts=None,
            source_speakers=None,
            requested_max_segments=60,
            provider_type="ollama",
        )
        self.assertFalse(is_single_pass)
        self.assertGreater(len(batches), 1)
        total_segments = 0
        for current_source, _, _, _ in batches:
            self.assertLessEqual(len(current_source), 25)
            total_segments += len(current_source)
        self.assertEqual(total_segments, 60)

    def test_ollama_single_pass_threshold(self):
        source_texts_30 = [f"Segment {i}" for i in range(1, 31)]
        batches_30, is_single_pass_30 = TranslationOrchestrator._build_ai_batches(
            source_texts=source_texts_30,
            translated_texts=None,
            source_speakers=None,
            requested_max_segments=50,
            provider_type="ollama",
        )
        self.assertTrue(is_single_pass_30)
        self.assertEqual(len(batches_30), 1)

        source_texts_31 = [f"Segment {i}" for i in range(1, 32)]
        batches_31, is_single_pass_31 = TranslationOrchestrator._build_ai_batches(
            source_texts=source_texts_31,
            translated_texts=None,
            source_speakers=None,
            requested_max_segments=50,
            provider_type="ollama",
        )
        self.assertFalse(is_single_pass_31)


if __name__ == "__main__":
    unittest.main()
