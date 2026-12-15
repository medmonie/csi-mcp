r"""Input loads: plot_results loads against the programs' own load assign display (comparison input).

    run_live_loads_compare.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_loads_compare.txt

Model (all three): a 12 m x 8 m floor of two 6 m x 8 m slabs (0.2 m) with edge beams and a middle beam
(ETABS: Story1 at 3 m on columns; SAP2000: Z = 0 on pinned corners; SAFE: its base level on pinned corners).
Pattern LL (live): slab A 4 kPa, slab B 6 kPa (gravity); edge beam y=0: 10 kN/m uniform; middle beam x=6:
trapezoid 5 -> 15 kN/m between 0.2 and 0.8 of its length; edge beam y=8: point load 25 kN at mid span;
joint (12, 8): Fz = -30 kN and Fx = 10 kN. The models are saved so the programs can show their own display.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "loads_compare"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def run(sw):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"loads_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=8.0, grid_lines_x=3, grid_lines_y=2)
    show("new model", "new_model", nm, limit=100)
    sap = bridge.sap_model(sw)
    z = 3.0 if sw == "ETABS" else (float(com(lambda: sap.Story.GetStories_2()[0])) if sw == "SAFE" else 0.0)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=50)
    show("B", "define_frame_section", {**S, "units": U, "name": "B", "shape": "rectangle", "material": "C",
                                       "depth": 0.6, "width": 0.3}, limit=80)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL", "material": "C", "thickness": 0.2,
                                       "kind": "shell_thin" if sw == "SAP2000" else "slab"}, limit=80)
    show("LL", "define_load_pattern", {**S, "name": "LL", "type": "live", "replace": True}, limit=80)
    beams = [((0, 0), (6, 0)), ((6, 0), (12, 0)), ((12, 0), (12, 8)), ((12, 8), (6, 8)), ((6, 8), (0, 8)),
             ((0, 8), (0, 0)), ((6, 0), (6, 8))]
    fr = [{"start": [*a, z], "end": [*b, z]} for a, b in beams]
    if sw == "ETABS":
        fr += [{"start": [x, y, 0], "end": [x, y, z]} for x in (0, 6, 12) for y in (0, 8)]
    r = show("frames", "create_frames", {**S, "units": U, "section": "B", "frames": fr}, limit=200)
    names = [c["name"] for c in r.get("created", [])] if ok(r) else []
    check(f"{sw}: frames", len(names) == len(fr), r)
    a = show("slabs", "create_areas", {**S, "units": U, "section": "SL", "areas": [
        {"points": [[0, 0, z], [6, 0, z], [6, 8, z], [0, 8, z]]},
        {"points": [[6, 0, z], [12, 0, z], [12, 8, z], [6, 8, z]]}]}, limit=200)
    sl = [c["name"] for c in a.get("created", [])] if ok(a) else []
    check(f"{sw}: slabs", len(sl) == 2, a)
    pts = {}
    for n in com(lambda: list(sap.PointObj.GetNameList()[1])):
        c = com(lambda: sap.PointObj.GetCoordCartesian(n, 0.0, 0.0, 0.0))
        pts[(round(c[0], 3), round(c[1], 3), round(c[2], 3))] = n
    sup = [pts[(x, y, 0.0 if sw == "ETABS" else z)] for x in (0, 6, 12) for y in (0, 8)]
    show("supports", "assign_point_properties", {**S, "point_names": sup, "restraint": "pinned"}, limit=80)
    for nm_, v in zip(sl, (4.0, 6.0)):
        show(f"slab {v}", "assign_area_load", {**S, "units": U, "area_names": [nm_], "load_pattern": "LL",
                                               "load_type": "uniform", "value": v}, limit=80)
    b = dict(zip(["b1", "b2", "b3", "b4", "b5", "b6", "bm"], names))
    show("udl", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame", "object_names": [b["b1"], b["b2"]],
                                              "load_pattern": "LL", "direction": "Gravity", "values": [10.0]}, limit=80)
    show("trap", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame", "object_names": [b["bm"]],
                                               "load_pattern": "LL", "direction": "Gravity",
                                               "values": [5.0, 15.0, 0.2, 0.8]}, limit=80)
    show("point on beam", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame",
                                                        "object_names": [b["b4"]], "load_pattern": "LL",
                                                        "direction": "Gravity", "frame_load_shape": "point",
                                                        "values": [25.0, 0.5]}, limit=80)
    show("joint", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point",
                                                "object_names": [pts[(12.0, 8.0, z)]], "load_pattern": "LL",
                                                "values": [10.0, 0, -30.0, 0, 0, 0]}, limit=80)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=50)
    lp = show("loads plot", "plot_results", {**S, "units": U, "plot": "loads", "load_patterns": ["LL"],
                                             "load_view": "3d"}, limit=2000)
    f = lp.get("files", []) if ok(lp) else []
    check(f"{sw}: load plot", len(f) == 1 and f[0]["loaded_areas"] == 2 and f[0]["loaded_frames"] == 4
          and f[0]["loaded_points"] == 1, lp)
    pl = show("plan view", "plot_results", {**S, "units": U, "plot": "loads", "load_patterns": ["LL"],
                                            "load_view": "plan"}, limit=600)
    check(f"{sw}: plan view", ok(pl) and len(pl.get("files", [])) == 1 and pl["files"][0]["loaded_points"] == 1, pl)
    bo = show("both views", "plot_results", {**S, "units": U, "plot": "loads", "load_patterns": ["LL"]}, limit=600)
    check(f"{sw}: default gives 3-D and plan", ok(bo) and [x["where"] == "3-D" for x in bo["files"]] == [True, False],
          bo)
    import plots
    raw = plots.read_loads_raw(sap)
    got = {"areas": sorted(round(x[2], 6) for x in raw["areas"] if x[1] == "LL"),
           "frames": sorted((round(x[2], 3), round(x[3], 3), round(x[4], 6), round(x[5], 6)) for x in raw["frames"]
                            if x[1] == "LL"),
           "frame_points": [(round(x[2], 3), round(x[3], 6)) for x in raw["frame_points"] if x[1] == "LL"],
           "points": [[round(c, 6) + 0.0 for c in x[2]] for x in raw["points"] if x[1] == "LL"]}
    want = {"areas": [4.0, 6.0], "frames": [(0.0, 1.0, 10.0, 10.0), (0.0, 1.0, 10.0, 10.0), (0.2, 0.8, 5.0, 15.0)],
            "frame_points": [(0.5, 25.0)], "points": [[10.0, 0.0, -30.0, 0.0, 0.0, 0.0]]}
    check(f"{sw}: values drawn = values assigned {got}", got == want, (got, want))
    check(f"{sw}: 3-D title and directions", f and f[0]["where"] == "3-D" and f[0]["directions"] == ["Gravity"]
          and "(LL)" in f[0]["title"], f)
    (OUT / f"loads_compare_{sw}.json").write_text(json.dumps({"files": f, "frames": b, "slabs": sl}, indent=1))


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
