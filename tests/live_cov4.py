r"""Coverage plan phase 4 live (0.36.0): load deletions (target force, rotate, tendon force-stress), tendon loaded
group, file function settings, coupled-spring flag, named displays, cylindrical grid systems. NEW instances; models
in tests\results\cov4.

    run_live_cov4.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_cov4.txt
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "cov4"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def names(sap, coll):
    return com(lambda: [str(x) for x in getattr(sap, coll).GetNameList()[1]])


def build(sw):
    S = {"software": sw}
    kw = {"SAP2000": {"kind": "frame_2d", "stories": 1, "bays_x": 2, "spacing_x": 5.0},
          "ETABS": {"kind": "steel_deck", "stories": 1, "story_height": 3.5, "grid_lines_x": 3, "grid_lines_y": 3},
          "SAFE": {"kind": "grid_only", "stories": 1, "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0}}[sw]
    show("new", "new_model", {**S, "units": U, "file_path": str(OUT / f"c4_{sw}{EXT[sw]}"), "discard_open_model": True,
                              "overwrite": True, **kw}, limit=200)
    return S, bridge.sap_model(sw)


def sap_items(sw, S, sap):
    fr = names(sap, "FrameObj")
    pat = names(sap, "LoadPatterns")[0]
    com(sap.FrameObj.SetLoadTargetForce, fr[0], pat, [True] + [False] * 5, [10.0] + [0.0] * 5, [0.5] * 6, 0)
    r = show("delete target force", "delete_loads", {**S, "object_type": "frame", "load_types": ["target_force"],
                                                     "load_pattern": pat, "names": [fr[0]]}, limit=300)
    g = com(sap.FrameObj.GetLoadTargetForce, fr[0])
    check(f"{sw}: frame target force removed", ok(r) and int(g[0]) == 0, g)
    com(sap.AreaObj.AddByCoord, 4, [0, 1, 1, 0], [1, 1, 2, 2], [0, 0, 0, 0], "", "Default", "A1", "Global")
    com(sap.AreaObj.SetLoadRotate, "A1", pat, 5.0, 0)
    before = com(sap.AreaObj.GetLoadRotate, "A1")
    r = show("delete rotate", "delete_loads", {**S, "object_type": "area", "load_types": ["rotate"],
                                               "load_pattern": pat, "names": ["A1"]}, limit=300)
    g = com(sap.AreaObj.GetLoadRotate, "A1")
    check(f"{sw}: area rotate load removed ({int(before[0])} -> {int(g[0])})",
          ok(r) and int(before[0]) == 1 and int(g[0]) == 0, g)
    com(sap.TendonObj.AddByCoord, 0.0, 0.0, 3.0, 5.0, 0.0, 3.0, "", "Default", "T1", "Global")
    com(sap.TendonObj.SetLoadForceStress, "T1", pat, 1, 0, 100.0, 0.15, 0.0066, 0.0, 0.0, 0.0, 0.0, 0.0, True, 0)
    before = com(sap.TendonObj.GetLoadForceStress, "T1")
    r = show("delete tendon load", "delete_loads", {**S, "object_type": "tendon", "load_types": ["force_stress"],
                                                    "load_pattern": pat, "names": ["T1"]}, limit=300)
    g = com(sap.TendonObj.GetLoadForceStress, "T1")
    check(f"{sw}: tendon force removed ({int(before[0])} -> {int(g[0])})", ok(r) and int(before[0]) == 1 and
          int(g[0]) == 0, g)
    show("group", "set_group", {**S, "operation": "define", "name": "GT"}, limit=80)
    r = show("loaded group", "assign_object_extras", {**S, "object_type": "tendon", "what": "loaded_group",
                                                      "names": ["T1"], "group_name": "GT"}, limit=300)
    check(f"{sw}: tendon loaded group read back", ok(r) and r["read_back"]["T1"] == "GT", r)
    f = OUT / "rs.txt"
    f.write_text("0 0.1\n0.5 0.25\n1.0 0.2\n2.0 0.1\n")
    r = show("RS file", "define_special_function", {**S, "name": "RSF", "source": "file", "kind": "response_spectrum",
                                                    "file_path": str(f), "damping_ratio": 0.05, "value_type": 1},
             limit=600)
    fs = (r.get("read_back") or {}).get("file_settings") if ok(r) else None
    check(f"{sw}: response spectrum file settings read back ({fs})",
          bool(fs) and Path(fs["file"]) == f and fs["damping_ratio"] == 0.05, r)
    r = show("TH file", "define_special_function", {**S, "name": "THF", "source": "file", "kind": "time_history",
                                                    "file_path": str(f), "value_type": 2, "points_per_line": 1},
             limit=600)
    fs = (r.get("read_back") or {}).get("file_settings") if ok(r) else None
    check(f"{sw}: time history file settings read back", bool(fs) and fs["value_type"] == 2, r)
    pts = names(sap, "PointObj")
    m = [[1.0 if i == j else 0.0 for j in range(6)] for i in range(6)]
    m[0][1] = m[1][0] = 0.5
    r = show("coupled", "assign_coupled_springs", {**S, "units": U, "points": [pts[0]], "matrix": m}, limit=400)
    check(f"{sw}: spring reported coupled", ok(r) and r.get("coupled", {}).get(pts[0]) is True, r)
    r = show("named display", "manage_definitions", {**S, "kind": "named_display", "operation": "rename",
                                                     "name": "ND1", "new_name": "ND2"}, expect_error=True, limit=200)
    check(f"{sw}: unknown named display refused", not ok(r) and "Not defined" in str(r), r)


def grids(sw, S, sap):
    r = show("cylindrical grid", "define_grid_system", {**S, "units": U, "name": "CYL", "origin": [30.0, 0.0],
                                                        "rotation": 0.0,
                                                        "r_lines": [{"id": "R1", "ordinate": 5.0},
                                                                    {"id": "R2", "ordinate": 10.0}],
                                                        "t_lines": [{"id": "T1", "ordinate": 0.0},
                                                                    {"id": "T2", "ordinate": 45.0},
                                                                    {"id": "T3", "ordinate": 90.0}]}, limit=1200)
    cyl = r.get("cylindrical_read_back") if ok(r) else None
    check(f"{sw}: cylindrical grid read back", ok(r) and cyl and [x["ordinate"] for x in cyl["r_lines"]] == [5, 10]
          and [x["ordinate"] for x in cyl["t_lines"]] == [0, 45, 90], r)
    check(f"{sw}: cylindrical grid listed", "CYL" in names(sap, "GridSys"), names(sap, "GridSys"))
    r = show("tendon load on ETABS", "delete_loads", {**S, "object_type": "tendon", "load_types": ["force_stress"],
                                                      "load_pattern": "Dead", "names": ["x"]}, expect_error=True,
             limit=200)
    check(f"{sw}: tendon force-stress removal refused", not ok(r), r)


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        S, sap = build(sw)
        try:
            (sap_items if sw == "SAP2000" else grids)(sw, S, sap)
        except Exception as exc:  # noqa: BLE001
            import traceback
            print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc(), flush=True)
            check(f"{sw} ran to the end", False, str(exc))
        show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
sys.exit(finish())
