r"""Live test for roadmap 8.19 (0.28.0): further result types and design forces against hand values.
Output: tests\results\live_819.txt (ends RESULT=OK).

1. Layered shells (SAP2000, ETABS, SAFE): cantilever strip L 4 m x b 1 m, two linear layers 0.1 m (E 2.5e7,
   nu 0, 2 integration points each), tip moment M0 = 10 kNm (pure bending, constant M):
   |S11| max = M0 z / I at the outer integration point z = 0.05 + 0.05 / sqrt(3) = 0.078868 m, I = b t^3 / 12
   -> 1183.0 kPa. Absolute joint displacements = relative ones (no ground motion). Layer strains: not offered
   (first run 29 Nov: SAP2000 AreaStrainShellLayered returned the stresses, ETABS / SAFE return code 1).
2. Modal load participation (SAP2000, ETABS): cantilever (own mass 0) with a tip mass, 3 eigen modes:
   acceleration UX static and dynamic participation 100 %.
3. Design forces (SAP2000, ETABS): simply supported W-shape beam 8 m, w = 20 kN/m, combination C1 = 1.0 W, AISC 360-16
   (test values, as a designer would give them): beam design forces |M3| max = w L^2 / 8 = 160 kNm, |V2| max =
   w L / 2 = 80 kN, combination C1 (ETABS names it 'C1 - 1').
4. Panel zones (SAP2000, ETABS): portal with a panel zone (column + doubler) at a beam-column joint, lateral load:
   panel_zone_forces / panel_zone_deformations answer rows (read only: no hand value).
section_cuts_design is not checked here (needs a section cut; covered offline).
"""
import math
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live819-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"
E, L, B, T, M0 = 2.5e7, 4.0, 1.0, 0.2, 10.0
Z_IP = 0.05 + 0.05 / math.sqrt(3)
S11 = M0 * Z_IP / (B * T ** 3 / 12)


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def close(a, b, rel=2e-3):
    return a is not None and abs(a - b) <= rel * max(1e-12, abs(b))


def rows(r):
    return r.get("rows", []) if ok(r) else []


def absmax(r, comp):
    vals = [abs(float(x.get(comp) or 0)) for x in rows(r)]
    return max(vals) if vals else None


def model(sw, tag, story=3.0, spacing=6.0):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l819_{tag}_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=story, spacing_x=spacing, spacing_y=spacing)
    show(f"new model {tag}", "new_model", nm, limit=200)
    return S


def run_only(S, cases):
    show("cases to run", "set_analysis_options", {**S, "run_cases": {"*": False, **{c: True for c in cases}}},
         limit=300)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)


