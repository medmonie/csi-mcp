r"""Probe 2 for cracked slab analysis: floor cracking assignment tables (import forms, read back through the display
and the editing table) and their effect on a cracked case, in SAFE (copy of S16) and ETABS (one-way slab).
Output tests\results\diag_crack2.txt."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="diagcrack2-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, show  # noqa: E402,I001
import db_edit  # noqa: E402

EX = HERE.parent / "CSI Solved Examples" / "Safe" / "Models" / "Analysis Examples" / "S16.FDB"
U = "kN_m_C"
KEY = "Area Assignments - Floor Cracking"


def raw(label, fn):
    try:
        r = com(fn)
        print(f"RAW {label}: {r}", flush=True)
        return r
    except Exception as exc:  # noqa: BLE001
        print(f"RAW {label}: EXC {type(exc).__name__} {exc}", flush=True)
        return None


def both(sw, sap, label):
    raw(f"{label} display", lambda: bridge.read_table(sap, sw, KEY))
    raw(f"{label} edit", lambda: db_edit.read_table(sap, KEY))
    raw(f"{label} frame display", lambda: bridge.read_table(sap, sw, "Frame Assignments - Floor Cracking"))


def uz(sw, case):
    r = show(f"U3 {case}", "get_results", {"software": sw, "result_type": "joint_displacements", "units": "kN_mm_C",
                                           "load_cases_or_combos": [case], "max_rows": 2000, "export": "none"},
             limit=100)
    v = max((abs(float(x["U3"])) for x in r.get("rows", [])), default=None) if isinstance(r, dict) else None
    print(f"RESULT {sw} {case} max |U3| = {v}", flush=True)


def tryimport(sw, sap, label, rows):
    raw(f"import {label}", lambda: db_edit.edit_table(sap, KEY, rows, drop=lambda r: True))
    both(sw, sap, f"after {label}")


def safe():
    sw = "SAFE"
    dst = OUT / "S16.FDB"
    shutil.copy2(EX, dst)
    show("open", "open_or_save_model", {"software": sw, "action": "open", "file_path": str(dst)}, limit=100)
    sap = bridge.sap_model(sw)
    raw("areas", lambda: sap.AreaObj.GetNameList(0, []))
    raw("frames", lambda: sap.FrameObj.GetNameList(0, []))
    both(sw, sap, "start")
    show("run", "run_analysis", {"software": sw}, limit=100)
    uz(sw, "CRACKED")
    uz(sw, "DEAD")
    raw("unlock", lambda: sap.SetModelIsLocked(False))
    tryimport(sw, sap, "No", [{"UniqueName": "1", "Consider": "No"}])
    show("run", "run_analysis", {"software": sw}, limit=100)
    uz(sw, "CRACKED")


def etabs():
    sw = "ETABS"
    S = {"software": sw}
    show("new", "new_model", {**S, "units": U, "file_path": str(OUT / "c2.edb"), "discard_open_model": True,
                              "overwrite": True, "kind": "grid_only", "stories": 1, "story_height": 3.0,
                              "spacing_x": 8.0, "spacing_y": 8.0}, limit=100)
    show("C30", "define_material", {**S, "units": U, "name": "C30", "type": "concrete", "E": 3.0e7, "poisson": 0.2,
                                    "unit_weight": 0.0, "fc": 30000.0}, limit=100)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL65", "kind": "slab", "material": "C30",
                                       "thickness": 0.65}, limit=100)
    ar = show("area", "create_areas", {**S, "units": U, "section": "SL65", "areas": [
        {"points": [[0, 0, 3], [8, 0, 3], [8, 0.3, 3], [0, 0.3, 3]]}]}, limit=200)
    an, pts = ar["created"][0]["name"], ar["created"][0]["points"]
    show("pins", "assign_point_properties", {**S, "point_names": pts, "restraint": "pinned"}, limit=100)
    show("W", "define_load_pattern", {**S, "name": "W", "type": "other", "self_weight_multiplier": 0.0}, limit=100)
    show("q", "assign_area_load", {**S, "units": U, "area_names": [an], "load_pattern": "W", "load_type": "uniform",
                                   "value": 57.0}, limit=100)
    show("options", "set_cracking_analysis_options", {**S, "units": U, "reinforcement_source": "quick",
                                                      "top_bar_size": "18", "top_spacing": 0.2827,
                                                      "bottom_bar_size": "18", "bottom_spacing": 0.0707,
                                                      "minimum_tension_ratio": 0.0018,
                                                      "minimum_compression_ratio": 0.0}, limit=200)
    show("ST", "define_cracked_load_case", {**S, "name": "CR_ST", "loads": [{"pattern": "W", "factor": 1.0}],
                                            "term": "short_term"}, limit=200)
    sap = bridge.sap_model(sw)
    raw("area label", lambda: sap.AreaObj.GetLabelFromName(an, "", ""))
    both(sw, sap, "start")
    raw("slab prop", lambda: sap.PropArea.GetSlab("SL65", 0, 0, "", 0, 0, "", ""))
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    show("run", "run_analysis", S, limit=100)
    uz(sw, "W")
    uz(sw, "CR_ST")
    q = show("modifiers", "query_database_table", {**S, "table_key": "Shell Element Cracked Section Modifiers",
                                                   "max_rows": 10}, limit=600)
    print("RESULT modifiers", q.get("records") if isinstance(q, dict) else q, flush=True)
    raw("unlock", lambda: sap.SetModelIsLocked(False))
    lab = com(lambda: sap.AreaObj.GetLabelFromName(an, "", ""))
    tryimport(sw, sap, "Yes", [{"UniqueName": an, "Consider": "Yes"}])
    tryimport(sw, sap, "Yes with story", [{"Story": lab[1], "Label": lab[0], "UniqueName": an, "Consider": "Yes"}])
    show("run", "run_analysis", S, limit=100)
    uz(sw, "CR_ST")


for sw, fn in (("ETABS", etabs), ("SAFE", safe)):
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible=True)
        fn()
    except Exception as exc:  # noqa: BLE001
        import traceback
        print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc()[-1500:], flush=True)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
print("DONE", flush=True)
sys.exit(0)
