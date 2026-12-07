r"""Live test for roadmap 8.21: further frame shapes, auto-select lists, ribbed / waffle slabs, shell design settings.
Output: tests\results\live_821.txt (ends RESULT=OK). Usage: run_live_821.bat [SAP2000|ETABS|SAFE ...] [--hidden]

Per program, on a new blank model (kN, m, C; scratch files deleted at the end):
- every new shape the program offers is defined; the answer must not be an error; the type code the program gives
  it (PropFrame.GetTypeOAPI) is printed - it confirms the eFramePropType numbers in model_read.FRAME_PROP_TYPES;
- section areas against hand values where they are plain: plate t3 t2, rod pi d^2 / 4, trapezoid (t2 + t2b) t3 / 2,
  double angle 2 (t2 tf + (t3 - tf) tw), concrete box, cross and pipe, cold-formed pipe;
- an auto-select steel list (and aluminum / cold-formed in SAP2000, walls in ETABS / SAFE) read back;
- ribbed and waffle slabs (ETABS / SAFE) read back; shell design settings (all) and notional size (SAP2000).
Values are test values, not a design.
"""
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live821-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001
from csi_bridge import api_call  # noqa: E402

U = "kN_m_C"
EXT = {"SAP2000": ".sdb", "ETABS": ".edb", "SAFE": ".fdb"}
LETTER = {"SAP2000": "S", "ETABS": "E", "SAFE": "F"}
args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]

ST = "STL"
CO = "CON"
# shape -> (parameters, hand area or None)
SHAPES = {
    "double_angle": ({"depth": 0.1, "width": 0.1, "flange_thickness": 0.01, "web_thickness": 0.01,
                      "distance": 0.012}, 2 * ((0.1 - 0.012) / 2 * 0.01 + (0.1 - 0.01) * 0.01)),
    # width = overall width of the pair: each angle's leg is (t2 - distance) / 2 (live_821, 7 Dec: 0.00268 in all three)
    "double_channel": ({"depth": 0.2, "width": 0.075, "flange_thickness": 0.012, "web_thickness": 0.008,
                        "distance": 0.01}, None),
    "trapezoidal": ({"depth": 0.5, "width": 0.3, "bottom_width": 0.5}, (0.3 + 0.5) * 0.5 / 2),
    "cold_hat": ({"depth": 0.1, "width": 0.1, "web_thickness": 0.002, "lip_depth": 0.02}, None),
    "cold_z": ({"depth": 0.2, "width": 0.075, "web_thickness": 0.002, "lip_depth": 0.02, "lip_angle": 90}, None),
    "cold_box": ({"depth": 0.1, "width": 0.1, "web_thickness": 0.003}, None),
    "cold_i": ({"depth": 0.2, "width": 0.1, "web_thickness": 0.003}, None),
    "cold_l": ({"depth": 0.1, "web_thickness": 0.003, "lip_depth": 0.015}, None),
    "cold_pipe": ({"depth": 0.1, "web_thickness": 0.003}, math.pi / 4 * (0.1 ** 2 - 0.094 ** 2)),
    "cold_t": ({"depth": 0.1, "width": 0.1, "web_thickness": 0.003}, None),
    "hybrid_i": ({"depth": 0.6, "width": 0.25, "flange_thickness": 0.02, "web_thickness": 0.012}, None),
    "concrete_box": ({"depth": 1.0, "width": 0.8, "flange_thickness": 0.2, "web_thickness": 0.15},
                     1.0 * 0.8 - 0.6 * 0.5),
    "concrete_cross": ({"depth": 0.8, "width": 0.8, "flange_thickness": 0.3, "web_thickness": 0.3},
                       0.8 * 0.3 + 0.3 * (0.8 - 0.3)),
    "concrete_l": ({"depth": 0.6, "width": 0.6, "flange_thickness": 0.2, "web_thickness": 0.2,
                    "web_thickness_tip": 0.2}, None),
    "concrete_pipe": ({"depth": 0.6, "web_thickness": 0.1}, math.pi / 4 * (0.6 ** 2 - 0.4 ** 2)),
    "concrete_tee": ({"depth": 0.6, "width": 1.0, "flange_thickness": 0.15, "web_thickness": 0.3,
                      "web_thickness_tip": 0.3}, None),
    "plate": ({"depth": 0.02, "width": 0.3}, 0.02 * 0.3),
    "rod": ({"depth": 0.05}, math.pi / 4 * 0.05 ** 2),
    "steel_angle": ({"depth": 0.1, "width": 0.1, "flange_thickness": 0.01, "web_thickness": 0.01,
                     "corner_radius": 0.012}, None),
    "steel_tee": ({"depth": 0.2, "width": 0.2, "flange_thickness": 0.015, "web_thickness": 0.01,
                   "corner_radius": 0.012}, None),
}
PROGRAMS = {"cold_box": "S", "cold_i": "S", "cold_l": "S", "cold_pipe": "S", "cold_t": "S", "hybrid_i": "S",
            "concrete_box": "EF", "concrete_cross": "EF", "concrete_l": "EF", "concrete_pipe": "EF",
            "concrete_tee": "EF", "plate": "EF", "rod": "EF", "steel_angle": "EF", "steel_tee": "EF"}
