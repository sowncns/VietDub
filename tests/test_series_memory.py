"""Cross-episode identity, snapshot isolation, persistence and UI contracts."""
from copy import deepcopy
import os
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "app"):
    sys.path.insert(0, str(directory))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from services.character_workspace import guidance, save_workspace, with_speakers
from services.project_service import ProjectService
from services.series_memory import SeriesMemoryStore, applied_guidance, apply_memory, binding_for, current_mapping, publish_profiles, speaker_readiness, suggest_links

CUES = [dict(start=0, end=1, text="Hello junior", speaker="SPEAKER_00"),
        dict(start=2, end=3, text="Hello senior", speaker="SPEAKER_01")]
WORKSPACE = {"context": "Episode one at school", "profiles": {
    "SPEAKER_00": {"name": "Minh", "gender": "nam", "role": "sinh viên năm ba",
                   "relations": {"SPEAKER_01": {"self": "anh", "address": "em", "relationship": "đàn em"}}},
    "SPEAKER_01": {"name": "Hà", "gender": "nữ", "role": "sinh viên năm nhất",
                   "relations": {"SPEAKER_00": {"self": "em", "address": "anh", "relationship": "đàn anh"}}},
}}


def saved_series(tmp_path):
    store = SeriesMemoryStore(tmp_path)
    series = store.create("Chuyện sân trường", "vi")
    series, mapping = publish_profiles(series, WORKSPACE, {}, create_speakers=list(WORKSPACE["profiles"]))
    series["notes"] = "Giữ nguyên tên nhân vật giữa các tập."
    series["glossary"] = [{"source": "学长", "translation": "đàn anh"}]
    return store, store.save(series, expected_revision=1), mapping


def test_unicode_roundtrip_and_cross_episode_ids_are_remapped_explicitly(tmp_path):
    store, series, mapping = saved_series(tmp_path)
    other = with_speakers({"context": "Episode two on a train", "profiles": {}}, CUES)
    reversed_map = {"SPEAKER_00": mapping["SPEAKER_01"], "SPEAKER_01": mapping["SPEAKER_00"]}
    binding = binding_for(series, reversed_map, CUES, "zh", "vi")
    applied = apply_memory(other, store.load(series["id"]), binding, CUES, "zh", "vi")
    assert applied["profiles"]["SPEAKER_00"]["name"] == "Hà"
    assert applied["profiles"]["SPEAKER_00"]["relations"]["SPEAKER_01"]["self"] == "em"
    assert applied["profiles"]["SPEAKER_01"]["relations"]["SPEAKER_00"]["self"] == "anh"
    assert applied["context"] == other["context"]
    assert "学长 -> đàn anh" in guidance(applied)
    assert all(character not in ("SPEAKER_00", "SPEAKER_01") for character in series["characters"])
    assert "series_memory" not in other
    assert store.list()[0]["name"] == "Chuyện sân trường"


def test_series_changes_and_deletion_do_not_change_project_snapshots(tmp_path):
    store, series, mapping = saved_series(tmp_path)
    binding = binding_for(series, mapping, CUES, "en", "vi")
    applied = apply_memory(WORKSPACE, series, binding, CUES, "en", "vi")
    original = deepcopy(applied)
    series["notes"] = "New common rules"
    series["characters"][mapping["SPEAKER_00"]]["name"] = "New name"
    revised = store.save(series, expected_revision=series["revision"])
    assert applied == original
    store.delete(series["id"], expected_revision=revised["revision"])
    assert applied == original
    assert "Giữ nguyên tên" in guidance(applied)


def test_mapping_is_not_inferred_from_speaker_numbers_and_stale_links_are_rejected(tmp_path):
    _, series, mapping = saved_series(tmp_path)
    assert current_mapping({}, series, CUES, "en", "vi") == {}
    binding = binding_for(series, mapping, CUES, "en", "vi")
    changed = deepcopy(CUES)
    changed[0]["speaker"] = "SPEAKER_01"
    assert current_mapping(binding, series, changed, "en", "vi") == {}
    with pytest.raises(ValueError, match="speaker labels changed"):
        apply_memory(WORKSPACE, series, binding, changed, "en", "vi")
    with pytest.raises(ValueError, match="different target language"):
        binding_for(series, mapping, CUES, "en", "ja")


def test_partial_episode_does_not_erase_known_profiles_or_unmapped_relationships(tmp_path):
    _, series, mapping = saved_series(tmp_path)
    episode = {"profiles": {"NEW_00": {"name": "", "role": "", "relations": {}}}}
    updated, _ = publish_profiles(series, episode, {"NEW_00": mapping["SPEAKER_00"]})
    assert updated == series
    episode["profiles"]["NEW_00"]["role"] = "new role"
    updated, _ = publish_profiles(series, episode, {"NEW_00": mapping["SPEAKER_00"]})
    assert updated["characters"][mapping["SPEAKER_00"]]["role"] == "new role"
    assert updated["characters"][mapping["SPEAKER_00"]]["relations"] == series["characters"][mapping["SPEAKER_00"]]["relations"]


def test_conflicting_fragments_cannot_silently_overwrite_same_character(tmp_path):
    store, series, mapping = saved_series(tmp_path)
    before = store.path(series["id"]).read_bytes()
    with pytest.raises(ValueError, match="profiles conflict"):
        publish_profiles(series, WORKSPACE, {speaker: mapping["SPEAKER_00"] for speaker in WORKSPACE["profiles"]})
    assert store.path(series["id"]).read_bytes() == before