def layered(sw):
    S = model(sw, "layered")
    z = 3.0 if sw == "ETABS" else 0.0          # ETABS holds joints at the Base level fixed
    show("CA", "define_material", {**S, "units": U, "name": "CA", "type": "concrete", "E": E, "poisson": 0.0,
                                   "unit_weight": 0.0, "fc": 30000.0}, limit=200)
    lay = [{"name": n, "distance": d, "thickness": 0.1, "behaviour": "shell", "material": "CA", "angle": 0.0,
            "integration_points": 2, "s11": "linear", "s22": "linear", "s12": "linear"}
           for n, d in (("TOP", 0.05), ("BOT", -0.05))]
    r = show("layered", "define_layered_shell", {**S, "units": U, "name": "LUNI", "layers": lay}, limit=800)
    check(f"{sw}: layered section read back", ok(r) and not r.get("not_kept_as_given"), r)
    areas = [{"points": [[0.5 * i, 0, z], [0.5 * (i + 1), 0, z], [0.5 * (i + 1), B, z], [0.5 * i, B, z]]}
             for i in range(8)]
    r = show("strip", "create_areas", {**S, "units": U, "section": "LUNI", "areas": areas}, limit=300)
    pts = sorted({p for a in (r.get("created", []) if ok(r) else []) for p in a["points"]})
    sap = bridge.sap_model(sw)
    xyz = {p: com(lambda p=p: sap.PointObj.GetCoordCartesian(p))[:3] for p in pts}
    root = [p for p, c in xyz.items() if abs(c[0]) < 1e-6]
    tip = [p for p, c in xyz.items() if abs(c[0] - L) < 1e-6]
    show("fix root", "assign_point_properties", {**S, "point_names": root, "restraint": "fixed"}, limit=200)
    show("pattern", "define_load_pattern", {**S, "name": "MT", "type": "other", "self_weight_multiplier": 0},
         limit=200)
    show("tip moment", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": tip,
                                                      "load_pattern": "MT", "direction": "MY",
                                                      "values": [M0 / max(1, len(tip))]}, limit=200)
    run_only(S, ["MT"])
    q = {**S, "units": U, "load_cases_or_combos": ["MT"], "max_rows": 2000, "export": "none"}
    rs = show("layered stresses", "get_results", {**q, "result_type": "area_stresses_layered"}, limit=900)
    s = absmax(rs, "S11")
    print(f"INFO {sw}: |S11| max {s} (hand {S11:.4f}); layers {sorted({x.get('Layer') for x in rows(rs)})}",
          flush=True)
    check(f"{sw}: layered |S11| max = M0 z / I = {S11:.1f} kPa", close(s, S11), s)
    re_ = show("layered strains refused", "get_results", {**q, "result_type": "area_strains_layered"},
               expect_error=True, limit=400)
    check(f"{sw}: area_strains_layered is not offered (API answers stresses / fails, first run 29 Nov)", not ok(re_),
          re_)
    rel = show("relative", "get_results", {**q, "result_type": "joint_displacements", "names": tip}, limit=900)
    ab = show("absolute", "get_results", {**q, "result_type": "joint_displacements_absolute", "names": tip},
              limit=900)
    a, b = absmax(rel, "U3"), absmax(ab, "U3")
    check(f"{sw}: absolute tip U3 = relative tip U3 (static case)", a and close(b, a, 1e-9), (a, b))


def modal(sw):
    S = model(sw, "modal")
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": E, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=150)
    show("BM", "define_frame_section", {**S, "units": U, "name": "BM", "shape": "rectangle", "material": "C",
                                        "depth": 0.5, "width": 0.3, "modifiers": [1, 1, 1, 1, 1, 1, 0, 0]}, limit=150)
    rk = show("cantilever", "create_frames", {**S, "units": U, "section": "BM",
                                              "frames": [{"start": [0, 0, 0], "end": [0, 0, 3.0], "name": "K"}]},
              limit=300)
    kb, kt = rk["created"][0]["points"] if ok(rk) else ("", "")
    show("base", "assign_point_properties", {**S, "point_names": [kb], "restraint": "fixed"}, limit=150)
    show("tip mass", "assign_point_properties", {**S, "units": U, "point_names": [kt],
                                                 "mass": [100.0, 100.0, 100.0, 0, 0, 0]}, limit=200)
    show("mass source", "set_mass_source", {**S, "from_elements": True, "from_masses": True, "from_loads": False},
         limit=300)
    show("modes", "define_load_case", {**S, "units": U, "name": "EIG", "type": "modal_eigen", "max_modes": 3},
         limit=300)
    run_only(S, ["EIG"])
    r = show("modal load participation", "get_results", {**S, "result_type": "modal_load_participation",
                                                         "max_rows": 200, "export": "none"}, limit=1500)
    ux = [x for x in rows(r) if str(x.get("LoadCase")) == "EIG" and str(x.get("Item")).upper() == "UX"]
    st = float(ux[0]["Static"]) if ux else None
    dy = float(ux[0]["Dynamic"]) if ux else None
    check(f"{sw}: UX static participation 100 %", close(st, 100.0, 1e-3), ux)
    check(f"{sw}: UX dynamic participation 100 %", close(dy, 100.0, 1e-3), ux)


