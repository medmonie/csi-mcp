r"""Live test for cracked slab analysis (0.31.0, ETABS and SAFE). Output: tests\results\live_crack.txt (ends RESULT=OK).

SAFE, on a copy of CSI's own Example 16 (S16.FDB, cracked slab: b 0.3 m, h 0.65 m, span 8 m, w 17.1 kN/m):
- the example's own cases: mid-span deflection CRACKED 13.55 mm (short term) and CRACKED_CS 24.51 mm (creep 2.5,
  shrinkage 0.00025) as CSI publishes them (independent: 14.4 / 23.9 mm, Ghali-Favre-Elbadry Ex. 8.4);
- set_cracking_analysis_options with the example's own options (read back unchanged), then define_cracked_load_case
  MCP_ST / MCP_LT with the example's loads: after the run they give the same 13.55 / 24.51 mm;
- cracked stiffness factors below 1 in 'Shell Element Cracked Section Modifiers' for MCP_ST;
- SAFE keeps no imported "not considered" (measured): refused with that reason.
KNOWN: SAFE 23.3 gives 13.30 / 24.08 mm for the example's own cases (PDF 13.55 / 24.51, -1.8 %).
ETABS, the same slab drawn as a floor (8 x 0.3 m, 0.65 m, pinned ends, 57 kN/m2 = 17.1 kN/m), the example's bars
(Quick: bottom As 1080 mm2, top 270 mm2 over 0.3 m):
- before the floor is set considered the cracked case equals the linear one (ETABS considers no floor by default);
  then the short-term deflection within 15 % of the hand value 14.4 mm, between the uncracked (4.09 mm) and the fully
  cracked hand value (5/48 x psi2 x L^2 = 16.7 mm), and the long-term case larger than the short-term one.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="livecrack-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

EX = HERE.parent / "CSI Solved Examples" / "Safe" / "Models" / "Analysis Examples" / "S16.FDB"
args = [a.upper() for a in sys.argv[1:] if not a.startswith("--")]
targets = args or ["SAFE", "ETABS"]
U = "kN_m_C"
UNCRACKED = 5 * 17.1 * 8 ** 4 / (384 * 30e6 * 7.436e-3) * 1000     # mm
FULLY_CRACKED = 5 / 48 * 2506e-6 * 64 * 1000                        # mm


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def run(sw):
    """run_analysis; SAFE 23.3's RunAnalysis can answer non-zero on CSI's S16 although every case finishes (seen
    29 Nov): judged by the case status, the return is printed."""
    import server
    try:
        r = server.executor.run(server.dispatch, "run_analysis", {"software": sw})
    except Exception as exc:  # noqa: BLE001
        r = getattr(exc, "payload", None) or {"_error": f"{type(exc).__name__}: {exc}"}
    print(f"INFO run {sw}: counts {r.get('case_status_counts')}, problems {r.get('problem_cases')}, "
          f"run_error {r.get('run_error')}, log {r.get('analysis_log', {}).get('warnings')}", flush=True)
    check(f"{sw}: every case set to run finished", isinstance(r, dict) and not r.get("_error")
          and not r.get("problem_cases") and bool(r.get("case_status_counts")), r)


def max_uz(sw, case):
    r = show(f"deflection {case}", "get_results", {"software": sw, "result_type": "joint_displacements",
                                                    "units": "kN_mm_C", "load_cases_or_combos": [case],
                                                    "max_rows": 2000, "export": "none"}, limit=300)
    vals = [abs(float(x["U3"])) for x in r.get("rows", []) if x.get("U3") is not None] if ok(r) else []
    v = max(vals) if vals else None
    print(f"INFO max |U3| {case}: {v} mm ({len(vals)} rows)", flush=True)
    return v


def near(a, b, rel):
    return a is not None and abs(a - b) <= rel * abs(b)


def safe():
    S = {"software": "SAFE"}
    E = {**S, "allow_unlock": True}      # edits after a run delete the results (the program's rule)
    dst = OUT / "S16.FDB"
    shutil.copy2(EX, dst)
    show("open copy of S16", "open_or_save_model", {**S, "action": "open", "file_path": str(dst)}, limit=200)
    run("SAFE")
    st, lt = max_uz("SAFE", "CRACKED"), max_uz("SAFE", "CRACKED_CS")
    # KNOWN (measured 29 Nov): SAFE 23.3 gives 13.30 / 24.08 mm for the example's own cases, 1.8 % below the PDF's
    # 13.55 / 24.51 (independent 14.4 / 23.9): the program version, not the MCP
    check("S16 CRACKED within 2.5 % of CSI's 13.55 mm (SAFE 23.3: 13.30, KNOWN)", near(st, 13.55, 0.025), st)
    check("S16 CRACKED_CS within 2.5 % of CSI's 24.51 mm (SAFE 23.3: 24.08, KNOWN)", near(lt, 24.51, 0.025), lt)

    d = show("options (dry run)", "set_cracking_analysis_options", {
        **S, "units": U, "reinforcement_source": "quick", "top_bar_size": "18", "top_spacing": 0.28,
        "bottom_bar_size": "18", "bottom_spacing": 0.0705, "minimum_tension_ratio": 0.0018,
        "minimum_compression_ratio": 0.0, "dry_run": True}, limit=600)
    before = d.get("would", {}).get("before", {}) if ok(d) else {}
    check("the example's options read: Quick, 18 @ 0.28 top, 18 @ 0.0705 bottom", before.get("reinforcement_source")
          == "quick" and str(before.get("top_bar_size")) == "18" and near(before.get("top_spacing"), 0.28, 1e-6)
          and near(before.get("bottom_spacing"), 0.0705, 1e-6), before)
    keys = ("reinforcement_source", "top_bar_size", "top_spacing", "bottom_bar_size", "bottom_spacing",
            "minimum_tension_ratio", "minimum_compression_ratio")
    r = show("options (the example's own values)", "set_cracking_analysis_options",
             {**E, "units": U, **{k: (str(before[k]) if k.endswith("bar_size") else before[k]) for k in keys}},
             limit=800)
    check("options written and read back unchanged", ok(r) and "not_kept_as_given" not in r
          and all(str(r["read_back"].get(k)) == str(before.get(k)) for k in keys), r)

    q = show("CRACKED rows", "query_database_table", {**S, "table_key": "Load Case Definitions - Nonlinear Static",
                                                      "max_rows": 50}, limit=300)
    rows = q.get("records", []) if ok(q) else []
    loads = {}
    for row in rows:
        if row.get("Name") in ("CRACKED", "CRACKED_CS") and row.get("LoadName"):
            loads.setdefault(row["Name"], []).append({"pattern": row["LoadName"], "factor": float(row["LoadSF"])})
    print("INFO example loads", loads, flush=True)
    check("the example's cracked cases list their loads", bool(loads.get("CRACKED")), loads)
    r = show("MCP_ST", "define_cracked_load_case", {**E, "name": "MCP_ST", "loads": loads.get("CRACKED", []),
                                                    "term": "short_term"}, limit=800)
    check("MCP_ST defined and read back (short term)", ok(r) and "not_kept_as_given" not in r
          and r["read_back"]["term"] == "short_term", r)
    r = show("MCP_LT", "define_cracked_load_case", {**E, "name": "MCP_LT", "loads": loads.get("CRACKED_CS", []),
                                                    "term": "long_term", "creep_coefficient": 2.5,
                                                    "shrinkage_strain": 0.00025}, limit=800)
    check("MCP_LT defined and read back (creep 2.5, shrinkage 0.00025)", ok(r) and "not_kept_as_given" not in r
          and r["read_back"]["creep_coefficient"] == 2.5 and r["read_back"]["shrinkage_strain"] == 0.00025, r)
    bad = show("MCP_ST again without replace", "define_cracked_load_case",
               {**E, "name": "MCP_ST", "loads": loads.get("CRACKED", []), "term": "short_term"}, expect_error=True)
    check("an existing case is refused without replace", not ok(bad))
    run("SAFE")
    a, b = max_uz("SAFE", "MCP_ST"), max_uz("SAFE", "MCP_LT")
    a0, b0 = max_uz("SAFE", "CRACKED"), max_uz("SAFE", "CRACKED_CS")
    # first run (29 Nov): MCP_ST 13.44 / MCP_LT 24.34 against the example's cases 13.30 / 24.08 - the new cases keep
    # the program's default iteration controls, the example's cases their own
    check("MCP_ST within 2 % of the example's own CRACKED (same run)", a0 is not None and near(a, a0, 0.02), (a, a0))
    check("MCP_LT within 2 % of the example's own CRACKED_CS (same run)", b0 is not None and near(b, b0, 0.02),
          (b, b0))
    check("MCP_ST within 2.5 % of CSI's 13.55 mm", near(a, 13.55, 0.025), a)
    check("MCP_LT within 2.5 % of CSI's 24.51 mm", near(b, 24.51, 0.025), b)
    q = show("MCP_ST row", "query_database_table", {**S, "table_key": "Load Case Definitions - Nonlinear Static",
                                                    "max_rows": 50}, limit=200)
    for row in (q.get("records", []) if ok(q) else []):
        if row.get("Name") in ("CRACKED", "MCP_ST"):
            print("INFO case row", {k: row.get(k) for k in ("Name", "InitialCond", "MaxTotal", "MaxNull",
                                                             "MaxCSIters", "MaxNRIters", "IterTol", "MassSource")},
                  flush=True)
    m = show("cracked modifiers", "query_database_table", {**S, "table_key": "Shell Element Cracked Section "
                                                           "Modifiers", "max_rows": 500}, limit=300)
    sf = [float(x["Sf11"]) for x in (m.get("records", []) if ok(m) else []) if x.get("OutputCase") == "MCP_ST"]
    print("INFO MCP_ST Sf11 min / max", (min(sf), max(sf)) if sf else None, flush=True)
    check("MCP_ST cracked stiffness factors: some below 1", bool(sf) and min(sf) < 0.9, sf[:10])

    areas = list(com(lambda: bridge.sap_model("SAFE").AreaObj.GetNameList(0, []))[1])
    bad = show("not considered (SAFE)", "set_cracking_analysis_options",
               {**E, "units": U, **{k: (str(before[k]) if k.endswith("bar_size") else before[k]) for k in keys},
                "not_considered": {"areas": areas}}, expect_error=True, limit=400)
    check("SAFE: not_considered refused with the measured reason", not ok(bad) and "SAFE 23.3" in str(bad), bad)


def etabs():
    S = {"software": "ETABS"}
    show("new model", "new_model", {**S, "units": U, "file_path": str(OUT / "crack_etabs.edb"),
                                    "discard_open_model": True, "overwrite": True, "kind": "grid_only", "stories": 1,
                                    "story_height": 3.0, "spacing_x": 8.0, "spacing_y": 8.0}, limit=200)
    show("C30", "define_material", {**S, "units": U, "name": "C30", "type": "concrete", "E": 3.0e7, "poisson": 0.2,
                                    "unit_weight": 0.0, "fc": 30000.0}, limit=150)
    show("slab 0.65", "define_area_section", {**S, "units": U, "name": "SL65", "kind": "slab", "material": "C30",
                                              "thickness": 0.65}, limit=150)
    ar = show("slab 8 x 0.3", "create_areas", {**S, "units": U, "section": "SL65",
                                               "areas": [{"points": [[0, 0, 3], [8, 0, 3], [8, 0.3, 3],
                                                                     [0, 0.3, 3]]}]}, limit=300)
    an, pts = (ar["created"][0]["name"], ar["created"][0]["points"]) if ok(ar) else ("?", [])
    show("pinned ends", "assign_point_properties", {**S, "point_names": pts, "restraint": "pinned"}, limit=150)
    show("W", "define_load_pattern", {**S, "name": "W", "type": "other", "self_weight_multiplier": 0.0}, limit=120)
    show("57 kN/m2", "assign_area_load", {**S, "units": U, "area_names": [an], "load_pattern": "W",
                                          "load_type": "uniform", "value": 57.0}, limit=150)
    q = show("bar sizes", "query_database_table", {**S, "table_key": "Reinforcing Bar Sizes", "max_rows": 50},
             limit=200)
    # the table shows areas rounded (0.0003): the area from the diameter
    bars = {str(x["Name"]): 3.141592653589793 * float(x["Diameter"]) ** 2 / 4
            for x in (q.get("records", []) if ok(q) else []) if x.get("Diameter")}
    name = "18" if "18" in bars else (sorted(bars, key=lambda k: abs(bars[k] - 2.545e-4))[0] if bars else "?")
    area = bars.get(name, 2.545e-4)
    bot, top = area * 0.3 / 1080e-6, area * 0.3 / 270e-6
    print(f"INFO bar {name} area {area} m2: bottom spacing {bot:.4f} m, top {top:.4f} m", flush=True)
    r = show("options", "set_cracking_analysis_options", {
        **S, "units": U, "reinforcement_source": "quick", "top_bar_size": name, "top_spacing": round(top, 4),
        "bottom_bar_size": name, "bottom_spacing": round(bot, 4), "minimum_tension_ratio": 0.0018,
        "minimum_compression_ratio": 0.0}, limit=800)
    check("ETABS cracking options read back", ok(r) and "not_kept_as_given" not in r, r)
    r = show("ST", "define_cracked_load_case", {**S, "name": "CR_ST", "loads": [{"pattern": "W", "factor": 1.0}],
                                                "term": "short_term"}, limit=800)
    check("ETABS short-term case read back", ok(r) and "not_kept_as_given" not in r, r)
    r = show("LT", "define_cracked_load_case", {**S, "name": "CR_LT", "loads": [{"pattern": "W", "factor": 1.0}],
                                                "term": "long_term", "creep_coefficient": 2.5,
                                                "shrinkage_strain": 0.00025}, limit=800)
    check("ETABS long-term case read back", ok(r) and "not_kept_as_given" not in r, r)
    show("only W and the cracked cases run (no mass: no modal case)", "set_analysis_options",
         {**S, "run_cases": {"*": False, "W": True, "CR_ST": True, "CR_LT": True}}, limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    run("ETABS")
    lin, st0 = max_uz("ETABS", "W"), max_uz("ETABS", "CR_ST")
    check("ETABS considers no floor for cracking until set: CR_ST = linear W", lin is not None and near(st0, lin, 1e-6),
          (st0, lin))
    r = show("floor considered", "set_cracking_analysis_options", {
        **S, "units": U, "allow_unlock": True, "reinforcement_source": "quick", "top_bar_size": name,
        "top_spacing": round(top, 4), "bottom_bar_size": name, "bottom_spacing": round(bot, 4),
        "minimum_tension_ratio": 0.0018, "minimum_compression_ratio": 0.0, "considered": {"areas": [an]}}, limit=800)
    check("ETABS floor set considered (read back)", ok(r) and r["floor_cracking_read_back"] == {"areas": {an: True}}
          and "not_kept_as_given" not in r, r)
    run("ETABS")
    st, lt = max_uz("ETABS", "CR_ST"), max_uz("ETABS", "CR_LT")
    check("ETABS cracked short term within 15 % of the hand value 14.4 mm (probe: 12.89)", near(st, 14.4, 0.15), st)
    check(f"ETABS linear W about the uncracked hand value (gross I: {UNCRACKED * 7.436e-3 / 6.866e-3:.2f} mm, "
          "within 15 %)", near(lin, UNCRACKED * 7.436e-3 / 6.866e-3, 0.15), lin)
    check(f"ETABS cracked short term between uncracked {UNCRACKED:.2f} and fully cracked {FULLY_CRACKED:.1f} mm",
          st is not None and UNCRACKED < st < FULLY_CRACKED * 1.05, st)
    check("ETABS long term larger than short term", st is not None and lt is not None and lt > st, (st, lt))


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        safe() if sw == "SAFE" else etabs()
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
