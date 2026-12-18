"""ETABS 24: the model's file name after File.ExportFile (raw API probe)."""
import os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "diag_table_files"
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, finish, show  # noqa: E402

try:
    com(bridge.launch_new, "ETABS", visible=False)
    show("new", "new_model", {"software": "ETABS", "units": "kN_m_C", "file_path": str(OUT / "en.edb"),
                              "discard_open_model": True, "overwrite": True, "kind": "grid_only", "stories": 1,
                              "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0}, limit=80)
    sap = bridge.sap_model("ETABS")
    print("start:", com(sap.GetModelFilename, True), flush=True)
    for kind, ext in ((1, ".e2k"), (2, ".xlsx"), (3, ".mdb"), (4, ".txt"), (5, ".xml")):
        com(sap.File.OpenFile, str(OUT / "en.edb"))
        r = com(sap.File.ExportFile, str(OUT / f"en_exp{ext}"), kind)
        print(kind, ext, "ret", r, "name:", com(sap.GetModelFilename, True), flush=True)
    r = com(sap.File.Save, str(OUT / "en.edb"))
    print("save to edb", r, "name:", com(sap.GetModelFilename, True), flush=True)
finally:
    print(com(bridge.disconnect, "ETABS", True, False), flush=True)
sys.exit(finish())