def design_forces(sw):
    S = model(sw, "dforces", spacing=8.0)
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
    check(f"{sw}: AISC 360-16 and C1 set (test values)", ok(r), r)
    run_only(S, ["WL"])
    show("design", "run_design", {**S, "kind": "steel_frame"}, limit=1500)
    r = show("design forces", "get_design_forces", {**S, "units": U, "kind": "beam", "names": [b], "combos": ["C1"],
                                                    "max_rows": 200}, limit=1500)
    m3, v2 = absmax(r, "M3"), absmax(r, "V2")
    check(f"{sw}: beam design |M3| max = w L^2 / 8 = 160", close(m3, 160.0), m3)
    check(f"{sw}: beam design |V2| max = w L / 2 = 80", close(v2, 80.0), v2)
    names = [c.rsplit(" - ", 1)[0] for c in (r.get("combinations") or [])] if ok(r) else []
    check(f"{sw}: design forces name C1 (ETABS: 'C1 - 1')", names == ["C1"], r.get("combinations"))
    all_ = show("design forces, all beams", "get_design_forces", {**S, "units": U, "kind": "beam"}, limit=900)
    check(f"{sw}: all beams (group call) includes {b}", ok(all_) and any(x["Frame"] == b for x in rows(all_)), all_)


def panel_zone(sw):
    S = model(sw, "pz", story=3.0, spacing=6.0)
    z0 = 0.0
    show("W", "define_frame_section", {**S, "units": U, "name": "W", "shape": "i_section", "material": "A992Fy50",
                                       "depth": 0.4, "width": 0.18, "flange_thickness": 0.012, "web_thickness": 0.008},
         limit=300)
    r = show("portal", "create_frames", {**S, "units": U, "section": "W", "frames": [
        {"start": [0, 0, z0], "end": [0, 0, 3.0], "name": "C1"}, {"start": [6, 0, z0], "end": [6, 0, 3.0], "name": "C2"},
        {"start": [0, 0, 3.0], "end": [6, 0, 3.0], "name": "B1"}]}, limit=600)
    cr = r.get("created", []) if ok(r) else []
    pts = {c["name"]: c["points"] for c in cr}
    base = [pts[c][0] for c in pts if c.startswith("C")] if cr else []
    top = pts.get("C1", ["", ""])[1] if cr else ""
    show("bases", "assign_point_properties", {**S, "point_names": base, "restraint": "fixed"}, limit=150)
    r = show("panel zone", "assign_panel_zone", {**S, "units": U, "point_names": [top], "property": "column",
                                                 "doubler_thickness": 0.01}, limit=800)
    check(f"{sw}: panel zone assigned", ok(r), r)
    show("H pattern", "define_load_pattern", {**S, "name": "H", "type": "other", "self_weight_multiplier": 0.0},
         limit=150)
    show("H", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [top],
                                             "load_pattern": "H", "direction": "X", "values": [50.0]}, limit=300)
    run_only(S, ["H"])
    q = {**S, "units": U, "load_cases_or_combos": ["H"], "max_rows": 200, "export": "none"}
    f = show("panel zone forces", "get_results", {**q, "result_type": "panel_zone_forces"}, limit=900)
    d = show("panel zone deformations", "get_results", {**q, "result_type": "panel_zone_deformations"}, limit=900)
    print(f"INFO {sw}: panel zone forces {rows(f)[:4]}; deformations {rows(d)[:2]}", flush=True)
    check(f"{sw}: panel zone forces answer rows", ok(f) and len(rows(f)) > 0 and (absmax(f, "M3") or 0) > 0, f)
    check(f"{sw}: panel zone deformations answer rows", ok(d) and len(rows(d)) > 0, d)


def run(sw):
    layered(sw)
    if sw != "SAFE":
        modal(sw)
        design_forces(sw)
        panel_zone(sw)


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
