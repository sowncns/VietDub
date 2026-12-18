"""Queue/Performance contracts, including isolated workers with synthetic media.

These tests never call AI providers: imported transcript + skip translation.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
for directory in (ROOT,ROOT/"app"):
    if str(directory) not in sys.path:sys.path.insert(0,str(directory))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from services.project_service import ProjectService
from services import processing_queue as queue
from runtime_paths import bin_path,subprocess_hidden_kwargs


class PerformanceQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=tempfile.TemporaryDirectory()
        cls.fixture=Path(cls.folder.name)/"fixture.mp4"
        ffmpeg=bin_path("ffmpeg","ffmpeg.exe")
        if not Path(ffmpeg).is_file():raise unittest.SkipTest("FFmpeg not installed")
        subprocess.run([ffmpeg,"-v","error","-y","-f","lavfi","-i","color=c=blue:s=320x180:d=1","-f","lavfi","-i","sine=frequency=440:duration=1","-c:v","libx264","-c:a","aac","-shortest",str(cls.fixture)],check=True,capture_output=True,**subprocess_hidden_kwargs())

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        self.workspace=tempfile.TemporaryDirectory()
        self.root=Path(self.workspace.name)
        self.service=ProjectService(str(self.root))
        self.environment=dict(os.environ)

    def tearDown(self):
        queue.release("test")
        os.environ.clear();os.environ.update(self.environment)
        self.workspace.cleanup()


    def source(self,name="video.mp4"):
        video=self.root/name
        shutil.copyfile(self.fixture,video)
        return video

    def test_store_deduplicates_recovers_interrupted_and_preserves_identity(self):
        video=self.source()
        store=queue.ProcessingQueue(self.root)
        store.add([str(video),str(video)])
        self.assertEqual(len(store.jobs),1)
        key=store.jobs[0]["id"]
        store.jobs[0]["status"]="running";store.save()
        restored=queue.ProcessingQueue(self.root)
        self.assertEqual(restored.jobs[0]["id"],key)
        self.assertEqual(restored.jobs[0]["status"],"interrupted")
        restored.retry(restored.jobs[0])
        self.assertEqual(restored.jobs[0]["status"],"pending")


    def test_completed_quality_project_cannot_be_added_to_performance(self):
        from services.project_work_mode import project_work_mode
        video=self.source()
        state=self.service.ensure_project(str(video))
        state.set_step_status("export","done")
        self.service.save_project(state)
        path=Path(self.service.project_file(state.project_root));before=path.read_bytes()
        store=queue.ProcessingQueue(self.root)
        self.assertEqual(project_work_mode(self.root,str(video)),"quality")
        self.assertEqual(store.add([str(video)]),[str(video)])
        self.assertFalse(store.jobs)
        self.assertEqual(path.read_bytes(),before)
        # Ownership is persistent, including after the queue/app is reopened.
        state.set_setting("ui_work_mode","quality");self.service.save_project(state)
        self.assertEqual(queue.ProcessingQueue(self.root).add([str(video)]),[str(video)])


    def test_corrupt_queue_retains_backup(self):
        (self.root/"processing_queue.json").write_text("{invalid")
        store=queue.ProcessingQueue(self.root)
        self.assertFalse(store.jobs)
        self.assertTrue(list(self.root.glob("processing_queue.invalid-*.json")))


    def test_project_save_failure_preserves_complete_previous_json(self):
        video=self.source();state=self.service.ensure_project(str(video))
        target=Path(self.service.project_file(state.project_root));before=target.read_bytes()
        # Fail after writing the temporary file, independent of the JSON
        # serializer, and verify the previous published project survives.
        with patch("services.project_service.os.fsync",side_effect=OSError("disk full")),self.assertRaises(OSError):
            self.service.save_project(state)
        self.assertEqual(target.read_bytes(),before)
        self.assertFalse(list(target.parent.glob(".project-*.tmp")))


    def test_grouped_tts_keeps_cue_times_and_audio_references(self):
        from services.voice_edit_service import group_voice_segments,merge_generated_voice_segments
        source=[dict(start=0,end=.4,text="First",tts_group_id="g"),dict(start=.4,end=.8,text="Second",tts_group_id="g")]
        grouped=group_voice_segments(source)
        self.assertEqual(len(grouped),1)
        self.assertEqual(grouped[0]["text"],"First Second")
        generated=[dict(grouped[0],_wav_path="speech.wav",_audio_end=1,voice_speed=1.1)]
        merge_generated_voice_segments(source,generated)
        self.assertEqual([(s["start"],s["end"]) for s in source],[(0,.4),(.4,.8)])
        self.assertTrue(all(s["_wav_path"]=="speech.wav" for s in source))
        self.assertTrue(all(s["voice_speed"]==1.1 for s in source))


class BrowserAIQueueEnvironmentTests(unittest.TestCase):
    def test_restore_profile_environment_preserves_browser_ai_settings(self):
        for key in ("CAPCAP_BROWSER_AI_PLATFORM", "CAPCAP_BROWSER_AI_TEMP_CHAT", "CAPCAP_BROWSER_AI_WORKERS"):
            self.assertIn(key, queue.ENV_KEYS)
        with patch.dict(os.environ, {}, clear=False):
            queue.restore_profile_environment({
                "environment": {
                    "CAPCAP_BROWSER_AI_PLATFORM": "chatgpt",
                    "CAPCAP_BROWSER_AI_TEMP_CHAT": "0",
                    "CAPCAP_BROWSER_AI_WORKERS": "3",
                }
            })
            self.assertEqual(os.environ.get("CAPCAP_BROWSER_AI_PLATFORM"), "chatgpt")
            self.assertEqual(os.environ.get("CAPCAP_BROWSER_AI_TEMP_CHAT"), "0")
            self.assertEqual(os.environ.get("CAPCAP_BROWSER_AI_WORKERS"), "3")


if __name__=="__main__":unittest.main()
