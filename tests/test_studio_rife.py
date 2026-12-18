from fractions import Fraction

import numpy as np
import pytest

from app.services.studio_rife import Rife, interpolate


class Linear:
    def between(self, a, b, times):
        return (a + (b - a) * t for t in times)


@pytest.mark.parametrize("fps", [60, 90, 120])
def test_intermediate_positions_and_duration(fps):
    frames = [(i / 30, i) for i in range(30)]
    result = list(interpolate(frames, Linear(), fps, 0, 1, Fraction(30)))
    assert len(result) == fps
    assert [t for t, _ in result] == pytest.approx([i / fps for i in range(fps)])
    assert [v for _, v in result] == pytest.approx([min(29, 30*i/fps) for i in range(fps)])


def test_fractional_cut_and_short_decode():
    result = list(interpolate([(0.013, 10)], Linear(), 120, .013, 1e10, 30))
    assert result == [(i / 120, 10) for i in range(2, 6)]


def test_hard_cut_and_still_do_not_invoke_network():
    model = Rife.__new__(Rife)
    a = np.zeros((16, 16, 3), dtype=np.uint8)
    for b in (a, 255-a):
        assert next(model.between(a, b, [.5])) is a
