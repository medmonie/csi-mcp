r"""Continuous slab: plot_results M11 / M22 against the programs' own contour display (comparison input).

    run_live_slab_compare.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_slab_compare.txt

Model (all three): an 18 m x 12 m flat slab, 0.2 m, C30, on 12 pinned point supports at a 6 m grid (3 x 2 spans,
continuous both ways), meshed 1 m x 1 m (18 x 12 elements), uniform load Q = 10 kPa (pattern Q, no self weight).
ETABS: slab at Story1 (3 m); SAP2000: Z = 0; SAFE: its base level. The model is saved with results, so the
program can open it and show its own contours for the side-by-side pictures.
Writes slab_compare_<program>.json: plot files, legend ranges, and joint-averaged M11 / M22 at spot points
(supports, midspans), next to the extremes of get_results.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "slab_compare"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"
LX, LY, SP, Q = 18.0, 12.0, 6.0, 10.0
SPOTS = {"corner support (0,0)": (0, 0), "edge support (6,0)": (6, 0), "interior support (6,6)": (6, 6),
         "interior support (12,6)": (12, 6), "end-span middle (3,3)": (3, 3), "middle-span middle (9,3)": (9, 3),
         "between supports along x (3,6)": (3, 6), "between supports along x (9,6)": (9, 6),
         "between supports along y (6,3)": (6, 3), "edge midspan (9,0)": (9, 0)}


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def spots(sap, sw):
    import results as rs
    df = rs.read_results(sap, sw, "area_forces", ["Q"], [], "envelope", None, None)
    xyz = {}
    for p_ in df["PointElm"].unique():
        c = sap.PointElm.GetCoordCartesian(str(p_), 0.0, 0.0, 0.0)
        xyz[str(p_)] = (round(float(c[0]), 3), round(float(c[1]), 3))
    df = df.assign(XY=[xyz[str(p_)] for p_ in df["PointElm"]])
    out = {}
    for label, (x, y) in SPOTS.items():
        rows = df[df["XY"] == (float(x), float(y))]
        out[label] = {c: round(float(rows[c].mean()), 3) if len(rows) else None for c in ("M11", "M22")}
        out[label]["elements_averaged"] = int(rows["Element"].nunique())
    ext = {c: [round(float(df[c].min()), 3), round(float(df[c].max()), 3)] for c in ("M11", "M22")}
    return out, ext


def run(sw: str) -> None:
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"slab_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=SP, spacing_y=SP)
    show("new model", "new_model", nm, limit=200)
    sap = bridge.sap_model(sw)
    z = float(com(lambda: sap.Story.GetStories_2()[0])) if sw == "SAFE" else {"ETABS": 3.0}.get(sw, 0.0)
    show("C", "define_material", {**S, "units": U, "name": "C30", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=150)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL200", "kind": "shell_thin" if sw == "SAP2000" else "slab", "material": "C30",
                                       "thickness": 0.2}, limit=150)
    show("pattern Q", "define_load_pattern", {**S, "name": "Q", "type": "other"}, limit=300)
    ar = show("slab", "create_areas", {**S, "units": U, "section": "SL200", "areas": [{"points": [
        [0, 0, z], [LX, 0, z], [LX, LY, z], [0, LY, z]]}]}, limit=300)
    slab = ar["created"][0]["name"]
    show("q", "assign_area_load", {**S, "units": U, "area_names": [slab], "load_pattern": "Q",
                                   "load_type": "uniform", "value": Q}, limit=200)
    show("mesh 1 m", "divide_areas", {**S, "units": U, "areas": [slab], "n1": 18, "n2": 12,
                                      **({} if sw == "SAP2000" else {"allow_unverified_uniform_to_frame": True})}, limit=300)
    sup = {}
    for n in com(lambda: list(sap.PointObj.GetNameList()[1])):
        c = com(lambda: sap.PointObj.GetCoordCartesian(n, 0.0, 0.0, 0.0))
        x, y = round(float(c[0]), 3), round(float(c[1]), 3)
        if x % SP == 0 and y % SP == 0 and abs(float(c[2]) - z) < 1e-6:
            sup[(x, y)] = n
    check(f"{sw}: 12 support joints", len(sup) == 12, sup)
    for (x, y), n in sup.items():
        rr = [x == 0 and y == 0, y == 0 and x in (0, LX), True] + [False] * 3   # pinned; plan held at two joints
        show(f"support {x},{y}", "assign_point_properties", {**S, "point_names": [n], "restraint": rr}, limit=120)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=200)
    show("analysis", "run_analysis", {**S}, limit=600)
    r = show("plot", "plot_results", {**S, "units": U, "plot": "slab_contours", "load_case_or_combo": "Q",
                                      "components": ["M11", "M22"]}, limit=3000)
    check(f"{sw}: two contour pictures", ok(r) and len(r.get("files", [])) == 2, r)
    if sw != "SAP2000":
        show("plot averaged", "plot_results", {**S, "units": U, "plot": "slab_contours", "load_case_or_combo": "Q",
                                               "components": ["M11", "M22"], "contour_averaging": "joints"},
             limit=3000)
    sp, ext = com(spots, sap, sw)
    data = {"program": sw, "units": "kN-m/m", "plots": r.get("files", []), "get_results_min_max": ext,
            "spot_values_joint_averaged": sp, "model": nm["file_path"]}
    (OUT / f"slab_compare_{sw}.json").write_text(json.dumps(data, indent=1))
    print(json.dumps(data, indent=1), flush=True)
    show("save with results", "open_or_save_model", {**S, "action": "save"}, limit=200)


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
