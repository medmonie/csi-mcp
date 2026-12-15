r"""assign_nonuniform_area_load live (0.36.0): hydrostatic pressure on a wall (ETABS, SAP2000) and a linear load on a
slab (SAFE), checked by the base reactions, plus the 3-D load plot. NEW instances; models in tests\results\nonuniform.

    run_live_nonuniform.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_nonuniform.txt

Wall 6 m long (y = 0, local 3 = -Y), 4 m high, fixed at its base; water 10 kN/m3 up to z = 3 m:
total = 10 x 3^2 / 2 x 6 = 270 kN toward -Y, so the base reaction FY = +270 kN.
SAFE: 6 m x 6 m slab pinned at its corners, p = 2x + 1 kN/m2 gravity: total = 6 x (36 + 6) = 252 kN, FZ = 252 kN.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "nonuniform"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def base(sw, S, comp):
    r = show("base reactions", "get_results", {**S, "units": U, "result_type": "base_reactions",
                                               "load_cases_or_combos": ["HP"]}, limit=800)
    rows = r.get("rows") if ok(r) else None
    if not rows:
        return None
    row = rows[0]
    return float(next((row[k] for k in row if k.upper() == comp), 0.0))


def run(sw):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"nu_{sw}{EXT[sw]}"), "discard_open_model": True, "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=4.0, spacing_x=6.0, spacing_y=6.0)
    show("new model", "new_model", nm, limit=100)
    sap = bridge.sap_model(sw)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=50)
    show("HP", "define_load_pattern", {**S, "name": "HP", "type": "other", "replace": True}, limit=80)
    if sw == "SAFE":
        z = float(com(lambda: sap.Story.GetStories_2()[0]))
        show("SL", "define_area_section", {**S, "units": U, "name": "SL", "material": "C", "thickness": 0.25,
                                           "kind": "slab"}, limit=80)
        a = show("slab", "create_areas", {**S, "units": U, "section": "SL", "areas": [
            {"points": [[0, 0, z], [6, 0, z], [6, 6, z], [0, 6, z]]}]}, limit=100)
        corners = [(0, 0), (6, 0), (6, 6), (0, 6)]
        restr, want_comp, want = "pinned", "FZ", 252.0
        load = {"method": "linear", "a": 2.0, "d": 1.0, "direction": "gravity"}
    else:
        kind = "wall" if sw == "ETABS" else "shell_thin"
        show("W", "define_area_section", {**S, "units": U, "name": "W", "material": "C", "thickness": 0.25,
                                          "kind": kind}, limit=80)
        a = show("wall", "create_areas", {**S, "units": U, "section": "W", "areas": [
            {"points": [[0, 0, 0], [6, 0, 0], [6, 0, 4], [0, 0, 4]]}]}, limit=100)
        z, corners = 0.0, [(0, 0), (6, 0)]
        restr, want_comp, want = "fixed", "FY", 270.0
        load = {"method": "hydrostatic", "unit_weight": 10.0, "fluid_level": 3.0}
    area = a["created"][0]["name"] if ok(a) else None
    check(f"{sw}: area created", area is not None, a)
    areas = [area]
    if sw == "ETABS":
        show("mesh", "set_area_mesh", {**S, "units": U, "area_names": [area], "mode": "max_size", "max_size_1": 0.25,
                                       "max_size_2": 0.25}, limit=200)
    elif sw == "SAP2000":
        # SAP2000 interpolates a joint pattern between the area OBJECT's joints (measured: one 6 x 4 object gave
        # 360 kN = mean of 0/0/30/30 over the wall, not 270): divide it so the free surface falls on joints
        warn = show("warning first", "assign_nonuniform_area_load", {**S, "units": U, "area_names": [area],
                                                                     "load_pattern": "HP", **load}, limit=600)
        check("SAP2000: warns that the free surface cuts the area", ok(warn) and "divide" in warn.get("note", ""), warn)
        dv = show("divide", "set_area_mesh", {**S, "units": U, "area_names": [area], "method": "divide",
                                             "mode": "divisions", "n1": 12, "n2": 8}, limit=400)
        areas = [n for v_ in (dv.get("new_areas") or {}).values() for n in v_] if ok(dv) else []
        check(f"SAP2000: wall divided ({len(areas)} areas)", len(areas) == 96, dv)
    pts = {}
    for n in com(lambda: list(sap.PointObj.GetNameList()[1])):
        c = com(lambda: sap.PointObj.GetCoordCartesian(n, 0.0, 0.0, 0.0))
        pts[(round(c[0], 3), round(c[1], 3), round(c[2], 3))] = n
    sup = [pts[(x, y, z)] for x, y in corners]
    show("supports", "assign_point_properties", {**S, "point_names": sup, "restraint": restr}, limit=80)
    dr = show("dry run", "assign_nonuniform_area_load", {**S, "units": U, "area_names": areas, "load_pattern": "HP",
                                                         "dry_run": True, **load}, limit=600)
    check(f"{sw}: dry run", ok(dr) and dr.get("dry_run"), dr)
    r = show("non-uniform load", "assign_nonuniform_area_load", {**S, "units": U, "area_names": areas,
                                                                 "load_pattern": "HP", **load}, limit=1200)
    vals = sorted({v_ for x in r.get("read_back", []) for v_ in x.get("corner_values", [])}) if ok(r) else []
    vals = [min(vals), min(vals), max(vals), max(vals)] if vals else []
    exp = [1.0, 1.0, 13.0, 13.0] if sw == "SAFE" else [0.0, 0.0, 30.0, 30.0]
    check(f"{sw}: corner values read back {vals}", len(vals) == 4 and all(abs(x - y) < 1e-6 for x, y in zip(vals, exp)),
          r)
    again = show("again (replace)", "assign_nonuniform_area_load", {**S, "units": U, "area_names": areas[:1],
                                                                    "load_pattern": "HP", **load}, limit=600)
    check(f"{sw}: replace keeps one load", ok(again) and len(again.get("read_back", [])) == 1, again)
    lp = show("3-D load plot", "plot_results", {**S, "units": U, "plot": "loads", "load_view": "3d"}, limit=800)
    f = lp.get("files", []) if ok(lp) else []
    check(f"{sw}: load plot shows the non-uniform load", len(f) == 1 and f[0]["loaded_areas"] == len(areas), lp)
    show("only HP", "set_analysis_options", {**S, "run_cases": {"*": False, "HP": True}}, limit=300)
    an = show("run", "run_analysis", {**S}, limit=800)
    check(f"{sw}: analysis", ok(an), an)
    got = base(sw, S, want_comp)
    check(f"{sw}: base {want_comp} = {want} ({got})", got is not None and abs(got - want) <= 0.02 * want, got)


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
