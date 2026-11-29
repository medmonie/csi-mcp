r"""Live test for roadmap 8.8 (0.27.0): typed results checked against hand values. Not run yet when written.
Output: tests\results\live_88.txt (ends RESULT=OK).

1. Links, generalized displacement, assembled mass, velocity / acceleration (SAP2000, ETABS):
   cantilever K (0.3 x 0.5, L 3, E 2.5e7, nu 0.2, own mass 0) fixed at the base with a tip mass m = 100 t, and a
   linear link (U1 stiffness kL = 10000 kN/m) from the tip to a fixed anchor 1 m away in X.
   kc = 1 / (L^3 / (3 EI) + L / (G As)) = 8510.3 kN/m; k = kc + kL.
   - static F = 100 kN in X at the tip: u = F / k; link |P| = kL u, |U1| = u; generalized displacement
     tip U1 - anchor U1 = u; assembled joint mass at the tip U1 = 100 t
   - linear direct-integration step load F (no damping): v_max = (F / k) w, a_max = F / m = 1 m/s2, w = sqrt(k / m);
     relative = absolute (no ground motion)
2. Shell joint forces (SAP2000, ETABS, SAFE): 2 x 2 m plate, corners pinned, q = 10 kN/m2:
   the joint forces of the area add up to q A = 40 kN.
3. Solid stresses (SAP2000): 1 m cube on rollers, 100 kN on the top face: S33 = -100 kPa, SVM = 100 kPa everywhere.
"""
import math
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live88-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"
E, NU = 2.5e7, 0.2
G = E / (2 * (1 + NU))
I33, AS = 0.3 * 0.5 ** 3 / 12, 0.125
L, M, F, KL = 3.0, 100.0, 100.0, 10000.0
KC = 1 / (L ** 3 / (3 * E * I33) + L / (G * AS))


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def close(a, b, rel=1e-3):
    return a is not None and abs(a - b) <= rel * max(1e-12, abs(b))


def rows(r):
    return r.get("rows", []) if ok(r) else []


def res(S, label, rt, case, names=None, step="envelope", **kw):
    return show(label, "get_results", {**S, "units": U, "result_type": rt, "load_cases_or_combos": [case],
                                       **({"names": names} if names else {}), "step_option": step,
                                       "max_rows": 2000, "export": "none", **kw}, limit=900)


def absmax(r, comp, **match):
    vals = [abs(float(x.get(comp) or 0)) for x in rows(r) if all(str(x.get(k)) == str(v) for k, v in match.items())]
    return max(vals) if vals else None


def model(sw, tag, story=3.0):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l88_{tag}_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=story, spacing_x=6.0, spacing_y=6.0)
    show(f"new model {tag}", "new_model", nm, limit=200)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": E, "poisson": NU,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=150)
    return S


def pattern(S, name):
    show(f"pattern {name}", "define_load_pattern", {**S, "units": U, "name": name, "type": "other",
                                                    "self_weight_multiplier": 0.0}, limit=120)


def part1(sw):
    S = model(sw, "links")
    show("BM", "define_frame_section", {**S, "units": U, "name": "BM", "shape": "rectangle", "material": "C",
                                        "depth": 0.5, "width": 0.3, "modifiers": [1, 1, 1, 1, 1, 1, 0, 0]}, limit=150)
    rk = show("cantilever", "create_frames", {**S, "units": U, "section": "BM",
                                              "frames": [{"start": [0, 0, 0], "end": [0, 0, L], "name": "K"}]},
              limit=300)
    kb, kt = rk["created"][0]["points"] if ok(rk) else ("", "")
    show("base", "assign_point_properties", {**S, "point_names": [kb], "restraint": "fixed"}, limit=150)
    ra = show("anchor", "create_points", {**S, "units": U, "points": [{"xyz": [1.0, 0, L], "name": "ANC"}],
                                          "restraint": "fixed"}, limit=200)
    anc = ra["point_names"][0] if ok(ra) else "ANC"
    show("tip mass", "assign_point_properties", {**S, "units": U, "point_names": [kt],
                                                 "mass": [M, M, M, 0, 0, 0]}, limit=200)
    show("mass source", "set_mass_source", {**S, "from_elements": True, "from_masses": True, "from_loads": False},
         limit=300)
    show("link property", "define_link_property", {**S, "units": U, "name": "LK", "type": "linear",
                                                   "stiffness": {"U1": KL}}, limit=300)
    lk = show("link", "create_links", {**S, "property": "LK", "links": [{"point1": kt, "point2": anc,
                                                                        "name": "LK1"}]}, limit=300)
    link = lk["created"][0]["name"] if ok(lk) and lk.get("created") else "LK1"
    r = show("generalized displacement", "define_generalized_displacement",
             {**S, "name": "GD1", "points": [{"point": kt, "factors": [1, 0, 0, 0, 0, 0]},
                                             {"point": anc, "factors": [-1, 0, 0, 0, 0, 0]}]}, limit=500)
    check("GD1 read back", ok(r) and "not_kept_as_given" not in r, r)
    pattern(S, "F")
    show("tip force", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [kt],
                                                     "load_pattern": "F", "direction": "X", "values": [F]})
    show("STEP", "define_function", {**S, "units": U, "name": "STEP", "kind": "time_history",
                                     "points": [[0.0, 1.0], [10.0, 1.0]]}, limit=300)
    r = show("THL", "define_advanced_load_case", {**S, "units": U, "name": "THL", "type": "linear_direct_history",
                                                  "loads": [{"name": "F", "function": "STEP"}], "steps": 600,
                                                  "step_size": 0.0025,
                                                  "integration": {"method": "newmark", "gamma": 0.5, "beta": 0.25},
                                                  "damping": {"method": "mass_stiffness"}}, limit=800)
    check("THL defined", ok(r), r)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)

    k = KC + KL
    u = F / k
    r = res(S, "link forces F", "link_forces", "F", [link])
    check(f"link |P| = kL u = {KL * u:.4f}", close(absmax(r, "P"), KL * u), absmax(r, "P"))
    r = res(S, "link deformations F", "link_deformations", "F", [link])
    check(f"link |U1| = u = {u:.6e}", close(absmax(r, "U1"), u), absmax(r, "U1"))
    r = res(S, "link joint forces F", "link_joint_forces", "F", [link])
    check("link joint |F1| = kL u", close(absmax(r, "F1"), KL * u), absmax(r, "F1"))
    r = res(S, "generalized displacement F", "generalized_displacements", "F", ["GD1"])
    check(f"GD1 = u = {u:.6e}", close(absmax(r, "Value"), u), rows(r)[:3])
    r = res(S, "assembled mass", "assembled_joint_mass", "F", [kt])
    check("assembled mass at the tip U1 = 100 t", close(absmax(r, "U1", PointElm=kt), M) or
          close(absmax(r, "U1"), M), rows(r)[:3])
    w = math.sqrt(k / M)
    rv = res(S, "velocity THL", "joint_velocities", "THL", [kt])
    check(f"v_max = (F / k) w = {u * w:.5f} (within 1 %)", close(absmax(rv, "U1"), u * w, 0.01), absmax(rv, "U1"))
    ra_ = res(S, "acceleration THL", "joint_accelerations", "THL", [kt])
    check("a_max = F / m = 1.0 m/s2 (within 1 %)", close(absmax(ra_, "U1"), F / M, 0.01), absmax(ra_, "U1"))
    rva = res(S, "absolute velocity THL", "joint_velocities_absolute", "THL", [kt])
    check("absolute velocity = relative (no ground motion)", close(absmax(rva, "U1"), absmax(rv, "U1"), 1e-6),
          (absmax(rva, "U1"), absmax(rv, "U1")))
    raa = res(S, "absolute acceleration THL", "joint_accelerations_absolute", "THL", [kt])
    check("absolute acceleration = relative", close(absmax(raa, "U1"), absmax(ra_, "U1"), 1e-6),
          (absmax(raa, "U1"), absmax(ra_, "U1")))


