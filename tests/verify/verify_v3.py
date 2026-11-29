r"""V3 (roadmap 8.16): Phase 5 features checked on copies of CSI's own verification examples. Not run yet when
written (0.27.0).

    run_verify_v3.bat [--hidden] [--only "Example 7-002"]
    Output: tests\results\verify_v3.txt, tests\results\verify\v3_results.csv

Same rules as V1 (verify_v1.py): a fresh copy of each model (originals are never opened in place), run_analysis,
every value read through get_results exactly as Claude would call it, graded against CSI's published program value
(MATCH within the printed rounding or 0.05 %, CLOSE within 1 %, DIFF beyond, MISSING when the row is not found).
Expected values live in expected_v3.py (taken from CSI's PDFs; local only, never published).

Selections: {"joint": name} | {"any": True} (the largest magnitude among the rows of the case, sign kept).
A check whose case is None takes every case that ran and keeps the largest magnitude; case "<combo>" takes the model's
only response combination (7-002 publishes POINT - SELF as a combination); case "A - B" reads both cases (last step)
and takes the difference (7-003 has no combination).
"""
import csv
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(HERE))
OUT = TESTS / "results" / "verify"
os.environ["CSI_MCP_OUTPUT"] = str(OUT / "output")

from live_common import FAILED, bridge, com, finish  # noqa: E402,I001
from expected_v3 import CHECKS, MODELS_V3  # noqa: E402
from verify_models import MODELS, model_copy  # noqa: E402
import server  # noqa: E402

MODELS.update(MODELS_V3)
args = sys.argv[1:]
visible = "--hidden" not in args
only_models = [args[i + 1] for i, a in enumerate(args) if a == "--only" and i + 1 < len(args)]


def run(action, params):
    try:
        return server.executor.run(server.dispatch, action, params)
    except Exception as exc:  # noqa: BLE001
        return {"_error": f"{type(exc).__name__}: {getattr(exc, 'payload', None) or exc}"}


def grade(ours: float, pub: float) -> tuple[str, float]:
    rel = abs(ours - pub) / abs(pub) if pub else (0.0 if abs(ours) < 1e-9 else float("inf"))
    s = repr(float(pub))
    dec = len(s.split(".")[1].rstrip("0")) if "." in s and "e" not in s else 0
    if abs(ours - pub) <= 0.5 * 10 ** (-dec) * 1.001 + 1e-12 or rel <= 5e-4:
        return "MATCH", rel
    return ("CLOSE", rel) if rel <= 0.01 else ("DIFF", rel)


def pick(check, rows):
    sel, comp = check["sel"], check["comp"]
    if check["case"] is not None:
        rows = [r for r in rows if str(r.get("LoadCase")) == check["case"]]
    if "joint" in sel:
        rows = [r for r in rows if str(r.get("Joint")) == sel["joint"]]
    vals = [float(r[comp]) for r in rows if r.get(comp) is not None]
    if not vals:
        return None, "no row"
    v = max(vals, key=abs)
    return (abs(v) if check["abs"] else v), ""


by_model = defaultdict(list)
for c in CHECKS:
    if not only_models or c["model"] in only_models:
        by_model[c["model"]].append(c)
