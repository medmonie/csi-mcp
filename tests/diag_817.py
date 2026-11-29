r"""Probe: which inputs SAP2000 27.1 PropLink.SetTriplePendulumIsolator accepts. Output tests\results\diag_817.txt."""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="diag817-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, show  # noqa: E402,I001

T, F = True, False
BASE = dict(k1=1e6, damp=0.05, k=[100.0, 100.0, 50.0], slow=[0.02] * 3, fast=[0.05] * 3, rate=[10.0] * 3,
            radius=[2.0, 2.0, 0.5], stop=[0.3, 0.3, 0.05], hout=0.2, hin=0.1)
VARIANTS = {
    "A_U2U3_nl": ([T, T, T, F, F, F], [F] * 6, [F, T, T, F, F, F], BASE),
    "B_U1U2U3_nl": ([T, T, T, F, F, F], [F] * 6, [T, T, T, F, F, F], BASE),
    "C_all6_U123_nl": ([T] * 6, [F] * 6, [T, T, T, F, F, F], BASE),
    "D_all6_all_nl": ([T] * 6, [F] * 6, [T] * 6, BASE),
    "E_B_radius_inner_eq": ([T, T, T, F, F, F], [F] * 6, [T, T, T, F, F, F], {**BASE, "radius": [2.0, 2.0, 2.0]}),
    "F_B_k_equal": ([T, T, T, F, F, F], [F] * 6, [T, T, T, F, F, F], {**BASE, "k": [100.0] * 3}),
    "G_all6_U123_nl_R_fixed": ([T] * 6, [F, F, F, T, T, T], [T, T, T, F, F, F], BASE),
}
try:
    com(bridge.launch_new, "SAP2000", visible=True)
    show("new", "new_model", {"software": "SAP2000", "units": "kN_m_C", "file_path": str(OUT / "d817.sdb"),
                              "discard_open_model": True, "overwrite": True}, limit=100)
    sap = bridge.sap_model("SAP2000")
    for tag, (dof, fixed, nl, b) in VARIANTS.items():
        ke = [1e6, 100.0, 100.0, 0.0, 0.0, 0.0]
        ce = [0.0] * 6
        try:
            ret = com(lambda: sap.PropLink.SetTriplePendulumIsolator(
                tag, dof, fixed, nl, ke, ce, b["k1"], b["damp"], b["k"], b["slow"], b["fast"], b["rate"],
                b["radius"], b["stop"], b["hout"], b["hin"], 0.0, 0.0))
        except Exception as exc:  # noqa: BLE001
            ret = f"EXC {exc}"
        print(f"RESULT {tag}: ret={ret}", flush=True)
        if ret in (0, [0]) or (isinstance(ret, (list, tuple)) and ret and ret[-1] == 0):
            g = com(lambda: sap.PropLink.GetTriplePendulumIsolator(
                tag, [F] * 6, [F] * 6, [F] * 6, [0.0] * 6, [0.0] * 6, 0.0, 0.0, [0.0] * 3, [0.0] * 3, [0.0] * 3,
                [0.0] * 3, [0.0] * 3, [0.0] * 3, 0.0, 0.0, 0.0, 0.0, "", ""))
            print(f"INFO {tag} get: {g}", flush=True)
finally:
    try:
        print(com(bridge.disconnect, "SAP2000", True, False), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("close", exc, flush=True)
print("DONE", flush=True)
sys.exit(0)
