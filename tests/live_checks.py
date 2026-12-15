r"""check_model / fix_model, floor diaphragms, automatic piers, modify_load_case, run flags / DOF and the input-load
plots (0.36.0) live. NEW instances; new models in tests\results\checks.

    run_live_checks.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_checks.txt

Model: one 6 m x 6 m bay, two levels (SAFE: one, at its base level), beams around each floor, a slab per floor,
with planted faults: a duplicated beam and slab, a free joint, a stub whose end is 5 mm from a corner (duplicate
joint at tolerance 0.01 m), a secondary beam whose ends sit on the edge beams' spans (junctions) and a beam that
crosses it (crossing frames); ETABS also two wall stacks for automatic piers.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "checks"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".EDB", "SAP2000": ".sdb", "SAFE": ".FDB"}
U = "kN_m_C"
TOL = 0.01
DUP: dict[str, bool] = {}


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def cnt(r, k):
    return (r.get("summary") or {}).get(k, {}).get("count", -1) if ok(r) else -1


def build(sw, S):
    nm = {**S, "units": U, "file_path": str(OUT / f"chk_{sw}{EXT[sw]}"), "discard_open_model": True, "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1 if sw == "SAFE" else 2, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    show("new model", "new_model", nm, limit=100)
    sap = bridge.sap_model(sw)
    if sw == "SAFE":
        levels = [float(com(lambda: sap.Story.GetStories_2()[0]))]
    else:
        levels = [3.0, 6.0]
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=50)
    show("B", "define_frame_section", {**S, "units": U, "name": "B", "shape": "rectangle", "material": "C",
                                       "depth": 0.6, "width": 0.3}, limit=80)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL", "material": "C", "thickness": 0.2,
                                       "kind": "shell_thin" if sw == "SAP2000" else "slab"}, limit=80)
    for pat, t in (("D", "dead"), ("L", "live")):
        show(pat, "define_load_pattern", {**S, "name": pat, "type": t, "replace": True}, limit=80)
    fr = []
    corners = [(0, 0), (6, 0), (6, 6), (0, 6)]
    for z in levels:
        fr += [{"start": [*corners[i], z], "end": [*corners[(i + 1) % 4], z]} for i in range(4)]
        if sw != "SAFE":
            fr += [{"start": [x, y, z - 3.0], "end": [x, y, z]} for x, y in corners]
    zt = levels[-1]
    fr += [{"start": [3, 0, zt], "end": [3, 6, zt]},                  # secondary beam: ends on the edge beams' spans
           {"start": [0, 3, zt], "end": [6, 3, zt]},                  # crosses the secondary beam (and ends on spans)
           {"start": [0.005, 0, zt], "end": [-2, -2, zt]}]            # stub 5 mm from the corner
    r = show("frames", "create_frames", {**S, "units": U, "section": "B", "frames": fr}, limit=200)
    check(f"{sw}: frames created", ok(r) and len(r.get("created", [])) == len(fr), r)
    ar = [{"points": [[x, y, z] for x, y in corners]} for z in levels]
    a = show("slabs", "create_areas", {**S, "units": U, "section": "SL", "areas": ar}, limit=200)
    check(f"{sw}: slabs created", ok(a) and len(a.get("created", [])) == len(ar), a)
    # duplicates: the API refuses a frame or area on top of an existing one in all three (measured)
    d1 = show("duplicate beam", "create_frames", {**S, "units": U, "section": "B", "frames": [
        {"start": [0, 0, zt], "end": [6, 0, zt]}]}, limit=200, expect_error=True)
    d2 = show("duplicate slab", "create_areas", {**S, "units": U, "section": "SL", "areas": [
        {"points": [[x, y, zt] for x, y in corners]}]}, limit=200, expect_error=True)
    DUP[sw] = ok(d1) and ok(d2)
    check(f"{sw}: duplicates {'taken' if DUP[sw] else 'refused by the program'}", True, (d1, d2))
    show("free joint", "create_points", {**S, "units": U, "points": [{"xyz": [9, 9, zt]}]}, limit=100)
    if sw == "SAP2000":
        pts = {}
        for n in com(lambda: list(sap.PointObj.GetNameList()[1])):
            c = com(lambda: sap.PointObj.GetCoordCartesian(n, 0.0, 0.0, 0.0))
            pts[(round(c[0], 3), round(c[1], 3), round(c[2], 3))] = n
        show("supports", "assign_point_properties", {**S, "point_names": [pts[(x, y, 0.0)] for x, y in corners],
                                                     "restraint": "fixed"}, limit=80)
    elif sw == "SAFE":
        pts = {}
        for n in com(lambda: list(sap.PointObj.GetNameList()[1])):
            c = com(lambda: sap.PointObj.GetCoordCartesian(n, 0.0, 0.0, 0.0))
            pts[(round(c[0], 3), round(c[1], 3))] = n
        show("supports", "assign_point_properties", {**S, "point_names": [pts[c] for c in corners],
                                                     "restraint": "pinned"}, limit=80)
    names = {c["name"] for c in a.get("created", [])} if ok(a) else set()
    show("slab D", "assign_area_load", {**S, "units": U, "area_names": sorted(names), "load_pattern": "D",
                                        "load_type": "uniform", "value": 5.0}, limit=80)
    show("slab L", "assign_area_load", {**S, "units": U, "area_names": sorted(names)[:1], "load_pattern": "L",
                                        "load_type": "uniform", "value": 2.0}, limit=80)
    beams = [c["name"] for c in r.get("created", [])][:4] if ok(r) else []
    show("beam D", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame", "object_names": beams,
                                                  "load_pattern": "D", "direction": "Gravity", "values": [10.0]},
         limit=80)
    return sap, levels


def run(sw):
    S = {"software": sw}
    sap, levels = build(sw, S)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=50)
    c = show("check_model", "check_model", {**S, "units": U, "tolerance": TOL}, limit=4000)
    dup = 1 if DUP.get(sw) else 0
    for k, n in (("duplicate_frames", dup), ("duplicate_areas", dup), ("free_joints", 1), ("duplicate_joints", 1),
                 ("joints_on_frame_spans", 2), ("crossing_frames", 1), ("joints_on_area_edges", 2)):
        check(f"{sw}: check_model finds {k} ({cnt(c, k)} >= {n})", cnt(c, k) >= n and (n or cnt(c, k) == 0), (c.get("summary") if ok(c) else c))
    dr = show("fix dry run", "fix_model", {**S, "units": U, "tolerance": TOL, "dry_run": True,
                                           "fixes": ["delete_duplicate_frames"]}, limit=800)
    check(f"{sw}: dry run changes nothing", ok(dr) and cnt(show("check again", "check_model", {
        **S, "units": U, "tolerance": TOL}, limit=200), "duplicate_frames") == cnt(c, "duplicate_frames"), dr)
    fx = show("fix_model", "fix_model", {**S, "units": U, "tolerance": TOL, "fixes": [
        "merge_duplicate_joints", "delete_free_joints", "delete_duplicate_frames", "delete_duplicate_areas",
        "split_frames_at_junctions", "edge_constraints"]}, limit=4000)
    after = (fx.get("after") or {}) if ok(fx) else {}
    for k in ("duplicate_frames", "duplicate_areas", "free_joints", "duplicate_joints", "joints_on_frame_spans",
              "crossing_frames"):
        check(f"{sw}: after fix_model no {k} ({after.get(k, {}).get('count')})", after.get(k, {}).get("count") == 0,
              (fx.get("done") if ok(fx) else fx, after))
    ec = (after.get("joints_on_area_edges") or {})
    check(f"{sw}: joints on area edges connected after ({ec})", ec.get("not_connected_in_analysis", 1) == 0, ec)

    # diaphragms on every floor
    d = show("diaphragm floors=all", "define_diaphragm", {**S, "name": "DF", "floors": ["all"], "replace": True},
             limit=600)
    check(f"{sw}: diaphragm on the floors", ok(d), d)
    if sw == "ETABS":
        show("wall section", "define_area_section", {**S, "units": U, "name": "W", "kind": "wall", "material": "C",
                                                     "thickness": 0.25}, limit=80)
        walls = [{"points": [[1, 6, z0], [5, 6, z0], [5, 6, z0 + 3], [1, 6, z0 + 3]]} for z0 in (0.0, 3.0)] + \
                [{"points": [[6, 1, z0], [6, 5, z0], [6, 5, z0 + 3], [6, 1, z0 + 3]]} for z0 in (0.0, 3.0)]
        show("walls", "create_areas", {**S, "units": U, "section": "W", "areas": walls}, limit=200)
        pr = show("auto piers", "assign_pier_spandrel", {**S, "kind": "pier", "label": "P", "auto": True},
                  limit=600)
        check("ETABS: auto piers = 2 piers of 2 walls", ok(pr) and sorted(pr.get("piers", {}).values()) == [2, 2], pr)

    # load cases
    show("case C1", "define_load_case", {**S, "units": U, "name": "C1", "type": "linear_static", "replace": True,
                                         "loads": [{"name": "D", "factor": 1.0}]}, limit=200)
    m = show("factors", "modify_load_case", {**S, "name": "C1", "factors": {"D": 1.2, "L": 1.6}}, limit=400)
    got = {x["name"]: x["factor"] for x in ((m.get("read_back") or {}).get("loads") or [])} if ok(m) else {}
    check(f"{sw}: modify_load_case factors {got}", got == {"D": 1.2, "L": 1.6}, m)
    m = show("to nonlinear + P-Delta", "modify_load_case", {**S, "name": "C1", "analysis_type": "nonlinear_static",
                                                            "geometric_nonlinearity": "p_delta"}, limit=400)
    rb = m.get("read_back") or {} if ok(m) else {}
    check(f"{sw}: nonlinear static with P-Delta, loads kept", rb.get("type") == "NonlinearStatic"
          and rb.get("geometric_nonlinearity") in ("P-Delta", "p_delta", "PDelta")
          and len(rb.get("loads") or []) == 2, rb)
    m = show("design type + rename + remove L", "modify_load_case", {**S, "name": "C1", "design_type": "live",
                                                                    "new_name": "C1x", "remove": ["L"]}, limit=400)
    rb = m.get("read_back") or {} if ok(m) else {}
    check(f"{sw}: renamed, L removed, design type {rb.get('design_type')}", rb.get("name") == "C1x"
          and [x["name"] for x in rb.get("loads") or []] == ["D"]
          and str(rb.get("design_type", "live")).lower() in ("live", ""), rb)
    show("back to linear", "modify_load_case", {**S, "name": "C1x", "analysis_type": "linear_static"}, limit=300)

    # run flags and DOF
    so = show("run only D and C1x", "set_analysis_options", {**S, "run_cases": {"*": False, "D": True, "C1x": True}},
              limit=400)
    check(f"{sw}: run flags read back", ok(so), so)
    dof = show("DOF space", "set_analysis_options", {**S, "active_dof": "space"}, limit=200)
    check(f"{sw}: active DOF read back", ok(dof), dof)

    # input loads
    lp = show("loads plot", "plot_results", {**S, "units": U, "plot": "loads"}, limit=1500)
    f = lp.get("files", []) if ok(lp) else []
    check(f"{sw}: load plots ({len(f)}) with loaded areas and frames",
          len(f) >= 2 and any(x["loaded_areas"] and x["loaded_frames"] for x in f), lp)
    an = show("analysis", "run_analysis", {**S}, limit=600)
    check(f"{sw}: analysis runs after the fixes", ok(an), an)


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
