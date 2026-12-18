"""Layout geometry, real FFmpeg composition and editor project contracts."""
import re
import subprocess
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
from app.video_layout import map_point, canvas_point, filter_chain
from runtime_paths import bin_path


class VideoLayoutTests(unittest.TestCase):
    def test_covered_background_skips_compositing_but_retains_fill_crop(self):
        cfg = dict(template="free", background="image", image="unused.png")
        self.assertEqual(filter_chain(cfg, 1920, 1080, 1920, 1080), "setsar=1")
        fill = filter_chain(cfg, 1080, 1920, 1920, 1080, "fill")
        self.assertIn("crop=1080:1920", fill)
        self.assertNotIn("movie=", fill)
        self.assertIn("movie=", filter_chain(cfg, 1080, 1920, 1920, 1080))
    def test_static_image_mask_shadow_preserve_source_frame_times(self):
        ffmpeg=bin_path('ffmpeg','ffmpeg.exe')
        for fps in (24,25,30,60):
            for background in ('color','image','blur'):
                cfg=dict(template='frame',background=background,image=str(ROOT/'assets/capcap.png'),
                         corner=12,shadow=8,video_height=80)
                graph=filter_chain(cfg,180,320,320,180)
                p=subprocess.run([ffmpeg,'-hide_banner','-loglevel','info','-f','lavfi','-i',
                    f'testsrc2=s=320x180:r={fps}:d=1','-vf',graph+',showinfo',
                    '-fps_mode','passthrough','-f','null','-'],capture_output=True,timeout=20)
                stderr=p.stderr.decode(errors='replace')
                self.assertEqual(p.returncode,0,stderr[-2000:])
                times=[float(t) for t in re.findall(r'\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:(\S+)',stderr)]
                self.assertEqual(len(times),fps,(background,fps,times))
                for index,time in enumerate(times):
                    self.assertAlmostEqual(time,index/fps,places=5)
                self.assertNotIn('non monotonically increasing',stderr)


    def test_geometry_round_trip_across_ratios(self):
        for canvas in ((320,180),(180,320),(400,400),(400,300)):
            for mode in ('fit','fill'):
                for point in ((.5,.5),(-.3,1.8)):
                    mapped = map_point(*point, {}, (320,180), canvas, mode, (.2,.7))
                    restored = canvas_point(*mapped, {}, (320,180), canvas, mode, (.2,.7))
                    for a,b in zip(point,restored): self.assertAlmostEqual(a,b)

    def test_ffmpeg_background_corner_shadow(self):
        ffmpeg = bin_path('ffmpeg','ffmpeg.exe')
        for background in ('color','blur','image'):
            for mode in ('fit','fill'):
                cfg = dict(template='hook',background=background,corner=12,shadow=8,
                           image=str(ROOT/'assets/capcap.png'))
                graph = filter_chain(cfg,180,320,320,180,mode)
                p = subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','color=c=blue:s=320x180:d=0.2',
                    '-vf',graph,'-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,timeout=30)
                self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace'))
                self.assertEqual(len(p.stdout),180*320*3)
                center = (160*180+90)*3
                self.assertGreater(p.stdout[center+2],200)
                if background == 'color':
                    self.assertLess(p.stdout[2],100)


if __name__=='__main__': unittest.main()
