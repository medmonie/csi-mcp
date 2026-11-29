r"""Live test of the 0.27.0 follow-ups. Not run yet when written. Output: tests\results\live_followups.txt (ends
RESULT=OK).

1. ETABS one-joint (grounded) link: create_links refuses it with the measured reason (AddByPoint and AddByCoord both
   return 1 in ETABS 23.2 - first run of this test, 29 Nov).
2. ETABS / SAFE edge constraint copied by divide_areas: an area with its edge constraint turned off is divided 2 x 2;
   every piece reads back off.
3. Lateral bracing in a steel design (SAP2000, ETABS): simply supported W-shape beam 8 m, w = 20 kN/m (C1 = 1.0 W),
   AISC 360-16 (as a designer would choose): the D/C with a brace at mid-span is lower than without (lateral-torsional
   buckling with Lb = L / 2 instead of L).
4. Probe (information only): ETABS / SAFE tables whose name mentions uniform loads to frames, with their fields.
   First run (29 Nov): none - only 'Uniform Load Sets' (shell load sets); ETABS / SAFE have no uniform-to-frame load.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="livefu-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def model(sw, tag):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"lfu_{tag}_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=8.0, spacing_y=8.0)
    show(f"new model {tag}", "new_model", nm, limit=200)
    return S


def grounded_link(sw):
    S = model(sw, "link")
    p = show("point", "create_points", {**S, "units": U, "points": [{"xyz": [0, 0, 3], "name": "G1"}]}, limit=200)
    pt = p["point_names"][0] if ok(p) else "G1"
    show("link property", "define_link_property", {**S, "units": U, "name": "LKG", "type": "linear",
                                                   "stiffness": {"U1": 1000.0}}, limit=300)
    r = show("grounded link", "create_links", {**S, "property": "LKG", "links": [{"point1": pt, "name": "LG1"}]},
             expect_error=True, limit=600)
    check(f"{sw}: one-joint link refused with the measured reason (AddByPoint and AddByCoord return 1)",
          isinstance(r, Exception) and "grounded" in str(r), r)


def edge_copy(sw):
    S = model(sw, "edge")
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.5e7, "poisson": 0.2,
                                  "unit_weight": 0.0, "fc": 30000.0}, limit=150)
    show("slab", "define_area_section", {**S, "units": U, "name": "SL", "kind": "slab", "material": "C",
                                         "thickness": 0.2}, limit=100)
    z = 3.0 if sw == "ETABS" else 0.0
    ar = show("area", "create_areas", {**S, "units": U, "section": "SL",
                                       "areas": [{"points": [[0, 0, z], [4, 0, z], [4, 4, z], [0, 4, z]]}]}, limit=300)
    an = ar["created"][0]["name"] if ok(ar) else "?"
    show("edge off", "assign_area_edge_constraint", {**S, "area_names": [an], "constrained": False}, limit=300)
    r = show("divide", "divide_areas", {**S, "areas": [an], "n1": 2, "n2": 2,
                                        "allow_unverified_uniform_to_frame": True}, limit=1500)
    pieces = [x for v in (r.get("new_areas") or {}).values() for x in v] if ok(r) else []
    vals = {}
    for pc in pieces:
        g = show(f"edge {pc}", "call_api_read", {**S, "path": "AreaObj", "method": "GetEdgeConstraint", "args": [pc]},
                 limit=300)
        vals[pc] = list((g.get("outputs") or {}).values())[0] if ok(g) and g.get("outputs") else None
    check(f"{sw}: 4 pieces, edge constraint off on each", len(pieces) == 4 and all(v is False for v in vals.values()),
          (r if not pieces else vals))


def bracing_design(sw):
    S = model(sw, "brace")
    z = 3.0 if sw == "ETABS" else 0.0
    show("W", "define_frame_section", {**S, "units": U, "name": "W", "shape": "i_section", "material": "A992Fy50",
                                       "depth": 0.4, "width": 0.18, "flange_thickness": 0.012, "web_thickness": 0.008},
         limit=300)
    fr = show("beam", "create_frames", {**S, "units": U, "section": "W",
                                        "frames": [{"start": [0, 0, z], "end": [8, 0, z], "name": "B1"}]}, limit=300)
    b, (a, e) = (fr["created"][0]["name"], fr["created"][0]["points"]) if ok(fr) else ("B1", ("", ""))
    show("supports", "assign_point_properties", {**S, "point_names": [a, e], "restraint": "pinned"}, limit=150)
    show("W pattern", "define_load_pattern", {**S, "name": "WL", "type": "other", "self_weight_multiplier": 0.0},
         limit=150)
    show("w", "assign_point_or_frame_load", {**S, "units": U, "target_type": "frame", "object_names": [b],
                                             "load_pattern": "WL", "direction": "Gravity", "values": [20.0]}, limit=300)
    show("C1", "define_combination", {**S, "name": "C1", "type": "linear_add", "items": [{"name": "WL"}]}, limit=300)
    r = show("design settings", "set_design_settings", {**S, "kind": "steel_frame", "code": "AISC 360-16",
                                                        "strength_combinations": {"C1": True}}, limit=1200)
    check(f"{sw}: AISC 360-16 and C1 set", ok(r), r)

    show("only C1's case runs", "set_analysis_options", {**S, "run_cases": {"*": False, "WL": True}}, limit=300)

    def ratio(tag):
        show(f"save {tag}", "open_or_save_model", {**S, "action": "save"}, limit=150)
        show(f"run {tag}", "run_analysis", {**S}, limit=1500)
        show(f"design {tag}", "run_design", {**S, "kind": "steel_frame"}, limit=1500)
        res = show(f"results {tag}", "get_design_results", {**S, "kind": "steel_frame", "names": [b]}, limit=1500)
        rows = res.get("steel", []) if ok(res) else []
        return max((x["Ratio"] for x in rows), default=None)

    r0 = ratio("unbraced")
    r = show("brace at mid-span", "assign_lateral_bracing", {**S, "frame_names": [b], "operation": "add",
                                                             "allow_unlock": True,
                                                             "bracing": [{"kind": "point", "location": "all",
                                                                          "start": 0.5}], "relative": True}, limit=800)
    check(f"{sw}: mid-span brace read back", ok(r) and not r.get("not_kept_as_given"), r)
    r1 = ratio("braced")
    print(f"INFO {sw}: D/C unbraced {r0}, braced at mid-span {r1}", flush=True)
    check(f"{sw}: D/C lower with the mid-span brace", r0 is not None and r1 is not None and r1 < r0, (r0, r1))


def probe_tables(sw):
    S = {"software": sw}
    r = show("tables", "call_api_read", {**S, "path": "DatabaseTables", "method": "GetAllTables", "max_items": 5000},
             limit=200)
    outs = list((r.get("outputs") or {}).values()) if ok(r) else []
    names = next((v for v in outs if isinstance(v, list) and v and isinstance(v[0], str)), [])
    hits = [t for t in names if "uniform" in t.lower() and ("frame" in t.lower() or "load set" in t.lower())]
    print(f"INFO {sw} uniform-to-frame tables: {hits}", flush=True)
    for t in hits[:5]:
        f = show(f"fields {t}", "call_api_read", {**S, "path": "DatabaseTables", "method": "GetAllFieldsInTable",
                                                   "args": [t]}, limit=1500)
        print(f"INFO {sw} fields of '{t}': {f.get('outputs') if ok(f) else f}", flush=True)


def run(sw):
    if sw == "ETABS":
        grounded_link(sw)
    if sw != "SAP2000":
        edge_copy(sw)
    if sw != "SAFE":
        bracing_design(sw)
    if sw != "SAP2000":
        probe_tables(sw)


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
