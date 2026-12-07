r"""Live test for roadmap 8.22: load-case options (set_load_case_options) and get_results base_reaction_point.
Output: tests\results\live_822.txt (ends RESULT=OK). Usage: run_live_822.bat [SAP2000|ETABS|SAFE ...] [--hidden]

Per program, on a new blank model (kN, m, C; scratch deleted at the end): a 3 m steel cantilever column (fixed at the
base, two frames so a diaphragm has two points) with a 10 kN lateral load at the top (pattern LAT).
- modal eigen case MODAL: eigen_parameters (shift 0, cut-off 0, tolerance 1e-8, automatic shifting) read back;
- response spectrum RS (ETABS / SAP2000; SAFE has no spectrum cases): eccentricity 0.05 read back;
  SAP2000 also diaphragm eccentricity, damping per mode, modal-combination parameters;
- nonlinear static NL (all): solution control, hinge unloading, target force read back;
- SAP2000: nonlinear direct history and FNA solution control, linear modal history motion type periodic;
- wrong case type refused (eccentricity on MODAL) before anything changes;
- base reactions about the origin and about the column top (0, 0, 3): with H = 10 kN at the top the moment about the
  base is H L = 30 kNm and about the top 0 (hand values).
Values are test values, not a design.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live822-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, server, show  # noqa: E402,I001

U = "kN_m_C"
EXT = {"SAP2000": ".sdb", "ETABS": ".edb", "SAFE": ".fdb"}
args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
H, L = 10.0, 3.0


def ok(r):
    return isinstance(r, dict) and not r.get("_error")


def after(r, key):
    return (r.get("after") or {}).get(key) if ok(r) else None


def _hinge_tables(S):
    """Second source for hinge unloading: the program's nonlinear static case tables (field with 'Unload')."""
    t = show("tables nonlinear", "list_available_tables", {**S, "search_term": "Nonlinear"}, limit=800)
    keys = [k for k in (t.get("tables") or t.get("keys") or []) if "static" in str(k).lower()] if ok(t) else []
    for k in [x if isinstance(x, str) else x.get("key", "") for x in keys][:4]:
        q = show(f"table {k}", "query_database_table", {**S, "table_key": k, "max_rows": 20}, limit=400)
        rows = q.get("rows", []) if ok(q) else []
        for r in rows:
            if any("NLX" == str(v) for v in r.values()):
                print("HINGE TABLE", k, {c: v for c, v in r.items() if "unload" in c.lower() or c in ("Name", "Case")},
                      flush=True)


