r"""Probe for 8.20 on copies of CSI example models: raw composite column summary, raw shell design requests, ETABS
shell StartDesign, all SAP2000 shell rows. Output tests\results\diag_820.txt."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="diag820-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)
from live_common import bridge, com, show  # noqa: E402,I001

EX = HERE.parent / "CSI Solved Examples"


def copy_open(sw, rel):
    src = EX / rel
    dst = OUT / src.name.replace(" ", "_")
    shutil.copy2(src, dst)
    show(f"open {dst.name}", "open_or_save_model", {"software": sw, "action": "open", "file_path": str(dst)},
         limit=100)
    return bridge.sap_model(sw)


def raw(label, fn):
    try:
        print(f"RAW {label}: {com(fn)}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"RAW {label}: EXC {exc}", flush=True)


def tables(sw, words):
    t = show("tables", "list_available_tables", {"software": sw, "search_term": words, "max_results": 40}, limit=100)
    keys = [x.get("key") for x in t.get("tables", [])] if isinstance(t, dict) and not t.get("_error") else []
    print(f"INFO tables '{words}':", keys, flush=True)
    return keys


def etabs():
    sap = copy_open("ETABS", "Etabs/Models/Design Examples/Composite Column/AISC-360-22 Example 001.EDB")
    raw("frames", lambda: sap.FrameObj.GetNameList(0, []))
    raw("analyze", lambda: sap.Analyze.RunAnalysis())
    d = sap.DesignCompositeColumn
    raw("start", lambda: d.StartDesign())
    raw("summary All group", lambda: d.GetSummaryResults("All", 0, [], [], [], [], [], [], [], [], [], [], [], [],
                                                          [], 1))
    names = com(lambda: sap.FrameObj.GetNameList(0, []))
    for n in list(names[1])[:3]:
        raw(f"summary {n}", lambda n=n: d.GetSummaryResults(n, 0, [], [], [], [], [], [], [], [], [], [], [], [], [],
                                                            0))
    for k in tables("ETABS", "composite column"):
        q = show(f"table {k}", "query_database_table", {"software": "ETABS", "table_key": k, "max_rows": 10},
                 limit=100)
        print(f"RESULT table {k}:", q.get("rows") if isinstance(q, dict) else q, flush=True)
    sap = copy_open("ETABS", "Etabs/Models/Design Examples/Concrete Shell/EN 2-2004 Example 001.EDB")
    r = sap.DesignConcreteShell.DesignRequest
    raw("requests", lambda: r.GetRequestList(0, []))
    raw("groups R1", lambda: r.GetGroupList("R1", 0, []))
    raw("combos R1", lambda: r.GetComboList("R1", 0, []))
    raw("code", lambda: sap.DesignConcreteShell.GetCode(""))
    raw("analyze", lambda: sap.Analyze.RunAnalysis())
    raw("locked", lambda: sap.GetModelIsLocked())
    raw("start shell design", lambda: sap.DesignConcreteShell.StartDesign())
    for k in tables("ETABS", "shell design"):
        q = show(f"table {k}", "query_database_table", {"software": "ETABS", "table_key": k, "max_rows": 40,
                                                         "filters": {"Area": "7|F7"}}, limit=100)
        print(f"RESULT table {k}:", q.get("rows") if isinstance(q, dict) else q, flush=True)


def sap2000():
    sap = copy_open("SAP2000", "Sap2000/Models/Design Examples/Concrete Shell/ACI 350-20 Ex001.sdb")
    r = sap.DesignConcreteShell.DesignRequest
    raw("requests", lambda: r.GetRequestList(0, []))
    raw("groups R1", lambda: r.GetGroupList("R1", 0, []))
    raw("combos R1", lambda: r.GetComboList("R1", 0, []))
    raw("analyze", lambda: sap.Analyze.RunAnalysis())
    raw("start shell design", lambda: sap.DesignConcreteShell.StartDesign())
    for k in tables("SAP2000", "shell design"):
        q = show(f"table {k}", "query_database_table", {"software": "SAP2000", "table_key": k, "max_rows": 1000},
                 limit=100)
        rows = q.get("rows", []) if isinstance(q, dict) else []
        print(f"INFO table {k}: {len(rows)} rows", flush=True)
        for row in rows:
            try:
                v = [float(row.get(f) or 0) for f in ("As1Top", "As2Top", "As1Bot", "As2Bot")]
            except (TypeError, ValueError):
                continue
            if abs(v[0] - 0.193) < 0.003 and abs(v[2] - 0.174) < 0.003:
                print("RESULT candidate", row, flush=True)


for sw, fn in (("ETABS", etabs), ("SAP2000", sap2000)):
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
