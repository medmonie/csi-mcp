r"""Probe: which solid assignment makes SAP2000 27.1 say "Error in creating Analysis Model - Solid Load Assigns".
One 1 m cube per variant; CreateAnalysisModel is timed (a dialog keeps it waiting until someone closes it).
Output: tests\results\diag_818.txt."""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="diag818-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, com, show  # noqa: E402,I001

S = {"software": "SAP2000"}
U = "kN_m_C"
VARIANTS2 = {
    "G_temperature_default_pattern": {"temperature": True, "jp": "Default"},
    "H_temperature_alpha": {"temperature": True, "alpha": True},
}
VARIANTS = {
    "A_pressure": {"pressure": True},
    "B_pressure_mesh": {"pressure": True, "mesh": True},
    "C_temperature": {"temperature": True},
    "D_temperature_mesh": {"temperature": True, "mesh": True},
    "E_spring_mesh": {"spring": True, "mesh": True},
    "F_spring": {"spring": True},
}


def variant(tag, v):
    print(f"\n######## {tag}", flush=True)
    show("new", "new_model", {**S, "units": U, "file_path": str(OUT / f"d818_{tag}.sdb"), "discard_open_model": True,
                              "overwrite": True}, limit=100)
    show("C", "define_material", {**S, "units": U, "name": "C", "type": "concrete", "E": 2.5e7, "poisson": 0.2,
                                  "unit_weight": 0.0, "fc": 30000.0}, limit=100)
    if v.get("alpha"):
        sap0 = bridge.sap_model("SAP2000")
        print("INFO SetMPIsotropic alpha", com(lambda: sap0.PropMaterial.SetMPIsotropic("C", 2.5e7, 0.2, 1e-5, 0.0)),
              com(lambda: sap0.PropMaterial.GetMPIsotropic("C", 0.0, 0.0, 0.0, 0.0, 0.0)), flush=True)
    show("SOL", "define_solid_property", {**S, "name": "SOL", "material": "C"}, limit=100)
    corners = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]]
    show("cube", "create_solids", {**S, "units": U, "solid_property": "SOL",
                                   "solids": [{"points": corners, "name": "CU"}]}, limit=100)
    props = {}
    if v.get("mesh"):
        props["auto_mesh"] = {"divisions": [2, 2, 2]}
    if v.get("spring"):
        props["surface_spring"] = {"face": 5, "stiffness": 1e4}
    if props:
        show("solid props", "assign_solid_properties", {**S, "units": U, "solid_names": ["CU"], **props}, limit=200)
    for kind, pat, extra in (("solid_surface_pressure", "PR", {"face": 6, "value": 100.0}),
                             ("solid_temperature", "TMP", {"value": 20.0})):
        if v.get({"PR": "pressure", "TMP": "temperature"}[pat]):
            show(pat, "define_load_pattern", {**S, "name": pat, "type": "other", "self_weight_multiplier": 0},
                 limit=100)
            show(kind, "assign_special_load", {**S, "units": U, "load_type": kind, "object_type": "solid",
                                               "names": ["CU"], "load_pattern": pat, **extra,
                                               **({"joint_pattern": v["jp"]} if v.get("jp") else {})}, limit=400)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    sap = bridge.sap_model("SAP2000")
    t0 = time.perf_counter()
    try:
        ret = com(lambda: sap.Analyze.CreateAnalysisModel())
    except Exception as exc:  # noqa: BLE001
        ret = f"EXC {exc}"
    dt = time.perf_counter() - t0
    flag = "SLOW (a dialog was probably shown)" if dt > 8 else "fast"
    print(f"RESULT {tag}: CreateAnalysisModel ret={ret} time={dt:.1f}s {flag}", flush=True)


try:
    com(bridge.launch_new, "SAP2000", visible=True)
    for tag, v in (VARIANTS2 if "--second" in sys.argv else VARIANTS).items():
        try:
            variant(tag, v)
        except Exception as exc:  # noqa: BLE001
            print(f"RESULT {tag}: EXCEPTION {type(exc).__name__} {exc}", flush=True)
finally:
    try:
        print(com(bridge.disconnect, "SAP2000", True, False), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("close", exc, flush=True)
print("DONE", flush=True)
sys.exit(0)
