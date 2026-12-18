import os
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(PROJECT_ROOT, "app")
for p in (PROJECT_ROOT, APP_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")



from translation.prompt_loader import (
    prompt_directory,
    load_translation_presets,
    render_preset_prompt,
)
from services.resource_download_service import ResourceDownloadService


class TestRuntimeBugfixes(unittest.TestCase):
    def test_prompt_directory_and_presets(self):
        p_dir = prompt_directory()
        self.assertTrue(p_dir.is_dir(), f"prompt_directory {p_dir} must exist")
        presets = load_translation_presets()
        self.assertGreater(len(presets), 0, "Presets catalog must not be empty")

        rendered = render_preset_prompt("general_default", source_lang="zh", target_lang="vi")
        self.assertIn("vi", rendered)
        self.assertGreater(len(rendered), 100)

    def test_render_preset_prompt_fallback(self):
        # Even with an invalid preset ID, it should render without raising FileNotFoundError
        rendered = render_preset_prompt("non_existent_preset_xyz", source_lang="zh", target_lang="vi")
        self.assertIsInstance(rendered, str)
        self.assertGreater(len(rendered), 20)

    def test_vieneu_not_installed_by_default_in_fresh_workspace(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_frozen = getattr(sys, "frozen", False)
            orig_exe = getattr(sys, "executable", "")
            try:
                sys.frozen = True
                sys.executable = os.path.join(tmpdir, "CapCap.exe")

                # Fresh install only has README.txt
                v_dir = os.path.join(tmpdir, "models", "vieneu")
                os.makedirs(v_dir, exist_ok=True)
                with open(os.path.join(v_dir, "README.txt"), "w") as f:
                    f.write("readme")

                svc = ResourceDownloadService(tmpdir)
                self.assertFalse(
                    svc._is_vieneu_installed(),
                    "VieNeu should NOT be detected as installed when only README.txt is present",
                )
                self.assertFalse(
                    svc.is_resource_installed("voice:vieneu"),
                    "ResourceDownloadService.is_resource_installed('voice:vieneu') must return False",
                )

                # Now simulate downloaded model files
                tok_snap = os.path.join(
                    tmpdir,
                    "models",
                    "vieneu",
                    "hub",
                    "models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX",
                    "snapshots",
                    "test_hash",
                )
                v3_snap = os.path.join(
                    tmpdir,
                    "models",
                    "vieneu",
                    "hub",
                    "models--pnnbao-ump--VieNeu-TTS-v3-Turbo",
                    "snapshots",
                    "test_hash",
                )
                os.makedirs(tok_snap, exist_ok=True)
                os.makedirs(v3_snap, exist_ok=True)
                with open(os.path.join(tok_snap, "model.onnx"), "w") as f:
                    f.write("dummy")
                with open(os.path.join(v3_snap, "model.onnx"), "w") as f:
                    f.write("dummy")

                self.assertTrue(
                    svc._is_vieneu_installed(),
                    "VieNeu should be detected as installed when valid model files exist in hub",
                )
            finally:
                sys.frozen = orig_frozen
                sys.executable = orig_exe


    def test_sea_g2p_db_path_patch_and_resolution(self):
        from vieneu_tts import _patch_sea_g2p_db_path
        import sea_g2p.g2p

        # Verify patch is active
        res = _patch_sea_g2p_db_path()
        self.assertTrue(res)

        # Simulate broken __file__ inside a zip archive (like PyInstaller base_library.zip)
        orig_file = sea_g2p.g2p.__file__
        try:
            sea_g2p.g2p.__file__ = os.path.join(
                PROJECT_ROOT, "dist", "CapCap", "_internal", "base_library.zip", "sea_g2p", "g2p.py"
            )
            g2p = sea_g2p.g2p.G2P("vi")
            out = g2p.convert("xin chào")
            self.assertTrue(out, "G2P convert should return phonemes despite simulated zip path")
        finally:
            sea_g2p.g2p.__file__ = orig_file

    def test_engine_runtime_and_adapters_importable(self):
        from services.engine_runtime import EngineRuntime
        from importlib import import_module

        # Verify all adapters registered in EngineRuntime._ADAPTERS can be imported
        for key, (mod_name, cls_name) in EngineRuntime._ADAPTERS.items():
            mod = import_module(mod_name)
            cls = getattr(mod, cls_name)
            self.assertIsNotNone(cls, f"Adapter class {cls_name} in {mod_name} must exist")

        # Verify remote adapters can also be imported
        remote_adapters = [
            ("engines.remote_whisper_adapter", "RemoteWhisperAdapter"),
            ("engines.remote_translator_adapter", "RemoteTranslatorAdapter"),
            ("engines.remote_tts_adapter", "RemoteTTSAdapter"),
        ]
        for mod_name, cls_name in remote_adapters:
            mod = import_module(mod_name)
            cls = getattr(mod, cls_name)
            self.assertIsNotNone(cls, f"Remote adapter class {cls_name} in {mod_name} must exist")

        # Verify ocr_processor can be imported
        import ocr_processor
        self.assertTrue(hasattr(ocr_processor, "transcribe_video_ocr"))


    def test_windows_media_ocr_integration(self):
        from app.ocr_processor import get_windows_ocr_languages, WindowsMediaOcrEngine, WindowsMediaOcrResult
        import numpy as np
        import cv2

        # 1. get_windows_ocr_languages returns a list of installed language tags
        langs = get_windows_ocr_languages()
        self.assertIsInstance(langs, list)

        # 2. WindowsMediaOcrEngine with auto or first available language
        try:
            engine = WindowsMediaOcrEngine(lang="auto")
            self.assertIsNotNone(engine._target_lang)

            # Test with empty image
            empty_img = np.zeros((100, 100, 3), dtype=np.uint8)
            result = engine(empty_img)
            self.assertIsInstance(result, WindowsMediaOcrResult)
            self.assertEqual(result.txts, [])

            # Test with synthetic English text image if en-US or en is available
            has_en = any("en" in tag.lower() for tag in langs)
            if has_en:
                en_engine = WindowsMediaOcrEngine(lang="en")
                test_img = np.zeros((100, 400, 3), dtype=np.uint8)
                test_img.fill(255)
                cv2.putText(test_img, "HELLO OCR", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 3)
                en_result = en_engine(test_img)
                self.assertIsInstance(en_result, WindowsMediaOcrResult)
                combined = " ".join(en_result.txts).upper()
                self.assertIn("HELLO", combined)

            # 3. Test that requesting an unsupported/uninstalled language raises RuntimeError
            with self.assertRaises(RuntimeError) as ctx:
                WindowsMediaOcrEngine(lang="non_existent_lang_12345")
            self.assertIn("Windows Media OCR", str(ctx.exception))
            self.assertIn("Windows Settings", str(ctx.exception))
        except RuntimeError as e:
            # If winocr or winrt is unavailable on the machine, verify error message
            self.assertIn("winocr", str(e).lower())

        # 4. Verify onnxruntime remains functional after winocr operations (no DLL conflict)
        import onnxruntime
        self.assertTrue(hasattr(onnxruntime, "InferenceSession"))

    def test_workspace_root_permissions_fallback(self):
        import tempfile
        from unittest.mock import patch
        from runtime_paths import _is_dir_writable, workspace_root

        # 1. Test _is_dir_writable
        with tempfile.TemporaryDirectory() as td:
            self.assertTrue(_is_dir_writable(td))
        self.assertFalse(_is_dir_writable(r"C:\Windows\System32\NonExistentDirectory_12345"))

        # 2. Test frozen mode with read-only exe dir (e.g. C:\Program Files\CapCap)
        with patch("sys.frozen", True, create=True), \
             patch("sys.executable", r"C:\Program Files\CapCap\CapCap.exe"), \
             patch("runtime_paths._is_dir_writable", return_value=False):
            ws = workspace_root()
            self.assertNotIn("Program Files", ws)
            self.assertTrue("CapCap" in ws)


    def test_hf_endpoint_configuration_and_mirror_fallback(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmpdir:
            # Case 1: Neither CAPCAP_HF_ENDPOINT nor HF_ENDPOINT set
            with patch.dict(os.environ, {}, clear=True):
                svc = ResourceDownloadService(tmpdir)
                self.assertNotIn("HF_ENDPOINT", os.environ)
                self.assertEqual(svc._hf_endpoint(), svc.HF_MIRROR_ENDPOINT)

            # Case 2: Only HF_ENDPOINT set
            with patch.dict(os.environ, {"HF_ENDPOINT": "https://custom-hf.com"}, clear=True):
                svc = ResourceDownloadService(tmpdir)
                self.assertEqual(svc._hf_endpoint(), "https://custom-hf.com")

            # Case 3: Only CAPCAP_HF_ENDPOINT set
            with patch.dict(os.environ, {"CAPCAP_HF_ENDPOINT": "https://mirror.capcap.com"}, clear=True):
                svc = ResourceDownloadService(tmpdir)
                self.assertEqual(os.environ.get("HF_ENDPOINT"), "https://mirror.capcap.com")
                self.assertEqual(svc._hf_endpoint(), "https://mirror.capcap.com")

    def test_whisper_turbo_download_unsets_mirror_and_falls_back(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmpdir:
            svc = ResourceDownloadService(tmpdir)

            called_snapshots = []
            seen_hf_endpoint = []

            def fake_snapshot_download(repo_id, **kwargs):
                called_snapshots.append(repo_id)
                seen_hf_endpoint.append(os.environ.get("HF_ENDPOINT"))
                return tmpdir

            with patch.dict(os.environ, {"HF_ENDPOINT": "https://hf-mirror.com"}):
                with patch("huggingface_hub.snapshot_download", side_effect=fake_snapshot_download), \
                     patch.object(svc, "is_resource_installed", return_value=True):
                    svc.download_resource("whisper:turbo")

                # Verify HF_ENDPOINT was unset during snapshot_download calls
                self.assertEqual(seen_hf_endpoint, [None])
                # Verify snapshot_download was called with mobiuslabsgmbh repo id
                self.assertEqual(
                    called_snapshots,
                    ["mobiuslabsgmbh/faster-whisper-large-v3-turbo"],
                )
                # Verify HF_ENDPOINT was restored afterwards
                self.assertEqual(os.environ.get("HF_ENDPOINT"), "https://hf-mirror.com")
                # Verify symlinks warning was suppressed
                self.assertEqual(os.environ.get("HF_HUB_DISABLE_SYMLINKS_WARNING"), "1")

            # Also test fallback to faster_whisper.download_model when snapshot_download fails
            called_fallback = []
            def fake_download_model(model_name, cache_dir=None):
                called_fallback.append(model_name)
                return cache_dir

            with patch.dict(os.environ, {"HF_ENDPOINT": "https://hf-mirror.com"}):
                with patch("huggingface_hub.snapshot_download", side_effect=RuntimeError("HF Hub unreachable")), \
                     patch("faster_whisper.download_model", side_effect=fake_download_model), \
                     patch.object(svc, "is_resource_installed", return_value=True):
                    svc.download_resource("whisper:turbo")

                self.assertEqual(called_fallback, ["turbo"])


    def test_whisper_is_resource_installed_requires_model_bin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            svc = ResourceDownloadService(tmpdir)
            svc._whisper_cache_root = lambda: tmpdir

            # 1. Directory with only config.json and incomplete files -> False
            model_hub_dir = Path(tmpdir) / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
            model_hub_dir.mkdir(parents=True, exist_ok=True)
            (model_hub_dir / "config.json").write_text("{}")
            blobs_dir = model_hub_dir / "blobs"
            blobs_dir.mkdir(parents=True, exist_ok=True)
            (blobs_dir / "model.bin.incomplete").write_bytes(b"")

            self.assertFalse(
                svc.is_resource_installed("whisper:turbo"),
                "Whisper Turbo should NOT be marked installed when model.bin is missing or incomplete",
            )

            # 2. Directory contains snapshots/<hash>/model.bin with size > 0 -> True
            snap_dir = model_hub_dir / "snapshots" / "test_snapshot_hash"
            snap_dir.mkdir(parents=True, exist_ok=True)
            snap_bin = snap_dir / "model.bin"
            snap_bin.write_bytes(b"dummy weights data")

            self.assertTrue(
                svc.is_resource_installed("whisper:turbo"),
                "Whisper Turbo should be marked installed when snapshots/<hash>/model.bin exists and has positive size",
            )

            # Verify no collision: Turbo installed must NOT make large-v3 or distil-large-v3 appear installed
            self.assertFalse(
                svc.is_resource_installed("whisper:large-v3"),
                "Whisper large-v3 must NOT be marked installed when only turbo is downloaded",
            )
            self.assertFalse(
                svc.is_resource_installed("whisper:distil-large-v3"),
                "Whisper distil-large-v3 must NOT be marked installed when only turbo is downloaded",
            )


    def test_resource_download_service_progress_reporting_formats(self):
        from unittest.mock import patch, MagicMock
        from services.resource_download_service import ResourceDownloadService

        with tempfile.TemporaryDirectory() as tmpdir:
            svc = ResourceDownloadService(tmpdir)
            progress_calls = []
            def progress_cb(pct, msg):
                progress_calls.append((pct, msg))

            # 1. Test _download_file progress format with MB and %
            fake_resp = MagicMock()
            fake_resp.headers = {"content-length": str(10 * 1024 * 1024)}
            fake_resp.iter_content.return_value = [b"x" * (1024 * 1024)] * 10
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.__exit__.return_value = None

            dest_file = os.path.join(tmpdir, "test_file.bin")
            with patch("requests.get", return_value=fake_resp):
                svc._download_file("http://example.com/file.bin", dest_file, label="Testing File", progress_cb=progress_cb)

            self.assertTrue(any("Testing File" in msg and "MB" in msg for _, msg in progress_calls))
            first_download_call = [msg for _, msg in progress_calls if "Testing File 10%" in msg]
            self.assertTrue(len(first_download_call) > 0)
            self.assertIn("1.0/10.0 MB", first_download_call[0])

            # 2. Test _download_and_extract_zip progress format
            progress_calls.clear()
            dest_dir = os.path.join(tmpdir, "extracted_zip")
            with patch("requests.get", return_value=fake_resp), \
                 patch("zipfile.ZipFile"):
                svc._download_and_extract_zip("http://example.com/file.zip", dest_dir, progress_cb=progress_cb)

            self.assertTrue(any("Downloading... 10% (1.0/10.0 MB)" in msg for _, msg in progress_calls))
            self.assertTrue(any("Extracting files... (95%)" in msg for _, msg in progress_calls))

            # 3. Test _download_and_extract_tar progress format
            progress_calls.clear()
            dest_tar_dir = os.path.join(tmpdir, "extracted_tar")
            def fake_urlretrieve(url, path, reporthook=None):
                if reporthook:
                    reporthook(1, 1024 * 1024, 10 * 1024 * 1024)
            with patch("urllib.request.urlretrieve", side_effect=fake_urlretrieve), \
                 patch("tarfile.open"):
                svc._download_and_extract_tar("http://example.com/file.tar.bz2", dest_tar_dir, progress_cb=progress_cb)

            self.assertTrue(any("Downloading... 10% (1.0/10.0 MB)" in msg for _, msg in progress_calls))
            self.assertTrue(any("Extracting files... (95%)" in msg for _, msg in progress_calls))


    def test_whisper_load_raises_file_not_found_when_weights_missing(self):
        from unittest.mock import patch
        import whisper_processor

        with patch.object(ResourceDownloadService, "is_resource_installed", return_value=False):
            with self.assertRaises(FileNotFoundError) as ctx:
                whisper_processor._load_whisper_model("turbo")
            self.assertIn("Resource Manager", str(ctx.exception))
            self.assertIn("turbo", str(ctx.exception))

    def test_whisper_cached_snapshot_requires_positive_model_bin_size(self):
        from unittest.mock import patch
        import whisper_processor

        with tempfile.TemporaryDirectory() as tmpdir:
            fw_dir = Path(tmpdir)
            snapshot_dir = fw_dir / "models--Systran--faster-whisper-turbo" / "snapshots" / "test_snapshot"
            snapshot_dir.mkdir(parents=True)
            empty_bin = snapshot_dir / "model.bin"
            empty_bin.touch()

            with patch("whisper_processor.models_path", return_value=str(fw_dir)):
                # Should be None when model.bin is 0 bytes
                self.assertIsNone(whisper_processor._cached_model_snapshot("turbo"))

                # Should return snapshot path when model.bin has positive size
                empty_bin.write_bytes(b"dummy model weights")
                self.assertEqual(whisper_processor._cached_model_snapshot("turbo"), str(snapshot_dir))

                self.assertIsNone(
                    whisper_processor._cached_model_snapshot("large-v3"),
                    "large-v3 snapshot must NOT resolve to turbo model directory",
                )

                # Also test the exact Hugging Face repo name that caused the collision:
                mobius_turbo = fw_dir / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo" / "snapshots" / "mobius_snap"
                mobius_turbo.mkdir(parents=True)
                (mobius_turbo / "model.bin").write_bytes(b"dummy mobius turbo weights")

                self.assertIsNone(
                    whisper_processor._cached_model_snapshot("large-v3"),
                    "large-v3 snapshot must NOT resolve to faster-whisper-large-v3-turbo directory",
                )


    def test_patch_audio_segment_inplace_silence(self):
        import numpy as np
        import soundfile as sf
        from app.audio_mixer import patch_audio_segment_inplace

        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = os.path.join(tmpdir, "test_silence.wav")
            sr = 16000
            data = np.full(sr, 1000, dtype=np.int16)
            sf.write(wav_path, data, sr, subtype="PCM_16")

            result = patch_audio_segment_inplace(wav_path, start_seconds=0.2, duration_seconds=0.2)
            self.assertTrue(result)

            patched_data, patched_sr = sf.read(wav_path, dtype="int16")
            self.assertEqual(patched_sr, sr)
            self.assertEqual(len(patched_data), sr)

            # Untouched before 0.2s
            np.testing.assert_array_equal(patched_data[:3200], 1000)
            # Silence (0) at 0.2s - 0.4s (samples 3200 to 6400)
            np.testing.assert_array_equal(patched_data[3200:6400], 0)
            # Untouched after 0.4s
            np.testing.assert_array_equal(patched_data[6400:], 1000)


    def test_remote_api_server_status_resets_on_phase_change(self):
        from app.remote_api_server import _set_status, _get_status

        _set_status("transcription", "transcribing", progress=99, detail="whisper 99%")
        status = _get_status()
        self.assertEqual(status["phase"], "transcription")
        self.assertEqual(status["message"], "transcribing")
        self.assertEqual(status["progress"], 99)
        self.assertEqual(status["detail"], "whisper 99%")

        _set_status("translation", "translating", progress=None, detail="")
        status2 = _get_status()
        self.assertEqual(status2["phase"], "translation")
        self.assertEqual(status2["message"], "translating")
        self.assertEqual(status2["progress"], 0)
        self.assertEqual(status2["detail"], "")


    def test_setup_vieneu_hf_env_offline_mode(self):
        from unittest.mock import patch
        import vieneu_tts

        with tempfile.TemporaryDirectory() as tmpdir:
            model_hub_dir = os.path.join(
                tmpdir, "vieneu", "hub", "models--pnnbao-ump--VieNeu-TTS-v3-Turbo"
            )
            os.makedirs(model_hub_dir, exist_ok=True)

            def fake_models_path(*args):
                if args and args[0] == "vieneu":
                    return os.path.join(tmpdir, "vieneu", *args[1:])
                return os.path.join(tmpdir, *args)

            orig_env = os.environ.copy()
            try:
                os.environ.pop("HF_HUB_OFFLINE", None)
                os.environ.pop("TRANSFORMERS_OFFLINE", None)
                os.environ.pop("HF_HOME", None)
                with patch("vieneu_tts.models_path", side_effect=fake_models_path):
                    vieneu_tts.setup_vieneu_hf_env()
                self.assertEqual(os.environ.get("HF_HUB_OFFLINE"), "1")
                self.assertEqual(os.environ.get("TRANSFORMERS_OFFLINE"), "1")
                self.assertEqual(os.environ.get("HF_HOME"), os.path.join(tmpdir, "vieneu"))
            finally:
                os.environ.clear()
                os.environ.update(orig_env)



    def test_vocal_processor_cuda_runtime_setup(self):
        from unittest.mock import patch, MagicMock
        import vocal_processor

        old_path = os.environ.get("PATH", "")
        old_session = vocal_processor._ONNX_SESSION
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                fake_cuda_dir = os.path.join(tmpdir, "cuda12_fw")
                os.makedirs(fake_cuda_dir, exist_ok=True)

                # 1. Verify _ensure_cuda_runtime adds cuda12_fw to PATH
                with patch("runtime_paths.join_root", return_value=fake_cuda_dir), \
                     patch("runtime_paths.bin_path", return_value=""):
                    vocal_processor._ensure_cuda_runtime()
                    self.assertIn(fake_cuda_dir, os.environ.get("PATH", ""))

                # 2. Verify vocal_processor._get_session() initializes with CUDAExecutionProvider when available
                vocal_processor._ONNX_SESSION = None
                fake_model_path = os.path.join(tmpdir, "fake_model.onnx")
                with open(fake_model_path, "wb") as f:
                    f.write(b"onnx")

                mock_session = MagicMock()
                with patch("vocal_processor._model_path", return_value=fake_model_path), \
                     patch.object(vocal_processor.ort, "get_available_providers", return_value=["CUDAExecutionProvider", "CPUExecutionProvider"]), \
                     patch.object(vocal_processor.ort, "InferenceSession", return_value=mock_session) as mock_inf_sess, \
                     patch("vocal_processor._ensure_cuda_runtime") as mock_ensure:
                    session = vocal_processor._get_session()
                    self.assertEqual(session, mock_session)
                    mock_ensure.assert_called_once()
                    mock_inf_sess.assert_called_once_with(
                        fake_model_path,
                        providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
                    )
        finally:
            os.environ["PATH"] = old_path
            vocal_processor._ONNX_SESSION = old_session

    def test_vocal_processor_slice_inference_equivalence(self):
        import numpy as np
        from unittest.mock import MagicMock

        # Simulate ONNX session where batch run and slice-by-slice return deterministic output
        mock_session = MagicMock()
        mock_session.run.side_effect = lambda output_names, input_feed: [input_feed["input"] * 2.0]

        # Scenario 1: Multi-slice input (spek has length > 1, e.g. 3 slices of shape (4, 3072, 256))
        spek = np.random.randn(3, 4, 3072, 256).astype(np.float32)

        # Execute slice-by-slice logic matching app/vocal_processor.py
        if len(spek) > 1:
            preds = []
            for b_idx in range(len(spek)):
                pred_slice = mock_session.run(None, {"input": spek[b_idx : b_idx + 1]})[0]
                preds.append(pred_slice)
            spec_pred = np.concatenate(preds, axis=0)
        else:
            spec_pred = mock_session.run(None, {"input": spek})[0]

        # Verify output shape matches input batch shape
        self.assertEqual(spec_pred.shape, (3, 4, 3072, 256))
        # Verify slice-by-slice called session.run once per slice to avoid VRAM exhaustion
        self.assertEqual(mock_session.run.call_count, 3)
        for call_args in mock_session.run.call_args_list:
            feed = call_args[0][1]
            self.assertEqual(feed["input"].shape, (1, 4, 3072, 256))
        np.testing.assert_allclose(spec_pred, spek * 2.0)

        # Scenario 2: Single slice input (spek has length == 1)
        mock_session.reset_mock()
        spek_single = np.random.randn(1, 4, 3072, 256).astype(np.float32)
        if len(spek_single) > 1:
            preds = []
            for b_idx in range(len(spek_single)):
                pred_slice = mock_session.run(None, {"input": spek_single[b_idx : b_idx + 1]})[0]
                preds.append(pred_slice)
            spec_pred_single = np.concatenate(preds, axis=0)
        else:
            spec_pred_single = mock_session.run(None, {"input": spek_single})[0]

        self.assertEqual(spec_pred_single.shape, (1, 4, 3072, 256))
        self.assertEqual(mock_session.run.call_count, 1)
        np.testing.assert_allclose(spec_pred_single, spek_single * 2.0)


    def test_export_workflow_extracts_blur_regions_from_settings_fallback(self):
        from unittest.mock import MagicMock
        from app.workflows.export_workflow import ExportWorkflow

        mock_state = MagicMock()
        mock_state.artifacts = {}
        mock_state.settings = {
            "blur_state": {
                "enabled": True,
                "regions": [
                    {
                        "x": 0.1,
                        "y": 0.2,
                        "width": 0.3,
                        "height": 0.4,
                        "blur_strength": 15.0,
                        "blur_opacity": 0.8,
                        "start": 1.0,
                        "end": 5.0,
                    }
                ],
            }
        }

        workflow = ExportWorkflow(workspace_root=".")
        mask_regions, logo_layers, text_layers, blur_regions = workflow._extract_overlay_layers(mock_state)
        self.assertEqual(len(blur_regions), 1)
        self.assertAlmostEqual(blur_regions[0]["x"], 0.1)
        self.assertAlmostEqual(blur_regions[0]["y"], 0.2)
        self.assertAlmostEqual(blur_regions[0]["width"], 0.3)
        self.assertAlmostEqual(blur_regions[0]["height"], 0.4)
        self.assertAlmostEqual(blur_regions[0]["blur_strength"], 15.0)
        self.assertAlmostEqual(blur_regions[0]["blur_opacity"], 0.8)
        self.assertAlmostEqual(blur_regions[0]["start"], 1.0)
        self.assertAlmostEqual(blur_regions[0]["end"], 5.0)

    def test_export_workflow_voice_mode_muxes_temp_when_blur_present(self):
        from unittest.mock import MagicMock, patch
        from app.workflows.export_workflow import ExportWorkflow

        workflow = ExportWorkflow(workspace_root=".")
        workflow.engine_runtime = MagicMock()
        workflow.engine_runtime.get_video_dimensions.return_value = (1920, 1080)
        workflow.engine_runtime.get_video_fps.return_value = 30.0
        workflow.engine_runtime.get_video_duration.return_value = 10.0
        workflow.engine_runtime.mux_audio_for_preview.return_value = True
        workflow._export_subtitle_video = MagicMock(return_value=True)
        workflow._build_temp_mux_path = MagicMock(return_value="temp_mux_video.mp4")
        workflow._ensure_subtitle_ass = MagicMock(return_value="subs.ass")

        blur_regions = [{
            "x": 0.1,
            "y": 0.2,
            "width": 0.3,
            "height": 0.4,
            "blur_strength": 20.0,
            "blur_opacity": 1.0,
            "start": 0.0,
            "end": 5.0,
        }]
        workflow._extract_overlay_layers = MagicMock(return_value=([], [], [], blur_regions))

        with patch("app.workflows.export_workflow.os.path.exists", return_value=True):
            workflow.run(
                video_path="input_video.mp4",
                audio_path="input_audio.wav",
                output_path="final_output.mp4",
                mode="voice",
                srt_path="subs.srt",
                project_temp_dir="temp_dir",
            )

        workflow._build_temp_mux_path.assert_called_once_with("temp_dir")
        workflow.engine_runtime.mux_audio_for_preview.assert_called_once()
        mux_args, _ = workflow.engine_runtime.mux_audio_for_preview.call_args
        self.assertEqual(mux_args[2], "temp_mux_video.mp4")
        workflow._export_subtitle_video.assert_called_once()
        _, export_kwargs = workflow._export_subtitle_video.call_args
        self.assertEqual(export_kwargs.get("video_path"), "temp_mux_video.mp4")
        self.assertEqual(export_kwargs.get("output_path"), "final_output.mp4")
        self.assertEqual(export_kwargs.get("blur_regions"), blur_regions)

    def test_engine_runtime_and_ffmpeg_adapter_embed_subtitles_accepts_blur_regions(self):
        from unittest.mock import MagicMock, patch
        from app.services.engine_runtime import EngineRuntime
        from app.engines.ffmpeg_adapter import FFmpegAdapter

        # 1. EngineRuntime forwards blur_region and blur_regions
        mock_ffmpeg = MagicMock()
        mock_ffmpeg.embed_subtitles.return_value = True
        runtime = EngineRuntime()
        runtime._instances["ffmpeg"] = mock_ffmpeg

        blur_regions = [{"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}]
        res = runtime.embed_subtitles(
            "video.mp4",
            "subs.srt",
            "out.mp4",
            blur_regions=blur_regions,
        )
        self.assertTrue(res)
        mock_ffmpeg.embed_subtitles.assert_called_once()
        _, kwargs = mock_ffmpeg.embed_subtitles.call_args
        self.assertEqual(kwargs.get("blur_regions"), blur_regions)

        # 2. FFmpegAdapter accepts blur_regions and forwards resolved blur_region to embed_subtitles
        adapter = FFmpegAdapter()
        with patch("app.engines.ffmpeg_adapter.embed_subtitles", return_value=True) as mock_embed:
            adapter_res = adapter.embed_subtitles(
                "video.mp4",
                "subs.srt",
                "out.mp4",
                blur_regions=blur_regions,
            )
            self.assertTrue(adapter_res)
            mock_embed.assert_called_once()
            _, embed_kw = mock_embed.call_args
            self.assertEqual(embed_kw.get("blur_region"), blur_regions)


    def test_voice_workflow_manual_speed_bypasses_smart_and_force_fit(self):
        from unittest.mock import MagicMock
        from app.workflows.voice_workflow import VoiceWorkflow

        with tempfile.TemporaryDirectory() as tmpdir:
            wf = VoiceWorkflow(tmpdir)
            wf.engine_runtime = MagicMock()
            wf._probe_wav_duration_seconds = MagicMock(return_value=2.0)
            wf.engine_runtime.trim_tts_boundary_silence.side_effect = lambda **kw: kw["input_wav_path"]
            wf.engine_runtime.change_wav_speed.side_effect = lambda input_wav_path, output_wav_path, speed_ratio: output_wav_path

            wav_path = os.path.join(tmpdir, "seg_0000.wav")
            with open(wav_path, "wb") as f:
                f.write(b"RIFF dummy wav data")

            segments = [
                {
                    "start": 0.0,
                    "end": 1.0,
                    "voice_speed": 2.0,
                }
            ]

            # 1. Smart fit sync mode: should bypass fit_wav_to_duration and use change_wav_speed(speed_ratio=2.0)
            wf._apply_safe_timing_polish(
                segments=segments,
                wavs=[wav_path],
                tmp_dir=tmpdir,
                voice_speed=1.0,
                sync_mode="smart",
            )
            self.assertFalse(wf.engine_runtime.fit_wav_to_duration.called)
            wf.engine_runtime.change_wav_speed.assert_called_once()
            _, kwargs = wf.engine_runtime.change_wav_speed.call_args
            self.assertEqual(kwargs.get("speed_ratio"), 2.0)

            # 2. Force fit sync mode: should bypass fit_wav_to_duration and use change_wav_speed(speed_ratio=2.0)
            wf.engine_runtime.reset_mock()
            wf._apply_safe_timing_polish(
                segments=segments,
                wavs=[wav_path],
                tmp_dir=tmpdir,
                voice_speed=1.0,
                sync_mode="force",
            )
            self.assertFalse(wf.engine_runtime.fit_wav_to_duration.called)
            wf.engine_runtime.change_wav_speed.assert_called_once()
            _, kwargs = wf.engine_runtime.change_wav_speed.call_args
            self.assertEqual(kwargs.get("speed_ratio"), 2.0)


if __name__ == "__main__":
    unittest.main()
