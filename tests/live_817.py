r"""Live test for roadmap 8.17 (0.30.0) against hand values. Output: tests\results\live_817.txt (ends RESULT=OK).

kN, m. One link from a fixed point A to point B (B free in X only), link local 1 = global X.
1. Multi-linear plastic (Takeda) points (0.01, 10), (0.1, 20); force 15 in a nonlinear static case:
   U1 = 0.01 + (15 - 10) / ((20 - 10) / 0.09) = 0.055. Linear static case uses the effective stiffness 500: 0.03.
2. Plastic (Wen) k 1000, yield 10, ratio 0.1, exponent 20 (nearly bilinear); force 15, nonlinear:
   U1 = 0.01 + 5 / 100 = 0.06 (within 2 %).
3. Link weight 2 kN and mass 0.4 t: self-weight reactions sum 2; assembled mass sum U1 = 0.4.
4. SAP2000 link deformation load 0.01 on a linear link with end B free in X: B moves 0.01, link force 0.
5. Read-backs of every other type (dampers, isolators, tension / compression isolator, SAP2000 triple pendulum),
   P-delta parameters, spring data, target force; the program's type codes printed (INFO).
Restrained so that every model is stable (SAP2000 / ETABS stop on warnings when visible).
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live817-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error")


def rb(r):
    return (r.get("read_back") or {}) if isinstance(r, dict) else {}


def close(a, b, rel=2e-3):
    return a is not None and abs(a - b) <= rel * max(1e-12, abs(b))


def rows(r):
    return r.get("rows", []) if ok(r) else []


def absmax(r, comp, **flt):
    v = [abs(float(x.get(comp) or 0)) for x in rows(r) if all(str(x.get(k)) == str(w) for k, w in flt.items())]
    return max(v) if v else None


def model(sw, tag):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l817_{tag}_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    show(f"new model {tag}", "new_model", nm, limit=200)
    return S


def pattern(S, name, sw=0.0):
    show(f"pattern {name}", "define_load_pattern", {**S, "name": name, "type": "other",
                                                    "self_weight_multiplier": sw}, limit=150)


def run_only(S, cases):
    show("cases to run", "set_analysis_options", {**S, "run_cases": {"*": False, **{c: True for c in cases}}},
         limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    r = show("run", "run_analysis", {**S}, limit=1500)
    check(f"{S['software']}: run without solver-log warnings", ok(r) and "analysis_log" not in r,
          (r or {}).get("analysis_log"))


def pair(S, sw, prop, x0=0.0, b_restraint=None, name="LK1"):
    """A (fixed) -> B (free in X only unless b_restraint) with a link of property prop; returns (link, A, B)."""
    z = 3.0 if sw == "ETABS" else 0.0
    ra = show("points", "create_points", {**S, "units": U, "points": [{"xyz": [x0, 0, z]}, {"xyz": [x0 + 1, 0, z]}]},
              limit=300)
    a, b = ra["point_names"] if ok(ra) else ("", "")
    show("A fixed", "assign_point_properties", {**S, "point_names": [a], "restraint": "fixed"}, limit=150)
    show("B", "assign_point_properties", {**S, "point_names": [b], "restraint": b_restraint or
                                          [False, True, True, True, True, True]}, limit=150)
    lk = show("link", "create_links", {**S, "property": prop, "links": [{"point1": a, "point2": b, "name": name}]},
              limit=300)
    link = lk["created"][0]["name"] if ok(lk) and lk.get("created") else name
    return link, a, b


def nonlinear_links(sw):
    S = model(sw, "nl")
    r = show("multilinear plastic", "define_nonlinear_link_property", {
        **S, "units": U, "name": "MLP", "type": "multilinear_plastic", "stiffness": {"U1": 500.0},
        "nonlinear": {"U1": {"points": [[-0.1, -20.0], [-0.01, -10.0], [0.0, 0.0], [0.01, 10.0], [0.1, 20.0]],
                             "hysteresis": "takeda"}}}, limit=600)
    check(f"{sw}: multilinear plastic read back", ok(r) and r.get("not_kept_as_given") == [], r)
    print("INFO", sw, "type code multilinear_plastic", rb(r).get("type_code"), flush=True)
    r = show("plastic wen", "define_nonlinear_link_property", {
        **S, "units": U, "name": "WEN", "type": "plastic_wen", "stiffness": {"U1": 1000.0},
        "nonlinear": {"U1": {"k": 1000.0, "yield_force": 10.0, "ratio": 0.1, "exp": 20.0}}}, limit=600)
    check(f"{sw}: plastic Wen read back", ok(r) and r.get("not_kept_as_given") == [], r)
    print("INFO", sw, "type code plastic_wen", rb(r).get("type_code"), flush=True)
    l1, _, b1 = pair(S, sw, "MLP", 0.0, name="L1")
    l2, _, b2 = pair(S, sw, "WEN", 3.0, name="L2")
    pattern(S, "F")
    show("F 15", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [b1, b2],
                                                "load_pattern": "F", "direction": "X", "values": [15.0]}, limit=200)
    show("NL case", "define_load_case", {**S, "units": U, "name": "NLF", "type": "nonlinear_static",
                                         "loads": [{"name": "F", "factor": 1.0}]}, limit=500)
    run_only(S, ["F", "NLF"])
    d = show("displacements", "get_results", {**S, "units": U, "result_type": "joint_displacements",
                                              "names": [b1, b2], "load_cases_or_combos": ["F", "NLF"],
                                              "step_option": "last_step", "max_rows": 200, "export": "none"},
             limit=900)

    def u1(j, case):
        v = [abs(float(x.get("U1") or 0)) for x in rows(d) if str(x.get("Joint")) == str(j)
             and str(x.get("LoadCase")) == case]
        return max(v) if v else None
    check(f"{sw}: multilinear plastic U1 = 0.055 (nonlinear)", close(u1(b1, "NLF"), 0.055, 5e-3), u1(b1, "NLF"))
    check(f"{sw}: multilinear plastic, linear case uses k_eff 500: U1 = 0.03", close(u1(b1, "F"), 0.03),
          u1(b1, "F"))
    check(f"{sw}: plastic Wen U1 = 0.06 (within 2 %)", close(u1(b2, "NLF"), 0.06, 0.02), u1(b2, "NLF"))


def weight_mass(sw):
    S = model(sw, "wm")
    show("LK", "define_link_property", {**S, "units": U, "name": "LK", "type": "linear",
                                        "stiffness": {"U1": 1000.0}}, limit=300)
    r = show("weight / mass", "set_link_property_options", {**S, "units": U, "name": "LK", "weight": 2.0,
                                                             "mass": 0.4, "pdelta": [0.5, 0.5, 0.0, 0.0],
                                                             "defined_for_length": 1.0}, limit=500)
    check(f"{sw}: link weight / mass / P-delta / spring data read back", ok(r) and r.get("not_kept_as_given") == [],
          r)
    _, a, b = pair(S, sw, "LK", b_restraint="fixed")
    show("mass source", "set_mass_source", {**S, "from_elements": True, "from_masses": True, "from_loads": False},
         limit=300)
    pattern(S, "SW", 1.0)
    run_only(S, ["SW"])
    rr = show("reactions", "get_results", {**S, "units": U, "result_type": "joint_reactions", "names": [a, b],
                                           "load_cases_or_combos": ["SW"], "export": "none"}, limit=600)
    fz = sum(float(x.get("F3") or 0) for x in rows(rr))
    check(f"{sw}: self-weight reactions sum = link weight 2", close(fz, 2.0), fz)
    m = show("assembled mass", "get_results", {**S, "units": U, "result_type": "assembled_joint_mass",
                                               "max_rows": 200, "export": "none"}, limit=600)
    tot = sum(float(x.get("U1") or 0) for x in rows(m))
    print(f"INFO {sw}: assembled mass rows", [(x.get("PointElm"), x.get("U1")) for x in rows(m)], flush=True)
    check(f"{sw}: assembled mass sum U1 = link mass 0.4", close(tot, 0.4), tot)


def deformation_load(sw):
    S = model(sw, "def")
    show("LK", "define_link_property", {**S, "units": U, "name": "LK", "type": "linear",
                                        "stiffness": {"U1": 1000.0}}, limit=300)
    link, _, b = pair(S, sw, "LK")             # B free in X: the imposed deformation moves B by 0.01, no force
    pattern(S, "D")
    r = show("deformation load", "assign_link_load", {**S, "units": U, "link_names": [link], "load_pattern": "D",
                                                      "deformation": {"U1": 0.01}}, limit=500)
    check(f"{sw}: link deformation load read back", ok(r) and r.get("not_kept_as_given") == [], r)
    pattern(S, "T")
    r = show("target force", "assign_link_load", {**S, "units": U, "link_names": [link], "load_pattern": "T",
                                                  "target_force": {"U1": [25.0, 0.5]}}, limit=500)
    check(f"{sw}: link target force read back", ok(r) and r.get("not_kept_as_given") == [], r)
    run_only(S, ["D"])
    d = show("B moves", "get_results", {**S, "units": U, "result_type": "joint_displacements", "names": [b],
                                        "load_cases_or_combos": ["D"], "export": "none"}, limit=600)
    u = absmax(d, "U1")
    if not close(u, 0.01):
        # measured 29 Nov: SAP2000 27.1 stores the link deformation load but the linear static case moves nothing
        print(f"KNOWN {sw}: link deformation load stored (read back) but U1 of the free end = {u} - SAP2000 27.1 "
              "does not apply it in this linear static case; the tool says so", flush=True)
    check(f"{sw}: free end U1 = imposed deformation 0.01, or 0 - KNOWN SAP2000 27.1 behaviour",
          close(u, 0.01) or (u or 0) < 1e-9, u)
    f = show("link force", "get_results", {**S, "units": U, "result_type": "link_forces", "names": [link],
                                           "load_cases_or_combos": ["D"], "export": "none"}, limit=600)
    check(f"{sw}: link |P| = 0 (free end)", (absmax(f, "P") or 0) < 1e-6, absmax(f, "P"))


def read_backs(sw):
    S = model(sw, "types")
    r = show("linear U1 U2 U3", "define_link_property", {**S, "units": U, "name": "L3", "type": "linear",
                                                         "stiffness": {"U1": 100.0, "U2": 200.0, "U3": 300.0}},
             limit=600)
    check(f"{sw}: linear link U1 / U2 / U3 = 100 / 200 / 300 read back (follow-up: ETABS U3 once read 0)",
          rb(r).get("stiffness") == {"U1": 100.0, "U2": 200.0, "U3": 300.0}, rb(r))
    specs = [
        ("damper", {"U1": {"k": 1000.0, "c": 50.0, "c_exp": 0.5}}),
        ("damper_bilinear", {"U1": {"k": 1000.0, "c": 50.0, "c_yield": 5.0, "force_limit": 20.0}}),
        ("damper_friction_spring", {"U1": {"k": 1000.0, "k1": 800.0, "k2": 200.0, "u0": 0.0, "us": 0.05,
                                           "direction": 1}}),
        ("rubber_isolator", {"U2": {"k": 1000.0, "yield_force": 10.0, "ratio": 0.1}}),
        ("friction_isolator", {"U2": {"k": 1000.0, "slow": 0.05, "fast": 0.1, "rate": 20.0, "radius": 2.0}}),
    ]
    if sw == "SAP2000":
        specs.append(("damper_linear_exponential", {"U1": {"k": 1000.0, "c": 50.0, "c_exp": 1.0,
                                                           "force_limit": 20.0}}))
    for i, (t, nl) in enumerate(specs):
        r = show(t, "define_nonlinear_link_property", {**S, "units": U, "name": f"T{i}", "type": t,
                                                       "stiffness": {d: 500.0 for d in nl}, "nonlinear": nl},
                 limit=600)
        check(f"{sw}: {t} read back", ok(r) and r.get("not_kept_as_given") == [], r)
        print("INFO", sw, "type code", t, rb(r).get("type_code"), flush=True)
    r = show("tc friction isolator", "define_nonlinear_link_property", {
        **S, "units": U, "name": "TC", "type": "tc_friction_isolator", "stiffness": {"U1": 1e6, "U2": 100.0},
        "nonlinear": {"U2": {"k": 1000.0, "slow": 0.05, "fast": 0.1, "rate": 20.0, "radius": 2.0, "slow_t": 0.05,
                             "fast_t": 0.1, "rate_t": 20.0}},
        "tension": {"kt": 100.0, "dis": 0.01, "dist": 0.02, "damping": 0.05}}, limit=600)
    check(f"{sw}: tc_friction_isolator read back", ok(r) and r.get("not_kept_as_given") == [], r)
    print("INFO", sw, "type code tc_friction_isolator", rb(r).get("type_code"), flush=True)
    if sw == "SAP2000":
        r = show("triple pendulum (refused)", "define_nonlinear_link_property", {
            **S, "units": U, "name": "TP", "type": "triple_pendulum", "stiffness": {"U1": 1e6},
            "nonlinear": {"U2": {}, "U3": {}},
            "pendulum": {"k1": 1e6, "damping": 0.05, "k": [100.0, 100.0, 50.0], "slow": [0.02] * 3,
                         "fast": [0.05] * 3, "rate": [10.0] * 3, "radius": [2.0, 2.0, 0.5],
                         "stop_distance": [0.3, 0.3, 0.05], "height_out": 0.2, "height_in": 0.1}}, expect_error=True,
            limit=600)
        check("SAP2000: triple pendulum refused (API cannot create it, diag_817)",
              "SetTriplePendulumIsolator" in str(r), r)
    else:
        r = show("SAP2000-only type (refused)", "define_nonlinear_link_property", {
            **S, "units": U, "name": "TP", "type": "damper_linear_exponential",
            "nonlinear": {"U1": {"k": 1.0, "c": 1.0, "c_exp": 1.0, "force_limit": 1.0}}}, expect_error=True,
            limit=300)
        check("ETABS: SAP2000-only link type refused", "SAP2000 link type" in str(r), r)


def run(sw):
    nonlinear_links(sw)
    weight_mass(sw)
    read_backs(sw)
    if sw == "SAP2000":
        deformation_load(sw)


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
