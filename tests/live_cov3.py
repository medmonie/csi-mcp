r"""Coverage plan phase 3 live (0.36.0): object identity, analysis-element reads, mesh and extrusion edits, SAP2000
reference lines / schedules / joint spectrum sets / external results, instance connection. NEW instances; models in
tests\results\cov3.

    run_live_cov3.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_cov3.txt
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "cov3"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
EXE = {"ETABS": "ETABS.exe", "SAP2000": "SAP2000.exe", "SAFE": "SAFE.exe"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def names(sap, coll):
    return com(lambda: [str(x) for x in getattr(sap, coll).GetNameList()[1]])


def pids(sw):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE[sw]}", "/FO", "CSV", "/NH"], capture_output=True,
                         text=True).stdout
    return {int(line.split('","')[1]) for line in out.splitlines() if line.count(",") >= 2}


def visible_windows(pid):
    import ctypes
    from ctypes import wintypes as w
    u, found = ctypes.windll.user32, []

    def cb(h, _):
        p = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            found.append(h)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)(cb), 0)
    return found


def build(sw):
    S = {"software": sw}
    path = str(OUT / f"c3_{sw}{EXT[sw]}")
    if sw == "SAP2000":
        show("new", "new_model", {**S, "units": U, "file_path": path, "discard_open_model": True, "overwrite": True,
                                  "kind": "frame_2d", "stories": 2, "bays_x": 2, "spacing_x": 5.0}, limit=200)
    elif sw == "ETABS":
        show("new", "new_model", {**S, "units": U, "file_path": path, "discard_open_model": True, "overwrite": True,
                                  "kind": "steel_deck", "stories": 2, "story_height": 3.5, "grid_lines_x": 3,
                                  "grid_lines_y": 3}, limit=200)
    else:
        show("new", "new_model", {**S, "units": U, "file_path": path, "discard_open_model": True, "overwrite": True,
                                  "kind": "grid_only", "stories": 1, "story_height": 3.0, "spacing_x": 6.0,
                                  "spacing_y": 6.0}, limit=200)
    sap = bridge.sap_model(sw)
    if sw != "SAP2000":
        z = float(com(lambda: sap.Story.GetStories_2()[3][-1])) if sw == "ETABS" else \
            float(com(lambda: sap.Story.GetStories_2()[0]))
        show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                      "unit_weight": 25.0, "fc": 30000.0}, limit=50)
        show("SL", "define_area_section", {**S, "units": U, "name": "SL", "material": "C", "thickness": 0.2,
                                           "kind": "slab"}, limit=60)
        ar = [{"points": [[x, y, z], [x + 3, y, z], [x + 3, y + 3, z], [x, y + 3, z]], "name": f"S{i}"}
              for i, (x, y) in enumerate(((20, 0), (23, 0), (20, 3), (23, 3)))]
        ar += [{"points": [[x, 0, z], [x + 3, 0, z], [x + 3, 3, z], [x, 3, z]], "name": f"T{i}"}
               for i, x in enumerate((0, 3))]
        show("slabs", "create_areas", {**S, "units": U, "section": "SL", "areas": ar}, limit=100)
        if sw == "SAFE":
            pts = names(sap, "PointObj")
            show("supports", "assign_point_properties", {**S, "point_names": pts[:4], "restraint": "pinned"},
                 limit=80)
    return S, sap


# --------------------------------------------------------------------------- G21
def instances(sw, S, sap, pid):
    r = show("status", "get_model_status", S, limit=400)
    check(f"{sw}: API version in status ({r.get('api_version')})", ok(r) and (r.get("api_version") or 0) >= 2, r)
    if pid:
        r = show("connect by pid", "connect", {**S, "process_id": pid}, limit=400)
        check(f"{sw}: attached by process id {pid}", ok(r) and "Process" in str(r.get("attached_via")), r)
    r = show("bad pid", "connect", {**S, "process_id": 4}, expect_error=True, limit=300)
    check(f"{sw}: a process id that is no instance is refused", not ok(r), r)
    r = show("dry host", "connect", {**S, "host": "OTHERPC", "dry_run": True}, limit=300)
    check(f"{sw}: host dry run", ok(r) and "OTHERPC" in str(r), r)
    r = show("window show", "connect", {**S, "process_id": pid, "window": "show", "active": True}, limit=300)
    vis = len(visible_windows(pid)) if pid else None
    check(f"{sw}: window shown ({vis} visible windows)", ok(r) and (vis or 0) > 0 and
          r.get("window_visible", True) is True, r)
    r = show("window hide", "connect", {**S, "process_id": pid, "window": "hide", "active": False}, limit=300)
    vis = len(visible_windows(pid)) if pid else None
    # SAP2000 27.1 Hide sets Visible() false but Windows still lists its main window as visible (measured)
    check(f"{sw}: window hidden ({vis} visible windows, reported {r.get('window_visible')})",
          ok(r) and (r.get("window_visible") is False if sw == "SAP2000" else vis == 0), r)


# --------------------------------------------------------------------------- G10
def identity(sw, S, sap):
    kind, coll = ("frame", "FrameObj") if sw != "SAFE" else ("area", "AreaObj")
    first = names(sap, coll)[0]
    r = show("rename", "edit_object_identity", {**S, "operation": "rename", "object_type": kind,
                                                "items": [{"name": first, "new_name": "RN1"}]}, limit=400)
    now = names(sap, coll)
    check(f"{sw}: {kind} renamed", ok(r) and "RN1" in now and first not in now and "not_kept_as_given" not in r, r)
    taken = now[1]
    r = show("rename taken", "edit_object_identity", {**S, "operation": "rename", "object_type": kind,
                                                      "items": [{"name": "RN1", "new_name": taken}]},
             expect_error=True, limit=300)
    check(f"{sw}: rename to a used name refused", not ok(r), r)
    g = "11111111-2222-3333-4444-555555555555"
    r = show("guid", "edit_object_identity", {**S, "operation": "set_guid", "object_type": kind,
                                              "items": [{"name": "RN1", "guid": g}, {"name": taken, "guid": ""}]},
             limit=400)
    got = {d["name"]: d["guid"] for d in r.get("done", [])} if ok(r) else {}
    check(f"{sw}: GUID set and a new one generated", got.get("RN1") == g and len(got.get(taken) or "") == 36, r)
    com(sap.SelectObj.ClearSelection)
    r = show("select", "edit_object_identity", {**S, "operation": "select", "object_type": kind,
                                                "items": [{"name": "RN1"}]}, limit=300)
    sel = com(sap.SelectObj.GetSelected)
    check(f"{sw}: selected by name", ok(r) and "RN1" in [str(x) for x in sel[2]], sel)
    com(sap.SelectObj.ClearSelection)
    r = show("cable on ETABS", "edit_object_identity", {**S, "operation": "rename", "object_type": "cable",
                                                        "items": [{"name": "x", "new_name": "y"}]},
             expect_error=True, limit=200)
    check(f"{sw}: cable objects refused" if sw != "SAP2000" else f"{sw}: unknown cable refused", not ok(r), r)


# --------------------------------------------------------------------------- G22
def elements(sw, S, sap):
    if sw == "SAP2000":
        show("analysis model", "create_analysis_model", S, limit=200)
    else:       # ETABS / SAFE reopen the model after create_analysis_model, which drops the analysis model again
        show("run", "run_analysis", {**S}, limit=300)
    if sw != "SAFE":
        r = show("lines", "get_analysis_elements", {**S, "kind": "lines", "details": [
            "property", "releases", "end_offsets", "transformation", "modifiers", "insertion_point", "loads"],
            "max_rows": 5}, limit=1500)
        row = (r.get("rows") or [{}])[0] if ok(r) else {}
        check(f"{sw}: line elements mapped to frames ({r.get('elements')})",
              ok(r) and r.get("elements", 0) > 0 and row.get("object") and len(row.get("points", [])) == 2, r)
        check(f"{sw}: line element property read", bool(row.get("property")), row)
        check(f"{sw}: element counts ({r.get('counts')})", (r.get("counts") or {}).get("elements") == r.get("elements"),
              r.get("counts"))
    if sw == "SAP2000":
        r = show("lines sap", "get_analysis_elements", {**S, "kind": "lines", "details": ["pdelta_force",
                                                                                          "material_temperature"],
                                                        "max_rows": 2}, limit=800)
        check(f"{sw}: SAP2000 line element extras", ok(r) and "pdelta_force" in (r.get("rows") or [{}])[0], r)
        r = show("solid elements", "get_analysis_elements", {**S, "kind": "solids", "details": [
            "property", "local_axes"], "max_rows": 3}, limit=800)
        check(f"{sw}: solid elements read", ok(r) and r.get("elements", 0) > 0 and
              bool((r.get("rows") or [{}])[0].get("property")), r)
    r = show("areas", "get_analysis_elements", {**S, "kind": "areas", "details": ["property", "thickness",
                                                                                   "local_axes", "loads"],
                                                "max_rows": 3}, limit=1500)
    row = (r.get("rows") or [{}])[0] if ok(r) else {}
    check(f"{sw}: area elements with property", ok(r) and r.get("elements", 0) > 0 and bool(row.get("property")), r)
    r = show("points", "get_analysis_elements", {**S, "kind": "points", "details": ["connectivity", "constraint",
                                                                                    "merge_number"],
                                                 "load_pattern": "Dead", "max_rows": 3}, limit=1500)
    row = (r.get("rows") or [{}])[0] if ok(r) else {}
    na = r.get("not_applicable", [])
    check(f"{sw}: point connectivity and counts", ok(r) and row.get("connectivity") is not None and
          "restrained" in (r.get("counts") or {}), r)
    check(f"{sw}: merge_number marked not applicable" if sw != "SAP2000" else f"{sw}: merge_number read",
          ("merge_number" in na) if sw != "SAP2000" else ("merge_number" in row), na)


# --------------------------------------------------------------------------- G18
def mesh(sw, S, sap):
    if sw != "SAP2000":
        before = names(sap, "AreaObj")
        r = show("merge user mesh", "edit_mesh_objects", {**S, "operation": "merge_to_user_mesh",
                                                          "areas": ["S0", "S1", "S2", "S3"]}, limit=600)
        after = names(sap, "AreaObj")
        check(f"{sw}: four floors merged into one with a user mesh ({len(before)} -> {len(after)})",
              ok(r) and len(after) == len(before) - 3, r)
        r = show("solids on ETABS", "edit_mesh_objects", {**S, "operation": "divide_solids", "solids": ["1"]},
                 expect_error=True, limit=200)
        check(f"{sw}: divide_solids refused", not ok(r), r)
        return
    r = show("polar points", "create_points", {**S, "units": U, "coordinates": "cylindrical",
                                               "points": [{"xyz": [5.0, 30.0, 2.0], "name": "CYL"}]}, limit=300)
    c = com(sap.PointObj.GetCoordCartesian, "CYL", 0.0, 0.0, 0.0)
    check(f"{sw}: cylindrical point at x {c[0]:.3f}", ok(r) and abs(c[0] - 4.330127) < 1e-4 and abs(c[1] - 2.5) < 1e-4,
          c)
    r = show("spherical", "create_points", {**S, "units": U, "coordinates": "spherical",
                                            "points": [{"xyz": [5.0, 30.0, 60.0], "name": "SPH"}]}, limit=300)
    c = com(sap.PointObj.GetCoordCartesian, "SPH", 0.0, 0.0, 0.0)
    check(f"{sw}: spherical point", ok(r) and abs(c[2] - 2.5) < 1e-4, c)
    com(sap.AreaObj.AddByCoord, 4, [0, 1, 1, 0], [1, 1, 2, 2], [0, 0, 0, 0], "", "Default", "A1", "Global")
    r = show("edge point", "edit_mesh_objects", {**S, "operation": "add_edge_points",
                                                 "edges": [{"area": "A1", "edge": 1}]}, limit=500)
    check(f"{sw}: a point added on edge 1 ({r.get('area_points')})",
          ok(r) and len(r.get("new_points", [])) == 1 and len(r["area_points"]["A1"]) == 5, r)
    newp = (r.get("new_points") or [""])[0]
    r = show("remove point", "edit_mesh_objects", {**S, "operation": "remove_points", "area": "A1",
                                                   "points": [newp]}, limit=500)
    check(f"{sw}: the point removed from A1", ok(r) and len(r.get("area_points") or []) == 4, r)
    s0 = set(names(sap, "SolidObj"))
    r = show("extrude normal", "extrude_objects", {**S, "units": U, "kind": "areas_to_solids", "names": ["A1"],
                                                   "section": "Default", "path": "normal",
                                                   "normal": [2, 0.5, 0, 0.0]}, limit=500)
    check(f"{sw}: area extruded to 2 solids along its normal", ok(r) and r.get("new_total") == 2, r)
    r = show("extrude user", "extrude_objects", {**S, "units": U, "kind": "areas_to_solids", "names": ["A1"],
                                                 "section": "Default", "offset": [0, 0, -0.5], "number": 2}, limit=500)
    check(f"{sw}: area extruded to 2 solids by offset", ok(r) and r.get("new_total") == 2, r)
    r = show("extrude radial", "extrude_objects", {**S, "units": U, "kind": "areas_to_solids", "names": ["A1"],
                                                   "section": "Default", "path": "radial", "axis": "z",
                                                   "center": [5, 5, 0], "angle": 30.0, "number": 3}, limit=500)
    check(f"{sw}: area extruded radially to 3 solids", ok(r) and r.get("new_total") == 3, r)
    fr = names(sap, "FrameObj")[0]
    r = show("frame radial", "extrude_objects", {**S, "units": U, "kind": "frames_to_areas", "names": [fr],
                                                 "section": "Default", "path": "radial", "axis": "z",
                                                 "center": [20, 0, 0], "angle": 15.0, "number": 2}, limit=500)
    check(f"{sw}: frame extruded radially to 2 areas", ok(r) and r.get("new_total") == 2, r)
    secs = names(sap, "PropFrame")
    r = show("point radial", "extrude_objects", {**S, "units": U, "kind": "points_to_frames", "names": ["CYL"],
                                                 "section": secs[0], "path": "radial", "axis": "z",
                                                 "center": [0, 0, 0], "angle": 10.0, "rise": 1.0, "number": 3},
             limit=500)
    check(f"{sw}: point extruded radially to 3 frames", ok(r) and r.get("new_total") == 3, r)
    sol = sorted(set(names(sap, "SolidObj")) - s0)
    r = show("divide solid", "edit_mesh_objects", {**S, "operation": "divide_solids", "solids": [sol[0]],
                                                   "divisions": [2, 1, 1]}, limit=500)
    check(f"{sw}: solid divided into 2", ok(r) and r.get("pieces") == 2 and sol[0] not in names(sap, "SolidObj"), r)
    solid = sorted(set(names(sap, "SolidObj")) - s0)[0]
    r = show("rename solid", "edit_object_identity", {**S, "operation": "rename", "object_type": "solid",
                                                      "items": [{"name": solid, "new_name": "SOL1"}]}, limit=300)
    check(f"{sw}: solid renamed", ok(r) and "SOL1" in names(sap, "SolidObj"), r)
    r = show("select solid", "edit_object_identity", {**S, "operation": "select", "object_type": "solid",
                                                      "items": [{"name": "SOL1"}]}, limit=300)
    sel = com(sap.SelectObj.GetSelected)
    check(f"{sw}: solid selected", ok(r) and "SOL1" in [str(x) for x in sel[2]], sel)
    com(sap.SelectObj.ClearSelection)
    r = show("select edge", "edit_object_identity", {**S, "operation": "select_edges", "object_type": "area",
                                                     "items": [{"name": "A1", "edge": 2}]}, limit=300)
    check(f"{sw}: area edge selected", ok(r), r)
    com(sap.SelectObj.ClearSelection)



# --------------------------------------------------------------------------- G19 / G20
def sap_extras(sw, S, sap):
    if sw != "SAP2000":
        return
    r = show("ref line", "define_sap_extras", {**S, "units": U, "kind": "reference_line", "name": "RL1",
                                               "plan_points": [{"at": [0, 0]}, {"at": [50, 10], "curve": "circular",
                                                                                "values": [100, 0, 0]},
                                                               {"at": [100, 0]}],
                                               "elevation_points": [{"at": [0, 0]}, {"at": [100, 2]}]}, limit=600)
    pr = r.get("plan_read_back") if ok(r) else None
    check(f"{sw}: reference line plan read back ({pr})", pr == [[0, 0], [50, 10], [100, 0]], r)
    check(f"{sw}: reference line elevation", ok(r) and r.get("elevation_read_back") == [[0, 0], [100, 2]], r)
    r = show("to BLL", "define_sap_extras", {**S, "kind": "reference_line_to_bridge_layout", "name": "RL1"},
             limit=300)
    check(f"{sw}: reference line converted to a bridge layout line", ok(r), r)
    r = show("delete RL", "define_sap_extras", {**S, "kind": "delete_reference_line", "name": "RL1"}, limit=300)
    check(f"{sw}: reference line deleted", ok(r) and "RL1" not in r.get("reference_lines", ["RL1"]), r)
    r = show("schedule", "define_sap_extras", {**S, "kind": "schedule", "name": "SCH1", "parameters": {
        "GeoNonLin": "P-Delta", "MaxTotal": 200, "ItConvTol": 1e-4, "StageSave": "Major Only"}}, limit=600)
    rb = r.get("parameters_read_back", {}) if ok(r) else {}
    check(f"{sw}: schedule parameters kept ({rb.get('GeoNonLin')}, {rb.get('MaxTotal')})",
          rb.get("GeoNonLin") == "P-Delta" and rb.get("MaxTotal") == 200 and "not_kept_as_given" not in r, r)
    r = show("rename schedule", "define_sap_extras", {**S, "kind": "rename_schedule", "name": "SCH1",
                                                      "new_name": "SCH2"}, limit=300)
    check(f"{sw}: schedule renamed", ok(r) and r.get("schedules") == ["SCH2"], r)
    r = show("delete schedule", "define_sap_extras", {**S, "kind": "delete_schedule", "name": "SCH2"}, limit=300)
    check(f"{sw}: schedule deleted", ok(r) and r.get("schedules") == [], r)
    com(sap.LoadCases.ModHistLinear.SetCase, "TH1")
    pts = names(sap, "PointObj")
    r = show("joint spectrum", "define_sap_extras", {**S, "kind": "joint_spectrum_set", "name": "JRS1",
                                                     "load_case": "TH1", "joints": pts[1:3], "direction": "U1",
                                                     "damping": [0.02, 0.05]}, limit=600)
    rb = r.get("read_back", {}) if ok(r) else {}
    check(f"{sw}: joint spectrum set read back", rb.get("load_case") == "TH1" and rb.get("joints") == pts[1:3] and
          rb.get("damping") == [0.02, 0.05], r)
    fr = names(sap, "FrameObj")
    st = [[1.0, 2.0, 0, 0, 0, 3.0], [1.0, 2.0, 0, 0, 0, 4.0], [1.0, 2.0, 0, 0, 0, 5.0]]
    st2 = [[v * 2 for v in row] for row in st]
    r = show("external results", "define_sap_extras", {**S, "units": U, "kind": "external_results", "name": "EXT1",
                                                       "forces": [{"frame": fr[0], "stations": [0, 1.5, 3.0],
                                                                   "steps": [st, st2]},
                                                                  {"frame": fr[1], "stations": [0, 3.0],
                                                                   "steps": [st[:2], st2[:2]]}]}, limit=800)
    g = com(sap.ExternalAnalysisResults.GetFrameForce, fr[0], "EXT1", 2, 0, [], [], [], [], [], [])
    check(f"{sw}: external frame forces kept (step 2 M3 {list(g[6])})",
          ok(r) and "not_kept_as_given" not in r and list(g[6]) == [6.0, 8.0, 10.0], r)
    r = show("delete ext one", "define_sap_extras", {**S, "kind": "delete_external_forces", "name": fr[1]},
             limit=300)
    g = com(sap.ExternalAnalysisResults.GetFrameForce, fr[1], "EXT1", 1, 0, [], [], [], [], [], [])
    check(f"{sw}: external forces of one frame deleted", ok(r) and int(g[0]) == 0, g)
    r = show("delete ext all", "define_sap_extras", {**S, "kind": "delete_external_forces"}, limit=300)
    g = com(sap.ExternalAnalysisResults.GetFrameForce, fr[0], "EXT1", 1, 0, [], [], [], [], [], [])
    check(f"{sw}: all external forces deleted", ok(r) and int(g[0]) == 0, g)



for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        before = pids(sw)
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        new_pid = sorted(pids(sw) - before)
        pid = new_pid[0] if len(new_pid) == 1 else None
        print("my process id:", pid, flush=True)
        S, sap = build(sw)
        for step in (mesh, identity, sap_extras, elements):
            try:
                step(sw, S, sap)
            except Exception as exc:  # noqa: BLE001
                import traceback
                print("EXCEPTION", step.__name__, type(exc).__name__, exc, traceback.format_exc(), flush=True)
                check(f"{sw} {step.__name__} ran to the end", False, str(exc))
        instances(sw, S, sap, pid)
        show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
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
