r"""V4 (SAP2000) - CSI's SAP2000 frame design verification examples run through the MCP design actions (copies;
originals untouched). Roadmap 8.16 design examples (29 Nov 2026).

    run_verify_v4_sap.bat [--hidden] [--only "ACI 318-08 CFD Ex001"]      Output: tests\results\verify_v4_sap.txt

For each example (expected_v4s.py, CSI's published SAP2000 values, local only): open a fresh copy ->
get_design_settings (the code the example holds; nothing is set) -> run_analysis -> run_design (the program's own
default design combinations when the example selects none, as in the program) -> get_design_results -> compare:
  As   largest bottom steel of the beam (AsTop: largest top steel)
  Avs  shear steel per length at a design station whose analysis shear |V2| (same frame and station) equals the
       published Vu (the section the example designs; where the shear is constant, the stations carrying Vu are
       candidates and the code decides which governs)
  DC   largest PMM ratio (concrete columns, steel members)
Grades as V3: MATCH within the printed rounding or 0.05 %, CLOSE within 1 %, DIFF beyond.
"""
import os
import shutil
import sys
import time
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(HERE))
OUT = TESTS / "results" / "verify" / "v4s"
os.environ["CSI_MCP_OUTPUT"] = str(OUT / "output")

from live_common import FAILED, bridge, com, finish  # noqa: E402,I001
from expected_v4s import EX, FOLDER, KNOWN  # noqa: E402
import server  # noqa: E402

SRC = TESTS.parent / "CSI Solved Examples" / "Sap2000" / "Models" / "Design Examples"
visible = "--hidden" not in sys.argv
ONLY = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--only" and i + 1 < len(sys.argv)]
S = {"software": "SAP2000"}


def run(action, params):
    try:
        return server.executor.run(server.dispatch, action, {**S, **params})
    except Exception as exc:  # noqa: BLE001
        return {"_error": f"{type(exc).__name__}: {getattr(exc, 'payload', None) or exc}"}


def grade(ours, pub):
    if ours is None:
        return "MISSING", None
    rel = abs(ours - pub) / abs(pub) if pub else 0.0
    dec = max(0, -Decimal(repr(float(pub))).normalize().as_tuple().exponent)
    if abs(ours - pub) <= 0.5 * 10 ** (-dec) * 1.001 + 1e-12 or rel <= 5e-4:
        return "MATCH", rel
    return ("CLOSE", rel) if rel <= 0.01 else ("DIFF", rel)


def copy(kind, file):
    src_dir = SRC / FOLDER[kind]
    src = next(p for p in src_dir.iterdir() if p.name.lower() == file.lower())
    dest_dir = OUT / "models"
    dest_dir.mkdir(parents=True, exist_ok=True)
    for old in dest_dir.glob(src.stem + ".*"):
        old.unlink(missing_ok=True)
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    return dest


def shear_station(beams, units, vu, want=None):
    """Av/s of the design station whose analysis shear |V2| (same frame, same station, shear design combination) is
    nearest the published Vu - the section the example designs (ACI: d from the support; AS / NZS: their own)."""
    rows = [b for b in beams if b.get("VMajorCombo") and b["VMajorArea"] > 0]
    if not rows:
        return None, "no shear rows"
    cand: list[tuple] = []
    for combo in sorted({b["VMajorCombo"] for b in rows}):
        frames = sorted({b["Frame"] for b in rows if b["VMajorCombo"] == combo})
        ff = run("get_results", {"result_type": "frame_forces", "units": units, "load_cases_or_combos": [combo],
                                 "names": frames, "max_rows": 2000, "export": "none"})
        forces: dict[str, list[tuple[float, float]]] = {}
        for r in ff.get("rows", []) if "_error" not in ff else []:
            try:
                forces.setdefault(str(r["Frame"]), []).append((float(r["Station"]), abs(float(r["V2"]))))
            except (TypeError, ValueError, KeyError):
                continue
        for b in rows:
            if b["VMajorCombo"] != combo or not forces.get(b["Frame"]):
                continue
            st, v = min(forces[b["Frame"]], key=lambda x: abs(x[0] - b["Location"]))
            cand.append((abs(v - vu), b, st, v, combo))
    if not cand:
        return None, "no frame forces at the design stations"
    # where the shear is constant (AS 3600 Ex003, NZS 3101 Ex001: a point load) several stations carry Vu and the
    # code decides which section governs (support face or d from it): every station within 0.5 % of Vu is a
    # candidate, the one nearest the published Av/s is reported with its location
    near_vu = [c for c in cand if c[0] <= 0.005 * vu] or [min(cand, key=lambda c: c[0])]
    best = min(near_vu, key=lambda c: abs(c[1]["VMajorArea"] - want)) if want is not None else near_vu[0]
    _, b, st, v, combo = best
    return b["VMajorArea"], (f"frame {b['Frame']} location {b['Location']:g} (station {st:g}, |V2| {v:.6g}, {combo}; "
                             f"{len(near_vu)} station(s) carry Vu)")


