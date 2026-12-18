import os
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, patch
import sys
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "app"):
    sys.path.insert(0, str(directory))


from services.character_workspace import (
    apply_speaker_overrides, cue_key, guidance, load_workspace, save_workspace,
    prepare_guidance,
    analyze_characters,
)
from services.project_service import ProjectService



def test_manual_context_is_preserved_when_workflow_runs_again(tmp_path):
    data = {"context": "User's corrected setting", "profiles": {}, "edited": True, "stale": True}
    save_workspace(str(tmp_path), data)
    with patch("services.character_workspace.analyze_characters") as analyze:
        assert prepare_guidance(str(tmp_path), [{"text": "Hello"}], "en", "vi") == data["context"]
        analyze.assert_not_called()


def test_character_analysis_parses_fenced_json_and_filters_unknown_speakers():
    from translation import TranslationOrchestrator
    provider = MagicMock()
    provider.is_configured.return_value = True
    provider.generate_text.return_value = (
        'Here is the result.\n```json\n{"context":"Campus conversation","profiles":'
        '{"SPEAKER_00":{"name":"Senior","role":"Student","relations":{"SPEAKER_99":{"self":"I"}}},'
        '"SPEAKER_99":{"name":"Invented"}}}\n```'
    )
    with patch.object(TranslationOrchestrator, "_resolve_ai_provider", return_value=("openai", provider)):
        data = analyze_characters([{"text": "Hello", "speaker": "SPEAKER_00"}], "en", "vi")
    assert set(data["profiles"]) == {"SPEAKER_00"}
    assert data["profiles"]["SPEAKER_00"]["relations"] == {}
    assert data["context"] == "Campus conversation"


def test_profile_roundtrip_preserves_two_way_rules_and_manual_speakers(tmp_path):
    cues = [{"start": 1, "end": 2, "text": "Hello", "speaker": "SPEAKER_00"}]
    data = {
        "context": "University dialogue", "edited": True, "stale": True,
        "profiles": {
            "SPEAKER_00": {"name": "Senior", "relations": {"SPEAKER_01": {"self": "anh", "address": "em"}}},
            "SPEAKER_01": {"name": "Junior", "relations": {"SPEAKER_00": {"self": "em", "address": "anh"}}},
        },
        "speaker_overrides": {cue_key(cues[0]): "SPEAKER_01"},
    }
    save_workspace(str(tmp_path), data)
    restored = load_workspace(str(tmp_path))
    assert restored == data
    assert "self=anh, address=em" in guidance(restored)
    assert "self=em, address=anh" in ProjectService.load_dialogue_context(str(tmp_path))
    assert apply_speaker_overrides(deepcopy(cues), restored)[0]["speaker"] == "SPEAKER_01"
    unrelated = [dict(cues[0], text="Different dialogue")]
    assert apply_speaker_overrides(unrelated, restored)[0]["speaker"] == "SPEAKER_00"
    assert load_workspace(str(tmp_path / "other"))["profiles"] == {}


def test_clearing_manual_context_clears_guidance_used_by_translation(tmp_path):
    save_workspace(str(tmp_path), {"context": "Old rules", "profiles": {}})
    cleared = {"context": "", "profiles": {}, "edited": True}
    save_workspace(str(tmp_path), cleared)
    assert load_workspace(str(tmp_path)) == cleared
    assert ProjectService.load_dialogue_context(str(tmp_path)) == ""


def test_manual_guidance_write_failure_is_reported_to_caller(tmp_path):
    original_write = ProjectService._write_json_atomically

    def fail_guidance(path, payload):
        if Path(path).name == "dialogue_context.json":
            raise OSError("Disk full")
        original_write(path, payload)

    with patch.object(ProjectService, "_write_json_atomically", side_effect=fail_guidance):
        with pytest.raises(OSError, match="Disk full"):
            save_workspace(str(tmp_path), {"context": "New rules", "profiles": {}})
