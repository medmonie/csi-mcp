r"""Live test for roadmap 8.13 (0.27.0): solver options, delete results, analysis-model elements. Not run yet when
written. Output: tests\results\live_813.txt (ends RESULT=OK).

In each program: a 2 x 2 m plate (corners pinned, q = 10 kN/m2, case Q), SAP2000 auto mesh 2 x 2.
- set_solver_options: analysis_threads and solver changed, every option read back; then put back as it was
- after the run: get_analysis_elements areas -> the area's mesh elements (SAP2000: exactly 4, each with 4 points);
  points -> the four corner point objects own point elements of type 'point'
- delete_results Q (allow_unlock) -> Q NotRun; delete all -> every case NotRun (the model stays locked)
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live813-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def run(sw):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l813_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    show("new model", "new_model", nm, limit=200)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.5e7, "poisson": 0.2,
                                  "unit_weight": 0.0, "fc": 30000.0}, limit=150)

    # solver options
    r0 = show("solver: dry run", "set_solver_options", {**S, "analysis_threads": 2, "dry_run": True}, limit=600)
    before = (r0.get("would") or {}).get("before", {}) if ok(r0) else {}
    threads = 2 if before.get("analysis_threads") != 2 else 3
    solver = "advanced" if before.get("solver") != "advanced" else "multithreaded"
    r = show("solver: set", "set_solver_options", {**S, "analysis_threads": threads, "solver": solver}, limit=800)
    check(f"solver options read back: threads {threads}, solver {solver}", ok(r) and not r.get("not_kept_as_given")
          and r["read_back"]["analysis_threads"] == threads and r["read_back"]["solver"] == solver, r)
    check("the options not given kept their values", ok(r) and all(
        r["read_back"][k] == before.get(k) for k in ("process", "parallel_runs", "response_file_size_mb",
                                                     "stiffness_case")), r)
    if before:
        r = show("solver: put back", "set_solver_options", {**S, **{k: v for k, v in before.items()
                                                                     if k in ("solver", "analysis_threads")}},
                 limit=600)
        check("solver options put back", ok(r) and r["read_back"] == before, r)

    # plate
    z = 3.0 if sw == "ETABS" else 0.0
    kind = {"SAP2000": "shell_thin", "ETABS": "slab", "SAFE": "slab"}[sw]
    show("slab", "define_area_section", {**S, "units": U, "name": "SL", "kind": kind, "material": "C",
                                         "thickness": 0.2}, limit=100)
    ar = show("area", "create_areas", {**S, "units": U, "section": "SL",
                                       "areas": [{"points": [[0, 0, z], [2, 0, z], [2, 2, z], [0, 2, z]]}]}, limit=300)
    an, pts = (ar["created"][0]["name"], ar["created"][0]["points"]) if ok(ar) else ("?", [])
    show("pinned", "assign_point_properties", {**S, "point_names": pts, "restraint": "pinned"}, limit=150)
    if sw == "SAP2000":
        show("mesh 2 x 2", "set_area_mesh", {**S, "area_names": [an], "method": "auto_mesh", "mode": "divisions",
                                             "n1": 2, "n2": 2}, limit=400)
    show("Q", "define_load_pattern", {**S, "name": "Q", "type": "other", "self_weight_multiplier": 0.0}, limit=120)
    show("q", "assign_area_load", {**S, "units": U, "area_names": [an], "load_pattern": "Q", "load_type": "uniform",
                                   "value": 10.0})
    show("only Q runs", "set_analysis_options", {**S, "run_cases": {"*": False, "Q": True}}, limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)

    r = show("area elements", "get_analysis_elements", {**S, "kind": "areas", "object_names": [an]}, limit=1500)
    n = r.get("elements") if ok(r) else None
    if sw == "SAP2000":
        check("SAP2000: 4 mesh elements, 4 points each", n == 4 and all(len(x.get("points", [])) == 4
                                                                         for x in r["rows"]), r)
    else:
        check(f"{sw}: the slab has mesh elements", n is not None and n >= 1, r)
    r = show("point elements", "get_analysis_elements", {**S, "kind": "points", "object_names": pts}, limit=1500)
    owners = {(x["object"], x.get("object_type")) for x in r.get("rows", [])} if ok(r) else set()
    check("each corner point owns a point element of type 'point'", ok(r) and all(
        (p, "point") in owners for p in pts), sorted(owners, key=str))
    r = show("all point elements", "get_analysis_elements", {**S, "kind": "points"}, limit=1500)
    every = {(x["object"], x.get("object_type")) for x in r.get("rows", [])} if ok(r) else set()
    check("the area's inner mesh points are reported with type 'area'", (an, "area") in every, sorted(every, key=str))

    st = bridge.case_status(bridge.sap_model(sw))
    other = [c for c, v in st.items() if v == "Finished" and c != "Q"]
    bad = show("delete Q without allow_unlock", "delete_results", {**S, "cases": ["Q"]}, expect_error=True,
               limit=300)
    check("refused without allow_unlock", not ok(bad))
    r = show("delete Q", "delete_results", {**S, "cases": ["Q"], "allow_unlock": True}, limit=600)
    check("Q results deleted", ok(r) and r["status_after"]["Q"] != "Finished" and "not_kept_as_given" not in r, r)
    st = bridge.case_status(bridge.sap_model(sw))
    check("the other cases kept their results", all(st.get(c) == "Finished" for c in other), (other, st))
    r = show("delete all", "delete_results", {**S, "allow_unlock": True}, limit=800)
    check("all results deleted", ok(r) and all(v != "Finished" for v in r["status_after"].values())
          and "not_kept_as_given" not in r, r)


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
sys.exit(finish())