def part2(sw):
    S = model(sw, "plate")
    z = 3.0 if sw == "ETABS" else 0.0
    kind = {"SAP2000": "shell_thin", "ETABS": "slab", "SAFE": "slab"}[sw]
    show("slab", "define_area_section", {**S, "units": U, "name": "SL", "kind": kind, "material": "C",
                                         "thickness": 0.2}, limit=100)
    ar = show("area", "create_areas", {**S, "units": U, "section": "SL",
                                       "areas": [{"points": [[0, 0, z], [2, 0, z], [2, 2, z], [0, 2, z]]}]}, limit=300)
    an, pts = (ar["created"][0]["name"], ar["created"][0]["points"]) if ok(ar) else ("?", [])
    show("corners pinned", "assign_point_properties", {**S, "point_names": pts, "restraint": "pinned"}, limit=150)
    pattern(S, "Q")
    show("q", "assign_area_load", {**S, "units": U, "area_names": [an], "load_pattern": "Q", "load_type": "uniform",
                                   "value": 10.0})
    show("only Q runs", "set_analysis_options", {**S, "run_cases": {"*": False, "Q": True}}, limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)
    r = res(S, "area joint forces Q", "area_joint_forces", "Q", [an])
    total = sum(float(x.get("F3") or 0) for x in rows(r) if x.get("LoadCase") == "Q")
    check("shell joint forces add up to q A = 40 kN", close(abs(total), 40.0), (total, len(rows(r))))


def part3(sw):
    S = model(sw, "solid")
    show("solid property", "define_solid_property", {**S, "name": "SOL", "material": "C"}, limit=300)
    cube = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]]
    so = show("solid", "create_solids", {**S, "units": U, "solid_property": "SOL",
                                         "solids": [{"points": cube, "name": "S1"}]}, limit=1000)
    cr = so.get("created", []) if ok(so) else []
    if not cr:
        check("solid created", False, so)
        return
    pts = cr[0]["points"]
    for pt, r in zip(pts[:4], ([1, 1, 1], [0, 1, 1], [1, 0, 1], [0, 0, 1])):
        show(f"support {pt}", "assign_point_properties",
             {**S, "point_names": [pt], "restraint": [bool(v) for v in r] + [False] * 3}, limit=150)
    pattern(S, "P")
    show("top", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": pts[4:],
                                               "load_pattern": "P", "values": [0, 0, -25, 0, 0, 0]}, limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)
    r = res(S, "solid stresses P", "solid_stresses", "P", ["S1"])
    s33 = [float(x.get("S33") or 0) for x in rows(r)]
    check("S33 = -100 kPa at every joint", s33 and all(close(v, -100.0) for v in s33), s33)
    check("SVM = 100 kPa", close(absmax(r, "SVM"), 100.0), absmax(r, "SVM"))
    r = res(S, "solid joint forces P", "solid_joint_forces", "P", ["S1"])
    tot = sum(float(x.get("F3") or 0) for x in rows(r) if str(x.get("PointElm")) in set(pts[4:]))
    check("solid joint forces on the 4 top joints add up to 100 kN (the joint loads)", close(abs(tot), 100.0), tot)


def run(sw):
    if sw != "SAFE":
        part1(sw)
    part2(sw)
    if sw == "SAP2000":
        part3(sw)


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
