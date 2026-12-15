r"""plot_results finishing (0.36.0) live: grids / supports on plans, slab deflection, soil pressure, punching, and the
pictures in export_report. NEW instances; works on copies.

    run_live_plots_finish.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_plots_finish.txt

Models:
- the continuous slab of live_slab_compare.py (run that first: tests\results\slab_compare\slab_<program>.*), copied;
- a mat, 12 m x 12 m x 0.6 m on area springs 20 000 kN/m3, 10 kPa, four 1500 kN column loads and a 30 000 kN-m
  moment at the middle (ETABS at Story1, SAFE at its base level, SAP2000 at Z = 0);
- SAFE punching: CSI's 'ACI 318-19 RC-PN Ex001.FDB' (verification example), copied, designed.
Checks: PNG files; slab_deflection range = get_results joint displacements; soil pressure range = the 'Soil
Pressures' table (ETABS / SAFE) or k x Uz (SAP2000); punching points and the largest ratio = the punching table;
a Word report with the pictures is written.
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "plots_finish"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".EDB", "SAP2000": ".sdb", "SAFE": ".FDB"}
U = "kN_m_C"
SRC = HERE / "results" / "slab_compare"
PN = Path(r"C:\Program Files\Computers and Structures\SAFE 24\Verification\Design Examples\Concrete and PT Slab"
          r"\ACI 318-19 RC-PN Ex001.FDB")
K = 20000.0


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def png(path) -> bool:
    try:
        return Path(path).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    except OSError:
        return False


def close(a, b, tol=1e-3):
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))


def files_ok(sw, r, what, n=1):
    f = r.get("files", []) if ok(r) else []
    check(f"{sw}: {what}: {n}+ PNG", len(f) >= n and all(png(x["path"]) for x in f), r)
    return f


def copy_model(src: Path, stem: str) -> str:
    dst = OUT / (stem + src.suffix)
    for f in src.parent.glob(src.stem + ".*"):
        shutil.copy2(f, OUT / (stem + f.suffix))
    return str(dst)


def slab(sw, S):
    path = copy_model(SRC / f"slab_{sw}{EXT[sw]}", f"fin_slab_{sw}")
    show("open slab", "open_or_save_model", {**S, "action": "open", "file_path": path, "discard_open_model": True},
         limit=200)
    show("analysis", "run_analysis", {**S}, limit=300)
    r = show("M11 with grids", "plot_results", {**S, "units": U, "plot": "slab_contours", "load_case_or_combo": "Q",
                                                "components": ["M11"]}, limit=1500)
    files_ok(sw, r, "slab contour with grids / supports")
    r = show("deflection", "plot_results", {**S, "units": U, "plot": "slab_deflection", "load_case_or_combo": "Q"},
             limit=1500)
    f = files_ok(sw, r, "slab deflection")
    g = show("joint displacements", "get_results", {**S, "units": U, "result_type": "joint_displacements",
                                                    "load_cases_or_combos": ["Q"], "max_rows": 1}, limit=800)
    gov = (g.get("governing") or {}).get("U3") if ok(g) else None
    if f and gov:
        check(f"{sw}: deflection min = get_results U3 min ({f[0]['min']} / {gov['min']})",
              close(f[0]["min"], gov["min"]), (f[0], gov))
    show("punching refused without design", "plot_results", {**S, "plot": "punching"}, expect_error=True, limit=400)


def mat(sw, S):
    nm = {**S, "units": U, "file_path": str(OUT / f"fin_mat_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    show("new mat model", "new_model", nm, limit=100)
    sap = bridge.sap_model(sw)
    z = float(com(lambda: sap.Story.GetStories_2()[0])) if sw == "SAFE" else {"ETABS": 3.0}.get(sw, 0.0)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.8e7, "poisson": 0.2,
                                  "unit_weight": 25.0, "fc": 30000.0}, limit=50)
    show("MAT", "define_area_section", {**S, "units": U, "name": "MAT", "material": "C", "thickness": 0.6,
                                        "kind": "shell_thick" if sw == "SAP2000" else "slab"}, limit=50)
    show("Q", "define_load_pattern", {**S, "name": "Q", "type": "other"}, limit=50)
    ar = show("mat", "create_areas", {**S, "units": U, "section": "MAT", "areas": [{"points": [
        [0, 0, z], [12, 0, z], [12, 12, z], [0, 12, z]]}]}, limit=100)
    a = ar["created"][0]["name"]
    show("q", "assign_area_load", {**S, "units": U, "area_names": [a], "load_pattern": "Q", "load_type": "uniform",
                                   "value": 10.0}, limit=50)
    dv = show("mesh", "divide_areas", {**S, "units": U, "areas": [a], "n1": 12, "n2": 12,
                                       **({} if sw == "SAP2000" else {"allow_unverified_uniform_to_frame": True})},
              limit=50)
    areas = dv["new_areas"][a]
    if sw == "SAP2000":
        show("springs", "assign_area_properties", {**S, "units": U, "area_names": areas, "subgrade_modulus": K},
             limit=200)
    else:
        show("SOIL", "define_spring_property", {**S, "units": U, "name": "SOIL", "kind": "area",
                                                "stiffness": [0, 0, K]}, limit=100)
        show("springs", "assign_area_properties", {**S, "units": U, "area_names": areas, "spring_property": "SOIL"},
             limit=200)
    pts = {}
    for n in com(lambda: list(sap.PointObj.GetNameList()[1])):
        c = com(lambda: sap.PointObj.GetCoordCartesian(n, 0.0, 0.0, 0.0))
        pts[(round(c[0], 3), round(c[1], 3))] = n
    if sw == "SAP2000":                     # in-plane stability: a shell on area springs normal to it only
        show("plan restraint", "assign_point_properties", {**S, "point_names": [pts[(0.0, 0.0)]],
                                                           "restraint": [True, True, False, False, False, True]},
             limit=80)
        show("plan restraint 2", "assign_point_properties", {**S, "point_names": [pts[(12.0, 0.0)]],
                                                             "restraint": [False, True, False, False, False, False]},
             limit=80)
    show("column loads", "assign_point_or_frame_load", {
        **S, "units": U, "target_type": "point", "object_names": [pts[(3.0, 3.0)], pts[(9.0, 3.0)], pts[(3.0, 9.0)],
                                                                  pts[(9.0, 9.0)]],
        "load_pattern": "Q", "values": [1500.0], "direction": "Gravity"}, limit=80)
    show("moment", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point",
                                                  "object_names": [pts[(6.0, 6.0)]], "load_pattern": "Q",
                                                  "values": [0, 0, 0, 0, 30000.0, 0], "replace": False}, limit=80)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=50)
    show("analysis", "run_analysis", {**S}, limit=300)
    r = show("soil pressure", "plot_results", {**S, "units": U, "plot": "soil_pressure", "load_case_or_combo": "Q"},
             limit=2500)
    f = files_ok(sw, r, "soil pressure")
    if not f:
        return
    if sw == "SAP2000":
        g = show("joint displacements", "get_results", {**S, "units": U, "result_type": "joint_displacements",
                                                        "load_cases_or_combos": ["Q"], "max_rows": 1}, limit=800)
        u3 = (g.get("governing") or {}).get("U3") if ok(g) else None
        if u3:
            check("SAP2000: soil pressure = k x U3 (min and max)",
                  close(f[0]["min"], K * u3["min"]) and close(f[0]["max"], K * u3["max"]), (f[0], u3))
    else:
        t = show("Soil Pressures table", "query_database_table", {**S, "units": U, "table_key": "Soil Pressures",
                                                                  "load_cases_or_combos": ["Q"], "max_rows": 1000},
                 limit=300)
        vals = [float(x["SoilPressure"]) for x in t.get("records", [])] if ok(t) else []
        if vals:
            check(f"{sw}: soil pressure range = the table ({f[0]['min']} .. {f[0]['max']} / {min(vals)} .. "
                  f"{max(vals)})", close(f[0]["min"], min(vals)) and close(f[0]["max"], max(vals)), (f[0], len(vals)))
    check(f"{sw}: uplift reported", "uplift_elements" in f[0], f[0])
    rep = show("Word report with the pictures", "export_report", {
        **S, "units": U, "format": "docx", "output_path": str(OUT / f"fin_report_{sw}.docx"), "overwrite": True,
        "sections": ["cover", "plots"], "plots": [{"plot": "soil_pressure", "load_case_or_combo": "Q"},
                                                  {"plot": "slab_deflection", "load_case_or_combo": "Q"},
                                                  {"plot": "slab_contours", "load_case_or_combo": "Q",
                                                   "components": ["M11", "M22"]}]}, limit=1500)
    check(f"{sw}: Word report with 4 pictures", ok(rep) and rep.get("figures", 0) >= 4
          and Path(rep["report"]).stat().st_size > 20000, rep)


def punching(sw, S):
    path = copy_model(PN, "fin_pn")
    show("open RC-PN Ex001", "open_or_save_model", {**S, "action": "open", "file_path": path,
                                                    "discard_open_model": True}, limit=200)
    show("design", "run_design", {**S, "kind": "concrete_slab", "program_default_combinations": True,
                                  "run_analysis_first": True}, limit=600)
    r = show("punching picture", "plot_results", {**S, "units": U, "plot": "punching"}, limit=3000)
    f = files_ok(sw, r, "punching")
    t = show("punching table", "query_database_table", {**S, "units": U, "table_key":
                                                        "Concrete Slab Design - Punching Shear Data",
                                                        "max_rows": 1000}, limit=300)
    rows = t.get("records", []) if ok(t) else []
    if f and rows:
        check(f"{sw}: punching points and largest ratio = the table", sum(x["points"] for x in f) == len(rows)
              and close(max(x["max"] for x in f), max(float(x["Ratio"]) for x in rows)), (f, len(rows)))


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    S = {"software": sw}
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        slab(sw, S)
        mat(sw, S)
        if sw == "SAFE" and PN.exists():
            punching(sw, S)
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
