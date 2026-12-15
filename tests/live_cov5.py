r"""Coverage plan phase 5 live (0.36.0): material models (temperatures, anisotropic, coupled / Von Mises / Faria,
tendon relaxation), Section Designer shapes (double angle, sector, segment, reference line / circle), design strips
(typed read-back, GUID, rename). NEW instances; models in tests\results\cov5.

    run_live_cov5.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_cov5.txt
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "cov5"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"
POISSON = [0.3, 0.3, 0.3] + [0.0] * 12


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def common(sw, S, sap):
    com(sap.PropMaterial.SetMaterial, "MS", 1)
    r = show("temperatures", "define_material_model", {**S, "units": U, "material": "MS",
                                                       "temperatures": [0.0, 100.0]}, limit=300)
    check(f"{sw}: temperatures read back", ok(r) and r["read_back"].get("temperatures") == [0, 100], r)
    r = show("anisotropic", "define_material_model", {**S, "units": U, "material": "MS", "anisotropic": {
        "E": [2e8, 1.8e8, 1.6e8], "poisson": POISSON, "alpha": [1.2e-5, 1.1e-5, 1e-5, 0, 0, 0],
        "G": [7.7e7, 7e7, 6.5e7]}}, limit=400)
    a = (r.get("read_back") or {}).get("anisotropic") if ok(r) else None
    check(f"{sw}: anisotropic read back", bool(a) and a["E"] == [2e8, 1.8e8, 1.6e8] and len(a["poisson"]) == 15
          and "not_kept_as_given" not in r, r)
    r = show("short poisson refused", "define_material_model", {**S, "units": U, "material": "MS", "anisotropic": {
        "E": [2e8] * 3, "poisson": [0.3] * 6, "alpha": [1e-5] * 6, "G": [7.7e7] * 3}}, expect_error=True, limit=200)
    check(f"{sw}: six Poisson terms refused", not ok(r), r)


def sap_items(sw, S, sap):
    common(sw, S, sap)
    com(sap.PropMaterial.SetMaterial, "MC", 2)
    com(sap.PropMaterial.SetMaterial, "MT", 7)
    com(sap.PropMaterial.SetMaterial, "MX", 1)
    r = show("von mises", "define_material_model", {**S, "units": U, "material": "MX", "coupled_2d": "von_mises",
                                                    "von_mises": {"isotropic_linear_modulus": 1000.0,
                                                                  "kinematic_modulus": 500.0}}, limit=500)
    rb = r.get("read_back", {}) if ok(r) else {}
    check(f"{sw}: von Mises coupled model and hardening read back", rb.get("coupled_2d") == "von_mises"
          and rb.get("von_mises", {}).get("isotropic_linear") == [True, 1000] and
          rb.get("von_mises", {}).get("kinematic") == [True, 500], r)
    r = show("faria", "define_material_model", {**S, "units": U, "material": "MC", "coupled_3d": "faria",
                                                "damage_plasticity": {"beta": 0.6, "biaxial_ratio": 1.16,
                                                                      "compression": [20000.0, 1.0, 0.5],
                                                                      "tension": [2000.0, 0.5]}}, limit=500)
    rb = r.get("read_back", {}) if ok(r) else {}
    dp = rb.get("damage_plasticity", {})
    check(f"{sw}: Faria damage plasticity read back", rb.get("coupled_3d") == "faria" and dp.get("biaxial_ratio")
          == 1.16 and dp.get("compression") == [20000, 1, 0.5] and dp.get("tension") == [2000, 0.5], r)
    r = show("steel faria refused", "define_material_model", {**S, "material": "MX", "coupled_3d": "faria"},
             expect_error=True, limit=200)
    check(f"{sw}: faria on steel refused before the call", not ok(r) and "takes" in str(r), r)
    r = show("tendon relaxation", "define_material_model", {**S, "material": "MT", "tendon_relaxation": {
        "cebfip_class": 2, "series_terms": 4, "scale_factor": 1.2}}, limit=400)
    tr = (r.get("read_back") or {}).get("tendon_relaxation", {}) if ok(r) else {}
    check(f"{sw}: tendon relaxation read back", tr.get("consider") is True and tr.get("cebfip_class") == 2 and
          tr.get("series_terms") == 4 and tr.get("scale_factor") == 1.2, r)
    shapes = [{"shape": "solid_rect", "center": [0, 0], "height": 0.5, "width": 0.3},
              {"shape": "double_angle", "material": "MX", "center": [1, 0], "height": 0.2, "width": 0.3,
               "flange_thickness": 0.01, "web_thickness": 0.01, "gap": 0.02},
              {"shape": "solid_sector", "center": [3, 0], "sweep_angle": 90, "radius": 0.5},
              {"shape": "solid_segment", "center": [5, 0], "sweep_angle": 90, "radius": 0.5},
              {"shape": "reference_line", "start": [0, 1], "end": [1, 1]},
              {"shape": "reference_circle", "center": [0, 2], "diameter": 0.5}]
    r = show("sd shapes", "define_section_designer_section", {**S, "units": U, "name": "SDX", "material": "MC",
                                                              "design_type": "no_design", "shapes": shapes},
             limit=1500)
    kinds = [s["shape"] for s in (r.get("read_back") or {}).get("shapes", [])] if ok(r) else []
    check(f"{sw}: Section Designer shapes drawn ({kinds})", kinds == [s["shape"] for s in shapes], r)
    det = {s["shape"]: s for s in r["read_back"]["shapes"]} if ok(r) else {}
    check(f"{sw}: shape details read back", det.get("double_angle", {}).get("gap") == 0.02 and
          det.get("solid_sector", {}).get("radius") == 0.5 and det.get("reference_line", {}).get("end") == [1, 1]
          and det.get("reference_circle", {}).get("diameter") == 0.5, det)


def ef_items(sw, S, sap):
    common(sw, S, sap)
    r = show("nonlinear refused", "define_material_model", {**S, "material": "MS", "coupled_2d": "von_mises"},
             expect_error=True, limit=200)
    check(f"{sw}: SAP2000-only models refused", not ok(r), r)
    st = names_list(sap.Story) if sw == "ETABS" else []
    z = 3.0
    if sw == "SAFE":
        z = float(com(lambda: sap.Story.GetStories_2()[0]))
        com(sap.PropMaterial.SetMaterial, "MC", 2)
        show("SL", "define_area_section", {**S, "units": U, "name": "SL", "kind": "slab", "material": "MC",
                                           "thickness": 0.2}, limit=100)
        show("slab", "create_areas", {**S, "units": U, "section": "SL", "areas": [{"points": [
            [0, 0, z], [6, 0, z], [6, 6, z], [0, 6, z]]}]}, limit=100)
    r = show("strips", "create_strips", {**S, "units": U, **({"story": st[-1]} if st else {}), "strips": [
        {"name": "SA", "start": [0, 3], "end": [6, 3], "width_left": 1.5, "width_right": 1.0, "layer": "A"}]},
        limit=1500)
    rb = r["read_back"][0] if ok(r) else {}
    stn = rb.get("stations", [])
    check(f"{sw}: strip stations read back (typed)", len(stn) == 2 and stn[0]["xyz"][:2] == [0, 3] and
          stn[1]["xyz"][:2] == [6, 3] and stn[0]["width_after"] == [1.5, 1.0], rb)
    g = "3f2504e0-4f89-11d3-9a0c-0305e82c3301"
    r = show("strip guid", "edit_object_identity", {**S, "operation": "set_guid", "object_type": "design_strip",
                                                    "items": [{"name": "SA", "guid": g}]}, limit=300)
    check(f"{sw}: strip GUID set and read back", ok(r) and r["done"][0]["guid"] == g and "not_kept_as_given" not in r,
          r)
    r = show("strip rename", "edit_object_identity", {**S, "operation": "rename", "object_type": "design_strip",
                                                      "items": [{"name": "SA", "new_name": "SX"}]}, limit=300)
    now = com(lambda: [str(x) for x in sap.DesignConcreteSlab.DesignStrip.GetNameList()[1]])
    check(f"{sw}: strip renamed ({now})", ok(r) and now == ["SX"] and "not_kept_as_given" not in r, r)


def names_list(coll):
    return com(lambda: [str(x) for x in coll.GetNameList()[1]])


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        S = {"software": sw}
        show("new", "new_model", {**S, "units": U, "file_path": str(OUT / f"c5_{sw}{EXT[sw]}"),
                                  "discard_open_model": True, "overwrite": True,
                                  **({"kind": "blank"} if sw == "SAP2000" else
                                     {"kind": "grid_only", "stories": 1, "story_height": 3.0, "spacing_x": 6.0,
                                      "spacing_y": 6.0})}, limit=200)
        sap = bridge.sap_model(sw)
        try:
            (sap_items if sw == "SAP2000" else ef_items)(sw, S, sap)
        except Exception as exc:  # noqa: BLE001
            import traceback
            print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc(), flush=True)
            check(f"{sw} ran to the end", False, str(exc))
        show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
sys.exit(finish())
