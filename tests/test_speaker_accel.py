import random
from copy import deepcopy
from unittest.mock import patch

import pytest
from desktop_ui.worker import assign_speakers
from services import speaker_identity as identity


def test_interval_index_matches_reference():
    if identity.interval_index([]) is None:
        pytest.skip("Build the Rust extension first")
    rng = random.Random(47)
    turns = [{"start": t, "end": t + rng.randint(1, 6), "speaker": str(i % 5)}
             for i, t in enumerate(rng.choices(range(300), k=150))]
    cues = turns[::-1] + [{"start": 400, "end": 401, "speaker": "keep"}]
    with patch.object(identity, "interval_index", return_value=None):
        expected = assign_speakers(deepcopy(cues), turns)
        clean = identity.clean_intervals(cues)
    assert assign_speakers(deepcopy(cues), turns) == expected
    assert identity.clean_intervals(cues) == clean
    assert assign_speakers(deepcopy(cues), []) == cues
    assert identity.interval_index([(2, 4), (0, 2)]).best_turns([(1, 3), (4, 5)]) == [0, None]
