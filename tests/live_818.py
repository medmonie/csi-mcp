r"""Live test for roadmap 8.18 (0.29.0) against hand values. Output: tests\results\live_818.txt (ends RESULT=OK).

kN, m. E = 2.5e7, nu = 0.2 unless stated; shear deformation off (shear area modifiers 0) where a formula ignores it.
1. Partial fixity (SAP2000, ETABS): cantilever L 3 m, 0.3 x 0.5 m (I33 = 0.003125), root rotational spring
   k = 50000 kNm/rad in the release, tip load P 10 kN: tip U3 = P L^3 / 3EI + P L^2 / k = 0.001152 + 0.0018 = 0.002952.
2. Added mass (SAP2000, ETABS, SAFE): frames 2 t/m on 3 m and an area 0.5 t/m2 on 2 x 2 m, own mass 0:
   assembled mass sum U1 = 6 + 2 = 8 t. (SAFE: the area only, 2 t.)
3. Line spring (SAP2000): stiff beam 4 m on vertical springs k = 1000 kN/m/m, P 100 kN at mid span: uniform
   settlement P / (k L) = 0.025 m.
4. P-delta force (SAP2000): pinned string 4 m (EI x 1e-6) with P-delta force T = 100 kN, P 10 kN at mid span,
   nonlinear static case with P-delta: sag = P L / (4 T) = 0.1 m.
5. Orthotropic plane stress (SAP2000): panel 2 x 1 m (XZ), t 0.1, E1 3e7, E2 = E3 1e7, nu12 0.2, tension 100 kN at
   x = 2: S11 = P / (H t) = 1000; U1 = P L / (E1 H t) = 6.667e-5 (E2 would give 2e-4); U3 top = -nu12 S11 H / E1 =
   -6.667e-6.
6. Asolid (SAP2000): one-radian wedge r 0..1, z 0..1, axial pressure p = 1000 on the top (nodal p a^2 / 6 at r = 0,
   p a^2 / 3 at r = 1): top U3 = -p h / E = -4e-5, outer U1 = nu p a / E = 8e-6, |stress| max = 1000.
7. Solid on surface springs (SAP2000): cube 1 m, bottom face (5) spring k = 1e4 kN/m3, top face (6) pressure
   p = 100: top settlement p / k + p h / E = 0.010004.
8. Read-backs: frame auto mesh, solid local axes and auto mesh, pore pressure / rotate (solid temperature refused), link local
   axes (SAP2000, ETABS), orthotropic material in ETABS / SAFE.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live818-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"
E = 2.5e7


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def close(a, b, rel=2e-3):
    return a is not None and abs(a - b) <= rel * max(1e-12, abs(b))


def rows(r):
    return r.get("rows", []) if ok(r) else []


def val(r, comp, joint=None, f=max):
    v = [float(x.get(comp) or 0) for x in rows(r) if joint is None or str(x.get("Joint")) == str(joint)]
    return f(v, key=abs) if v else None


def model(sw, tag):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l818_{tag}_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    show(f"new model {tag}", "new_model", nm, limit=200)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": E, "poisson": 0.2,
                                  "unit_weight": 0.0, "fc": 30000.0}, limit=150)
    return S


def run_only(S, cases):
    show("cases to run", "set_analysis_options", {**S, "run_cases": {"*": False, **{c: True for c in cases}}},
         limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)


def pattern(S, name):
    show(f"pattern {name}", "define_load_pattern", {**S, "name": name, "type": "other", "self_weight_multiplier": 0},
         limit=150)


def frames(S, defs, section="R", mods=None):
    show("R", "define_frame_section", {**S, "units": U, "name": section, "shape": "rectangle", "material": "C",
                                       "depth": 0.5, "width": 0.3, "modifiers": mods or [1, 0, 0, 1, 1, 1, 0, 0]},
         limit=150)
    r = show("frames", "create_frames", {**S, "units": U, "section": section, "frames": defs}, limit=400)
    return {c["name"]: c["points"] for c in (r.get("created", []) if ok(r) else [])}


def partial_fixity(sw):
    S = model(sw, "pf")
    z = 3.0 if sw == "ETABS" else 0.0
    f = frames(S, [{"start": [0, 0, z], "end": [3, 0, z], "name": "K"}])
    root, tip = f.get("K", ["", ""])
    show("root", "assign_point_properties", {**S, "point_names": [root], "restraint": "fixed"}, limit=150)
    r = show("partial fixity", "assign_frame_advanced", {**S, "units": U, "frame_names": ["K"],
                                                         "partial_fixity": {"i": {"R3": 50000.0}}}, limit=800)
    check(f"{sw}: release spring R3 = 50000 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    pattern(S, "P")
    show("P", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [tip],
                                             "load_pattern": "P", "direction": "Z", "values": [-10.0]}, limit=200)
    run_only(S, ["P"])
    d = show("tip", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": [tip],
                                    "load_cases_or_combos": ["P"], "export": "none"}, limit=500)
    u3 = val(d, "U3", tip)
    check(f"{sw}: tip U3 = PL^3/3EI + PL^2/k = 0.002952", close(abs(u3 or 0), 0.002952), u3)


def added_mass(sw):
    S = model(sw, "mass")
    z = 3.0 if sw == "ETABS" else 0.0
    # material mass is 0, so mass modifier 1 adds nothing (ETABS may scale the added mass by it)
    f = {} if sw == "SAFE" else frames(S, [{"start": [0, 0, z], "end": [3, 0, z], "name": "M"}],
                                       mods=[1, 0, 0, 1, 1, 1, 1, 1])
    show("slab", "define_area_section", {**S, "units": U, "name": "SL", "kind": "slab" if sw != "SAP2000" else "shell_thin",
                                         "material": "C", "thickness": 0.2,
                                         **({"modifiers": [1] * 8 + [0, 0]} if sw == "SAP2000" else {})}, limit=200)
    ar = show("area", "create_areas", {**S, "units": U, "section": "SL",
                                       "areas": [{"points": [[0, 2, z], [2, 2, z], [2, 4, z], [0, 4, z]]}]}, limit=300)
    an = ar["created"][0]["name"] if ok(ar) else ""
    if sw != "SAP2000":
        show("slab mass 0", "assign_area_properties", {**S, "area_names": [an],
                                                       "modifiers": [1] * 8 + [0, 0]}, limit=200)
    pts = [p for v in f.values() for p in v] + (ar["created"][0]["points"] if ok(ar) else [])
    # fixed, not pinned: a frame pinned at both ends can spin about its own axis (an "unstable" warning)
    show("supports", "assign_point_properties", {**S, "point_names": pts, "restraint": "fixed"}, limit=200)
    if f:
        r = show("frame mass", "assign_added_mass", {**S, "units": U, "frame_names": ["M"], "mass_per_length": 2.0},
                 limit=500)
        check(f"{sw}: frame mass 2 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    r = show("area mass", "assign_added_mass", {**S, "units": U, "area_names": [an], "mass_per_area": 0.5}, limit=500)
    check(f"{sw}: area mass 0.5 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    show("mass source", "set_mass_source", {**S, "from_elements": True, "from_masses": True, "from_loads": False},
         limit=300)
    pattern(S, "D")
    run_only(S, ["D"])
    m = show("assembled mass", "get_results", {**S, "units": U, "result_type": "assembled_joint_mass",
                                               "max_rows": 500, "export": "none"}, limit=600)
    tot = sum(float(x.get("U1") or 0) for x in rows(m))
    tot3 = sum(float(x.get("U3") or 0) for x in rows(m))
    print(f"INFO {sw}: assembled mass rows", [(x.get("PointElm"), x.get("U1"), x.get("U3")) for x in rows(m)],
          flush=True)
    want = 2.0 if sw in ("SAFE", "ETABS") else 8.0  # ETABS 23.2 leaves the frame's added mass out (known)
    if sw == "SAFE":  # SAFE assembles the vertical mass only
        tot = tot3
    label = " (area only: ETABS does not assemble frame added mass - known)" if sw == "ETABS" else ""
    check(f"{sw}: assembled mass sum = {want} t{label}", close(tot, want, 1e-3), tot)


def line_spring(sw):
    S = model(sw, "spring")
    f = frames(S, [{"start": [0, 0, 0], "end": [2, 0, 0], "name": "B1"}, {"start": [2, 0, 0], "end": [4, 0, 0],
                                                                         "name": "B2"}],
               mods=[1, 0, 0, 1, 1, 1e4, 0, 0])
    a, mid = f.get("B1", ["", ""])
    b = f.get("B2", ["", ""])[1]
    show("restraint a", "assign_point_properties", {**S, "point_names": [a],
                                                    "restraint": [True, True, False, True, False, True]}, limit=150)
    show("restraint b", "assign_point_properties", {**S, "point_names": [b],
                                                    "restraint": [False, True, False, False, False, False]}, limit=150)
    r = show("line spring", "assign_frame_advanced", {**S, "units": U, "frame_names": ["B1", "B2"],
                                                      "line_spring": {"direction": "U2", "stiffness": 1000.0},
                                                      "auto_mesh": {"segments": 4}}, limit=900)
    check(f"{sw}: line spring + auto mesh read back", ok(r) and r.get("not_kept_as_given") == [] and
          (r["read_back"]["B1"].get("auto_mesh") or {}).get("segments") == 4, r)
    pattern(S, "P")
    show("P", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [mid],
                                             "load_pattern": "P", "direction": "Z", "values": [-100.0]}, limit=200)
    run_only(S, ["P"])
    d = show("settlement", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": [a, mid, b],
                                           "load_cases_or_combos": ["P"], "export": "none"}, limit=800)
    for j in (a, mid, b):
        check(f"{sw}: settlement at {j} = P/(kL) = 0.025", close(abs(val(d, "U3", j) or 0), 0.025, 5e-3),
              val(d, "U3", j))


def pdelta(sw):
    S = model(sw, "pdelta")
    f = frames(S, [{"start": [0, 0, 0], "end": [2, 0, 0], "name": "S1"}, {"start": [2, 0, 0], "end": [4, 0, 0],
                                                                         "name": "S2"}],
               mods=[1, 0, 0, 1, 1e-6, 1e-6, 0, 0])
    a, mid = f.get("S1", ["", ""])
    b = f.get("S2", ["", ""])[1]
    show("end a", "assign_point_properties", {**S, "point_names": [a], "restraint": [True, True, True, True, False,
                                                                                      True]}, limit=150)
    show("end b", "assign_point_properties", {**S, "point_names": [b], "restraint": [True, True, True, False, False,
                                                                                      True]}, limit=150)
    show("mid", "assign_point_properties", {**S, "point_names": [mid], "restraint": [False, True, False, False,
                                                                                      False, True]}, limit=150)
    r = show("P-delta force", "assign_frame_advanced", {**S, "units": U, "frame_names": ["S1", "S2"],
                                                        "pdelta_force": {"force": 100.0},
                                                        "auto_mesh": {"segments": 8}}, limit=800)
    sap = bridge.sap_model(sw)
    print("INFO raw GetPDeltaForce", com(lambda: sap.FrameObj.GetPDeltaForce("S1", 0, [], [], [])), flush=True)
    check(f"{sw}: P-delta force 100 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    pattern(S, "P")
    show("P", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [mid],
                                             "load_pattern": "P", "direction": "Z", "values": [-10.0]}, limit=200)
    show("NL case", "define_load_case", {**S, "units": U, "name": "NLP", "type": "nonlinear_static",
                                         "loads": [{"name": "P", "factor": 1.0}], "geometric_nonlinearity": "p_delta"},
         limit=500)
    run_only(S, ["NLP"])
    d = show("sag", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": [mid],
                                    "load_cases_or_combos": ["NLP"], "step_option": "last_step", "export": "none"},
             limit=600)
    # 8 elements per half span: the frame geometric stiffness converges on the string value
    check(f"{sw}: string sag = PL/(4T) = 0.1 (3%)", close(abs(val(d, "U3", mid) or 0), 0.1, 3e-2), val(d, "U3", mid))


def orthotropic_plane(sw):
    S = model(sw, "ortho")
    r = show("orthotropic", "set_material_orthotropic", {**S, "units": U, "material": "C", "E": [3e7, 1e7, 1e7],
                                                         "poisson": [0.2, 0.2, 0.2], "G": [1e7, 1e7, 1e7]}, limit=500)
    check(f"{sw}: orthotropic E1 3e7 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    if sw != "SAP2000":
        return
    r = show("plane section", "define_plane_section", {**S, "units": U, "name": "PS", "kind": "plane_stress",
                                                       "material": "C", "thickness": 0.1}, limit=400)
    check("SAP2000: plane stress section read back", ok(r) and r.get("not_kept_as_given") == [], r)
    ar = show("panel", "create_areas", {**S, "units": U, "section": "PS",
                                        "areas": [{"points": [[0, 0, 0], [2, 0, 0], [2, 0, 1], [0, 0, 1]]}]}, limit=300)
    p = ar["created"][0]["points"] if ok(ar) else ["", "", "", ""]
    sap = bridge.sap_model(sw)
    xyz = {n: com(lambda n=n: sap.PointObj.GetCoordCartesian(n))[:3] for n in p}
    left = [n for n, c in xyz.items() if abs(c[0]) < 1e-6]
    right = [n for n, c in xyz.items() if abs(c[0] - 2) < 1e-6]
    bl = next(n for n in left if abs(xyz[n][2]) < 1e-6)
    tr = next(n for n in right if abs(xyz[n][2] - 1) < 1e-6)
    show("out of plane", "assign_point_properties", {**S, "point_names": p,
                                                     "restraint": [False, True, False, True, True, True]}, limit=150)
    show("left U1", "assign_point_properties", {**S, "point_names": [n for n in left if n != bl],
                                                "restraint": [True, True, False, True, True, True]}, limit=150)
    show("left bottom", "assign_point_properties", {**S, "point_names": [bl],
                                                    "restraint": [True, True, True, True, True, True]}, limit=150)
    pattern(S, "T")
    show("tension", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": right,
                                                   "load_pattern": "T", "direction": "X", "values": [50.0]}, limit=200)
    run_only(S, ["T"])
    d = show("disp", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": p,
                                     "load_cases_or_combos": ["T"], "export": "none"}, limit=800)
    check("SAP2000: U1 at x = 2 = PL/(E1 H t) = 6.667e-5 (E1 used)", close(val(d, "U1", tr) or 0, 6.6667e-5),
          val(d, "U1", tr))
    # SAP2000 convention (CSI Analysis Reference): eps22 = -u12 s11 / e2, so the lateral strain uses E2
    check("SAP2000: U3 top right = -u12 S11 H / E2 = -2e-5 (CSI convention)", close(val(d, "U3", tr) or 0, -2e-5),
          val(d, "U3", tr))
    s = show("plane stresses", "get_results", {**S, "units": U, "result_type": "area_stresses_plane",
                                               "load_cases_or_combos": ["T"], "export": "none"}, limit=800)
    check("SAP2000: plane S11 = P / (H t) = 1000", close(val(s, "S11") or 0, 1000.0), val(s, "S11"))


def asolid(sw):
    S = model(sw, "asolid")
    r = show("asolid section", "define_plane_section", {**S, "units": U, "name": "AS", "kind": "asolid",
                                                         "material": "C", "arc": 0.0}, limit=400)
    check("SAP2000: asolid section read back", ok(r) and r.get("not_kept_as_given") == [], r)
    r2 = show("asolid 30 deg", "define_plane_section", {**S, "units": U, "name": "AS30", "kind": "asolid",
                                                        "material": "C", "arc": 30.0}, limit=400)
    check("SAP2000: asolid arc 30 accepted (arc read back not confirmed by GetAsolid)", ok(r2) and
          r2.get("not_kept_as_given") == [] and "arc_not_confirmed" in r2, r2)
    sap = bridge.sap_model(sw)
    print("INFO raw GetAsolid AS", com(lambda: sap.PropArea.GetAsolid("AS", "", 0.0, 0.0, False, "", 0, "", "")),
          flush=True)
    ar = show("wedge", "create_areas", {**S, "units": U, "section": "AS",
                                        "areas": [{"points": [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]]}]}, limit=300)
    p = ar["created"][0]["points"] if ok(ar) else ["", "", "", ""]
    sap = bridge.sap_model(sw)
    xyz = {n: com(lambda n=n: sap.PointObj.GetCoordCartesian(n))[:3] for n in p}
    at = {(round(c[0]), round(c[2])): n for n, c in xyz.items()}
    show("all", "assign_point_properties", {**S, "point_names": p,
                                            "restraint": [False, True, False, True, True, True]}, limit=150)
    show("axis top", "assign_point_properties", {**S, "point_names": [at[(0, 1)]],
                                                 "restraint": [True, True, False, True, True, True]}, limit=150)
    show("axis bottom", "assign_point_properties", {**S, "point_names": [at[(0, 0)]],
                                                    "restraint": [True, True, True, True, True, True]}, limit=150)
    show("outer bottom", "assign_point_properties", {**S, "point_names": [at[(1, 0)]],
                                                     "restraint": [False, True, True, True, True, True]}, limit=150)
    pattern(S, "PZ")
    for key, f in (((0, 1), -1000.0 / 6), ((1, 1), -1000.0 / 3)):
        show("top load", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point",
                                                        "object_names": [at[key]], "load_pattern": "PZ",
                                                        "direction": "Z", "values": [f]}, limit=200)
    pattern(S, "ROT")
    r = show("rotate (read back only)", "assign_special_load", {**S, "units": U, "load_type": "rotate",
                                                                "object_type": "area", "names": [ar["created"][0]["name"]],
                                                                "load_pattern": "ROT", "value": 10.0}, limit=500)
    check("SAP2000: rotate load 10 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    pattern(S, "PORE")
    r = show("pore pressure (read back only)", "assign_special_load", {
        **S, "units": U, "load_type": "pore_pressure", "object_type": "area", "names": [ar["created"][0]["name"]],
        "load_pattern": "PORE", "value": 5.0}, limit=500)
    check("SAP2000: pore pressure 5 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    run_only(S, ["PZ"])
    d = show("disp", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": p,
                                     "load_cases_or_combos": ["PZ"], "export": "none"}, limit=800)
    check("SAP2000: asolid top U3 = -p h / E = -4e-5", close(val(d, "U3", at[(1, 1)]) or 0, -4e-5),
          val(d, "U3", at[(1, 1)]))
    check("SAP2000: asolid outer U1 = nu p a / E = 8e-6", close(val(d, "U1", at[(1, 1)]) or 0, 8e-6),
          val(d, "U1", at[(1, 1)]))
    s = show("asolid stresses", "get_results", {**S, "units": U, "result_type": "area_stresses_plane",
                                                "load_cases_or_combos": ["PZ"], "export": "none"}, limit=800)
    big = max((abs(float(x.get(k) or 0)) for x in rows(s) for k in ("S11", "S22", "S33")), default=None)
    check("SAP2000: asolid |stress| max = p = 1000", close(big or 0, 1000.0), big)


def solid_spring(sw):
    S = model(sw, "solid")
    show("solid property", "define_solid_property", {**S, "name": "SOL", "material": "C"}, limit=300)
    corners = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]]
    so = show("cube", "create_solids", {**S, "units": U, "solid_property": "SOL",
                                        "solids": [{"points": corners, "name": "CU"}]}, limit=500)
    pts = so["created"][0]["points"] if ok(so) else []
    r = show("solid props", "assign_solid_properties", {**S, "units": U, "solid_names": ["CU"],
                                                        "local_axes": [0.0, 0.0, 0.0],
                                                        "auto_mesh": {"divisions": [2, 2, 2]},
                                                        "surface_spring": {"face": 5, "stiffness": 1e4}}, limit=900)
    check("SAP2000: solid spring face 5 + mesh read back", ok(r) and r.get("not_kept_as_given") == [] and
          (r["read_back"]["CU"].get("auto_mesh") or {}).get("divisions") == [2, 2, 2], r)
    if len(pts) == 8:
        show("p1", "assign_point_properties", {**S, "point_names": [pts[0]],
                                               "restraint": [True, True, False, False, False, False]}, limit=150)
        show("p2", "assign_point_properties", {**S, "point_names": [pts[1]],
                                               "restraint": [False, True, False, False, False, False]}, limit=150)
    pattern(S, "PR")
    r = show("top pressure", "assign_special_load", {**S, "units": U, "load_type": "solid_surface_pressure",
                                                     "object_type": "solid", "names": ["CU"], "load_pattern": "PR",
                                                     "face": 6, "value": 100.0}, limit=500)
    check("SAP2000: surface pressure face 6 read back", ok(r) and r.get("not_kept_as_given") == [], r)
    pattern(S, "TMP")
    # refused: SAP2000 27.1 stores it but then stops every run on "Error in creating Analysis Model - Solid Load
    # Assigns" (diag_818); the refusal must leave the model without the load
    r = show("temperature (refused)", "assign_special_load", {**S, "units": U, "load_type": "solid_temperature",
                                                              "object_type": "solid", "names": ["CU"],
                                                              "load_pattern": "TMP", "value": 20.0},
             expect_error=True, limit=500)
    check("SAP2000: solid temperature refused with the measured reason", "Solid Load Assigns" in str(r), r)
    # solids carry no rotations, but the surface-spring links add rotational DOFs: without this SAP2000 warns
    # "unstable or ill-conditioned" (and stops on a message in its window)
    show("translations only", "set_analysis_options", {**S, "active_dof": ["UX", "UY", "UZ"]}, limit=300)
    run_only(S, ["PR"])
    d = show("disp", "get_results", {**S, "units": U, "result_type": "joint_displacements",
                                     "load_cases_or_combos": ["PR"], "max_rows": 500, "export": "none"}, limit=600)
    tops = [float(x.get("U3") or 0) for x in rows(d)]
    u = max(tops, key=abs) if tops else None
    print(f"INFO SAP2000: solid U3 values {sorted(set(round(t, 7) for t in tops))[:10]}", flush=True)
    check("SAP2000: top settlement p/k + p h/E = 0.010004", close(abs(u or 0), 0.010004, 2e-3), u)


def link_axes(sw):
    S = model(sw, "link")
    z = 3.0 if sw == "ETABS" else 0.0
    show("link property", "define_link_property", {**S, "units": U, "name": "LK", "type": "linear",
                                                   "stiffness": {"U1": 1000.0}}, limit=400)
    pr = show("points", "create_points", {**S, "units": U, "points": [{"xyz": [0, 0, z]}, {"xyz": [1, 0, z]}],
                                          "restraint": "fixed"}, limit=300)
    pn = pr["point_names"] if ok(pr) else ["", ""]
    r = show("link", "create_links", {**S, "property": "LK", "links": [{"point1": pn[0], "point2": pn[1],
                                                                        "name": "LKA"}]}, limit=400)
    ln = (r.get("created") or [{}])[0].get("name") if ok(r) else None
    r = show("link axes", "assign_link_local_axes", {**S, "link_names": [ln] if ln else [], "angle": 30.0}, limit=400)
    check(f"{sw}: link local axis 30 deg read back", ok(r) and r.get("not_kept_as_given") == [], r)


def run(sw):
    if sw == "SAFE":
        added_mass(sw)
        orthotropic_plane(sw)
        return
    partial_fixity(sw)
    added_mass(sw)
    orthotropic_plane(sw)
    link_axes(sw)
    if sw == "SAP2000":
        line_spring(sw)
        pdelta(sw)
        asolid(sw)
        solid_spring(sw)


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