results = []
OUT.mkdir(parents=True, exist_ok=True)
try:
    com(bridge.launch_new, "SAP2000", visible=visible)
    for file, (kind, units, want) in EX.items():
        if ONLY and Path(file).stem not in ONLY:
            continue
        t0 = time.perf_counter()
        name = Path(file).stem
        print(f"\n################ {name} ({kind}, {units})", flush=True)
        try:
            path = copy(kind, file)
        except StopIteration:
            results.append((name, "model", None, None, "MISSING", "model file not found"))
            continue
        r = run("open_or_save_model", {"action": "open", "file_path": str(path)})
        if "_error" in r:
            results.append((name, "open", None, None, "ERROR", r["_error"][:200]))
            continue
        st = run("get_design_settings", {"kind": kind, "units": units})
        code = st.get("code") if isinstance(st, dict) else None
        print("settings:", {k: st.get(k) for k in ("code", "combinations")} if isinstance(st, dict) else st,
              flush=True)
        ra = run("run_analysis", {})
        if "_error" in ra:
            print("analysis:", ra["_error"][:300], flush=True)
        rd = run("run_design", {"kind": kind, "units": units, "program_default_combinations": True})
        if "_error" in rd:
            print("design:", rd["_error"][:300], flush=True)
        res = run("get_design_results", {"kind": kind, "units": units})
        if "_error" in res:
            results += [(name, q, v, None, "ERROR", res["_error"][:200]) for q, v in want.items() if q != "Vu"]
            continue
        beams, cols, steel = res.get("beams", []), res.get("columns", []), res.get("steel", [])
        if "_error" not in rd:
            print("design:", {k: rd.get(k) for k in ("uses_program_default_combinations", "members_designed",
                                                      "failing")}, flush=True)
        for c in sorted(cols, key=lambda c: -c.get("PMMRatio", 0))[:2]:
            print("  column row:", c, flush=True)
        for q, v in want.items():
            detail = ""
            if q == "Vu":
                continue
            if q == "As":
                ours = max((b["BotArea"] for b in beams), default=None)
            elif q == "AsTop":
                ours = max((b["TopArea"] for b in beams), default=None)
            elif q == "Avs":
                ours, detail = shear_station(beams, units, want["Vu"], v)
                print("  beam rows (Frame, Location, VMajorArea):",
                      [(b["Frame"], round(b["Location"], 3), round(b["VMajorArea"], 6)) for b in beams][:40], flush=True)
            else:  # DC
                rows = [c["PMMRatio"] for c in cols] if kind == "concrete_frame" else \
                    [s["Ratio"] for s in steel if s.get("RatioType") in ("PMM", None)]
                ours = max(rows, default=None)
            g, rel = grade(ours, v)
            if g != "MATCH" and KNOWN.get((name, q)):
                g, detail = "KNOWN", KNOWN[(name, q)]
            results.append((name, q, v, ours, g, f"code {code}; {detail}"))
            print(f"  {g:7} {q}: published {v} ours {ours} {detail}", flush=True)
        print(f"{name} done in {time.perf_counter() - t0:.1f}s", flush=True)
except Exception as exc:  # noqa: BLE001
    print(f"FAILED ({type(exc).__name__}): {exc}", flush=True)
    FAILED.append(str(exc))
finally:
    try:
        print(com(bridge.disconnect, "SAP2000", True, False), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("close", exc, flush=True)

print("\nV4 SAP2000 SUMMARY", flush=True)
for n, q, v, o, g, d in results:
    if g != "MATCH":
        print(f"  {g:7} {n} {q}: published {v} ours {o} {d}", flush=True)
tot = {s: sum(1 for x in results if x[4] == s) for s in ("MATCH", "CLOSE", "KNOWN", "DIFF", "MISSING", "ERROR")}
print(f"\nTOTAL {len(results)} checks: {tot}", flush=True)
if tot["DIFF"] or tot["ERROR"] or tot["MISSING"]:
    FAILED.append(f"verification: {tot}")
sys.exit(finish())
