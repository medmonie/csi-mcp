r"""Live test for roadmap 8.25 (detailing), 8.26 (functions) and 8.27 (object completeness).
Output: tests\results\live_825.txt (ends RESULT=OK). Usage: run_live_825.bat [SAP2000|ETABS|SAFE ...] [--hidden]

Per program, a new model (kN, m, C; SAP2000 blank, ETABS / SAFE grid only with one 3 m story; scratch deleted):
8.27  a 3 m steel column C1 and a 6 m beam B1; pattern P1.
  - frame distributed load on B1, delete_loads -> none left (get_object_assignments);
  - modifiers on B1, reset_modifiers -> all 1;
  - set_material_damping on STL (modal 0.02, viscous 0.1 / 0.002) read back;
  - assign_coupled_springs at the base of C1 (diagonal 1e5 ... with a coupling term U1R2 = 5e3) read back;
  - SAP2000: end skew 10 / 20 deg, load transfer false, a shell with corner thicknesses 0.2 / 0.25 / 0.3 / 0.25 and
    offsets, a cable with distributed (gravity and local 2), gravity, target force (50 kN at 0.5) and deformation
    (-0.01 m) loads read back, disconnect / connect a shared point, select_objects
    previous / supported_points / parallel_to_axis;
  - ETABS / SAFE: column splice overwrite on C1 (height 1.0), select_objects previous.
8.26  describe_code_spectrum lists codes; SAP2000: define_code_spectrum UBC97 (Ca 0.36, Cv 0.54): plateau 2.5 Ca =
  0.9 (UBC 97 spectrum), sine (period 1, 16 steps, 2 cycles, amplitude 1): peak 1, a time history from a text file
  (3 points), ramp; ETABS / SAFE: NTC 2018 with the program's own parameters (recorded, not checked against hand).
8.25  ETABS: a concrete frame (two columns, one beam) designed with the program's default combinations, then
  run_detailing and get_detailing_results (bars per frame; recorded). Test values, not a design.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live825-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

U = "kN_m_C"
EXT = {"SAP2000": ".sdb", "ETABS": ".edb", "SAFE": ".fdb"}
args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]


def ok(r):
    return isinstance(r, dict) and not r.get("_error")


def payload(r):
    return r if ok(r) else getattr(r, "payload", r)


def run(sw):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l825_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, grid_lines_x=2, grid_lines_y=2, spacing_x=6,
                  spacing_y=6)
    show("new model", "new_model", nm, limit=300)
    show("steel", "define_material", {**S, "units": U, "name": "STL", "type": "steel", "E": 2.0e8, "poisson": 0.3,
                                      "unit_weight": 77.0, "fy": 355000, "fu": 510000}, limit=200)
    show("I", "define_frame_section", {**S, "units": U, "name": "I30", "shape": "i_section", "material": "STL",
                                       "depth": 0.3, "width": 0.2, "flange_thickness": 0.015, "web_thickness": 0.01},
         limit=200)
    fr = show("frames", "create_frames", {**S, "units": U, "section": "I30", "frames": [
        {"start": [0, 0, 0], "end": [0, 0, 3], "name": "C1"}, {"start": [0, 0, 3], "end": [6, 0, 3], "name": "B1"}]},
        limit=800)
    cr = fr.get("created", []) if ok(fr) else []
    c1, b1 = (cr[0]["name"], cr[1]["name"]) if len(cr) == 2 else ("C1", "B1")
    base = cr[0]["points"][0] if cr else None
    show("P1", "define_load_pattern", {**S, "name": "P1", "type": "other", "self_weight_multiplier": 0.0}, limit=200)
    # ---- 8.27 loads and modifiers
    show("udl", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame", "object_names": [b1],
                                               "load_pattern": "P1", "direction": "Gravity", "values": [10, 10]},
         limit=300)
    r = show("delete loads", "delete_loads", {**S, "object_type": "frame", "load_types": ["distributed"],
                                              "load_pattern": "P1", "names": [b1]}, limit=600)
    check(f"{sw} delete_loads ran", ok(r), payload(r))
    a = show("assignments", "get_object_assignments", {**S, "object_type": "frames", "names": [b1],
                                                       "include_loads": True}, limit=1500)
    txt = str(a).lower()
    check(f"{sw} no distributed load left on {b1}", ok(a) and "'p1'" not in txt and '"p1"' not in txt, a)
    show("modifiers", "assign_frame_properties", {**S, "frame_names": [b1],
                                                  "modifiers": [1, 1, 1, 1, 0.35, 0.35, 1, 1]}, limit=300)
    r = show("reset modifiers", "reset_modifiers", {**S, "object_type": "frame", "names": [b1]}, limit=600)
    rb = r["read_back"][b1] if ok(r) else None
    check(f"{sw} modifiers back to 1", isinstance(rb, str) or (bool(rb) and all(abs(x - 1) < 1e-9 for x in rb)),
          payload(r))
    r = show("damping", "set_material_damping", {**S, "name": "STL", "modal_ratio": 0.02, "viscous_mass": 0.1,
                                                 "viscous_stiffness": 0.002}, limit=600)
    check(f"{sw} material damping read back", ok(r) and r["read_back"][:3] == [0.02, 0.1, 0.002], payload(r))
    m = [[0.0] * 6 for _ in range(6)]
    for i, k in enumerate((1e5, 1e5, 2e5, 1e4, 1e4, 1e4)):
        m[i][i] = k
    m[0][4] = m[4][0] = 5e3
    r = show("coupled springs", "assign_coupled_springs", {**S, "units": U, "points": [base], "matrix": m}, limit=900)
    check(f"{sw} coupled springs read back", ok(r) and "not_kept_as_given" not in r, payload(r))
    show("previous selection", "select_objects", {**S, "mode": "names", "frames": [c1]}, limit=300)
    show("clear", "select_objects", {**S, "mode": "clear"}, limit=200)
    r = show("select previous", "select_objects", {**S, "mode": "previous"}, limit=400)
    check(f"{sw} select previous", ok(r), payload(r))
    if sw == "SAP2000":
        r = show("frame extras", "assign_frame_extras", {**S, "frames": [b1], "end_skew": [10, 20],
                                                         "load_transfer": False}, limit=900)
        check("SAP2000 end skew / load transfer read back", ok(r) and "not_kept_as_given" not in r, payload(r))
        show("shell", "define_area_section", {**S, "units": U, "name": "SH", "kind": "shell_thin", "material": "STL",
                                              "thickness": 0.2}, limit=200)
        ar = show("area", "create_areas", {**S, "units": U, "section": "SH", "areas": [
            {"points": [[0, 2, 0], [2, 2, 0], [2, 4, 0], [0, 4, 0]], "name": "A1"}]}, limit=500)
        an = (ar.get("created") or [{}])[0].get("name", "A1") if ok(ar) else "A1"
        r = show("area overwrites", "assign_area_overwrites", {**S, "units": U, "areas": [an],
                                                               "thickness": [0.2, 0.25, 0.3, 0.25],
                                                               "offsets": [0, 0.01, 0.02, 0.01]}, limit=900)
        check("SAP2000 area thickness / offsets read back", ok(r) and "not_kept_as_given" not in r, payload(r))
        show("cable property", "define_cable_property", {**S, "units": U, "name": "CB", "material": "STL",
                                                         "area": 0.001}, limit=200)
        cb = show("cable", "create_cables", {**S, "units": U, "cable_property": "CB", "shape": "max_sag",
                                             "value": 0.2, "cables": [{"start": [0, 6, 0], "end": [6, 6, 0],
                                                                       "name": "CBL"}]}, limit=600)
        cn = (cb.get("created") or cb.get("cables") or [{}])[0].get("name", "CBL") if ok(cb) else "CBL"
        r = show("cable distributed", "assign_cable_loads", {**S, "units": U, "cables": [cn], "load_pattern": "P1",
                                                             "load_type": "distributed", "direction": "gravity",
                                                             "value": 1.0}, limit=500)
        check("SAP2000 cable distributed load", ok(r), payload(r))
        r = show("cable gravity", "assign_cable_loads", {**S, "cables": [cn], "load_pattern": "P1",
                                                         "load_type": "gravity", "gravity_multipliers": [0, 0, -1]},
                 limit=500)
        check("SAP2000 cable gravity load", ok(r), payload(r))
        # 8 Dec 2026 (Gemini audit): target force and deformation take plain numbers (ref double in the type
        # library; lists were sent before and this was never run live); local directions take CSys "Local"
        r = show("cable local 2", "assign_cable_loads", {**S, "units": U, "cables": [cn], "load_pattern": "P1",
                                                         "load_type": "distributed", "direction": "local_2",
                                                         "value": 0.5, "replace": False}, limit=500)
        check("SAP2000 cable distributed load, local 2", ok(r), payload(r))
        r = show("cable target force", "assign_cable_loads", {**S, "units": U, "cables": [cn],
                                                              "load_pattern": "P1", "load_type": "target_force",
                                                              "target_force": 50.0, "target_location": 0.5},
                 limit=500)
        check("SAP2000 cable target force", ok(r), payload(r))
        g = show("target force back", "call_api_read", {**S, "units": U, "path": "CableObj",
                                                        "method": "GetLoadTargetForce", "args": [cn]}, limit=900)
        print("CABLE TARGET FORCE READ BACK (expected P 50, relative distance 0.5)", payload(g), flush=True)
        check("SAP2000 cable target force read back: 50 at 0.5", ok(g) and "50" in str(g) and "0.5" in str(g),
              payload(g))
        r = show("cable deformation", "assign_cable_loads", {**S, "units": U, "cables": [cn], "load_pattern": "P1",
                                                             "load_type": "deformation", "deformation": -0.01},
                 limit=500)
        check("SAP2000 cable deformation load", ok(r), payload(r))
        g = show("deformation back", "call_api_read", {**S, "units": U, "path": "CableObj",
                                                       "method": "GetLoadDeformation", "args": [cn]}, limit=900)
        check("SAP2000 cable deformation read back: -0.01", ok(g) and "-0.01" in str(g), payload(g))
        top = cr[0]["points"][1] if cr else None
        r = show("disconnect", "connect_points", {**S, "operation": "disconnect", "points": [top]}, limit=600)
        check("SAP2000 disconnect adds a point", ok(r) and r["points_in_model_after"] > r["points_in_model_before"],
              payload(r))
        pts = r.get("points_returned") if ok(r) else []
        r = show("connect", "connect_points", {**S, "operation": "connect", "points": [top] + [x for x in pts if x != top]},
                 limit=600)
        check("SAP2000 connect", ok(r), payload(r))
        show("restraint", "assign_point_properties", {**S, "point_names": [base], "restraint": "fixed"}, limit=200)
        r = show("supported points", "select_objects", {**S, "mode": "supported_points"}, limit=600)
        check("SAP2000 select supported points", ok(r) and r.get("selected_total", 0) >= 1, payload(r))
        r = show("parallel to z", "select_objects", {**S, "mode": "parallel_to_axis", "parallel_to": ["z"]},
                 limit=600)
        check("SAP2000 select lines parallel to z (the column)", ok(r) and c1 in str(r.get("names")), payload(r))
    else:
        r = show("column splice", "assign_frame_extras", {**S, "units": U, "frames": [c1], "column_splice": "height",
                                                          "splice_height": 1.0}, limit=900)
        check(f"{sw} column splice read back", ok(r), payload(r))
    # ---- 8.26 functions
    d = show("spectrum codes", "describe_code_spectrum", {**S}, limit=1500)
    check(f"{sw} code spectra listed", ok(d) and len(d.get("codes", [])) >= 1, payload(d))
    if sw == "SAP2000":
        dd = show("UBC97", "describe_code_spectrum", {**S, "code": "UBC97"}, limit=800)
        names = [x["name"] for x in dd.get("parameters", [])] if ok(dd) else []
        vals = {n: v for n, v in zip(names, (0.36, 0.54, 0.05))}
        r = show("UBC97 spectrum", "define_code_spectrum", {**S, "name": "UBC", "code": "UBC97", "parameters": vals},
                 limit=1500)
        pk = max((y for _, y in (r.get("read_back") or {}).get("points", [])), default=None) if ok(r) else None
        check("SAP2000 UBC97 plateau = 2.5 Ca = 0.9", pk is not None and abs(pk - 0.9) < 1e-6, payload(r))
        r = show("sine", "define_special_function", {**S, "name": "SIN", "source": "periodic", "shape": "sine",
                                                     "period": 1.0, "steps_per_cycle": 16, "cycles": 2,
                                                     "amplitude": 1.0}, limit=800)
        pk = max((y for _, y in (r.get("read_back") or {}).get("points", [])), default=None) if ok(r) else None
        check("SAP2000 sine peak 1", pk is not None and abs(pk - 1.0) < 1e-6, payload(r))
        r = show("ramp", "define_special_function", {**S, "name": "RMP", "source": "periodic", "shape": "ramp",
                                                     "ramp_time": 1.0, "amplitude": 2.0, "max_time": 3.0}, limit=600)
        check("SAP2000 ramp", ok(r), payload(r))
        f = OUT / "th.txt"
        f.write_text("0 0\n1 1\n2 0\n", encoding="ascii")
        r = show("from file", "define_special_function", {**S, "name": "THF", "source": "file",
                                                         "kind": "time_history", "file_path": str(f),
                                                         "value_type": 1}, limit=800)
        pts = (r.get("read_back") or {}).get("points") if ok(r) else None
        check("SAP2000 time history from file: 3 points", pts is not None and len(pts) == 3, payload(r))
    else:
        dd = show("NTC2018", "describe_code_spectrum", {**S, "code": "NTC2018"}, limit=2000)
        print("NTC2018 PARAMETERS", sw, payload(dd), flush=True)
    # ---- 8.25 detailing (ETABS)
    if sw == "ETABS":
        show("concrete", "define_material", {**S, "units": U, "name": "CON", "type": "concrete", "E": 2.6e7,
                                             "poisson": 0.2, "unit_weight": 25.0, "fc": 30000}, limit=200)
        show("rebar", "define_material", {**S, "units": U, "name": "REB", "type": "rebar", "E": 2.0e8,
                                          "poisson": 0.3, "unit_weight": 77.0, "fy": 420000, "fu": 620000}, limit=200)
        show("beam section", "define_frame_section", {**S, "units": U, "name": "B30x60", "shape": "rectangle",
                                                      "material": "CON", "depth": 0.6, "width": 0.3}, limit=200)
        show("column section", "define_frame_section", {**S, "units": U, "name": "C40", "shape": "rectangle",
                                                        "material": "CON", "depth": 0.4, "width": 0.4}, limit=200)
        show("beam rebar", "set_frame_rebar", {**S, "units": U, "section": "B30x60", "rebar_material": "REB",
                                               "confinement_material": "REB", "beam": {
                                                   "cover_top": 0.05, "cover_bottom": 0.05, "top_area_i": 0,
                                                   "top_area_j": 0, "bottom_area_i": 0, "bottom_area_j": 0}},
             limit=400)
        show("column rebar", "set_frame_rebar", {**S, "units": U, "section": "C40", "rebar_material": "REB",
                                                 "confinement_material": "REB", "column": {
                                                     "pattern": "rectangular", "confinement": "ties", "cover": 0.04, "bars_3_face": 3, "bars_2_face": 3,
                                                     "bar_size": "20", "tie_size": "10", "tie_spacing": 0.15,
                                                     "ties_2_dir": 3, "ties_3_dir": 3, "mode": "design"}},
             limit=400)
        fr2 = show("concrete frame", "create_frames", {**S, "units": U, "section": "C40", "frames": [
            {"start": [0, 6, 0], "end": [0, 6, 3], "name": "CC1"}, {"start": [6, 6, 0], "end": [6, 6, 3],
                                                                    "name": "CC2"}]}, limit=500)
        show("concrete beam", "create_frames", {**S, "units": U, "section": "B30x60", "frames": [
            {"start": [0, 6, 3], "end": [6, 6, 3], "name": "CB1"}]}, limit=500)
        cpts = [f["points"][0] for f in fr2.get("created", [])] if ok(fr2) else []
        show("fixed", "assign_point_properties", {**S, "point_names": cpts, "restraint": "fixed"}, limit=200)
        show("dead load", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame",
                                                         "object_names": ["CB1"], "load_pattern": "P1",
                                                         "direction": "Gravity", "values": [30, 30]}, limit=300)
        dc = show("default concrete combos", "set_design_settings", {**S, "kind": "concrete_frame",
                                                                     "add_default_combinations": True}, limit=900)
        added = (dc.get("done") or {}).get("default_combinations_added", []) if ok(dc) else []
        if added:
            show("select combos", "set_design_settings", {**S, "kind": "concrete_frame",
                                                          "strength_combinations": {c: True for c in added}},
                 limit=900)
        show("run only P1", "set_analysis_options", {**S, "run_cases": {"*": False, "P1": True}}, limit=400)
        show("run", "run_analysis", {**S}, limit=600)
        d = show("concrete design", "run_design", {**S, "kind": "concrete_frame",
                                       "program_default_combinations": not added}, limit=1500)
        check("ETABS concrete design ran", ok(d), payload(d))
        r = show("detailing", "run_detailing", {**S}, limit=1500)
        print("DETAILING RAW", com(lambda: [str(bridge.sap_model("ETABS").Detailing.GetDetailingAvailable()),
                                            str(bridge.sap_model("ETABS").Detailing.GetDetailedBeamLines())]),
              flush=True)
        avail = ok(r) and r.get("detailing_available")
        # ETABS 23.3.2 made no detailing for this API-built frame (7 Dec, GetDetailingAvailable False after 30 s):
        # the tool must then say so (note), not claim detailing. Open item: a model detailed in the program.
        check("ETABS detailing ran, or the tool says the program made none" + ("" if avail else " (OPEN)"),
              bool(avail) or (ok(r) and "note" in r), payload(r))
        r = show("detailing frames", "get_detailing_results", {**S, "units": U, "kind": "frames",
                                                               "names": ["CB1", "CC1"]}, expect_error=not avail,
                 limit=4000)
        check("ETABS detailing gives bars" if avail else "ETABS no detailing: refused with a hint",
              (ok(r) and (r.get("beam_long_bars_count", 0) + r.get("column_long_bars_count", 0)) > 0) if avail
              else not ok(r), payload(r))


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        run(sw)
    except Exception as exc:  # noqa: BLE001
        import traceback
        print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc()[-2000:], flush=True)
        check(f"{sw} ran to the end", False, exc)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
code = finish()
shutil.rmtree(OUT, ignore_errors=True)       # scratch models: never left behind
sys.exit(code)
