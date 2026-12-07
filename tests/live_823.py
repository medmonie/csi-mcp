r"""Live test for roadmap 8.23 (section cuts, base reactions with centroids) and 8.24 (design operations).
Output: tests\results\live_823.txt (ends RESULT=OK). Usage: run_live_823.bat [SAP2000|ETABS|SAFE ...] [--hidden]

Per program, a new blank model (kN, m, C; scratch deleted at the end): two 3 m steel cantilever columns C1 (x = 0)
and C2 (x = 4), fixed at the base, H = 10 kN at the top of C1 (pattern LAT, linear static).
8.23
- section cut CUT1 by quadrilateral at z = 1.5 through C1 (group CUTG = C1): hand shear = H = 10 kN, moment about the
  cut = H (L - 1.5) = 15 kNm; read back group / type / quad / result point; deleted at the end.
- base_reactions_centroid: rows with FX = -H (sign as the program gives it) and the centroid of FX at x = 0.
8.24 (steel frame design, the program's own default design combinations - test values, not a design):
- design_operations target_displacements (LAT, top of C1, 0.01 m) and target_periods (MODALX mode 1, 0.5 s) read
  back; reset_overwrites; after run_design, set_design_section C1 -> COL2 read back, then last_analysis.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live823-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

U = "kN_m_C"
EXT = {"SAP2000": ".sdb", "ETABS": ".edb", "SAFE": ".fdb"}
args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
H, L, ZC = 10.0, 3.0, 1.5


def ok(r):
    return isinstance(r, dict) and not r.get("_error")


def payload(r):
    return r if ok(r) else getattr(r, "payload", r)


def run(sw):
    S = {"software": sw}
    show("new model", "new_model", {**S, "units": U, "file_path": str(OUT / f"l823_{sw}{EXT[sw]}"),
                                    "discard_open_model": True, "overwrite": True}, limit=200)
    show("steel", "define_material", {**S, "units": U, "name": "STL", "type": "steel", "E": 2.0e8, "poisson": 0.3,
                                      "unit_weight": 77.0, "fy": 355000, "fu": 510000}, limit=200)
    for n, d in (("COL", 0.3), ("COL2", 0.4)):
        show(n, "define_frame_section", {**S, "units": U, "name": n, "shape": "i_section", "material": "STL",
                                         "depth": d, "width": 0.2, "flange_thickness": 0.015,
                                         "web_thickness": 0.01}, limit=200)
    fr = show("columns", "create_frames", {**S, "units": U, "section": "COL", "frames": [
        {"start": [0, 0, 0], "end": [0, 0, L], "name": "C1"}, {"start": [4, 0, 0], "end": [4, 0, L], "name": "C2"}]},
        limit=600)
    pts = [f["points"] for f in fr.get("created", [])] if ok(fr) else []
    names = [f["name"] for f in fr.get("created", [])] if ok(fr) else ["C1", "C2"]
    base, top = [p[0] for p in pts], [p[1] for p in pts]
    show("fixed", "assign_point_properties", {**S, "point_names": base, "restraint": "fixed"}, limit=200)
    show("LAT", "define_load_pattern", {**S, "name": "LAT", "type": "other", "self_weight_multiplier": 0.0}, limit=200)
    show("H", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": top[:1],
                                             "load_pattern": "LAT", "direction": "X", "values": [H]}, limit=200)
    show("mass", "assign_point_properties", {**S, "units": U, "point_names": top, "mass": [1, 1, 1, 0, 0, 0]},
         limit=200)
    show("MODALX", "define_load_case", {**S, "name": "MODALX", "type": "modal_eigen", "max_modes": 4,
                                        "min_modes": 1}, limit=300)
    show("group", "set_group", {**S, "operation": "define", "name": "CUTG"}, limit=200)
    show("group C1", "set_group", {**S, "operation": "add", "name": "CUTG", "frames": names[:1]}, limit=200)
    quad = [[-0.5, -0.5, ZC], [0.5, -0.5, ZC], [0.5, 0.5, ZC], [-0.5, 0.5, ZC]]
    r = show("section cut", "define_section_cut", {**S, "units": U, "name": "CUT1", "group": "CUTG", "quad": quad,
                                                   "result_point": [0, 0, ZC]}, limit=1500)
    rb = r.get("read_back", {}) if ok(r) else {}
    check(f"{sw} section cut defined and read back", ok(r) and rb.get("group") == "CUTG"
          and rb.get("cut_type") == "analysis", payload(r))
    # 8.24 targets (before analysis)
    r = show("target displacement", "design_operations", {**S, "units": U, "kind": "steel_frame",
                                                          "operation": "target_displacements",
                                                          "target_displacements": [{"load_case": "LAT",
                                                                                    "point": top[0],
                                                                                    "displacement": 0.01}]},
             limit=1200)
    td = (r.get("after") or {}).get("target_displacements") if ok(r) else None
    check(f"{sw} target displacement read back", bool(td) and abs(td["items"][0]["displacement"] - 0.01) < 1e-9,
          payload(r))
    r = show("target period", "design_operations", {**S, "kind": "steel_frame", "operation": "target_periods",
                                                    "modal_case": "MODALX",
                                                    "target_periods": [{"mode": 1, "period": 0.5}]}, limit=1200)
    tp = (r.get("after") or {}).get("target_periods") if ok(r) else None
    check(f"{sw} target period read back" + (" (SAP2000: set, no API read-back)" if sw == "SAP2000" else ""),
          (ok(r) and "read_back_note" in r) if sw == "SAP2000" else
          (bool(tp) and tp["items"] and abs(tp["items"][0]["period"] - 0.5) < 1e-9), payload(r))
    r = show("reset overwrites", "design_operations", {**S, "kind": "steel_frame", "operation": "reset_overwrites"},
             expect_error=sw == "SAP2000", limit=400)
    check(f"{sw} reset overwrites ({'refused: SAP2000 confirmation box' if sw == 'SAP2000' else 'ran'})",
          ok(r) != (sw == "SAP2000"), payload(r))
    show("run only LAT", "set_analysis_options", {**S, "run_cases": {"*": False, "LAT": True}},
         limit=400)       # no mass: modal cases cannot start (live_822 / 823, 7 Dec)
    show("run", "run_analysis", {**S}, limit=800)
    r = show("cut forces", "get_results", {**S, "units": U, "result_type": "section_cuts",
                                           "load_cases_or_combos": ["LAT"]}, limit=1500)
    rows = r.get("rows", []) if ok(r) else []
    f = max((abs(float(x.get(k, 0) or 0)) for x in rows for k in ("F1", "F2")), default=None)
    m = max((abs(float(x.get(k, 0) or 0)) for x in rows for k in ("M1", "M2")), default=None)
    check(f"{sw} cut shear = H = {H}", f is not None and abs(f - H) < 1e-3, rows[:2])
    check(f"{sw} cut moment = H (L - z) = {H * (L - ZC)}", m is not None and abs(m - H * (L - ZC)) < 1e-3, rows[:2])
    r = show("base reactions centroid", "get_results", {**S, "units": U, "result_type": "base_reactions_centroid",
                                                        "load_cases_or_combos": ["LAT"]}, limit=1500)
    rows = r.get("rows", []) if ok(r) else []
    check(f"{sw} base reaction FX = H", bool(rows) and abs(abs(float(rows[0]["FX"])) - H) < 1e-3, rows[:1])
    check(f"{sw} FX centroid at x = 0", bool(rows) and abs(float(rows[0].get("XCentroidFX", 99))) < 1e-3, rows[:1])
    # 8.24 design section (needs design results)
    dc = show("default combos", "set_design_settings", {**S, "kind": "steel_frame", "add_default_combinations": True},
              limit=800)
    added = (dc.get("done") or {}).get("default_combinations_added", []) if ok(dc) else []
    if added:          # SAP2000 adds them without selecting them for design (live_823, 7 Dec)
        show("select combos", "set_design_settings", {**S, "kind": "steel_frame",
                                                      "strength_combinations": {c: True for c in added}}, limit=800)
    d = show("design", "run_design", {**S, "kind": "steel_frame",
                                       "program_default_combinations": not added}, limit=1200)
    if ok(d):
        r = show("design section", "design_operations", {**S, "kind": "steel_frame",
                                                         "operation": "set_design_section", "names": names[:1],
                                                         "section": "COL2"}, limit=1200)
        check(f"{sw} design section COL2 read back", ok(r) and (r.get("design_sections") or {}).get(names[0]) ==
              "COL2", payload(r))
        r = show("design section back", "design_operations", {**S, "kind": "steel_frame",
                                                              "operation": "set_design_section",
                                                              "names": names[:1], "last_analysis": True}, limit=1200)
        check(f"{sw} design section back to the analysis section", ok(r), payload(r))
    else:
        print("DESIGN NOT RUN", sw, payload(d), flush=True)
    r = show("delete cut", "define_section_cut", {**S, "name": "CUT1", "operation": "delete", "allow_unlock": True},
             limit=400)
    check(f"{sw} section cut deleted", ok(r) and r.get("deleted"), payload(r))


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
