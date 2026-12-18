r"""Probe the DatabaseTables file calls (raw API). NEW instances; files in tests\results\diag_table_files.

GetTableForDisplayCSVFile, GetTableForDisplayXMLString, GetTableForEditingCSVFile, SetTableForEditingCSVFile (+
ApplyEditedTables), ShowTablesInExcel (only with --excel: it opens Excel on the screen).

    run_diag_table_files.bat [ETABS] [SAP2000] [SAFE] [--hidden] [--excel]   Output: tests\results\diag_table_files.txt
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "diag_table_files"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
EDIT_KEY = {"ETABS": "Load Pattern Definitions", "SAP2000": "Load Pattern Definitions",
            "SAFE": "Load Pattern Definitions"}


def call(label, fn, *a):
    try:
        r = com(fn, *a)
    except Exception as exc:  # noqa: BLE001
        r = f"EXC {type(exc).__name__}: {exc}"
    text = repr(r)
    print(f"  {label}: {text[:600]}", flush=True)
    return r


def head(path, n=8):
    if not path.exists():
        print(f"    {path.name}: not written", flush=True)
        return
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    print(f"    {path.name}: {len(lines)} lines, {path.stat().st_size} bytes", flush=True)
    for ln in lines[:n]:
        print("      | " + ln[:200], flush=True)


def run(sw, sap):
    kw = {"SAP2000": {"kind": "frame_2d", "stories": 1, "bays_x": 2, "spacing_x": 6.0},
          "ETABS": {"kind": "steel_deck", "stories": 1, "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0},
          "SAFE": {"kind": "grid_only", "stories": 1, "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0}}[sw]
    show("new", "new_model", {"software": sw, "units": "kN_m_C", "file_path": str(OUT / f"t_{sw}{EXT[sw]}"),
                              "discard_open_model": True, "overwrite": True, **kw}, limit=150)
    dt = sap.DatabaseTables
    for key in ("Joint Coordinates", "Load Pattern Definitions"):
        f = OUT / f"{sw}_display_{key.replace(' ', '_')}.csv"
        f.unlink(missing_ok=True)
        call(f"GetTableForDisplayCSVFile '{key}'", dt.GetTableForDisplayCSVFile, key, [], "All", 0, str(f), ",")
        head(f)
    f = OUT / f"{sw}_display_semicolon.csv"
    call("GetTableForDisplayCSVFile sep ';'", dt.GetTableForDisplayCSVFile, "Joint Coordinates", [], "All", 0, str(f),
         ";")
    head(f, 3)
    call("GetTableForDisplayCSVFile bad key", dt.GetTableForDisplayCSVFile, "No Such Table", [], "All", 0,
         str(OUT / f"{sw}_bad.csv"), ",")
    r = call("GetTableForDisplayXMLString", dt.GetTableForDisplayXMLString, "Load Pattern Definitions", [], "All",
             False, 0, "")
    r = call("GetTableForDisplayXMLString schema", dt.GetTableForDisplayXMLString, "Load Pattern Definitions", [],
             "All", True, 0, "")
    key = EDIT_KEY[sw]
    f = OUT / f"{sw}_edit.csv"
    f.unlink(missing_ok=True)
    r = call(f"GetTableForEditingCSVFile '{key}'", dt.GetTableForEditingCSVFile, key, "", 0, str(f), ",")
    head(f, 12)
    if f.exists():
        lines = f.read_text(encoding="utf-8").splitlines()
        # add one load pattern row: copy the last data row with a new name
        data = [ln for ln in lines if ln.strip()]
        last = data[-1].split(",")
        new = ["MCP_FILE"] + last[1:]
        f2 = OUT / f"{sw}_edit_new.csv"
        f2.write_text("\n".join(lines + [",".join(new)]) + "\n", encoding="utf-8")
        ver = r[1] if isinstance(r, (list, tuple)) and len(r) > 1 else 0
        call("SetTableForEditingCSVFile (+1 row)", dt.SetTableForEditingCSVFile, key, ver, str(f2), ",")
        call("ApplyEditedTables", dt.ApplyEditedTables, True, 0, 0, 0, 0, "")
        print("    load patterns now:", com(lambda: [str(x) for x in sap.LoadPatterns.GetNameList()[1]]), flush=True)
        bad = OUT / f"{sw}_edit_bad.csv"
        bad.write_text("Nonsense,Fields\n1,2\n", encoding="utf-8")
        call("SetTableForEditingCSVFile (bad file)", dt.SetTableForEditingCSVFile, key, ver, str(bad), ",")
        call("ApplyEditedTables (bad)", dt.ApplyEditedTables, True, 0, 0, 0, 0, "")
        call("CancelTableEditing", dt.CancelTableEditing)
        print("    load patterns now:", com(lambda: [str(x) for x in sap.LoadPatterns.GetNameList()[1]]), flush=True)
    if "--excel" in sys.argv:
        call("ShowTablesInExcel", dt.ShowTablesInExcel, ["Joint Coordinates", "Load Pattern Definitions"], 0)


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        sap = bridge.sap_model(sw)
        try:
            run(sw, sap)
        except Exception as exc:  # noqa: BLE001
            import traceback
            print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc(), flush=True)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
sys.exit(finish())
