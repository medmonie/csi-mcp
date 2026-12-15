r"""ETABS / SAFE 24 API additions (0.36.0) live, in NEW instances.

    run_live_v24.bat [ETABS] [SAFE] [--hidden]      Output: tests\results\live_v24.txt

Checks: typed grid lines (GridSys.SetGridSysCartesian_1) keep the other axis; add_or_delete_story (ETABS);
point loads with a load size for punching shear (PointObj.SetLoadForce_1) read back; create_frames / create_areas
with 10 or more objects go through AddMultipleByCoord; the response-spectrum sign method (ETABS) reads back.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "v24_output"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def run(sw: str) -> None:
    S = {"software": sw}
    show("new model", "new_model", {**S, "units": U, "file_path": str(OUT / f"v24_{sw}{EXT[sw]}"),
                                    "discard_open_model": True, "overwrite": True, "kind": "grid_only",
                                    "stories": 2 if sw == "ETABS" else 1, "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0},
         limit=200)
    sap = bridge.sap_model(sw)
    z = float(com(lambda: sap.Story.GetStories_2()[0])) if sw == "SAFE" else 3.0

    # typed grid lines
    g = show("grids", "get_grids", {**S, "units": U}, limit=800)
    systems = g.get("grid_systems") or g.get("systems") or [] if ok(g) else []
    gname = systems[0]["name"] if systems else "G1"
    before_y = [ln["ordinate"] for ln in systems[0].get("y_lines", [])] if systems else []
    xs = [{"id": c, "ordinate": o} for c, o in zip("ABCDE", (0, 4, 8, 12, 16))]
    r = show("typed x lines", "define_grid_system", {**S, "units": U, "name": gname, "x_lines": xs}, limit=1500)
    check(f"{sw}: x lines set through the typed grid API", ok(r) and "SetGridSysCartesian_1" in str(r), r)
    g2 = show("grids after", "get_grids", {**S, "units": U}, limit=800)
    s2 = (g2.get("grid_systems") or g2.get("systems") or []) if ok(g2) else []
    gx = [ln for s in s2 if s["name"] == gname for ln in s.get("x_lines", [])]
    gy = [ln["ordinate"] for s in s2 if s["name"] == gname for ln in s.get("y_lines", [])]
    check(f"{sw}: x lines read back", [(ln["id"], round(ln["ordinate"], 6)) for ln in gx] ==
          [(x["id"], float(x["ordinate"])) for x in xs], gx)
    check(f"{sw}: y lines kept", sorted(round(v, 6) for v in gy) == sorted(round(v, 6) for v in before_y),
          (before_y, gy))

    # stories (ETABS)
    if sw == "ETABS":
        r = show("add story", "add_or_delete_story", {**S, "units": U, "operation": "add", "story": "Story2",
                                                      "height": 4.0, "names": ["Roof"]}, limit=1200)
        check("ETABS: story added", ok(r) and "Roof" in str(r.get("new_stories")), r)
        st = show("stories", "get_stories", {**S, "units": U}, limit=1500)
        check("ETABS: Roof at 10 m", ok(st) and any(s.get("name") == "Roof" and abs(s.get("elevation", 0) - 10) < 1e-6
                                                    for s in st.get("stories_top_down", [])), st)
        r = show("delete story", "add_or_delete_story", {**S, "operation": "delete", "story": "Roof"}, limit=1200)
        check("ETABS: story deleted", ok(r) and "Roof" not in str(r.get("stories_after")), r)
        show("delete Base refused", "add_or_delete_story", {**S, "operation": "delete", "story": "Base"},
             expect_error=True, limit=300)
    else:
        show("stories not in SAFE", "add_or_delete_story", {**S, "operation": "delete", "story": "x"},
             expect_error=True, limit=300)

    # bulk frames and areas (>= 10 by coordinates)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=150)
    show("B", "define_frame_section", {**S, "units": U, "name": "B", "shape": "rectangle", "material": "C",
                                       "depth": 0.5, "width": 0.3}, limit=150)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL", "kind": "slab", "material": "C",
                                       "thickness": 0.2}, limit=150)
    frames = [{"start": [2.0 * i, 0, z], "end": [2.0 * i, 6, z]} for i in range(12)]
    r = show("12 beams", "create_frames", {**S, "units": U, "section": "B", "frames": frames}, limit=800)
    check(f"{sw}: 12 frames added by AddMultipleByCoord", ok(r) and len(r.get("created", [])) == 12 and
          "AddMultipleByCoord" in str(r.get("added_by")), r)
    areas = [{"points": [[2.0 * i, 10, z], [2.0 * i + 2, 10, z], [2.0 * i + 2, 12, z], [2.0 * i, 12, z]]}
             for i in range(10)]
    r = show("10 slabs", "create_areas", {**S, "units": U, "section": "SL", "areas": areas}, limit=800)
    check(f"{sw}: 10 areas added by AddMultipleByCoord", ok(r) and len(r.get("created", [])) == 10 and
          "AddMultipleByCoord" in str(r.get("added_by")), r)
    slab = r["created"][0] if ok(r) and r.get("created") else {}
    r = show("3 beams one by one", "create_frames", {**S, "units": U, "section": "B", "frames": [{"start": [2.0 * i + 1, 0, z], "end": [2.0 * i + 1, 6, z]} for i in range(3)]},
             limit=500)
    check(f"{sw}: fewer than 10 added one by one", ok(r) and "AddMultipleByCoord" not in str(r.get("added_by")), r)

    # point load with a load size
    show("pattern P", "define_load_pattern", {**S, "name": "P", "type": "other"}, limit=300)
    pt = (slab.get("points") or ["?"])[0]
    r = show("point load with size", "assign_point_or_frame_load", {
        **S, "units": U, "target_type": "point", "object_names": [pt], "load_pattern": "P", "values": [100.0],
        "direction": "Gravity", "load_size": [0.4, 0.6]}, limit=1200)
    check(f"{sw}: load size read back 0.4 x 0.6", ok(r) and "load_size_read_back" in str(r) and
          "not_kept_as_given" not in str(r).replace("'not_kept_as_given': []", ""), r)
    show("load size on a frame refused", "assign_point_or_frame_load", {
        **S, "target_type": "frame", "object_names": ["x"], "load_pattern": "P", "values": [1.0],
        "load_size": [0.4, 0.6]}, expect_error=True, limit=300)

    # response-spectrum sign method (ETABS)
    if sw == "ETABS":
        show("MODAL", "define_load_case", {**S, "name": "MODALX", "type": "modal_eigen", "max_modes": 6,
                                           "min_modes": 1}, limit=300)
        show("spectrum", "define_function", {**S, "name": "RSF", "kind": "response_spectrum",
                                             "points": [[0, 0.2], [1, 0.2], [2, 0.1]], "damping_ratio": 0.05},
             limit=200)
        show("RS case", "define_load_case", {**S, "units": U, "name": "RSX", "type": "response_spectrum",
                                             "modal_case": "MODALX", "loads": [{"kind": "acceleration", "name": "U1",
                                                                                "function": "RSF", "factor": 9.81}]},
             limit=400)
        for meth, extra in (("dominant_mode", {}), ("user_mode", {"sign_user_mode": 2}), ("unsigned", {})):
            r = show(f"sign {meth}", "set_load_case_options", {**S, "name": "RSX", "sign_method": meth, **extra},
                     limit=900)
            check(f"ETABS: sign method {meth} read back", ok(r) and meth in str(r.get("after", r)), r)
        show("sign method on a modal case refused", "set_load_case_options",
             {**S, "name": "MODALX", "sign_method": "dominant_mode"}, expect_error=True, limit=300)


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
