r"""Coverage plan phase 2 live (0.36.0): object assignment extras, table CSV and display options, design
housekeeping, story edits, load case extras, section cut quads, generalized displacement type, link acceptance
criteria, precast sections, named sets, SAFE links and staged construction. NEW instances; models in
tests\results\cov2.

    run_live_cov2.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_cov2.txt
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "cov2"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def names(sap, coll):
    return com(lambda: [str(x) for x in getattr(sap, coll).GetNameList()[1]])


def new(sw, **kw):
    return show("new model", "new_model", {"software": sw, "units": U, "file_path": str(OUT / f"c2_{sw}{EXT[sw]}"),
                                           "discard_open_model": True, "overwrite": True, **kw}, limit=300)


def build(sw):
    S = {"software": sw}
    if sw == "SAP2000":
        new(sw, kind="frame_2d", stories=2, bays_x=2, spacing_x=5.0)
    elif sw == "ETABS":
        new(sw, kind="steel_deck", stories=2, story_height=3.5, grid_lines_x=3, grid_lines_y=3)
    else:
        new(sw, kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    sap = bridge.sap_model(sw)
    if sw == "SAFE":
        z = float(com(lambda: sap.Story.GetStories_2()[0]))
        show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                      "unit_weight": 25.0, "fc": 30000.0}, limit=50)
        show("SL", "define_area_section", {**S, "units": U, "name": "SL", "material": "C", "thickness": 0.2,
                                           "kind": "slab"}, limit=60)
        ar = [{"points": [[x, y, z], [x + 3, y, z], [x + 3, y + 3, z], [x, y + 3, z]]} for x in (0, 3) for y in (0, 3)]
        show("slabs", "create_areas", {**S, "units": U, "section": "SL", "areas": ar}, limit=100)
        pts = names(sap, "PointObj")
        show("supports", "assign_point_properties", {**S, "point_names": pts[:4], "restraint": "pinned"}, limit=80)
    return S, sap


# --------------------------------------------------------------------------- G09
def objects(sw, S, sap):
    pts = names(sap, "PointObj")
    frames = names(sap, "FrameObj") if sw != "SAFE" else []
    show("group G2", "set_group", {**S, "operation": "define", "name": "G2"}, limit=80)
    r = show("points to group", "assign_object_extras", {**S, "object_type": "point", "what": "group",
                                                        "names": pts[:2], "group_name": "G2"}, limit=600)
    g = com(sap.GroupDef.GetAssignments, "G2")
    check(f"{sw}: 2 points in G2", ok(r) and int(g[0]) == 2, g[:2])
    r = show("special point", "assign_object_extras", {**S, "object_type": "point", "what": "special_point",
                                                      "names": [pts[0]]}, limit=600)
    check(f"{sw}: special point", ok(r) and com(sap.PointObj.GetSpecialPoint, pts[0])[0] is True, r)
    r = show("mass by weight", "assign_object_extras", {**S, "units": U, "object_type": "point",
                                                       "what": "mass_by_weight", "names": [pts[1]],
                                                       "mass": [9.81, 9.81, 0, 0, 0, 0], "replace": True}, limit=600)
    m = com(sap.PointObj.GetMass, pts[1])
    check(f"{sw}: mass by weight 9.81 kN -> 1 t in U1 ({m[0][0] if m else None})",
          ok(r) and abs(float(m[0][0]) - 1.0) < 1e-3, m)
    if sw == "SAP2000":
        r = show("frame advanced axes", "assign_object_extras", {
            **S, "object_type": "frame", "what": "advanced_local_axes", "names": [frames[0]],
            "plane_reference": {"vector": [0, 1, 0]}, "plane": 12}, limit=900)
        a = com(sap.FrameObj.GetLocalAxesAdvanced, frames[0])
        check("SAP2000: advanced axes active", ok(r) and a[0] is True, a)
        r = show("frame temperature", "assign_object_extras", {**S, "units": U, "object_type": "frame",
                                                              "what": "material_temperature", "names": frames[:2],
                                                              "temperature": 35.0}, limit=600)
        t = com(sap.FrameObj.GetMatTemp, frames[0])
        check("SAP2000: material temperature 35", ok(r) and abs(float(t[0]) - 35.0) < 1e-9, t)
        r = show("merge number", "assign_object_extras", {**S, "object_type": "point", "what": "merge_number",
                                                         "names": [pts[0]], "merge_number": 7}, limit=400)
        check("SAP2000: merge number 7", ok(r) and int(com(sap.PointObj.GetMergeNumber, pts[0])[0]) == 7, r)
        com(sap.PatternDef.SetPattern, "JP1")
        r = show("pressure pattern", "assign_object_extras", {**S, "units": U, "object_type": "point",
                                                             "what": "pressure_pattern", "names": pts[:3],
                                                             "joint_pattern": "JP1", "zero_pressure_z": 6.0,
                                                             "unit_weight": 10.0, "replace": True}, limit=600)
        v = com(sap.PointObj.GetPatternValue, pts[0], "JP1")
        c = com(sap.PointObj.GetCoordCartesian, pts[0])
        check(f"SAP2000: pressure value {v[0]} = 10 x (6 - z {c[2]})",
              ok(r) and abs(float(v[0]) - 10 * (6.0 - float(c[2]))) < 1e-6, v)
        r = show("delete pattern value", "assign_object_extras", {**S, "object_type": "point",
                                                                 "what": "delete_pattern_value", "names": [pts[0]],
                                                                 "joint_pattern": "JP1"}, limit=400)
        check("SAP2000: pattern value deleted", ok(r) and abs(float(com(sap.PointObj.GetPatternValue, pts[0],
                                                                         "JP1")[0])) < 1e-12, r)
        beam = next(f for f in frames if _horizontal(sap, f))
        p1, p2 = com(sap.FrameObj.GetPoints, beam)[:2]
        c1, c2 = com(sap.PointObj.GetCoordCartesian, p1), com(sap.PointObj.GetCoordCartesian, p2)
        mid = [(c1[0] + c2[0]) / 2, 0.0, c1[2] + 0.5]
        r = show("curved beam", "assign_object_extras", {**S, "units": U, "object_type": "frame", "what": "curved",
                                                        "names": [beam], "curve": "arc_third_point", "point": mid,
                                                        "segments": 6}, limit=900)
        cv = (r.get("read_back") or {}).get(beam) if ok(r) else None
        check(f"SAP2000: beam curved ({cv})", isinstance(cv, dict) and "3rd Point" in cv.get("CurveType", ""), r)
        r = show("straight again", "assign_object_extras", {**S, "object_type": "frame", "what": "straight",
                                                           "names": [beam]}, limit=500)
        check("SAP2000: beam straight", ok(r) and r["read_back"].get(beam) == "straight", r)
        for w in ("delete_fireproofing", "delete_pdelta_force"):
            r = show(w, "assign_object_extras", {**S, "object_type": "frame", "what": w, "group": "ALL"}, limit=300)
            check(f"SAP2000: {w} over the ALL group", ok(r), r)


def _horizontal(sap, f):
    p1, p2 = com(sap.FrameObj.GetPoints, f)[:2]
    return abs(com(sap.PointObj.GetCoordCartesian, p1)[2] - com(sap.PointObj.GetCoordCartesian, p2)[2]) < 1e-9


# --------------------------------------------------------------------------- G12
def tables(sw, S, sap):
    key = "Load Pattern Definitions"
    a = show("table array", "query_database_table", {**S, "table_key": key, "export": "none"}, limit=800)
    c = show("table csv", "query_database_table", {**S, "table_key": key, "export": "none", "read_mode": "csv"},
             limit=800)
    check(f"{sw}: csv read gives the same rows as array ({a.get('total_rows') if ok(a) else None})",
          ok(a) and ok(c) and a.get("rows") == c.get("rows"), (a, c))
    before = com(sap.DatabaseTables.GetLoadPatternsSelectedForDisplay)
    pats = names(sap, "LoadPatterns")
    r = show("named set for one read", "query_database_table", {**S, "table_key": key, "export": "none",
                                                               "named_sets": {"load_patterns": pats[:1]}}, limit=400)
    after = com(sap.DatabaseTables.GetLoadPatternsSelectedForDisplay)
    check(f"{sw}: load pattern display selection put back", ok(r) and list(before[1] or []) == list(after[1] or []),
          (before, after))
    rd = show("edit table read csv", "edit_database_table", {**S, "table_key": key, "transfer": "csv"}, limit=800)
    if ok(rd) and rd.get("rows"):
        row = dict(rd["rows"][0])
        k0 = next(iter(row))
        row[k0] = "LP_CSV"
        row = {k: ("" if k == "GUID" else v) for k, v in row.items()}
        e = show("edit table csv upsert", "edit_database_table", {**S, "table_key": key, "mode": "edit",
                                                                 "transfer": "csv", "upsert_rows": [row],
                                                                 "key_fields": [k0]}, limit=900)
        check(f"{sw}: pattern added through the CSV table edit", ok(e) and "LP_CSV" in names(sap, "LoadPatterns"), e)
    else:
        check(f"{sw}: CSV table read for editing", False, rd)


def modal_options(sw, S, sap):
    show("cases to run", "set_analysis_options", {**S, "run_cases": {"*": False, **{
        c: True for c in names(sap, "LoadCases") if c.upper().startswith("MODAL")}}}, limit=200)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    show("run", "run_analysis", {**S}, limit=300)
    key = "Modal Participating Mass Ratios"
    full = show("modal all", "query_database_table", {**S, "table_key": key, "export": "none"}, limit=300)
    two = show("modal 1-1", "query_database_table", {**S, "table_key": key, "export": "none",
                                                     "output_options": {"modes": [1, 1]}}, limit=300)
    again = show("modal all again", "query_database_table", {**S, "table_key": key, "export": "none"}, limit=300)
    n = lambda r: r.get("total_rows") if ok(r) else None  # noqa: E731
    if sw == "ETABS":   # ETABS 24 keeps the mode range (GetOutputOptionsForDisplay) but this table ignores it
        check(f"ETABS: options read and put back ({n(two)} / {n(full)} / {n(again)})",
              ok(two) and n(again) == n(full), (n(full), n(two)))
        return
    check(f"{sw}: modes 1-1 option gives 1 row ({n(two)} of {n(full)}) and is put back ({n(again)})",
          n(two) == 1 and (n(full) or 0) > 1 and n(again) == n(full), (n(full), n(two)))


# --------------------------------------------------------------------------- G13 / G14
def design_and_stories(sw, S, sap):
    kind = {"ETABS": "steel_frame", "SAP2000": "steel_frame", "SAFE": "concrete_slab"}[sw]
    r = show("delete design results", "design_operations", {**S, "kind": kind, "operation": "delete_results"},
             limit=300, expect_error=sw == "SAFE")
    check(f"{sw}: delete {kind} design results" + (" refused (no DeleteResults in SAFE)" if sw == "SAFE" else ""),
          ok(r) != (sw == "SAFE"), r)
    if sw == "ETABS":
        st = names(sap, "Story")
        r = show("story height", "add_or_delete_story", {**S, "units": U, "operation": "edit", "story": st[-1],
                                                         "new_height": 4.0}, limit=900)
        h = com(sap.Story.GetHeight, st[-1])
        check(f"ETABS: {st[-1]} height 4.0 ({h[0]})", ok(r) and abs(float(h[0]) - 4.0) < 1e-9, r)
        show("lower story master", "add_or_delete_story", {**S, "operation": "edit", "story": st[-1],
                                                           "master": True}, limit=300)
        r = show("story similar", "add_or_delete_story", {**S, "operation": "edit", "story": st[0], "master": False,
                                                          "similar_to": st[-1]}, limit=900)
        sim = com(sap.Story.GetSimilarTo, st[0])
        check(f"ETABS: {st[0]} similar to {st[-1]} ({sim})", ok(r) and str(sim[1]) == st[-1], r)
    if sw == "SAFE":
        st = names(sap, "Story")
        r = show("story elevation", "add_or_delete_story", {**S, "units": U, "operation": "edit", "story": st[-1],
                                                            "splice": True, "splice_height": 1.0}, limit=900)
        sp = com(sap.Story.GetSplice, st[-1])
        check(f"SAFE: splice set ({sp})", ok(r) and sp[0] is True, r)
    if sw in ("ETABS", "SAFE"):
        st = names(sap, "Story")
        gid = "0b6f7c1e-1111-4a2b-9c3d-123456789abc"
        r = show("story guid", "add_or_delete_story", {**S, "operation": "edit", "story": st[-1], "guid": gid},
                 limit=300)
        check(f"{sw}: story GUID set", ok(r) and r.get("guid_read_back") == gid, r)


# --------------------------------------------------------------------------- G15
def cases(sw, S, sap):
    pats = names(sap, "LoadPatterns")
    dead = pats[0]
    r = show("NL static case", "define_load_case", {**S, "name": "NLS", "type": "nonlinear_static",
                                                    "loads": [{"name": dead}], "replace": True}, limit=300)
    ms = names(sap, "SourceMass") if sw == "SAP2000" else (["MsSrc1"] if sw == "ETABS" else [])
    if ms:
        r = show("mass source", "set_load_case_options", {**S, "name": "NLS", "mass_source": ms[0]}, limit=600)
        g = com(sap.LoadCases.StaticNonlinear.GetMassSource, "NLS")
        if sw == "ETABS":   # ETABS 24: the setter answers 0, the getter fails (probe_cov2)
            check("ETABS: NLS mass source set (getter fails in ETABS 24)", ok(r) and "mass_source" not in
                  r.get("not_kept_as_given", {}), r)
        else:
            check(f"{sw}: NLS mass source {g[0]}", ok(r) and str(g[0]) == ms[0], r)
    show("group ALLX", "set_group", {**S, "operation": "define", "name": "STG"}, limit=60)
    com(sap.GroupDef.SetGroup, "STG")
    if sw == "SAFE":
        for a_ in names(sap, "AreaObj"):
            com(sap.AreaObj.SetGroupAssign, a_, "STG")
    else:
        for f in names(sap, "FrameObj"):
            com(sap.FrameObj.SetGroupAssign, f, "STG")
    r = show("staged case", "define_staged_construction", {
        **S, "name": "STAGED", "geometric_nonlinearity": "none", "replace": True,
        "stages": [{"duration": 10, "operations": [{"operation": "add", "group": "STG"},
                                                   {"operation": "load", "group": "STG", "load_name": dead}]}]},
        limit=900)
    check(f"{sw}: staged case defined", ok(r), r)
    r = show("staged results saved", "set_load_case_options", {
        **S, "name": "STAGED", "staged_results_saved": {"option": "two_or_more_times", "min_steps": 3,
                                                        "min_steps_time_dependent": 2}}, limit=700)
    g = com(sap.LoadCases.StaticNonlinearStaged.GetResultsSaved, "STAGED")
    check(f"{sw}: staged results saved {list(g[:3])}", ok(r) and int(g[0]) == 3 and int(g[1]) == 3, g)
    if sw != "SAP2000":
        return
    r = show("design action", "set_load_case_options", {**S, "name": dead, "design_action": "long_term_composite"},
             limit=600)
    g = com(sap.LoadCases.GetDesignAction, dead)
    check(f"SAP2000: design action {list(g[:2])}", ok(r) and int(g[1]) == 3, g)
    for t in ("linear_static_multistep", "nonlinear_static_multistep"):
        r = show(t, "define_advanced_load_case", {**S, "name": t[:12].upper(), "type": t, "loads": [{"name": dead}],
                                                  "replace": True}, limit=900)
        tp = com(sap.LoadCases.GetTypeOAPI_1, t[:12].upper())
        check(f"SAP2000: {t} defined (type {list(tp[:2])})", ok(r) and r["read_back"]["type"] == t
              and list(tp[:2]) == {"l": [13, 0], "n": [2, 3]}[t[0]] or (t[0] == "l" and int(tp[0]) == 13), (r, tp))
    show("ramp", "define_function", {**S, "kind": "time_history", "name": "RAMP", "points": [[0, 0], [1, 1]]},
         limit=200)
    r = show("modal history", "define_load_case", {**S, "name": "MHL", "type": "linear_modal_history",
                                                   "modal_case": "MODAL",
                                                   "loads": [{"kind": "acceleration", "name": "U1",
                                                              "function": "RAMP"}], "steps": 10, "step_size": 0.1,
                                                   "replace": True}, limit=300)
    r = show("proportional damping", "set_load_case_options", {
        **S, "name": "MHL", "proportional_damping": {"by": "coefficients", "mass_coefficient": 0.1,
                                                     "stiffness_coefficient": 0.002}}, limit=700)
    g = com(sap.LoadCases.ModHistLinear.GetDampProportional, "MHL")
    check(f"SAP2000: proportional damping {list(g[:3])}", ok(r) and int(g[0]) == 1 and abs(float(g[1]) - 0.1) < 1e-9,
          g)


# --------------------------------------------------------------------------- G16 / G17
def cuts_and_sections(sw, S, sap):
    pts = names(sap, "PointObj")
    show("group CUT", "set_group", {**S, "operation": "define", "name": "CUT"}, limit=60)
    for o in names(sap, "AreaObj" if sw == "SAFE" else "FrameObj"):
        com((sap.AreaObj if sw == "SAFE" else sap.FrameObj).SetGroupAssign, o, "CUT")
    q1 = [[1, -1, -1], [1, 20, -1], [1, 20, 20], [1, -1, 20]]
    q2 = [[2, -1, -1], [2, 20, -1], [2, 20, 20], [2, -1, 20]]
    r = show("cut two quads", "define_section_cut", {**S, "units": U, "name": "SC2", "group": "CUT", "quad": q1,
                                                    "extra_quads": [q2], "replace": True,
                                                    "advanced_axes": {"axis_reference": {"direction": ["+X", "+Y"]},
                                                                      "plane_reference": {"direction": ["+Z", "+X"]},
                                                                      "plane": 13}}, limit=1200)
    check(f"{sw}: section cut with 2 quads", ok(r) and r["read_back"].get("quads") == 2
          and len(r["read_back"].get("extra_quads", [])) == 1, r)
    a = com(sap.SectCut.GetLocalAxesAdvancedAnalysis, "SC2")
    check(f"{sw}: cut advanced axes active", a[0] is True, a)
    r = show("GD", "define_generalized_displacement", {**S, "name": "GD1", "points": [
        {"point": pts[0], "factors": [1, 0, 0, 0, 0, 0]}]}, limit=300)
    r = show("GD rotational", "define_generalized_displacement", {**S, "name": "GD1", "operation": "set_type",
                                                                  "gd_type": "rotational"}, limit=500)
    check(f"{sw}: GD set to rotational, points kept", ok(r) and r["read_back"]["type"] == "rotational"
          and "not_kept_as_given" not in r, r)
    mat = "C" if sw == "SAFE" else next((m for m in names(sap, "PropMaterial") if "4000" in m or "C" in m.upper()),
                                         names(sap, "PropMaterial")[0])
    if sw != "SAFE":
        r = show("precast I", "define_frame_section", {**S, "units": U, "name": "PCI", "shape": "precast_i",
                                                      "material": mat, "replace": True, "dimensions": {
                                                          "b": [0.6, 0.2, 0.15, 0.0], "d": [1.4, 0.1, 0.05, 0.0,
                                                                                            0.15, 0.1]}}, limit=900)
        area = ((r.get("read_back") or {}).get("properties") or {}).get("area") if ok(r) else None
        check(f"{sw}: precast I section area {area}", bool(area) and area > 0.1, r)
    if sw == "SAP2000":
        r = show("precast U", "define_frame_section", {**S, "units": U, "name": "PCU", "shape": "precast_u",
                                                      "material": mat, "replace": True, "dimensions": {
                                                          "b": [2.4, 1.8, 0.15, 0.2, 0.1, 0.1],
                                                          "d": [1.6, 0.25, 0.1, 0.05, 0.1, 0.0, 0.0]}}, limit=900)
        check("SAP2000: precast U section", ok(r), r)
        r = show("hybrid U", "define_frame_section", {**S, "units": U, "name": "HYU", "shape": "hybrid_u",
                                                     "material": names(sap, "PropMaterial")[0], "replace": True,
                                                     "dimensions": {"t": [1.5, 1.8, 1.6, 0.4, 0.05, 0.016, 0.025,
                                                                          0.03]}}, limit=900)
        check("SAP2000: hybrid U section", ok(r), r)
        for kind, vals in (("frame_modifiers", [1, 1, 1, 0.1, 0.7, 0.35, 1, 1]),
                           ("area_modifiers", [0.25] * 6 + [1, 1, 1, 1]),
                           ("rebar_size", [0.000314, 0.02])):
            r = show(kind, "define_named_set", {**S, "units": U, "kind": kind, "name": "N_" + kind[:6],
                                                "values": vals}, limit=600)
            check(f"SAP2000: named {kind} read back", ok(r) and "not_kept_as_given" not in r, r)
        r = show("frame releases", "define_named_set", {**S, "kind": "frame_releases", "name": "PIN_J",
                                                        "releases_i": [False] * 6,
                                                        "releases_j": [False] * 4 + [True, True]}, limit=600)
        check("SAP2000: named release set", ok(r) and "not_kept_as_given" not in r, r)


def links(sw, S, sap):
    r = show("linear link", "define_link_property", {**S, "units": U, "name": "LK1", "type": "linear",
                                                     "stiffness": {"U1": 1000.0}, "replace": True}, limit=300)
    check(f"{sw}: linear link property", ok(r), r)
    r = show("wen link", "define_nonlinear_link_property", {**S, "units": U, "name": "LKW", "type": "plastic_wen",
                                                            "stiffness": {"U1": 1000.0}, "nonlinear": {
                                                                "U1": {"k": 1000.0, "yield_force": 50.0,
                                                                       "ratio": 0.05, "exp": 2.0}}}, limit=600)
    check(f"{sw}: plastic Wen link property", ok(r), r)
    if sw == "SAP2000":
        return
    r = show("acceptance", "set_link_property_options", {**S, "units": U, "name": "LKW", "acceptance": {
        "type": "deformation", "symmetric": True, "criteria": {"U1": [0.01, 0.02, 0.03]}}}, limit=800)
    acc = ((r.get("read_back") or {}).get("acceptance") or {}) if ok(r) else {}
    check(f"{sw}: acceptance criteria U1 {acc.get('criteria')}", acc.get("criteria", {}).get("U1", [])[:3]
          == [0.01, 0.02, 0.03], r)
    show("point spring", "define_spring_property", {**S, "units": U, "name": "PSP", "kind": "point",
                                                    "stiffness": [0, 0, 1000.0, 0, 0, 0]}, limit=200)
    r = show("spring links", "define_named_set", {**S, "kind": "point_spring_links", "name": "PSP",
                                                  "links": [{"link": "LK1", "axial_direction": 3}]}, limit=600)
    check(f"{sw}: point spring made of link LK1", ok(r) and "not_kept_as_given" not in r, r)


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        S, sap = build(sw)
        for step in (objects, tables, design_and_stories, cases, cuts_and_sections, links):
            try:
                step(sw, S, sap)
            except Exception as exc:  # noqa: BLE001
                import traceback
                print("EXCEPTION", step.__name__, type(exc).__name__, exc, traceback.format_exc(), flush=True)
                check(f"{sw} {step.__name__} ran to the end", False, str(exc))
        if sw != "SAFE":
            modal_options(sw, S, sap)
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
