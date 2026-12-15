r"""Coverage plan phase 1 live (0.36.0): templates, project info, definitions housekeeping, combinations,
quick materials, design details, output options, analysis model, imperfections. NEW instances; models in
tests\results\cov1.

    run_live_cov1.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_cov1.txt

Imperfection hand check (ETABS, SAP2000): cantilever column 4 m, fixed base. The first mode scaled to 20 mm at the
top (in X; the mode with the largest X mass ratio), then a vertical load P = 100 kN at the top in a linear static case: the base moment is
P x 0.02 = 2.0 kN m (the notional-load equivalent H = P x 0.02 / 4 = 0.5 kN at the top gives the same).
SAFE: four 3 m x 3 m slabs pinned at the outer corners, 5 kN/m2; the case's displacements x 10 move the middle
joint by 10 x its deflection.
"""
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "cov1"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def txt(r):
    return str(getattr(r, "payload", r))


def new(sw, tag, **kw):
    return show(f"new model {tag}", "new_model", {"software": sw, "units": U,
                                                   "file_path": str(OUT / f"c1_{tag}_{sw}{EXT[sw]}"),
                                                   "discard_open_model": True, "overwrite": True, **kw}, limit=400)


def run_only(S, cases):
    show("cases to run", "set_analysis_options", {**S, "run_cases": {"*": False, **{c: True for c in cases}}},
         limit=200)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    return show("run", "run_analysis", {**S}, limit=600)


def names(sap, coll):
    return com(lambda: [str(x) for x in getattr(sap, coll).GetNameList()[1]])


def templates(sw):
    S = {"software": sw}
    if sw == "SAP2000":
        for tag, kw, key, want in (
                ("f2d", {"kind": "frame_2d", "stories": 2, "bays_x": 2, "spacing_x": 5.0}, "FrameObj", 10),
                ("f2dcb", {"kind": "frame_2d", "template": "concentric_braced", "stories": 1, "bays_x": 1},
                 "FrameObj", None),
                ("f3d", {"kind": "frame_3d", "template": "beam_slab", "stories": 1, "bays_x": 2, "bays_y": 2,
                         "divisions": [2, 2]}, "AreaObj", 4),
                ("beam", {"kind": "beam", "bays_x": 3, "spacing_x": 4.0}, "FrameObj", 3),
                ("wall", {"kind": "wall", "divisions": [4, 4], "size": [1.0, 1.0]}, "AreaObj", 16),
                ("solid", {"kind": "solid_block", "divisions": [2, 2, 2], "size": [2.0, 2.0, 2.0]}, "SolidObj", 8)):
            r = new(sw, tag, **kw)
            n = (r.get("objects") or {}).get(key) if ok(r) else None
            check(f"{sw}: template {tag} -> {key} {n}", n is not None and ((want is None and n > 0) or n == want), r)
        return
    r = new(sw, "deck", kind="steel_deck", stories=2, story_height=3.5, grid_lines_x=3, grid_lines_y=3)
    n = (r.get("objects") or {}).get("FrameObj") if ok(r) else None
    check(f"{sw}: steel deck template frames {n}", bool(n), r)
    r = show("rebar preferences", "get_design_details", {**S, "units": U, "what": "rebar_preferences"}, limit=2500)
    if sw == "ETABS":
        check(f"{sw}: rebar preferences (beams 24, columns 12, piers 24, spandrels 15 items)",
              ok(r) and len(r["beams"]) == 24 and len(r["columns"]) == 12 and len(r["piers"]) == 24
              and len(r["spandrels"]) == 15, r)
    else:
        check(f"{sw}: rebar preferences", ok(r) and len(r["beams"]) == 24 and len(r["columns"]) == 12, r)
    if sw == "ETABS":
        r = show("seismic framing", "get_design_details", {**S, "what": "seismic_framing"}, limit=800)
        check(f"{sw}: seismic framing type per frame", ok(r) and r.get("count", 0) > 0, r)


