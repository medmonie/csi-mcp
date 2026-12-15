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


def test_load_3d_draws_all_kinds():
    import diagrams as dg
    geo = {"points": [{"name": n, "x": x, "y": y, "z": 0.0, "restraint": "pinned" if n in "12" else None}
                      for n, x, y in (("1", 0, 0), ("2", 6, 0), ("3", 6, 8), ("4", 0, 8))],
           "frames": [{"name": "B1", "x1": 0, "y1": 0, "z1": 0, "x2": 6, "y2": 0, "z2": 0, "section": "B"}],
           "areas": [{"name": "A1", "coords": [[0, 0, 0], [6, 0, 0], [6, 8, 0], [0, 8, 0]], "z_min": 0, "z_max": 0}]}
    loads = {"areas": [("A1", 4.0, "Gravity")], "frames": [("B1", 0.2, 0.8, 5.0, 15.0, "Gravity")],
             "frame_points": [("B1", 0.5, 25.0, "Gravity")], "points": [("3", [10.0, 0, -30.0, 0, 0, 0])]}
    for style in ("ETABS", "SAP2000", "SAFE"):
        d, counts = dg.load_3d(geo, loads, 520, 400, style)
        assert counts == (1, 2, 1)
    assert dg.load_dir_vector("Gravity") == (0.0, 0.0, -1.0)
    assert dg.load_dir_vector("ProjectedX") == (1.0, 0.0, 0.0)
    assert dg.load_dir_vector("Local3", ((1, 0, 0), (0, 0, 1), (0, -1, 0))) == (0, -1, 0)


def test_nonuniform_rule_and_values():
    import nonuniform as nu
    p = nu.NonUniformP(software="ETABS", area_names=["1"], load_pattern="HP", method="hydrostatic",
                       unit_weight=10.0, fluid_level=3.0)
    a, b, c, d, r = nu.rule(p)
    assert (a, b, c, d, r) == (0.0, 0.0, -10.0, 30.0, "positive_only")
    assert nu.value_at(a, b, c, d, r, (0, 0, 0)) == 30.0 and nu.value_at(a, b, c, d, r, (0, 0, 4)) == 0.0
    rv = nu.rule(nu.NonUniformP(software="ETABS", area_names=["1"], load_pattern="HP", method="hydrostatic",
                                unit_weight=10.0, fluid_level=3.0, reverse=True))
    assert rv == (-0.0, -0.0, 10.0, -30.0, "negative_only")
    sp = nu.rule(nu.NonUniformP(software="SAP2000", area_names=["1"], load_pattern="HP", method="hydrostatic",
                                unit_weight=10.0, fluid_level=3.0, reverse=True))
    assert sp[4] == "positive_only"            # SAP2000: the face carries the side
    with pytest.raises(ValueError):
        nu.NonUniformP(software="SAFE", area_names=["1"], load_pattern="HP", method="hydrostatic")
