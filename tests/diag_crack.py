r"""Probe for cracked slab analysis (ETABS / SAFE): which tables hold the cracking options and the nonlinear cracked
load cases, on a copy of SAFE's own Example 16 (S16.FDB: cracked slab, published mid-span 13.55 / 24.51 mm) and a blank
ETABS model. Output tests\results\diag_crack.txt."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="diagcrack-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, show  # noqa: E402,I001

EX = HERE.parent / "CSI Solved Examples"
WORDS = ("crack", "load case", "nonlinear", "long term", "creep", "shrink", "analysis option", "reinforc")


def raw(label, fn):
    try:
        r = com(fn)
        print(f"RAW {label}: {r}", flush=True)
        return r
    except Exception as exc:  # noqa: BLE001
        print(f"RAW {label}: EXC {exc}", flush=True)
        return None


def all_tables(sap, sw):
    r = raw(f"{sw} GetAllTables", lambda: sap.DatabaseTables.GetAllTables(0, [], [], []))
    keys = list(r[1]) if r else []
    hits = [k for k in keys if any(w in k.lower() for w in WORDS)]
    print(f"INFO {sw} {len(keys)} tables; matching:", hits, flush=True)
    return hits


def fields(sap, sw, key):
    raw(f"{sw} fields {key}", lambda: sap.DatabaseTables.GetAllFieldsInTable(key, 0, 0, [], [], [], [], []))


def rows(sw, key, n=40):
    q = show(f"table {key}", "query_database_table", {"software": sw, "table_key": key, "max_rows": n}, limit=60)
    print(f"RESULT {sw} {key}:", q.get("records", q.get("rows")) if isinstance(q, dict) else q, flush=True)


def safe():
    src = EX / "Safe" / "Models" / "Analysis Examples" / "S16.FDB"
    dst = OUT / "S16.FDB"
    shutil.copy2(src, dst)
    show("open S16", "open_or_save_model", {"software": "SAFE", "action": "open", "file_path": str(dst)}, limit=100)
    sap = bridge.sap_model("SAFE")
    names = raw("cases", lambda: sap.LoadCases.GetNameList(0, []))
    for n in (list(names[1]) if names else []):
        raw(f"case type {n}", lambda n=n: sap.LoadCases.GetTypeOAPI(n, 0, 0))
    for k in all_tables(sap, "SAFE"):
        fields(sap, "SAFE", k)
        rows("SAFE", k)
    show("run", "run_analysis", {"software": "SAFE"}, limit=200)
    for k in all_tables(sap, "SAFE"):
        if "crack" in k.lower():
            rows("SAFE", k, 20)
    show("displ", "get_results", {"software": "SAFE", "result_type": "joint_displacements", "units": "kN_mm_C",
                                   "max_rows": 400, "export": "none"}, limit=400)


def etabs():
    show("new", "new_model", {"software": "ETABS", "kind": "grid_only", "discard_open_model": True,
                              "file_path": str(OUT / "crack_blank.edb")}, limit=100)
    sap = bridge.sap_model("ETABS")
    for k in all_tables(sap, "ETABS"):
        fields(sap, "ETABS", k)


for sw, fn in (("SAFE", safe), ("ETABS", etabs)):
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible=True)
        fn()
    except Exception as exc:  # noqa: BLE001
        import traceback
        print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc()[-1500:], flush=True)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
print("DONE", flush=True)
sys.exit(0)