def housekeeping(sw, S, used_section, used_material, frames):
    r = show("project info", "set_project_info", {**S, "units": U, "items": {"Engineer": "MCP test",
                                                                             "Not An Item": "x"},
                                                  "merge_tolerance": 0.002,
                                                  **({"user_comment": "phase 1 test"} if sw == "SAP2000" else {})},
             limit=900)
    rb = r.get("read_back", {}) if ok(r) else {}
    check(f"{sw}: project info kept", rb.get("project_info", {}).get("Engineer") == "MCP test"
          and abs((rb.get("merge_tolerance") or 0) - 0.002) < 1e-9, r)
    if sw == "SAP2000":     # SAP2000 keeps its own items too (measured)
        check(f"{sw}: own project item kept", rb.get("project_info", {}).get("Not An Item") == "x", rb)
    else:
        check(f"{sw}: item the program does not keep is reported", ok(r) and "Not An Item" in r.get("not_kept", []),
              r)
    if sw == "SAP2000":
        check(f"{sw}: user comment", "phase 1 test" in (rb.get("user_comment") or ""), rb)
    show("project info read", "get_project_info", {**S}, limit=600)
    show("merge tol back", "set_project_info", {**S, "units": U, "merge_tolerance": 0.001}, limit=200)
    # sections
    show("XS", "define_frame_section", {**S, "units": U, "name": "XS", "shape": "rectangle", "material": used_material,
                                        "depth": 0.3, "width": 0.3}, limit=100)
    r = show("rename XS", "manage_definitions", {**S, "kind": "frame_section", "operation": "rename", "name": "XS",
                                                 "new_name": "XS2"}, limit=400)
    check(f"{sw}: section renamed", ok(r) and r.get("renamed") == {"XS": "XS2"}, r)
    kind = "frame_section" if frames else "area_section"
    r = show("delete used section", "manage_definitions", {**S, "kind": kind, "operation": "delete",
                                                           "names": [used_section]}, expect_error=True, limit=600)
    check(f"{sw}: used section refused", not ok(r) and used_section in txt(r), r)
    r = show("delete XS2 dry", "manage_definitions", {**S, "kind": "frame_section", "operation": "delete",
                                                      "names": ["XS2"], "dry_run": True}, limit=400)
    check(f"{sw}: dry run delete", ok(r) and r.get("dry_run"), r)
    r = show("delete XS2", "manage_definitions", {**S, "kind": "frame_section", "operation": "delete",
                                                  "names": ["XS2"]}, limit=400)
    check(f"{sw}: section deleted", ok(r) and r.get("deleted") == ["XS2"], r)
    # materials
    show("M2", "define_material", {**S, "units": U, "name": "M2", "type": "concrete", "E": 3e7, "poisson": 0.2,
                                   "unit_weight": 24.0, "fc": 40000.0}, limit=60)
    r = show("delete used material", "manage_definitions", {**S, "kind": "material", "operation": "delete",
                                                            "names": [used_material]}, expect_error=True, limit=500)
    check(f"{sw}: used material refused", not ok(r) and used_material in txt(r), r)
    r = show("delete M2", "manage_definitions", {**S, "kind": "material", "operation": "delete", "names": ["M2"]},
             limit=300)
    check(f"{sw}: material deleted", ok(r) and r.get("deleted") == ["M2"], r)
    # load pattern and its case
    show("TMP", "define_load_pattern", {**S, "name": "TMP", "type": "other", "replace": True}, limit=80)
    r = show("rename pattern", "manage_definitions", {**S, "kind": "load_pattern", "operation": "rename",
                                                      "name": "TMP", "new_name": "TMP2"}, limit=300)
    check(f"{sw}: pattern renamed", ok(r) and r.get("renamed") == {"TMP": "TMP2"}, r)
    r = show("delete pattern in use", "manage_definitions", {**S, "kind": "load_pattern", "operation": "delete",
                                                             "names": ["TMP2"]}, expect_error=True, limit=500)
    check(f"{sw}: pattern used by a case refused", not ok(r) and "load case" in txt(r), r)
    cases = [c for c in names(bridge.sap_model(sw), "LoadCases") if c.startswith("TMP")]
    r = show("delete its case", "manage_definitions", {**S, "kind": "load_case", "operation": "delete",
                                                       "names": cases}, limit=300)
    check(f"{sw}: case deleted {cases}", ok(r) and r.get("deleted") == cases, r)
    r = show("delete pattern", "manage_definitions", {**S, "kind": "load_pattern", "operation": "delete",
                                                      "names": ["TMP2"]}, limit=300)
    check(f"{sw}: pattern deleted", ok(r) and r.get("deleted") == ["TMP2"], r)
    # group
    if frames:
        show("group", "set_group", {**S, "operation": "define", "name": "G1", "frames": frames}, limit=200)
    else:
        show("group", "set_group", {**S, "operation": "define", "name": "G1"}, limit=200)
    if sw == "SAP2000":
        r = show("clear group", "manage_definitions", {**S, "kind": "group", "operation": "clear", "name": "G1"},
                 limit=300)
        check(f"{sw}: group cleared", ok(r) and r.get("members_now") == 0, r)
        r = show("rename group", "manage_definitions", {**S, "kind": "group", "operation": "rename", "name": "G1",
                                                        "new_name": "G2"}, limit=300)
        check(f"{sw}: group renamed", ok(r) and r.get("renamed") == {"G1": "G2"}, r)
        g = "G2"
        ms = names(bridge.sap_model(sw), "SourceMass")[0]
        r = show("mass source default", "manage_definitions", {**S, "kind": "mass_source", "operation": "set_default",
                                                               "name": ms}, limit=300)
        check(f"{sw}: mass source default", ok(r) and r.get("default_now") == ms, r)
    else:
        r = show("group rename refused", "manage_definitions", {**S, "kind": "group", "operation": "rename",
                                                                "name": "G1", "new_name": "G2"}, expect_error=True,
                 limit=300)
        check(f"{sw}: group rename refused outside SAP2000", not ok(r), r)
        g = "G1"
    r = show("delete group", "manage_definitions", {**S, "kind": "group", "operation": "delete", "names": [g]},
             limit=400)
    check(f"{sw}: group deleted", ok(r) and r.get("deleted") == [g], r)


