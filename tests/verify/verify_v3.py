r"""V3 (roadmap 8.16): features checked on copies of CSI's own verification examples (batch 1 in 0.27.0, batch 2
29 Nov: the examples whose features the MCP reads, values from SAP2000_Verification.xls and the ETABS / SAFE PDFs).

    run_verify_v3.bat [--hidden] [--only "Example 7-002"] [--b3]
    Output: tests\results\verify_v3.txt, tests\results\verify\v3_results.csv

Same rules as V1 (verify_v1.py): a fresh copy of each model (originals are never opened in place), run_analysis,
every value read through get_results exactly as Claude would call it, graded against CSI's published program value
(MATCH within the printed rounding or 0.05 %, CLOSE within 1 %, DIFF beyond, MISSING when the row is not found).
Expected values live in expected_v3.py (taken from CSI's PDFs; local only, never published).

Selections (combined): {"joint": name} | {"avg": [joints], "absavg": bool} (average over joints, batch 3) |
{"point": joint, "area" / "solid": object} (stress rows at a joint of an element) | {"link": name} | {"frame": name, "at": fraction of length or "absmax"} |
{"mode": n} | {"step": x} (StepNum equal to x - a step number or a time; step "step_by_step") | {"steptype": "Max"} | {"any": True} / {} (the largest magnitude
among the remaining rows of the case, sign kept) | {"at_def": x, "def_comp": "U1|U2|U3"} (the step whose link
deformation is x). KNOWN: a DIFF that is explained in the check's "known" note (counted apart, not a failure). comp "A|B" takes the largest of the components.
A check whose case is None takes every case that ran and keeps the largest magnitude; case "<combo>" takes the model's
only response combination (7-002 publishes POINT - SELF as a combination); case "A - B" reads both cases (last step)
and takes the difference (7-003 has no combination).
"""
import csv
import os
import sys
import time
from collections import defaultdict
from decimal import Decimal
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
if "--b3" in args:
    # batch 3 only (run_verify_v3b.bat)
    from expected_v3 import B3  # noqa: E402
    only_models = sorted({c["model"] for c in B3})


def run(action, params):
    try:
        return server.executor.run(server.dispatch, action, params)
    except Exception as exc:  # noqa: BLE001
        return {"_error": f"{type(exc).__name__}: {getattr(exc, 'payload', None) or exc}"}


def grade(ours: float, pub: float) -> tuple[str, float]:
    rel = abs(ours - pub) / abs(pub) if pub else (0.0 if abs(ours) < 1e-9 else float("inf"))
    # decimals as printed (1.7e-06 has 7: before batch 3 an exponent form counted as 0 decimals)
    dec = max(0, -Decimal(repr(float(pub))).normalize().as_tuple().exponent)
    if abs(ours - pub) <= 0.5 * 10 ** (-dec) * 1.001 + 1e-12 or rel <= 5e-4:
        return "MATCH", rel
    return ("CLOSE", rel) if rel <= 0.01 else ("DIFF", rel)