CONCRETE = {"concrete_box", "concrete_cross", "concrete_l", "concrete_pipe", "concrete_tee", "trapezoidal"}


def ok(r):
    return isinstance(r, dict) and not r.get("_error")


def run(sw):
    S = {"software": sw}
    show("new model", "new_model", {**S, "units": U, "file_path": str(OUT / f"l821_{sw}{EXT[sw]}"),
                                    "discard_open_model": True, "overwrite": True}, limit=200)
    show("steel", "define_material", {**S, "units": U, "name": ST, "type": "steel", "E": 2.0e8, "poisson": 0.3,
                                      "unit_weight": 77.0, "fy": 355000, "fu": 510000}, limit=200)
    show("concrete", "define_material", {**S, "units": U, "name": CO, "type": "concrete", "E": 2.6e7,
                                         "poisson": 0.2, "unit_weight": 25.0, "fc": 30000}, limit=200)
    show("rebar", "define_material", {**S, "units": U, "name": "REB", "type": "rebar", "E": 2.0e8, "poisson": 0.3,
                                      "unit_weight": 77.0, "fy": 500000, "fu": 550000}, limit=200)
    sap = bridge.sap_model(sw)
    codes = {}
    for shape, (dims, area) in SHAPES.items():
        if LETTER[sw] not in PROGRAMS.get(shape, "ESF"):
            continue
        cold = shape.startswith("cold_")
        mat = CO if shape in CONCRETE else ST
        if cold and sw == "SAP2000":
            mat = "CF"
            if "CF" not in bridge.name_list(sap, "PropMaterial"):
                show("cold-formed material", "define_material", {**S, "units": U, "name": "CF", "type": "cold_formed",
                                                                 "E": 2.0e8, "poisson": 0.3, "unit_weight": 77.0},
                     limit=200)
        r = show(shape, "define_frame_section", {**S, "units": U, "name": f"X_{shape}", "shape": shape,
                                                 "material": mat, **dims}, limit=900)
        check(f"{sw} {shape} defined", ok(r), r if not ok(r) else "")
        try:
            t = com(lambda n=f"X_{shape}": api_call("PropFrame.GetTypeOAPI",
                                                    bridge.sap_model(sw).PropFrame.GetTypeOAPI, n))
        except Exception as exc:  # noqa: BLE001 - ETABS / SAFE: GetTypeOAPI answers 1 for a trapezoidal section
            print("GetTypeOAPI", shape, exc, flush=True)
            t = None
        codes[shape] = (int(t[0]) if t else None, (r.get("read_back") or {}).get("type") if ok(r) else None)
        got = ((r.get("read_back") or {}).get("properties") or {}).get("area") if ok(r) else None
        if area is not None:
            check(f"{sw} {shape} area {area:.6g}", got is not None and abs(got - area) <= 1e-6 + 1e-3 * area, got)
    print("TYPE CODES (shape: GetTypeOAPI, type name read back):", codes, flush=True)
    for shape, (code, name) in codes.items():
        check(f"{sw} {shape} has a type name (code {code})", name is not None and not str(name).isdigit(), name)
    # cover-plated I on an I section
    show("I section", "define_frame_section", {**S, "units": U, "name": "I400", "shape": "i_section", "material": ST,
                                               "depth": 0.4, "width": 0.2, "flange_thickness": 0.016,
                                               "web_thickness": 0.01}, limit=300)
    show("I section 2", "define_frame_section", {**S, "units": U, "name": "I300", "shape": "i_section",
                                                 "material": ST, "depth": 0.3, "width": 0.15,
                                                 "flange_thickness": 0.012, "web_thickness": 0.008}, limit=300)
    r = show("cover plated I", "define_frame_section", {**S, "units": U, "name": "CPI", "shape": "cover_plated_i",
                                                        "material": ST, "base_section": "I400",
                                                        "cover_top": {"thickness": 0.02, "width": 0.25},
                                                        "cover_bottom": {"thickness": 0.02, "width": 0.25}},
             limit=1200)
    check(f"{sw} cover plated I", ok(r), r)
    # auto-select lists
    r = show("auto steel", "define_auto_select_list", {**S, "name": "AUTO_STL", "sections": ["I300", "I400"]},
             limit=800)
    check(f"{sw} auto-select steel read back", ok(r) and sorted(r["read_back"]["sections"]) == ["I300", "I400"], r)
    g = show("auto read", "get_definition_details", {**S, "kind": "frame_sections", "names": ["AUTO_STL"]}, limit=900)
    check(f"{sw} auto-select list in get_definition_details", ok(g) and "auto_select" in str(g), g)
    if sw == "SAP2000":
        show("aluminum", "define_material", {**S, "units": U, "name": "AL", "type": "aluminum", "E": 6.9e7,
                                             "poisson": 0.33, "unit_weight": 26.6}, limit=200)
        show("al tube", "define_frame_section", {**S, "units": U, "name": "ALT", "shape": "tube", "material": "AL",
                                                 "depth": 0.1, "width": 0.1, "flange_thickness": 0.005,
                                                 "web_thickness": 0.005}, limit=300)
        show("al tube 2", "define_frame_section", {**S, "units": U, "name": "ALT2", "shape": "tube", "material": "AL",
                                                   "depth": 0.15, "width": 0.15, "flange_thickness": 0.005,
                                                   "web_thickness": 0.005}, limit=300)
        r = show("auto aluminum", "define_auto_select_list", {**S, "name": "AUTO_AL", "kind": "aluminum",
                                                              "sections": ["ALT", "ALT2"], "start_section": "ALT"},
                 limit=800)
        check("auto-select aluminum", ok(r), r)
        r = show("auto cold", "define_auto_select_list", {**S, "name": "AUTO_CF", "kind": "cold_formed",
                                                          "sections": ["X_cold_box", "X_cold_i"]}, limit=800)
        check("auto-select cold-formed", ok(r), r)
    else:
        for n, t in (("W200", 0.2), ("W300", 0.3)):
            show(f"wall {n}", "define_area_section", {**S, "units": U, "name": n, "kind": "wall", "material": CO,
                                                      "thickness": t}, limit=200)
        r = show("auto walls", "define_auto_select_list", {**S, "name": "AUTO_W", "kind": "wall",
                                                           "sections": ["W200", "W300"]}, limit=800)
        check(f"{sw} wall auto-select list", ok(r), r)
        for kind, extra in (("ribbed", {"rib_spacing": 0.6}), ("waffle", {"rib_spacing": 0.9, "rib_spacing_2": 0.9})):
            r = show(kind, "define_area_section", {**S, "units": U, "name": kind.upper(), "kind": "slab",
                                                   "material": CO, "thickness": 0.08, "slab_type": kind,
                                                   "overall_depth": 0.4, "stem_width_top": 0.16,
                                                   "stem_width_bottom": 0.12, **extra}, limit=900)
            rb = (r.get("read_back") or {}).get(kind) if ok(r) else None
            check(f"{sw} {kind} slab read back", bool(rb) and rb.get("overall_depth") == 0.4, r)
    # shell design settings
    if sw == "SAP2000":
        show("shell", "define_area_section", {**S, "units": U, "name": "SH", "kind": "shell_thin", "material": CO,
                                              "thickness": 0.2}, limit=200)
        sec = "SH"
    else:
        show("slab", "define_area_section", {**S, "units": U, "name": "SL", "kind": "slab", "material": CO,
                                             "thickness": 0.2}, limit=200)
        sec = "SL"
    r = show("shell design", "set_area_section_design", {**S, "units": U, "name": sec, "rebar_material": "REB",
                                                         "layout": "two_layers", "cover_top_1": 0.03,
                                                         "cover_top_2": 0.045, "cover_bottom_1": 0.03,
                                                         "cover_bottom_2": 0.045}, limit=900)
    sd = (r.get("read_back") or {}).get("shell_design") if ok(r) else None
    check(f"{sw} shell design read back", bool(sd) and sd.get("layout") == "two_layers"
          and abs(sd.get("cover_top_2", 0) - 0.045) < 1e-9, r)
    if sw == "SAP2000":
        r = show("notional size", "set_area_section_design", {**S, "units": U, "name": sec,
                                                              "notional_size": {"type": "user", "value": 0.1}},
                 limit=600)
        check("SAP2000 notional size", ok(r), r)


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
code = finish()
shutil.rmtree(OUT, ignore_errors=True)       # scratch models: never left behind
sys.exit(code)