OUT.mkdir(parents=True, exist_ok=True)
results = []
programs = sorted({MODELS[m][0] for m in by_model})
for sw in programs:
    models = [m for m in by_model if MODELS[m][0] == sw]
    print(f"\n################ {sw}: {len(models)} models, {sum(len(by_model[m]) for m in models)} checks", flush=True)
    try:
        com(bridge.launch_new, sw, visible=visible)
    except Exception as exc:  # noqa: BLE001
        FAILED.append(f"{sw} start: {exc}")
        continue
    try:
        for model in models:
            t0 = time.perf_counter()
            path = model_copy(model)
            r = run("open_or_save_model", {"software": sw, "action": "open", "file_path": str(path)})
            if "_error" in r:
                results += [{**c, "status": "ERROR", "ours": None, "detail": "open failed"} for c in by_model[model]]
                continue
            ra = run("run_analysis", {"software": sw})
            if "_error" in ra:
                print(f"{model}: ANALYSIS: {str(ra['_error'])[:300]}", flush=True)
            status = com(bridge.case_status, bridge.sap_model(sw))
            ran = [k for k, v in status.items() if v == "Finished"]
            combos = com(bridge.name_list, bridge.sap_model(sw), "RespCombo")
            print(f"{model}: cases that ran {ran}; combinations {combos}", flush=True)
            cache = {}
            for c in by_model[model]:
                if c["case"] == "<combo>":
                    # published as a response combination (e.g. POINT - SELF in 7-002 / 7-003): the model's only one
                    if len(combos) != 1:
                        results.append({**c, "status": "MISSING", "ours": None,
                                        "detail": f"expected one combination, found {combos}"})
                        continue
                    c = {**c, "case": combos[0]}
                if c["case"] and " - " in c["case"]:
                    # published as the difference of two cases (7-003: POINT - SELF, the model has no combination)
                    a_case, b_case = [x.strip() for x in c["case"].split(" - ")]
                    vals = []
                    for cs in (a_case, b_case):
                        rr = run("get_results", {"software": sw, "result_type": c["rt"], "units": c["units"],
                                                 "load_cases_or_combos": [cs], "step_option": "last_step",
                                                 "max_rows": 2000, "export": "none"})
                        v, _ = pick({**c, "case": cs, "abs": False}, rr.get("rows", []) if "_error" not in rr else [])
                        vals.append(v)
                    if None in vals:
                        results.append({**c, "status": "MISSING", "ours": None, "detail": f"rows {vals}"})
                        continue
                    ours = abs(vals[0] - vals[1]) if c["abs"] else vals[0] - vals[1]
                    st, rel = grade(ours, c["published"])
                    results.append({**c, "status": st, "ours": ours, "rel": rel, "detail": f"{a_case} {vals[0]:.5g} - {b_case} {vals[1]:.5g}"})
                    continue
                cases = [c["case"]] if c["case"] else ran
                key = (c["rt"], tuple(cases), c["units"], c["step"])
                if key not in cache:
                    cache[key] = run("get_results", {"software": sw, "result_type": c["rt"], "units": c["units"],
                                                     "load_cases_or_combos": cases, "step_option": c["step"],
                                                     "max_rows": 2000, "export": "none"})
                res = cache[key]
                if "_error" in res:
                    results.append({**c, "status": "ERROR", "ours": None, "detail": str(res["_error"])[:200]})
                    continue
                ours, detail = pick(c, res.get("rows", []))
                if ours is None:
                    results.append({**c, "status": "MISSING", "ours": None, "detail": detail})
                    continue
                st, rel = grade(ours, c["published"])
                results.append({**c, "status": st, "ours": ours, "rel": rel, "detail": detail})
            mine = [x for x in results if x["model"] == model]
            tally = {s: sum(1 for x in mine if x["status"] == s) for s in ("MATCH", "CLOSE", "DIFF", "MISSING", "ERROR")}
            print(f"{model}: {tally} ({time.perf_counter() - t0:.1f}s)", flush=True)
            for x in mine:
                if x["status"] != "MATCH":
                    print(f"   {x['status']:7} {x['case']} {x['rt']}/{x['comp']} sel={x['sel']} published "
                          f"{x['published']} ours {x['ours']} {x.get('detail', '')} {x['note']}", flush=True)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"could not close {sw}: {exc}", flush=True)

with open(OUT / "v3_results.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh)
    w.writerow(["model", "case", "result_type", "component", "selection", "units", "published", "ours", "rel_diff",
                "status", "independent", "note", "detail"])
    for x in results:
        w.writerow([x["model"], x["case"], x["rt"], x["comp"], x["sel"], x["units"], x["published"], x["ours"],
                    x.get("rel"), x["status"], x["independent"], x["note"], x.get("detail", "")])
tot = {s: sum(1 for x in results if x["status"] == s) for s in ("MATCH", "CLOSE", "DIFF", "MISSING", "ERROR")}
print(f"\nTOTAL {len(results)} checks: {tot}", flush=True)
if tot["DIFF"] or tot["ERROR"] or tot["MISSING"]:
    FAILED.append(f"verification: {tot}")
sys.exit(finish())
