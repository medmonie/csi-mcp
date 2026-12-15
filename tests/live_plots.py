r"""plot_results (0.36.0) live: result pictures drawn from the programs' own results, in NEW instances.

    run_live_plots.bat [ETABS] [SAFE] [--hidden]      Output: tests\results\live_plots.txt, pictures in plots_output\

Model (both): a 6 m x 6 m slab, 0.2 m, divided 4 x 4, uniform load Q = 10 kPa. ETABS: one story of 3 m, a wall along
x = 0 (divided 4 x 2) and columns at (6, 0) and (6, 6), fixed at the base. SAFE: point supports at the four corners
(one also restrained in plan) and two design strips (layer A along x, layer B along y) through the middle.
Checks: every picture is a PNG file; the min / max each picture reports equal what get_results (shells) or the
'Strip Forces' table (strips) give for the same objects and case, so the pictures show the program's values.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "plots_output"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAFE": ".fdb"}
U = "kN_m_C"
A, Q = 6.0, 10.0


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def png(path) -> bool:
    try:
        return Path(path).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    except OSError:
        return False


def close(a, b, tol=1e-4):
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("nan")


def plots_ok(sw, r, what):
    files = r.get("files", []) if ok(r) else []
    check(f"{sw}: {what}: pictures written as PNG", bool(files) and all(png(f["path"]) for f in files),
          [f.get("path") for f in files] or r)
    return files


def run(sw: str) -> None:
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"plots_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True, "kind": "grid_only", "stories": 1, "story_height": 3.0, "spacing_x": 6.0,
          "spacing_y": 6.0}
    show("new model", "new_model", nm, limit=200)
    sap = bridge.sap_model(sw)
    z = float(com(lambda: sap.Story.GetStories_2()[0])) if sw == "SAFE" else 3.0
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=150)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL", "kind": "slab", "material": "C",
                                       "thickness": 0.2}, limit=150)
    show("pattern Q", "define_load_pattern", {**S, "name": "Q", "type": "other"}, limit=300)
    ar = show("slab", "create_areas", {**S, "units": U, "section": "SL", "areas": [{"points": [
        [0, 0, z], [A, 0, z], [A, A, z], [0, A, z]]}]}, limit=300)
    slab = ar["created"][0]["name"] if ok(ar) else "?"
    corners = ar["created"][0]["points"] if ok(ar) else []
    show("q", "assign_area_load", {**S, "units": U, "area_names": [slab], "load_pattern": "Q",
                                   "load_type": "uniform", "value": Q}, limit=200)
    r = show("divide slab", "divide_areas", {**S, "units": U, "areas": [slab], "n1": 4, "n2": 4,
                                             "allow_unverified_uniform_to_frame": True}, limit=600)
    pieces = r["new_areas"][slab] if ok(r) else [slab]
    if sw == "ETABS":
        show("W", "define_area_section", {**S, "units": U, "name": "W", "kind": "wall", "material": "C",
                                          "thickness": 0.25}, limit=150)
        wr = show("wall", "create_areas", {**S, "units": U, "section": "W", "areas": [{"points": [
            [0, 0, 0], [0, A, 0], [0, A, z], [0, 0, z]]}]}, limit=300)
        wall = wr["created"][0]["name"] if ok(wr) else "?"
        show("divide wall", "divide_areas", {**S, "units": U, "areas": [wall], "n1": 4, "n2": 2,
                                             "allow_unverified_uniform_to_frame": True}, limit=600)
        show("COL", "define_frame_section", {**S, "units": U, "name": "COL", "shape": "rectangle", "material": "C",
                                             "depth": 0.4, "width": 0.4}, limit=150)
        show("columns", "create_frames", {**S, "units": U, "section": "COL", "frames": [
            {"start": [A, 0, 0], "end": [A, 0, z]}, {"start": [A, A, 0], "end": [A, A, z]}]}, limit=300)
        base = com(lambda: [n for n in sap.PointObj.GetNameList()[1]
                            if abs(float(sap.PointObj.GetCoordCartesian(n, 0, 0, 0)[2])) < 1e-6])
        show("base fixed", "assign_point_properties", {**S, "point_names": list(base), "restraint": [True] * 6},
             limit=300)
    else:
        for pt, rr in zip(corners, ([1, 1, 1], [0, 1, 1], [0, 0, 1], [0, 0, 1])):
            show(f"support {pt}", "assign_point_properties", {**S, "point_names": [pt],
                                                              "restraint": [bool(v) for v in rr] + [False] * 3},
                 limit=200)
        show("strips", "create_strips", {**S, "units": U, "strips": [
            {"name": "SA", "start": [0, A / 2], "end": [A, A / 2], "width_left": 1.5, "width_right": 1.5,
             "layer": "A"},
            {"name": "SB", "start": [A / 2, 0], "end": [A / 2, A], "width_left": 1.5, "width_right": 1.5,
             "layer": "B"}]}, limit=1500)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=200)
    show("analysis", "run_analysis", {**S}, limit=600)

    # slab contours = the program's shell results for the same areas
    r = show("slab contours", "plot_results", {**S, "units": U, "plot": "slab_contours", "load_case_or_combo": "Q",
                                               "components": ["M11", "M22", "V13"]}, limit=2500)
    files = plots_ok(sw, r, "slab contours")
    g = show("shell results", "get_results", {**S, "units": U, "result_type": "area_forces",
                                              "load_cases_or_combos": ["Q"], "names": pieces, "max_rows": 1},
             limit=1500)
    gov = g.get("governing", {}) if ok(g) else {}
    for f in files:
        c = f["component"]
        check(f"{sw}: slab {c} range = get_results ({f['min']} .. {f['max']})",
              c in gov and close(f["min"], gov[c]["min"]) and close(f["max"], gov[c]["max"]), (f, gov.get(c)))
    show("unknown level refused cleanly", "plot_results", {**S, "plot": "slab_contours", "load_case_or_combo": "Q",
                                                           "levels": ["NoSuchStory"]}, limit=600)
    show("bad component refused", "plot_results", {**S, "plot": "slab_contours", "load_case_or_combo": "Q",
                                                   "components": ["M3"]}, expect_error=True, limit=600)
    show("unknown case refused", "plot_results", {**S, "plot": "slab_contours", "load_case_or_combo": "NOPE"},
         expect_error=True, limit=600)
    if sw == "ETABS":
        r = show("wall contours", "plot_results", {**S, "units": U, "plot": "wall_contours",
                                                   "load_case_or_combo": "Q", "components": ["F22", "F12"]},
                 limit=2500)
        plots_ok(sw, r, "wall contours")
        r = show("frame forces", "plot_results", {**S, "units": U, "plot": "frame_forces", "load_case_or_combo": "Q",
                                                  "components": ["bending", "P"]}, limit=2500)
        plots_ok(sw, r, "frame diagrams")
    else:
        r = show("strip forces", "plot_results", {**S, "units": U, "plot": "strip_forces", "load_case_or_combo": "Q",
                                                  "components": ["M3", "V2"]}, limit=2500)
        files = plots_ok(sw, r, "strip diagrams")
        t = show("strip table", "query_database_table", {**S, "units": U, "table_key": "Strip Forces",
                                                         "load_cases_or_combos": ["Q"], "max_rows": 1000}, limit=600)
        rows = t.get("records", []) if ok(t) else []
        for f in files:
            c = f["component"]
            vals = [num(x.get(c)) for x in rows]
            vals = [v for v in vals if v == v]
            if not vals:
                check(f"{sw}: strip {c}: table rows", False, t)
                continue
            # each picture covers one layer: its range lies within the table's range, and together they reach it
            check(f"{sw}: strip {c} ({f['where']}) within the table's range",
                  min(vals) - 1e-6 <= f["min"] and f["max"] <= max(vals) + 1e-6, (f, min(vals), max(vals)))
        for c in ("M3", "V2"):
            mine = [f for f in files if f["component"] == c]
            vals = [num(x.get(c)) for x in rows if num(x.get(c)) == num(x.get(c))]
            if mine and vals:
                check(f"{sw}: strip {c}: pictures reach the table's min and max",
                      close(min(f["min"] for f in mine), min(vals)) and close(max(f["max"] for f in mine), max(vals)),
                      (mine, min(vals), max(vals)))


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        run(sw)
    except Exception as exc:  # noqa: BLE001
        import traceback
        print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc(), flush=True)
        check(f"{sw} ran to the end", False, str(exc))
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
sys.exit(finish())