def test_compatible_fragments_can_share_one_stable_character(tmp_path):
    _, series, mapping = saved_series(tmp_path)
    profiles = {"profiles": {"A": {"name": "Minh"}, "B": {"role": "sinh viên năm ba"}}}
    updated, result = publish_profiles(series, profiles, {"A": mapping["SPEAKER_00"], "B": mapping["SPEAKER_00"]})
    assert result["A"] == result["B"]
    assert updated["characters"][result["A"]]["name"] == "Minh"


def test_atomic_write_failure_and_stale_revision_preserve_previous_memory(tmp_path):
    store, series, _ = saved_series(tmp_path)
    stale = deepcopy(series)
    series["notes"] = "New revision"
    revised = store.save(series, expected_revision=series["revision"])
    before = store.path(series["id"]).read_bytes()
    with pytest.raises(ValueError, match="changed"):
        store.save(stale, expected_revision=stale["revision"])
    with pytest.raises(ValueError, match="changed"):
        store.delete(stale["id"], expected_revision=stale["revision"])
    with patch.object(ProjectService, "_write_json_atomically", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            store.save(revised, expected_revision=revised["revision"])
    assert store.path(series["id"]).read_bytes() == before


def test_store_lock_prevents_two_windows_from_publishing_simultaneously(tmp_path):
    store, series, _ = saved_series(tmp_path)
    with store._write_lock():
        with pytest.raises(ValueError, match="another window"):
            SeriesMemoryStore(tmp_path).save(series, expected_revision=series["revision"])


@pytest.mark.parametrize("bad_id", ["../project", "../../outside", "", "not-a-uuid"])
def test_invalid_ids_cannot_address_other_files(tmp_path, bad_id):
    store = SeriesMemoryStore(tmp_path)
    with pytest.raises(ValueError, match="Invalid series ID"):
        store.load(bad_id)


def test_corrupt_record_and_duplicate_terminology_are_rejected(tmp_path):
    store, series, _ = saved_series(tmp_path)
    (store.directory / "invalid.json").write_text("{", encoding="utf-8")
    assert len(store.list()) == 1
    series["glossary"] = [{"source": "Term", "translation": "A"}, {"source": "term", "translation": "B"}]
    with pytest.raises(ValueError, match="only once"):
        store.save(series, expected_revision=series["revision"])


def test_suggestions_use_unique_names_and_exclude_generic_speaker_labels(tmp_path):
    _, series, mapping = saved_series(tmp_path)
    assert suggest_links(WORKSPACE, series) == mapping
    duplicate = deepcopy(series)
    duplicate["characters"][mapping["SPEAKER_01"]]["name"] = "Minh"
    assert suggest_links(WORKSPACE, duplicate) == {}
    generic = deepcopy(series)
    generic["characters"][mapping["SPEAKER_00"]]["name"] = "SPEAKER_00"
    assert suggest_links({"profiles": {"OTHER_ID": {"name": "SPEAKER_00"}}}, generic) == {}


def test_explicit_series_context_is_used_when_automatic_analysis_is_off(tmp_path):
    from workflows.prepare_workflow import PrepareWorkflow
    store, series, mapping = saved_series(tmp_path)
    video = tmp_path / "episode.mp4"
    video.touch()
    workflow = PrepareWorkflow(str(tmp_path))
    state = workflow.project_service.ensure_project(str(video))
    binding = binding_for(series, mapping, CUES, "en", "vi")
    workspace = apply_memory(WORKSPACE, series, binding, CUES, "en", "vi")
    save_workspace(state.project_root, workspace)
    assert applied_guidance(workspace, CUES, "en", "ja") == ""
    changed = deepcopy(CUES)
    changed[0]["text"] = "different episode"
    assert applied_guidance(workspace, changed, "en", "vi") == ""
    with patch.dict(os.environ, {"CAPCAP_RUNTIME_PROFILE": "local"}), \
         patch("workflows.prepare_workflow.ResourceDownloadService.validate_pipeline_runtime", return_value=[]), \
         patch("workflows.prepare_workflow.ResourceDownloadService.validate_ocr_runtime", return_value=[]), \
         patch("workflows.prepare_workflow.subprocess.run"), \
         patch("services.character_workspace.analyze_characters") as analyze, \
         patch.object(workflow.engine_runtime, "transcribe_video_ocr", return_value=CUES), \
         patch.object(workflow.engine_runtime, "translate_segments", return_value=CUES) as translate:
        workflow.run(str(video), source_language="en", transcription_engine="ocr", analyze_dialogue_context=False)
        assert "学长 -> đàn anh" in translate.call_args.kwargs["context_guidance"]
        assert "self=anh, address=em" in translate.call_args.kwargs["context_guidance"]
        analyze.assert_not_called()


def test_readiness_counts_dialogue_labels_in_metadata_and_ignores_empty_rows():
    rows = [{"text": "one", "metadata": {"speaker": "A"}}, {"original_text": "two", "speaker": "B"},
            {"text": "missing"}, {"text": " "}]
    assert speaker_readiness(rows, {"A": "known"}) == {
        "total": 3, "missing": 1, "speakers": {"A", "B"}, "unlinked": {"B"}}