def run(sw):
    S = {"software": sw}
    show("new model", "new_model", {**S, "units": U, "file_path": str(OUT / f"l822_{sw}{EXT[sw]}"),
                                    "discard_open_model": True, "overwrite": True}, limit=200)
    show("steel", "define_material", {**S, "units": U, "name": "STL", "type": "steel", "E": 2.0e8, "poisson": 0.3,
                                      "unit_weight": 77.0, "fy": 355000, "fu": 510000}, limit=200)
    try:          # recorded, not checked: ETABS / SAFE answered SetTube with 1 here on 7 Dec
        com(server.dispatch, "define_frame_section", {**S, "units": U, "name": "TUBE", "shape": "tube",
                                                      "material": "STL", "depth": 0.2, "width": 0.2,
                                                      "flange_thickness": 0.01, "web_thickness": 0.01})
        print("TUBE RESULT", sw, "ok", flush=True)
    except Exception as exc:  # noqa: BLE001
        print("TUBE RESULT", sw, type(exc).__name__, exc, flush=True)
    show("section", "define_frame_section", {**S, "units": U, "name": "COL", "shape": "i_section", "material": "STL",
                                             "depth": 0.3, "width": 0.2, "flange_thickness": 0.015,
                                             "web_thickness": 0.01}, limit=200)
    fr = show("columns", "create_frames", {**S, "units": U, "section": "COL", "frames": [
        {"start": [0, 0, 0], "end": [0, 0, L], "name": "C1"}, {"start": [4, 0, 0], "end": [4, 0, L], "name": "C2"}]},
        limit=600)
    pts = [f["points"] for f in fr.get("created", [])] if ok(fr) else []
    base = [p[0] for p in pts]
    top = [p[1] for p in pts]
    show("fixed", "assign_point_properties", {**S, "point_names": base, "restraint": "fixed"}, limit=200)
    show("LAT", "define_load_pattern", {**S, "name": "LAT", "type": "other", "self_weight_multiplier": 0.0}, limit=200)
    show("H", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": top[:1],
                                             "load_pattern": "LAT", "direction": "X", "values": [H]}, limit=200)
    show("mass", "assign_point_properties", {**S, "units": U, "point_names": top, "mass": [1, 1, 1, 0, 0, 0]},
         limit=200)
    show("MODAL", "define_load_case", {**S, "name": "MODALX", "type": "modal_eigen", "max_modes": 6, "min_modes": 1},
         limit=300)
    r = show("eigen parameters", "set_load_case_options", {**S, "name": "MODALX", "eigen_parameters": {
        "shift_frequency": 0, "cutoff_frequency": 0, "tolerance": 1e-8, "automatic_shifting": True}}, limit=900)
    ep = after(r, "eigen_parameters")
    check(f"{sw} eigen parameters read back", bool(ep) and abs(ep["tolerance"] - 1e-8) < 1e-12, r)
    bad = show("eccentricity on a modal case", "set_load_case_options", {**S, "name": "MODALX", "eccentricity": 0.05},
               expect_error=True, limit=400)
    check(f"{sw} wrong case type refused", not ok(bad))
    if sw != "SAFE":
        show("spectrum", "define_function", {**S, "name": "RSF", "kind": "response_spectrum",
                                            "points": [[0, 0.2], [1, 0.2], [2, 0.1]], "damping_ratio": 0.05},
             limit=200)
        r = show("RS case", "define_load_case", {**S, "units": U, "name": "RSX", "type": "response_spectrum",
                                                 "modal_case": "MODALX", "loads": [{"kind": "acceleration",
                                                                                    "name": "U1", "function": "RSF",
                                                                                    "factor": 9.81}]}, limit=400)
        check(f"{sw} RS case", ok(r), r)
        r = show("RS eccentricity", "set_load_case_options", {**S, "name": "RSX", "eccentricity": 0.05}, limit=900)
        check(f"{sw} RS eccentricity 0.05", ok(r) and abs((after(r, "eccentricity") or 0) - 0.05) < 1e-9, r)
        if sw == "SAP2000":
            show("diaphragm", "define_diaphragm", {**S, "name": "D1", "points": top}, limit=300)
            r = show("RS diaphragm eccentricity", "set_load_case_options", {
                **S, "units": U, "name": "RSX", "diaphragm_eccentricities": [{"diaphragm": "D1", "eccentricity": 0.2}]},
                limit=900)
            check("SAP2000 diaphragm eccentricity", ok(r) and bool(after(r, "diaphragm_eccentricities")), r)
            r = show("RS damping per mode", "set_load_case_options", {
                **S, "name": "RSX", "damping_overrides": [{"mode": 1, "damping": 0.02}, {"mode": 2, "damping": 0.03}]},
                limit=900)
            check("SAP2000 damping overrides", ok(r) and bool(after(r, "damping_overrides")), r)
            r = show("RS modal combination parameters", "set_load_case_options", {
                **S, "name": "RSX", "modal_combination_parameters": {"f1": 1.0, "f2": 0.0, "periodic_rigid": "srss",
                                                                      "td": 60}}, limit=900)
            check("SAP2000 modal combination parameters", ok(r), r)
    r = show("NL case", "define_load_case", {**S, "name": "NLX", "type": "nonlinear_static",
                                             "loads": [{"name": "LAT", "factor": 1.0}]}, limit=400)
    check(f"{sw} NL case", ok(r), r)
    sc = {"max_total_steps": 300, "max_null_steps": 60, "max_constant_stiffness_iterations": 12,
          "max_newton_iterations": 40, "convergence_tolerance": 1e-4, "event_stepping": True, "event_tolerance": 0.01,
          "max_line_searches": 20, "line_search_tolerance": 0.1, "line_search_step_factor": 1.618}
    r = show("NL solution control", "set_load_case_options", {**S, "name": "NLX", "solution_control": sc,
                                                              "target_force": {"tolerance": 0.01, "max_iterations": 8,
                                                                               "acceleration_factor": 1.0}},
             limit=1500)
    if not ok(r):
        print("NOT KEPT", getattr(r, "payload", {}).get("not_kept_as_given"), flush=True)
    for hu in ("unload_entire_structure", "apply_local_redistribution", "restart_using_secant"):
        h = show(f"hinge unloading {hu}", "set_load_case_options", {**S, "name": "NLX", "hinge_unloading": hu},
                 limit=300)
        print("HINGE", sw, hu, "->", after(h, "hinge_unloading") if ok(h) else getattr(h, "payload", {}).get(
            "after", {}).get("hinge_unloading"), flush=True)
        _hinge_tables(S)
    got = after(r, "solution_control") or {}
    check(f"{sw} NL solution control read back", ok(r) and got.get("max_total_steps") == 300
          and got.get("max_newton_iterations") == 40, r)

    if sw == "SAP2000":
        show("TH function", "define_function", {**S, "name": "THF", "kind": "time_history",
                                               "points": [[0, 0], [0.1, 1], [0.2, 0], [1, 0]]}, limit=200)
        r = show("NL direct history", "define_advanced_load_case", {
            **S, "units": U, "name": "DHX", "type": "nonlinear_direct_history", "steps": 50, "step_size": 0.02,
            "loads": [{"kind": "load_pattern", "name": "LAT", "function": "THF"}]}, limit=500)
        check("SAP2000 DH case", ok(r), r)
        r = show("DH solution control", "set_load_case_options", {**S, "name": "DHX", "direct_solution_control": {
            "max_substep": 0.01, "min_substep": 1e-5, "max_constant_stiffness_iterations": 10,
            "max_newton_iterations": 40, "convergence_tolerance": 1e-4}}, limit=1200)
        check("SAP2000 DH solution control", ok(r) and bool(after(r, "direct_solution_control")), r)
        r = show("FNA", "define_advanced_load_case", {
            **S, "units": U, "name": "FNAX", "type": "nonlinear_modal_history", "steps": 50, "step_size": 0.02,
            "modal_case": "MODALX", "loads": [{"kind": "load_pattern", "name": "LAT", "function": "THF"}]}, limit=500)
        check("SAP2000 FNA case", ok(r), r)
        r = show("FNA solution control", "set_load_case_options", {**S, "name": "FNAX", "fna_solution_control": {
            "static_period": 0.01, "max_substep": 0, "min_substep": 0, "force_tolerance": 1e-5,
            "energy_tolerance": 1e-5, "max_iterations": 100, "min_iterations": 2, "convergence_factor": 1}},
            limit=1200)
        check("SAP2000 FNA solution control", ok(r) and bool(after(r, "fna_solution_control")), r)
        r = show("MH case", "define_load_case", {**S, "units": U, "name": "MHX", "type": "linear_modal_history",
                                                 "modal_case": "MODALX", "steps": 50, "step_size": 0.02,
                                                 "loads": [{"kind": "load_pattern", "name": "LAT", "function": "THF"}]},
                 limit=400)
        r = show("MH periodic", "set_load_case_options", {**S, "name": "MHX", "motion_type": "periodic"}, limit=900)
        check("SAP2000 modal history periodic", ok(r) and after(r, "motion_type") == "periodic", r)
    # base reactions about a point (only LAT runs: the blank ETABS / SAFE models have no mass for the modal cases)
    show("only LAT", "set_analysis_options", {**S, "run_cases": {"*": False, "LAT": True}}, limit=600)
    show("run", "run_analysis", {**S}, limit=1500)
    r0 = show("base reactions", "get_results", {**S, "units": U, "result_type": "base_reactions",
                                                "load_cases_or_combos": ["LAT"]}, limit=1500)
    r1 = show("base reactions about the top", "get_results", {**S, "units": U, "result_type": "base_reactions",
                                                              "load_cases_or_combos": ["LAT"],
                                                              "base_reaction_point": [0, 0, L]}, limit=1500)

    def my(r):
        rows = r.get("rows") if ok(r) else None
        return float(rows[0].get("MY", rows[0].get("My", 0))) if rows else None
    m0, m1 = my(r0), my(r1)
    check(f"{sw} base moment about the origin = H L = {H * L}", m0 is not None and abs(abs(m0) - H * L) < 1e-3, m0)
    check(f"{sw} base moment about the top = 0", m1 is not None and abs(m1) < 1e-3, m1)
    r2 = show("base reactions again (setting put back)", "get_results", {
        **S, "units": U, "result_type": "base_reactions", "load_cases_or_combos": ["LAT"]}, limit=600)
    check(f"{sw} program's base reaction point put back", my(r2) is not None and abs(my(r2) - (m0 or 0)) < 1e-6,
          my(r2))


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
