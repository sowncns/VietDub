"""Saved layouts are portable visual recipes, with transactional editor history."""
import copy
import json
import unittest

from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
from app import layout_presets as recipes
from app.layers.base import LayerType
from app.layers.image import ImageLayer
from app.layers.text import TextLayer
from app.layers.background import BackgroundLayer
from app.layers.timeline import Timeline, Track
from app.layers.transform import Transform
from app.layers.keyframe import KeyframeTrack, Keyframe
from app.video_layout import config, map_point


class RecipeTests(unittest.TestCase):
    def test_portability_timing_keyframes_and_canvas_placement(self):
        layout = config(dict(template='frame', background='image', image='D:/private/background.jpg'))
        controls = dict(ratio='9:16', scale_mode='fit', focus=[.5, .5])
        logo = ImageLayer(source='D:/private/logo.jpg', start=2, end=8,
                          transform=Transform(x=15, y=-25, scale_x=.5, scale_y=.6,
                              keyframes=[KeyframeTrack('x', [Keyframe(2, 15), Keyframe(8, 30)])]),
                          metadata={'_canvas_layouts': {'old': 'D:/private/file'}})
        text = TextLayer(text='My title', font_size=64, start=0, end=10)
        model = Timeline(duration=10, tracks=[Track(name='L1 Logo', type=LayerType.IMAGE, layers=[logo]),
            Track(name='T1 Text', type=LayerType.TEXT, layers=[text]),
            Track(name='Background', type=LayerType.BACKGROUND,
                  layers=[BackgroundLayer(mode='image', source='D:/private/background.jpg', end=10)])])
        styles = {'primary': {'size': 60, 'color': '#FF0000'}, 'secondary': {'size': 45}}
        recipe = recipes.capture(model, layout=layout, controls=controls, styles=styles,
                                 canvas=(1080, 1920), source=(1920, 1080))
        self.assertNotIn('private', json.dumps(recipe))
        original = copy.deepcopy(recipe)
        tracks, result_styles = recipes.materialize(recipe, layout=layout, controls=controls,
            canvas=(540, 960), source=(720, 1280), duration=20)
        self.assertEqual(recipe, original)
        result = tracks[0]['track']['layers'][0]
        self.assertEqual((result['start'], result['end']), (4, 16))
        self.assertNotEqual(result['id'], logo.id)
        self.assertEqual(result['source'], recipes.sample_asset(recipes.LOGO_ASSET))
        before = map_point(.15, -.25, layout, (1920, 1080), (1080, 1920))
        after = map_point(result['transform']['x']/100, result['transform']['y']/100,
                          layout, (720, 1280), (540, 960))
        for a, b in zip(before, after):
            self.assertAlmostEqual(a, b)
        channel = result['transform']['keyframes'][0]['keyframes']
        self.assertEqual([f['time'] for f in channel], [4, 16])
        self.assertEqual(tracks[1]['track']['layers'][0]['font_size'], 32)
        self.assertEqual(result_styles['primary']['size'], 30)
        self.assertEqual(result_styles['secondary']['size'], 22)
        self.assertEqual(tracks[2]['track']['layers'][0]['end'], 20)


if __name__ == '__main__':
    unittest.main()
