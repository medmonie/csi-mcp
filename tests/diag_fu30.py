r"""Probe for the 0.30.0 follow-ups. Output tests\results\diag_fu30.txt.

1. SAP2000 AreaObj.SetLoadStrain components 4-8: thick-shell cantilever strips L = 4 m along X (local 1 = X) and along
   Y, width 0.5 m, fixed at the root edge. A curvature k gives tip U3 = k L^2 / 2 = 0.008 on the strip along its
   direction; a transverse shear strain g gives g L = 0.004; a twist gives opposite signs at the two tip corners.
2. ETABS frame added mass: a beam between two columns (ends not restrained), 2 t/m on 6 m = 12 t; assembled mass and
   the mass tables are printed.
3. ETABS link property with U1, U2, U3 stiffness: read back.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="difu30-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, show  # noqa: E402,I001

U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error")


def strains():
    S = {"software": "SAP2000"}
    show("new", "new_model", {**S, "units": U, "file_path": str(OUT / "dfu_strain.sdb"), "discard_open_model": True,
                              "overwrite": True}, limit=100)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.5e7, "poisson": 0.2,
                                  "unit_weight": 0.0, "fc": 30000.0}, limit=100)
    show("SH", "define_area_section", {**S, "units": U, "name": "SH", "kind": "shell_thick", "material": "C",
                                       "thickness": 0.2}, limit=200)
    ax = [{"points": [[i, 0, 0], [i + 1, 0, 0], [i + 1, 0.5, 0], [i, 0.5, 0]]} for i in range(4)]
    ay = [{"points": [[10, j, 0], [10.5, j, 0], [10.5, j + 1, 0], [10, j + 1, 0]]} for j in range(4)]
    rx = show("strip X", "create_areas", {**S, "units": U, "section": "SH", "areas": ax}, limit=300)
    ry = show("strip Y", "create_areas", {**S, "units": U, "section": "SH", "areas": ay}, limit=300)
    sap = bridge.sap_model("SAP2000")
    names = [a["name"] for a in rx["created"] + ry["created"]] if ok(rx) and ok(ry) else []
    pts = sorted({p for a in (rx["created"] + ry["created"]) for p in a["points"]}) if names else []
    xyz = {p: com(lambda p=p: sap.PointObj.GetCoordCartesian(p))[:3] for p in pts}
    root = [p for p, c in xyz.items() if (c[0] < 5 and abs(c[0]) < 1e-6) or (c[0] > 5 and abs(c[1]) < 1e-6)]
    show("roots", "assign_point_properties", {**S, "point_names": root, "restraint": "fixed"}, limit=200)
    tipx = [p for p, c in xyz.items() if c[0] < 5 and abs(c[0] - 4) < 1e-6]
    tipy = [p for p, c in xyz.items() if c[0] > 5 and abs(c[1] - 4) < 1e-6]
    print("INFO tips X", [(p, xyz[p]) for p in tipx], "tips Y", [(p, xyz[p]) for p in tipy], flush=True)
    for comp in range(1, 9):
        pat = f"S{comp}"
        show(pat, "define_load_pattern", {**S, "name": pat, "type": "other", "self_weight_multiplier": 0}, limit=100)
        rets = [com(lambda n=n: sap.AreaObj.SetLoadStrain(n, pat, comp, 0.001, True, "")) for n in names]
        print(f"INFO component {comp} set ret {set(map(str, rets))}", flush=True)
        g = com(lambda: sap.AreaObj.GetLoadStrain(names[0], 0, [], [], [], [], [], 0))
        print(f"INFO component {comp} get {g}", flush=True)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    r = show("run", "run_analysis", {**S}, limit=600)
    print("INFO run log", (r or {}).get("analysis_log") if isinstance(r, dict) else r, flush=True)
    for comp in range(1, 9):
        d = show(f"disp S{comp}", "get_results", {**S, "units": U, "result_type": "joint_displacements",
                                                  "names": tipx + tipy, "load_cases_or_combos": [f"S{comp}"],
                                                  "export": "none"}, limit=100)
        rows = d.get("rows", []) if ok(d) else []
        vals = {str(x["Joint"]): (round(float(x.get("U1") or 0), 6), round(float(x.get("U2") or 0), 6),
                                  round(float(x.get("U3") or 0), 6)) for x in rows}
        print(f"RESULT component {comp}: X-strip tips {[vals.get(p) for p in tipx]}  Y-strip tips "
              f"{[vals.get(p) for p in tipy]}", flush=True)


def etabs():
    S = {"software": "ETABS"}
    show("new", "new_model", {**S, "units": U, "file_path": str(OUT / "dfu_mass.edb"), "discard_open_model": True,
                              "overwrite": True, "kind": "grid_only", "stories": 1, "story_height": 3.0,
                              "spacing_x": 6.0, "spacing_y": 6.0}, limit=100)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.5e7, "poisson": 0.2,
                                  "unit_weight": 0.0, "fc": 30000.0}, limit=100)
    show("R", "define_frame_section", {**S, "units": U, "name": "R", "shape": "rectangle", "material": "C",
                                       "depth": 0.5, "width": 0.3, "modifiers": [1, 1, 1, 1, 1, 1, 1, 1]}, limit=100)
    r = show("frames", "create_frames", {**S, "units": U, "section": "R", "frames": [
        {"start": [0, 0, 0], "end": [0, 0, 3], "name": "C1"}, {"start": [6, 0, 0], "end": [6, 0, 3], "name": "C2"},
        {"start": [0, 0, 3], "end": [6, 0, 3], "name": "B1"}]}, limit=300)
    bases = [c["points"][0] for c in r.get("created", [])[:2]] if ok(r) else []
    show("bases", "assign_point_properties", {**S, "point_names": bases, "restraint": "fixed"}, limit=100)
    r = show("beam mass", "assign_added_mass", {**S, "units": U, "frame_names": ["B1"], "mass_per_length": 2.0},
             limit=300)
    print("INFO beam mass read back", (r or {}).get("read_back") if isinstance(r, dict) else r, flush=True)
    show("mass source", "set_mass_source", {**S, "from_elements": True, "from_masses": True, "from_loads": False},
         limit=200)
    show("D", "define_load_pattern", {**S, "name": "D", "type": "other", "self_weight_multiplier": 0}, limit=100)
    show("cases", "set_analysis_options", {**S, "run_cases": {"*": False, "D": True}}, limit=100)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    show("run", "run_analysis", {**S}, limit=600)
    m = show("assembled mass", "get_results", {**S, "units": U, "result_type": "assembled_joint_mass",
                                               "max_rows": 200, "export": "none"}, limit=100)
    rows = m.get("rows", []) if ok(m) else []
    print("RESULT ETABS assembled mass rows", [(x.get("PointElm"), x.get("U1")) for x in rows],
          "sum", sum(float(x.get("U1") or 0) for x in rows), flush=True)
    t = show("tables", "list_available_tables", {**S, "search_term": "mass", "max_results": 50}, limit=100)
    keys = [x.get("key") if isinstance(x, dict) else x for x in (t.get("tables", []) if ok(t) else [])]
    mk = [k for k in keys if k and "mass" in str(k).lower()]
    print("INFO mass tables", mk, flush=True)
    for k in mk[:6]:
        q = show(f"table {k}", "query_database_table", {**S, "table_key": k, "max_rows": 40}, limit=100)
        print(f"RESULT table {k}:", (q.get("rows") if ok(q) else q), flush=True)
    r = show("link U1 U2 U3", "define_link_property", {**S, "units": U, "name": "L3", "type": "linear",
                                                         "stiffness": {"U1": 100.0, "U2": 200.0, "U3": 300.0}},
             limit=600)
    print("RESULT ETABS link read back", (r or {}).get("read_back") if isinstance(r, dict) else r, flush=True)


for sw, fn in (("SAP2000", strains), ("ETABS", etabs)):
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
