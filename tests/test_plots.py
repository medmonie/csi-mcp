"""plot_results helpers offline (0.36.0): strip series and drawings, parameter checks."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import plots  # noqa: E402


def _strip_df():
    rows = []
    for st in (0.0, 1.0, 2.0):
        for loc, extra in (("Before", 0.0), ("After", 1.0 if st == 1.0 else 0.0)):
            for step, sign in (("Max", 1.0), ("Min", -0.5)):
                rows.append({"StripObject": "SA", "Station": str(st), "Location": loc, "StepType": step,
                             "GlobalX": str(st), "GlobalY": "0.5", "GlobalZ": "3",
                             "M3": str(sign * (10 * st - 5 * st * st + extra)), "V2": "1"})
    return pd.DataFrame(rows)


def test_strip_series_orders_stations_and_reduces_envelopes():
    s = plots.strip_series(_strip_df(), "M3", "absmax")["SA"]
    assert [round(p[0], 6) for p in s] == [0.0, 0.0, 1.0, 1.0, 2.0, 2.0]
    assert s[2][3] == pytest.approx(5.0) and s[3][3] == pytest.approx(6.0)     # before / after the jump
    mins = plots.strip_series(_strip_df(), "M3", "min")["SA"]
    assert mins[2][3] == pytest.approx(-2.5)


def test_strip_diagram_draws_and_reports_the_largest_value():
    d, vmax = plots.strip_diagram(plots.strip_series(_strip_df(), "M3", "max"), "M3", plots.W, plots.H)
    assert vmax == pytest.approx(6.0)
    from doc_export import drawing_png
    png, _, _ = drawing_png(d)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_components_are_checked_per_plot():
    p = plots.PlotP(software="SAFE", plot="strip_forces", load_case_or_combo="Q")
    assert p.components == ["M3"]
    with pytest.raises(ValueError):
        plots.PlotP(software="ETABS", plot="slab_contours", load_case_or_combo="Q", components=["M3"])
    assert plots.PlotP(software="ETABS", plot="frame_forces", load_case_or_combo="D",
                       components=["P", "P"]).components == ["P"]


def test_pick():
    assert plots._pick([1.0, -3.0, 2.0], "absmax") == -3.0
    assert plots._pick([1.0, -3.0, 2.0], "max") == 2.0
    assert plots._pick([1.0, -3.0, 2.0], "min") == -3.0


def test_grid_overlay_and_punching_plan_draw():
    import diagrams as dg
    geo = {"points": [{"name": "1", "x": 0.0, "y": 0.0, "z": 0.0, "restraint": "pinned"},
                      {"name": "2", "x": 6.0, "y": 0.0, "z": 0.0, "restraint": ""}],
           "frames": [], "areas": []}
    ov = dg.plan_overlay(geo, 0.0, {"x": {"A": 0.0, "A'": 0.05, "B": 6.0}, "y": {"1": 0.0, "2": 6.0}})
    assert ov["supports"] == [(0.0, 0.0, "pinned")]
    assert dg.overlay_margin(ov, [(0, 0), (6, 6)], 700) > 14        # A and A' stagger
    els = [{"poly": [(0, 0), (6, 0), (6, 6), (0, 6)], "nodes": ["1", "2", "3", "4"], "vals": [1.0, -2.0, 3.0, 0.5]}]
    d, (lo, hi) = dg.shell_contour(els, "Soil", 700, 500, overlay={**ov, "flag_polys": [els[0]["poly"]]})
    assert (lo, hi) == (-2.0, 3.0)
    pts = [{"x": 0.0, "y": 0.0, "ratio": 1.2, "perimeter": 2.0, "location": "Corner", "status": "OK", "point": "1"},
           {"x": 6.0, "y": 0.0, "ratio": 0.8, "perimeter": 3.0, "location": "Edge", "status": "OK", "point": "2"}]
    d, worst = dg.punching_plan(pts, [[(0, 0), (6, 0), (6, 6), (0, 6)]], 700, 500, ov)
    assert worst == pytest.approx(1.2)


def test_new_plot_kinds_validate():
    with pytest.raises(ValueError):
        plots.PlotP(software="ETABS", plot="soil_pressure")             # needs a case
    assert plots.PlotP(software="SAFE", plot="punching").load_case_or_combo is None
    with pytest.raises(ValueError):
        plots.PlotP(software="ETABS", plot="soil_pressure", load_case_or_combo="Q", components=["M11"])
