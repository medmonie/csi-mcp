"""check_model geometry helpers, automatic piers and modify_load_case parameters offline (0.36.0)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import checks  # noqa: E402
import program_specific as ps  # noqa: E402


def test_segment_helpers():
    assert checks._on_segment((3, 0.004, 0), (0, 0, 0), (6, 0, 0), 0.01) == pytest.approx(3.0)
    assert checks._on_segment((0.005, 0, 0), (0, 0, 0), (6, 0, 0), 0.01) is None      # at an end: not a junction
    x = checks._seg_cross((0, 3, 0), (6, 3, 0), (3, 0, 0), (3, 6, 0), 0.01)
    assert x and x[0] == pytest.approx(3.0) and x[1] == pytest.approx(3.0)
    assert checks._seg_cross((0, 0, 0), (6, 0, 0), (0, 1, 0), (6, 1, 0), 0.01) is None  # parallel


def test_auto_piers_groups_stacks_by_plan_line():
    def wall(n, a, b, z):
        return {"name": n, "coords": [[*a, z], [*b, z], [*b, z + 3], [*a, z + 3]]}
    walls = [wall("1", (1, 6), (5, 6), 0), wall("2", (1, 6), (5, 6), 3), wall("3", (6, 1), (6, 5), 0),
             wall("4", (6, 1), (6, 5), 3), wall("5", (7, 6), (9, 6), 0)]          # same line, no overlap: own pier
    g = ps.auto_piers(walls)
    assert sorted(sorted(x) for x in g) == [["1", "2"], ["3", "4"], ["5"]]


def test_modify_load_case_needs_a_change():
    import cases_edit
    with pytest.raises(ValueError):
        cases_edit.ModifyCaseP(software="ETABS", name="C1")
    assert cases_edit.ModifyCaseP(software="SAFE", name="C1", factors={"D": 1.2}).factors == {"D": 1.2}