def combos(sw, S, case):
    show("C1", "define_combination", {**S, "name": "C1", "type": "linear_add", "items": [
        {"name": case, "factor": 1.4, "kind": "case"}]}, limit=200)
    show("C0", "define_combination", {**S, "name": "C0", "type": "linear_add", "items": [
        {"name": case, "factor": 1.0, "kind": "case"}]}, limit=200)
    r = show("modify C1", "modify_combination", {**S, "name": "C1", "factors": {case: 1.2, "C0": 0.5}}, limit=900)
    items = {it["name"]: it["factor"] for it in r["after"]["items"]} if ok(r) else {}
    check(f"{sw}: combination factors {items}", items.get(case) == 1.2 and items.get("C0") == 0.5, r)
    r = show("delete C0 in use", "manage_definitions", {**S, "kind": "combination", "operation": "delete",
                                                         "names": ["C0"]}, expect_error=True, limit=300)
    check(f"{sw}: combination used by another refused", not ok(r) and "C1" in txt(r), r)
    r = show("remove C0", "modify_combination", {**S, "name": "C1", "remove": ["C0"]}, limit=600)
    check(f"{sw}: item removed", ok(r) and [it["name"] for it in r["after"]["items"]] == [case], r)
    if sw == "SAP2000":
        r = show("type/note/rename", "modify_combination", {**S, "name": "C1", "type": "envelope", "note": "env",
                                                            "new_name": "C1E"}, limit=600)
        check(f"{sw}: type, note, name", ok(r) and r["after"]["type"] == "Envelope" and r["after"]["note"] == "env"
              and r["after"]["name"] == "C1E", r)
        r = show("rename combo", "manage_definitions", {**S, "kind": "combination", "operation": "rename",
                                                        "name": "C1E", "new_name": "C1"}, limit=300)
        check(f"{sw}: combination renamed back", ok(r), r)
    else:
        r = show("type refused", "modify_combination", {**S, "name": "C1", "type": "envelope"}, expect_error=True,
                 limit=300)
        check(f"{sw}: type change refused outside SAP2000", not ok(r), r)
    r = show("delete C0", "manage_definitions", {**S, "kind": "combination", "operation": "delete",
                                                 "names": ["C0"]}, limit=300)
    check(f"{sw}: unused combination deleted", ok(r) and r.get("deleted") == ["C0"], r)