def pick(check, rows):
    sel, comp = check["sel"], check["comp"]
    if check["case"] is not None:
        rows = [r for r in rows if str(r.get("LoadCase")) == check["case"]]
    if "avg" in sel:
        # CSI publishes some values as the average of several joints (2-002: "average of jts 7 and 14"; "absavg":
        # average of the absolute values)
        comps = comp.split("|")
        per = []
        for j in sel["avg"]:
            v = [float(r[k]) for r in rows if str(r.get("Joint")) == j for k in comps if r.get(k) is not None]
            if not v:
                return None, f"no row for joint {j}"
            x = max(v, key=abs)
            per.append(abs(x) if sel.get("absavg") else x)
        v = sum(per) / len(per)
        return (abs(v) if check["abs"] else v), f"joints {sel['avg']}: {[round(x, 6) for x in per]}"
    if "joint" in sel:
        rows = [r for r in rows if str(r.get("Joint")) == sel["joint"]]
    for key, col in (("point", "PointElm"), ("area", "Area"), ("solid", "Solid")):
        if key in sel:
            rows = [r for r in rows if str(r.get(col)) == str(sel[key])]
    if "link" in sel:
        rows = [r for r in rows if str(r.get("Link")) == sel["link"]]
    if "frame" in sel:
        rows = [r for r in rows if str(r.get("Frame")) == sel["frame"]]
        at = sel.get("at", "absmax")
        if at != "absmax" and rows:
            L = max(float(r["Station"]) for r in rows)
            near = [r for r in rows if abs(float(r["Station"]) - at * L) <= 1e-3 * L + 1e-6]
            if not near:
                return None, f"no output station at {at} L (stations {sorted({float(r['Station']) for r in rows})[:12]})"
            rows = near
    if "mode" in sel:
        rows = [r for r in rows if int(round(float(r.get("StepNum") or 0))) == sel["mode"]]
    if "step" in sel:
        rows = [r for r in rows if r.get("StepNum") is not None and abs(float(r["StepNum"]) - sel["step"]) < 1e-6]
    if "steptype" in sel:
        rows = [r for r in rows if str(r.get("StepType")) == sel["steptype"]]
    comps = comp.split("|")      # "P|V2|V3": the largest of these components (link with its own local axes)
    vals = [float(r[k]) for r in rows for k in comps if r.get(k) is not None]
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
                if "at_def" in c["sel"]:
                    # link force at a given link deformation (6-008 / 6-009): find that step in the deformations
                    rd = run("get_results", {"software": sw, "result_type": "link_deformations", "units": c["units"],
                                             "load_cases_or_combos": [c["case"]], "step_option": "step_by_step",
                                             "max_rows": 2000, "export": "none"})
                    best = None
                    for r in rd.get("rows", []) if "_error" not in rd else []:
                        d = max((float(r[k]) for k in c["sel"]["def_comp"].split("|") if r.get(k) is not None),
                                key=abs, default=None)
                        if d is not None and r.get("StepNum") is not None and (
                                best is None or abs(d - c["sel"]["at_def"]) < abs(best[0] - c["sel"]["at_def"])):
                            best = (d, float(r["StepNum"]))
                    if best is None or abs(best[0] - c["sel"]["at_def"]) > 0.02 * abs(c["sel"]["at_def"]) + 1e-3:
                        results.append({**c, "status": "MISSING", "ours": None,
                                        "detail": f"no step at deformation {c['sel']['at_def']} (nearest {best})"})
                        continue
                    c = {**c, "sel": {"step": best[1]}, "step": "step_by_step"}
                cases = [c["case"]] if c["case"] else ran
                # a joint check reads that joint only (long time histories pass max_rows for all joints)
                names = ([c["sel"]["joint"]] if "joint" in c["sel"] and c["step"] == "step_by_step" else
                         list(c["sel"]["avg"]) if "avg" in c["sel"] and c["rt"].startswith("joint_") else None)
                key = (c["rt"], tuple(cases), c["units"], c["step"], tuple(names or ()))
                if key not in cache:
                    q = {"software": sw, "result_type": c["rt"], "units": c["units"], "load_cases_or_combos": cases,
                         "step_option": c["step"], "max_rows": 2000, "export": "none"}
                    if names:
                        q["names"] = names
                    cache[key] = run("get_results", q)
                res = cache[key]
                if "_error" in res:
                    results.append({**c, "status": "ERROR", "ours": None, "detail": str(res["_error"])[:200]})
                    continue
                ours, detail = pick(c, res.get("rows", []))
                if ours is None:
                    results.append({**c, "status": "MISSING", "ours": None, "detail": detail})
                    continue
                st, rel = grade(ours, c["published"])
                if st != "MATCH" and c.get("known"):
                    st, detail = "KNOWN", c["known"]
                results.append({**c, "status": st, "ours": ours, "rel": rel, "detail": detail})
            mine = [x for x in results if x["model"] == model]
            tally = {s: sum(1 for x in mine if x["status"] == s) for s in ("MATCH", "CLOSE", "KNOWN", "DIFF", "MISSING", "ERROR")}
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
tot = {s: sum(1 for x in results if x["status"] == s)
       for s in ("MATCH", "CLOSE", "KNOWN", "DIFF", "MISSING", "ERROR")}
print(f"\nTOTAL {len(results)} checks: {tot}", flush=True)
if tot["DIFF"] or tot["ERROR"] or tot["MISSING"]:
    FAILED.append(f"verification: {tot}")
sys.exit(finish())
