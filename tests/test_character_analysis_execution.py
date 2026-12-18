"""UI analysis choices must not start models from the main workflow."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import wave
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "app"):
    sys.path.insert(0, str(directory))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from services.character_workspace import cue_key, save_workspace, source_signature
from workflows.prepare_workflow import PrepareWorkflow


CUES = [{"text": "hello", "start": 0, "end": .5}, {"text": "goodbye", "start": .5, "end": 1}]


def write_audio(path):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x10\x01" * 16000)
    return str(path)


@pytest.mark.parametrize("cached", [False, True])
def test_reuse_mode_never_runs_models_and_preserves_saved_labels_and_context(tmp_path, cached):
    from services.speaker_diarization_service import SpeakerDiarizationService
    workflow = PrepareWorkflow(str(tmp_path))
    video = tmp_path / "video.mp4"
    video.touch()
    state = workflow.project_service.ensure_project(str(video))
    audio = Path(state.project_root) / "source" / "extracted_audio.wav"
    write_audio(audio)
    state.set_artifact("extracted_audio", str(audio))
    state.set_setting("extraction_signature", workflow.project_service.build_extraction_signature(str(video)))
    turns = [{"start": 0, "end": .5, "speaker": "SPEAKER_00"},
             {"start": .5, "end": 1, "speaker": "SPEAKER_01"}]
    if cached:
        workflow.project_service.save_json_artifact(state, "speaker_diarization", "analysis/speaker_diarization.json", turns)
        state.set_setting("speaker_diarization_signature",
                          workflow._speaker_diarization_signature(str(audio), SpeakerDiarizationService.cache_key()))
        labeled = workflow._apply_speaker_labels(deepcopy(CUES), turns)
        # A manually corrected cue has priority over stored automatic turns.
        labeled[1]["speaker"] = "SPEAKER_00"
        save_workspace(state.project_root, {
            "context": "Reviewed context", "profiles": {"SPEAKER_00": {"name": "Anna"}},
            "source_signature": source_signature(labeled, "en", "vi"),
            "speaker_overrides": {cue_key(CUES[1]): "SPEAKER_00"},
        })
    workflow.project_service.save_project(state)
    with patch.dict(os.environ, {"CAPCAP_RUNTIME_PROFILE": "local", "CAPCAP_AUTO_TRANSLATION_CONTEXT": "1"}), \
         patch("workflows.prepare_workflow.ResourceDownloadService.validate_pipeline_runtime", return_value=[]), \
         patch.object(workflow, "_prepare_asr_working_audio", side_effect=lambda path, _: path), \
         patch("services.speech_timing.SpeechTiming") as timing, \
         patch.object(workflow.engine_runtime, "transcribe_audio_capcut", return_value=deepcopy(CUES)), \
         patch.object(workflow.engine_runtime, "translate_segments", return_value=CUES) as translate, \
         patch.object(SpeakerDiarizationService, "diarize", side_effect=AssertionError("must not detect")) as detect, \
         patch("services.character_workspace.analyze_characters", side_effect=AssertionError("must not analyze")) as analyze:
        timing.return_value.align.side_effect = lambda rows: rows
        result = workflow.run(str(video), source_language="en", transcription_engine="capcut",
                              speaker_diarization=True, analyze_dialogue_context=True, reuse_saved_analysis=True)
    detect.assert_not_called()
    analyze.assert_not_called()
    sent = translate.call_args.args[0]
    assert [row.get("speaker", "") for row in sent] == (["SPEAKER_00"] * 2 if cached else [""] * 2)
    context = translate.call_args.kwargs["context_guidance"]
    assert ("Reviewed context" in context) if cached else (context == "__SKIP__")
    assert result.steps["diarize"] == ("done" if cached else "skipped")


def test_saved_context_for_different_transcript_is_not_used(tmp_path):
    workflow = PrepareWorkflow(str(tmp_path))
    video = tmp_path / "video.mp4"
    video.touch()
    state = workflow.project_service.ensure_project(str(video))
    save_workspace(state.project_root, {"context": "Wrong old context", "profiles": {},
        "source_signature": source_signature([dict(CUES[0], text="different text")], "en", "vi")})
    with patch.dict(os.environ, {"CAPCAP_RUNTIME_PROFILE": "local"}), \
         patch("workflows.prepare_workflow.ResourceDownloadService.validate_pipeline_runtime", return_value=[]), \
         patch("workflows.prepare_workflow.ResourceDownloadService.validate_ocr_runtime", return_value=[]), \
         patch("workflows.prepare_workflow.subprocess.run"), \
         patch.object(workflow.engine_runtime, "transcribe_video_ocr", return_value=CUES), \
         patch.object(workflow.engine_runtime, "translate_segments", return_value=CUES) as translate, \
         patch("services.character_workspace.analyze_characters") as analyze:
        workflow.run(str(video), source_language="en", transcription_engine="ocr", reuse_saved_analysis=True)
    assert translate.call_args.kwargs["context_guidance"] == "__SKIP__"
    analyze.assert_not_called()


def test_queue_ignores_legacy_analysis_execution_flags(tmp_path):
    from queue_worker import run_job
    runtime = MagicMock()
    runtime.project_service.projects_root = str(tmp_path / "projects")
    runtime.project_service._build_project_id.return_value = "project"
    runtime.run_prepare.side_effect = RuntimeError("stop after inspecting prepare")
    config = {"prepare": {"speaker_diarization": True, "analyze_dialogue_context": True}}
    with patch("services.workflow_runtime.WorkflowRuntime", return_value=runtime):
        with pytest.raises(RuntimeError, match="stop after inspecting prepare"):
            run_job(str(tmp_path), "video.mp4", config, task="process")
    assert runtime.run_prepare.call_args.kwargs["speaker_diarization"] is False
    assert runtime.run_prepare.call_args.kwargs["analyze_dialogue_context"] is False
    assert runtime.run_prepare.call_args.kwargs["reuse_saved_analysis"] is True
    assert config["prepare"]["speaker_diarization"] is True  # no mutation of the stored profile