def column(sw):
    """Cantilever column, imperfection by the first mode, P at the top: base moment = P x delta."""
    S = {"software": sw}
    kw = {} if sw == "SAP2000" else {"kind": "grid_only", "stories": 1, "story_height": 4.0}
    new(sw, "col", **kw)
    sap = bridge.sap_model(sw)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=50)
    show("COL", "define_frame_section", {**S, "units": U, "name": "COL", "shape": "rectangle", "material": "C",
                                         "depth": 0.4, "width": 0.4}, limit=60)
    rk = show("column", "create_frames", {**S, "units": U, "section": "COL",
                                          "frames": [{"start": [0, 0, 0], "end": [0, 0, 4.0], "name": "K"}]},
              limit=300)
    kname, (kb, kt) = (rk["created"][0]["name"], rk["created"][0]["points"]) if ok(rk) else ("K", ("", ""))
    show("base", "assign_point_properties", {**S, "point_names": [kb], "restraint": "fixed"}, limit=100)
    show("PV", "define_load_pattern", {**S, "name": "PV", "type": "other", "replace": True}, limit=80)
    show("P", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [kt],
                                             "load_pattern": "PV", "values": [0, 0, -100, 0, 0, 0]}, limit=100)
    housekeeping(sw, S, "COL", "C", [kname])
    combos(sw, S, "PV")
    modal = next(c for c in names(sap, "LoadCases") if c.upper() == "MODAL")
    r = show("analysis model", "create_analysis_model", {**S}, limit=300)
    check(f"{sw}: analysis model built", ok(r) and r.get("created"), r)
    run_only(S, [modal, "PV"])
    before = com(sap.Results.Setup.GetOptionModeShape)
    r = show("mode 2 only", "get_results", {**S, "units": U, "result_type": "mode_shapes",
                                            "load_cases_or_combos": [modal], "modes": [2, 2], "max_rows": 20},
             limit=900)
    rows = r.get("rows", []) if ok(r) else []
    steps = {round(float(x.get("StepNum", 0))) for x in rows}
    check(f"{sw}: mode shapes of mode 2 only {steps}", steps == {2}, r)
    after = com(sap.Results.Setup.GetOptionModeShape)
    check(f"{sw}: mode option put back", list(after[:3]) == list(before[:3]), (before, after))
    if sw == "SAP2000":
        b2 = com(sap.Results.Setup.GetOptionPSD)
        r = show("psd option", "get_results", {**S, "units": U, "result_type": "joint_displacements",
                                               "load_cases_or_combos": ["PV"], "psd_output": "sqrt_psd",
                                               "steady_state_output": "at_frequencies", "max_rows": 5}, limit=500)
        a2 = com(sap.Results.Setup.GetOptionPSD)
        check(f"{sw}: PSD / steady-state options accepted and put back", ok(r) and a2[0] == b2[0], (b2, a2))
    else:
        r = show("psd refused", "get_results", {**S, "result_type": "joint_displacements", "psd_output": "rms"},
                 expect_error=True, limit=200)
        check(f"{sw}: PSD option refused outside SAP2000", not ok(r), r)
    mm = show("modal mass", "get_results", {**S, "result_type": "modal_mass_ratios", "load_cases_or_combos": [modal],
                                             "max_rows": 50}, limit=900)
    mrows = mm.get("rows", []) if ok(mm) else []
    lat = max(mrows, key=lambda x: float(x.get("UX", 0))) if mrows else {}
    mode = int(round(float(lat.get("StepNum", 1)))) if lat else 1
    print("first sway mode in X:", mode, lat, flush=True)
    if sw == "ETABS":
        r = show("imperfection refused", "set_imperfections", {**S, "units": U, "method": "mode_shape", "case": modal,
                                                              "mode": mode, "max_displacement": 0.02, "direction": "x"},
                 expect_error=True, limit=400)
        check(f"{sw}: imperfection shift refused (measured: the API moves joints only vertically)",
              not ok(r), r)
        return
    r = show("imperfection dry", "set_imperfections", {**S, "units": U, "method": "mode_shape", "case": modal,
                                                      "mode": mode, "max_displacement": 0.02, "direction": "x",
                                                      "dry_run": True}, limit=300)
    check(f"{sw}: imperfection dry run", ok(r) and r.get("dry_run"), r)
    r = show("imperfection", "set_imperfections", {**S, "units": U, "method": "mode_shape", "case": modal, "mode": mode,
                                                  "max_displacement": 0.02, "direction": "x"},
             limit=900)
    sh = r.get("largest_shifts", [{}])[0] if ok(r) and r.get("largest_shifts") else {}
    check(f"{sw}: top joint moved 20 mm in X ({sh})", sh.get("joint") == kt
          and abs(abs(sh.get("to", [0])[0]) - 0.02) < 1e-6, r)
    run_only(S, ["PV"])
    rb = show("base", "get_results", {**S, "units": U, "result_type": "base_reactions",
                                      "load_cases_or_combos": ["PV"]}, limit=600)
    row = rb.get("rows", [{}])[0] if ok(rb) and rb.get("rows") else {}
    m = math.hypot(float(row.get("MX", 0)), float(row.get("MY", 0)))
    check(f"{sw}: base moment = P x 0.02 = 2.0 kN m ({m:.4f})", abs(m - 2.0) < 0.01, row)
    r = show("reset", "set_imperfections", {**S, "units": U, "method": "reset"}, limit=600)
    back = com(sap.PointObj.GetCoordCartesian, kt)
    check(f"{sw}: reset puts the top joint back ({back[:3]})", ok(r) and max(abs(back[0]), abs(back[1])) < 1e-9
          and abs(back[2] - 4.0) < 1e-9, r)


