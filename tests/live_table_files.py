r"""export_table_files / import_table_csv live. NEW instances; files in tests\results\table_files.

    run_live_table_files.bat [ETABS] [SAP2000] [SAFE] [--hidden] [--excel]   Output: tests\results\live_table_files.txt
"""
import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "table_files"
OUT.mkdir(parents=True, exist_ok=True)
for f in OUT.glob("*"):
    if f.is_file():
        f.unlink()
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
LP = "Load Pattern Definitions"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def patterns(sap):
    return com(lambda: [str(x) for x in sap.LoadPatterns.GetNameList()[1]])


def run(sw):
    S = {"software": sw}
    kw = {"SAP2000": {"kind": "frame_2d", "stories": 1, "bays_x": 2, "spacing_x": 6.0},
          "ETABS": {"kind": "steel_deck", "stories": 1, "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0},
          "SAFE": {"kind": "grid_only", "stories": 1, "story_height": 3.0, "spacing_x": 6.0, "spacing_y": 6.0}}[sw]
    model = OUT / f"tf_{sw}{EXT[sw]}"
    show("new", "new_model", {**S, "units": "kN_m_C", "file_path": str(model), "discard_open_model": True,
                              "overwrite": True, **kw}, limit=150)
    sap = bridge.sap_model(sw)
    if sw == "SAFE":
        # measured, SAFE 24: GetAvailableTables answers 1 after AreaObj.AddByCoord until the model is saved
        com(sap.AreaObj.AddByCoord, 4, [0, 6, 6, 0], [0, 0, 6, 6], [0, 0, 0, 0], "", "Slab1", "S1", "Global")
        pts = com(sap.AreaObj.GetPoints, "S1")[1]
        for pt in pts:
            com(sap.PointObj.SetRestraint, pt, [True, True, True, False, False, False], 0)
        show("save", "open_or_save_model", {**S, "action": "save"}, limit=100)
    for fmt in ("csv", "xml", "editing_csv"):
        r = show(f"export {fmt}", "export_table_files", {**S, "format": fmt, "table_keys": [LP],
                                                         "output_path": str(OUT)}, limit=600)
        f = Path(r["files"][0]["file"]) if ok(r) else None
        check(f"{sw}: {fmt} written", bool(f and f.is_file() and f.stat().st_size > 0),
              r.get("files") if ok(r) else r)
    r = show("export again without overwrite", "export_table_files", {**S, "format": "csv", "table_keys": [LP],
                                                                      "output_path": str(OUT)}, expect_error=True,
             limit=300)
    check(f"{sw}: an existing file is not replaced without overwrite", not ok(r))
    edit = next(OUT.glob(f"tf_{sw}_*_edit.csv"))
    rows = list(csv.reader(edit.open(encoding="utf-8-sig")))
    header, data = rows[0], [x for x in rows[1:] if x]
    plus = OUT / f"{sw}_plus.csv"
    with plus.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(data)
        new = list(data[-1])
        new[0] = "MCP_FILE"
        if "GUID" in header:
            new[header.index("GUID")] = ""
        w.writerow(new)
    r = show("import dry run", "import_table_csv", {**S, "table_key": LP, "file_path": str(plus), "dry_run": True},
             limit=600)
    check(f"{sw}: dry run names the new row", ok(r) and r["would"]["names_added"] == ["mcp_file"]
          and not r["would"]["names_deleted"] and "MCP_FILE" not in patterns(sap), r.get("would") if ok(r) else r)
    r = show("import", "import_table_csv", {**S, "table_key": LP, "file_path": str(plus)}, limit=600)
    check(f"{sw}: imported row is a load pattern now", ok(r) and "MCP_FILE" in patterns(sap), patterns(sap))
    r = show("import without the row", "import_table_csv", {**S, "table_key": LP, "file_path": str(edit)},
             expect_error=True, limit=400)
    check(f"{sw}: deleting rows needs allow_row_deletion", not ok(r) and "MCP_FILE" in patterns(sap))
    bad = OUT / f"{sw}_bad.csv"
    bad.write_text("Nonsense,Fields\n1,2\n", encoding="utf-8")
    r = show("bad header", "import_table_csv", {**S, "table_key": LP, "file_path": str(bad),
                                                "allow_row_deletion": True}, expect_error=True, limit=400)
    check(f"{sw}: a file that does not fit the table is refused before the program sees it",
          not ok(r) and "MCP_FILE" in patterns(sap), patterns(sap))
    r = show("import with deletion", "import_table_csv", {**S, "table_key": LP, "file_path": str(edit),
                                                          "allow_row_deletion": True}, limit=600)
    check(f"{sw}: allow_row_deletion removes the row", ok(r) and "MCP_FILE" not in patterns(sap), patterns(sap))
    if sw != "SAP2000":
        for kind in ("text", "excel", "access", "tables_text", "xml"):
            r = show(f"model_file {kind}", "export_table_files", {**S, "format": "model_file",
                                                                  "model_file_kind": kind}, limit=400)
            check(f"{sw}: model file {kind}", ok(r) and r["bytes"] > 0, r if not ok(r) else r["written"])
            if kind == "text" and sw == "ETABS":
                check("ETABS: the e2k export says the model is renamed", ok(r) and "model_file_now" in r,
                      r.get("model_file_now") if ok(r) else r)
    show("save", "open_or_save_model", {**S, "action": "save", "file_path": str(model), "overwrite": True}, limit=100)
    show("analyse", "run_analysis", {**S}, limit=200)
    case = patterns(sap)[0]
    before = com(bridge.display_selection, sap)
    r = show("results csv", "export_table_files", {**S, "format": "csv", "table_keys": ["Joint Reactions"],
                                                   "load_cases_or_combos": [case]}, limit=600)
    after = com(bridge.display_selection, sap)
    rows = r["files"][0].get("rows") if ok(r) else None
    check(f"{sw}: results table to CSV with one case", ok(r) and (rows or 0) > 0, r.get("files") if ok(r) else r)
    check(f"{sw}: display selection put back", before == after, (before, after))
    if "--excel" in sys.argv:
        r = show("excel window", "export_table_files", {**S, "format": "excel_window", "table_keys": [LP]}, limit=300)
        check(f"{sw}: ShowTablesInExcel", ok(r))


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        try:
            run(sw)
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
