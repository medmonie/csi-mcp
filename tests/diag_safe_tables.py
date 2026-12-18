"""SAFE 24: GetAvailableTables after AreaObj.AddByCoord (raw API probe)."""
import os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "diag_table_files"
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, finish, show  # noqa: E402

def gat(sap, label):
    try:
        r = com(sap.DatabaseTables.GetAvailableTables)
        print(label, "ret", r[-1], "n", r[0], flush=True)
    except Exception as exc:  # noqa: BLE001
        print(label, "EXC", exc, flush=True)

try:
    com(bridge.launch_new, "SAFE", visible=False)
    show("new", "new_model", {"software": "SAFE", "units": "kN_m_C", "file_path": str(OUT / "st.fdb"),
                              "discard_open_model": True, "overwrite": True, "kind": "grid_only", "stories": 1,
                              "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0}, limit=80)
    sap = bridge.sap_model("SAFE")
    gat(sap, "new model:")
    print("area sections", com(sap.PropArea.GetNameList), flush=True)
    r = com(sap.AreaObj.AddByCoord, 4, [0, 6, 6, 0], [0, 0, 6, 6], [0, 0, 0, 0], "", "Default", "S1", "Global")
    print("add area", r, flush=True)
    gat(sap, "after area:")
    com(sap.File.Save, str(OUT / "st.fdb"))
    gat(sap, "after save:")
    com(sap.View.RefreshView, 0, False)
    gat(sap, "after refresh:")
finally:
    print(com(bridge.disconnect, "SAFE", True, False), flush=True)
sys.exit(finish())