def sap_extras():
    S = {"software": "SAP2000"}
    for t, g, c in (("steel", "S355", None), ("concrete", "C30", None), ("rebar", "HRB400", None),
                    ("tendon", "A416Gr270", None), ("aluminum", None, 1), ("cold_formed", None, 1)):
        r = show(f"quick {t}", "add_quick_material", {**S, "units": U, "type": t,
                                                      **({"grade": g} if g else {"code": c})}, limit=600)
        check(f"SAP2000: quick {t} {g or c} -> {r.get('material') if ok(r) else r}", ok(r) and r.get("material")
              and (g is None or r["material"].startswith(g)), r)
    r = show("quick unknown", "add_quick_material", {**S, "type": "steel", "grade": "XYZ"}, expect_error=True,
             limit=300)
    check("SAP2000: unknown grade refused", not ok(r), r)
    new("SAP2000", "steel", kind="frame_2d", stories=1, bays_x=1, spacing_x=6.0, story_height=4.0)
    r = show("design", "run_design", {**S, "kind": "steel_frame", "run_analysis_first": True,
                                      "program_default_combinations": True}, limit=800)
    check("SAP2000: steel design ran", ok(r), r)
    r = show("auto combos", "get_design_details", {**S, "what": "auto_combinations"}, limit=300)
    check("SAP2000: auto-generation flags", ok(r) and "steel" in r.get("auto_generate", {}), r)
    def detail(tag):
        r = show(f"steel detail {tag}", "get_design_details", {**S, "units": U, "what": "steel_detail", "table": 2,
                                                               "names": ["1", "2", "3"]}, limit=1800)
        fr = r.get("frames", []) if ok(r) else []
        check(f"SAP2000: steel detail rows {tag} {len(fr)} ({r.get('source') if ok(r) else ''})",
              len(fr) == 3 and len(fr[0]) > 5, r)
        if not fr:
            return r
        sap = bridge.sap_model("SAP2000")
        fl, trows, _ = com(bridge.read_table, sap, "SAP2000", r["table"])
        table = {str(t[0]): dict(zip(fl, t)) for t in trows}
        same, nz = [], 0
        for f0 in fr:
            trow = table.get(f0["frame"], {})
            for k, v in f0.items():
                if k != "frame" and isinstance(v, float) and k in trow:
                    try:
                        same.append(abs(float(trow[k]) - v) <= 1e-3 * max(1.0, abs(v)))
                        nz += v != 0
                    except ValueError:
                        pass
        check(f"SAP2000: {tag} detail values = the program's design table ({sum(same)}/{len(same)} fields, "
              f"{nz} non-zero)", bool(same) and all(same) and nz > 0, fr[0])
        return r

    r = detail("Chinese 2018")
    check("SAP2000: detail from the table when the API gives none for the code",
          ok(r) and "database table" in r.get("source", ""), r.get("source") if ok(r) else r)
    show("AISC", "set_design_settings", {**S, "kind": "steel_frame", "code": "AISC 360-16"}, limit=300)
    show("design AISC", "run_design", {**S, "kind": "steel_frame", "program_default_combinations": True}, limit=400)
    r = detail("AISC 360-16")
    check("SAP2000: AISC detail through the API", ok(r) and r.get("source", "").startswith("DesignSteel"),
          r.get("source") if ok(r) else r)


