r"""import_model_file live: imports the files tests\diag_import.py exported (run it first) through the MCP action.
NEW instances; models in tests\results\import.

    run_live_import.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\live_import.txt
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "results" / "diag_import"
OUT = HERE / "results" / "import"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAP2000", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
SOURCE = {"ETABS": {"points": 24, "frames": 18, "areas": 2}, "SAFE": {"points": 4, "frames": 1, "areas": 1},
          "SAP2000": {"points": 9, "frames": 10, "areas": 0}}


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and "error" not in r


def same(r, sw):
    o = r.get("objects", {}) if ok(r) else {}
    want = SOURCE[sw]
    # ETABS e2k carries the 2 base points of its grid as well (measured)
    return o.get("frames") == want["frames"] and o.get("areas") == want["areas"] and o.get("points", 0) >= want["points"]


def ef(sw, S):
    files = sorted(SRC.glob(f"exp_{sw}_*"))
    check(f"{sw}: exported files present", len(files) == 5, [f.name for f in files])
    for f in files:
        r = show(f"import {f.name}", "import_model_file", {**S, "file_path": str(f), "discard_open_model": True},
                 limit=600)
        check(f"{sw}: {f.suffix} imports the source model", same(r, sw), r.get("objects") if ok(r) else r)
    r = show("save imported", "open_or_save_model", {**S, "action": "save", "file_path": str(OUT / f"imp_{sw}{EXT[sw]}"),
                                                    "overwrite": True}, limit=200)
    check(f"{sw}: imported model saves", ok(r) and (OUT / f"imp_{sw}{EXT[sw]}").exists())
    r = show("open model guard", "import_model_file", {**S, "file_path": str(files[0])}, expect_error=True, limit=300)
    check(f"{sw}: an open model is not closed without discard_open_model", not ok(r))
    dxf = SRC / "t.dxf"
    r = show("dxf refused", "import_model_file", {**S, "file_path": str(dxf), "discard_open_model": True},
             expect_error=True, limit=400)
    check(f"{sw}: dxf refused before any call", not ok(r))
    bogus = OUT / "bogus.txt"
    bogus.write_text("not tables\n")
    r = show("unreadable tables", "import_model_file", {**S, "file_path": str(bogus), "discard_open_model": True},
             expect_error=True, limit=400)
    check(f"{sw}: a file the program cannot read is an error", not ok(r))
    if sw == "ETABS":
        e2k = next(f for f in files if f.suffix == ".e2k")
        show("reopen", "open_or_save_model", {**S, "action": "open", "file_path": str(OUT / "imp_ETABS.edb"),
                                              "discard_open_model": True}, limit=200)
        r = show("add_to_model", "import_model_file", {**S, "file_path": str(e2k), "mode": "add_to_model"},
                 limit=800)
        check("ETABS: add_to_model merges and answers before / after", ok(r) and "added" in r, r.get("added"))
    else:
        r = show("add_to_model refused", "import_model_file", {**S, "file_path": str(files[0]),
                                                                "mode": "add_to_model"}, expect_error=True, limit=300)
        check("SAFE: add_to_model refused", not ok(r))


def sap(sw, S):
    two = SRC / "src_SAP2000.$2k"
    s2k = SRC / "copy_SAP2000.s2k"
    for f in (two, s2k):
        r = show(f"import {f.name}", "import_model_file", {**S, "file_path": str(f), "discard_open_model": True},
                 limit=600)
        check(f"SAP2000: {f.suffix} imports the source model", same(r, sw), r.get("objects") if ok(r) else r)
    r = show("save imported", "open_or_save_model", {**S, "action": "save", "file_path": str(OUT / "imp_SAP2000.sdb"),
                                                    "overwrite": True}, limit=200)
    check("SAP2000: imported model saves", ok(r))
    r = show("dxf refused", "import_model_file", {**S, "file_path": str(SRC / "t.dxf"), "discard_open_model": True},
             expect_error=True, limit=400)
    check("SAP2000: dxf refused", not ok(r))


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        S = {"software": sw}
        try:
            (sap if sw == "SAP2000" else ef)(sw, S)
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
