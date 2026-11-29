r"""Probe: ETABS 23.2 linear link U3 stiffness (SetLinear / GetLinear and the link property table).
Output tests\results\diag_817b.txt."""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="diag817b-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, show  # noqa: E402,I001

T, F = True, False
try:
    com(bridge.launch_new, "ETABS", visible=True)
    show("new", "new_model", {"software": "ETABS", "units": "kN_m_C", "file_path": str(OUT / "d817b.edb"),
                              "discard_open_model": True, "overwrite": True, "kind": "grid_only", "stories": 1,
                              "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0}, limit=100)
    sap = bridge.sap_model("ETABS")
    for tag, dof, ke in (("A_U123", [T, T, T, F, F, F], [100.0, 200.0, 300.0, 0, 0, 0]),
                         ("B_all6", [T] * 6, [100.0, 200.0, 300.0, 400.0, 500.0, 600.0]),
                         ("C_U3only", [F, F, T, F, F, F], [0, 0, 300.0, 0, 0, 0])):
        print(f"RESULT {tag} set:", com(lambda: sap.PropLink.SetLinear(tag, dof, [F] * 6, ke, [0.0] * 6, 0.0, 0.0,
                                                                         False, False)), flush=True)
        print(f"RESULT {tag} get:", com(lambda: sap.PropLink.GetLinear(tag, [F] * 6, [F] * 6, [0.0] * 6, [0.0] * 6,
                                                                         0.0, 0.0, False, False, "", "")), flush=True)
    t = show("tables", "list_available_tables", {"software": "ETABS", "search_term": "link property", "max_results": 30},
             limit=100)
    keys = [x.get("key") for x in t.get("tables", [])] if isinstance(t, dict) and not t.get("_error") else []
    print("INFO tables", keys, flush=True)
    for k in keys:
        if "linear" in k.lower() or "definition" in k.lower():
            q = show(f"table {k}", "query_database_table", {"software": "ETABS", "table_key": k, "max_rows": 40},
                     limit=100)
            print(f"RESULT table {k}:", q.get("records") if isinstance(q, dict) else q, flush=True)
finally:
    try:
        print(com(bridge.disconnect, "ETABS", True, False), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("close", exc, flush=True)
print("DONE", flush=True)
sys.exit(0)
