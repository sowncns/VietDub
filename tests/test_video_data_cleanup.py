import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import hashlib

ROOT=Path(__file__).resolve().parents[1]
for directory in (ROOT,ROOT/'app'):
    sys.path.insert(0,str(directory))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from services.project_service import ProjectService
from services.video_data_cleanup import clean_generated_video_data,delete_project_video_data


class VideoDataCleanupTests(unittest.TestCase):
    def test_clean_keeps_log_and_source_and_removes_caches(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);video=root/'source.mp4';video.write_bytes(b'source')
            service=ProjectService(folder);service.ensure_project(str(video))
            log=root/'temp'/'capcap_runtime.log';log.parent.mkdir();log.write_text('session')
            (log.parent/'preview.wav').write_bytes(b'preview')
            with log.open('a'):
                result=clean_generated_video_data(folder)
            self.assertFalse(result.errors)
            self.assertFalse(result.remaining_project_ids)
            self.assertEqual(log.read_text(),'session')
            self.assertEqual(video.read_bytes(),b'source')
            self.assertFalse((log.parent/'preview.wav').exists())


    def test_single_project_cleanup_removes_its_caches_and_preserves_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);video=root/'source.mp4';video.write_bytes(b'source')
            service=ProjectService(folder);state=service.ensure_project(str(video))
            other=root/'other.mp4';other.write_bytes(b'other');other_state=service.ensure_project(str(other))
            digest=hashlib.md5(str(video).encode()).hexdigest()
            targets=[root/'temp/projects'/state.project_id/'voice.wav',root/'temp'/state.project_id/'old.wav',
                     root/'temp/launcher_thumbs'/f'{digest}.jpg',root/'temp'/f'waveform_{digest[:12]}.wav',
                     root/'temp/timeline_visuals'/f'{digest[:12]}.json',
                     root/'temp/timeline_thumbnails'/f'launcher_{digest[:12]}_v4_000.jpg']
            for target in targets:
                target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b'cache')
            keep=root/'temp/keep.wav';keep.write_bytes(b'keep')
            result=delete_project_video_data(folder,str(video))
            self.assertFalse(result.errors)
            self.assertFalse(Path(state.project_root).exists())
            self.assertTrue(Path(other_state.project_root).is_dir())
            self.assertTrue(all(not target.exists() for target in targets))
            self.assertEqual(video.read_bytes(),b'source')
            self.assertEqual(keep.read_bytes(),b'keep')

    def test_single_cleanup_refuses_source_inside_selected_data_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'projects/imported/source.mp4'
            source.parent.mkdir(parents=True);source.write_bytes(b'only copy')
            with patch.object(ProjectService,'_build_project_id',return_value='imported'):
                result=delete_project_video_data(folder,str(source))
            self.assertTrue(result.errors)
            self.assertFalse(result.projects_checked)
            self.assertEqual(source.read_bytes(),b'only copy')


    def test_delete_project_refuses_redirected_project_root(self):
        with tempfile.TemporaryDirectory() as folder,tempfile.TemporaryDirectory() as outside:
            root=Path(folder);video=root/'source.mp4';video.write_bytes(b'source')
            victim=Path(outside)/'keep.txt';victim.write_text('keep')
            try:
                (root/'projects').symlink_to(outside,target_is_directory=True)
            except OSError as exc:
                self.skipTest(f'Symlink creation unavailable: {exc}')
            result=delete_project_video_data(folder,str(video))
            self.assertTrue(result.errors)
            self.assertFalse(result.projects_checked)
            self.assertEqual(victim.read_text(),'keep')


if __name__=='__main__':unittest.main()