def safe_run():
    sw = "SAFE"
    S = {"software": sw}
    new(sw, "slab", kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    sap = bridge.sap_model(sw)
    z = float(com(lambda: sap.Story.GetStories_2()[0]))
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=50)
    show("SL", "define_area_section", {**S, "units": U, "name": "SL", "material": "C", "thickness": 0.2,
                                       "kind": "slab"}, limit=60)
    ar = [{"points": [[x, y, z], [x + 3, y, z], [x + 3, y + 3, z], [x, y + 3, z]]} for x in (0, 3) for y in (0, 3)]
    a = show("slabs", "create_areas", {**S, "units": U, "section": "SL", "areas": ar}, limit=200)
    pts = {}
    for i in names(sap, "PointObj"):
        c = com(sap.PointObj.GetCoordCartesian, i)
        pts[(round(c[0], 3), round(c[1], 3))] = i
    show("supports", "assign_point_properties", {**S, "point_names": [pts[c] for c in ((0, 0), (6, 0), (6, 6),
                                                                                       (0, 6))],
                                                 "restraint": "pinned"}, limit=100)
    show("PV", "define_load_pattern", {**S, "name": "PV", "type": "other", "replace": True}, limit=80)
    show("q", "assign_nonuniform_area_load", {**S, "units": U, "area_names": [c["name"] for c in a["created"]],
                                              "load_pattern": "PV", "method": "linear", "d": 5.0,
                                              "direction": "gravity"}, limit=200)
    housekeeping(sw, S, "SL", "C", [])
    combos(sw, S, "PV")
    r = show("analysis model", "create_analysis_model", {**S}, limit=300)
    check("SAFE: analysis model built", ok(r) and r.get("created"), r)
    run_only(S, ["PV"])
    mid = pts[(3, 3)]
    d = show("mid", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": [mid],
                                    "load_cases_or_combos": ["PV"]}, limit=500)
    uz = float(d["rows"][0]["U3"]) if ok(d) and d.get("rows") else None
    r = show("scaled case", "set_imperfections", {**S, "units": U, "method": "scaled_case", "case": "PV",
                                                 "scale_factor": 10.0}, limit=900)
    sh = r.get("largest_shifts", [{}])[0] if ok(r) and r.get("largest_shifts") else {}
    check(f"SAFE: middle joint moved 10 x {uz} in the deflection's direction ({sh})", uz is not None
          and sh.get("joint") == mid and abs(sh.get("to", [0, 0, 0])[2] - (z + 10 * uz)) < 1e-6, r)
    r = show("reset", "set_imperfections", {**S, "units": U, "method": "reset"}, limit=400)
    back = com(sap.PointObj.GetCoordCartesian, mid)
    check("SAFE: reset", ok(r) and abs(back[2] - z) < 1e-9, back)


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        templates(sw)
        if sw == "SAFE":
            safe_run()
        else:
            column(sw)
        if sw == "SAP2000":
            sap_extras()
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
