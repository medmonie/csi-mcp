r"""Regression run for a release: the selected live suites, one after another, with one summary.

    tests\run_regression.bat               (about 1 hour)
    Output: tests\results\regression_summary.txt (ends RESULT=OK), each suite's own log as usual

Each suite runs as its own .bat (a new CSI instance per suite, so one failure does not spoil the next); the summary
takes each log's last RESULT= / TOTAL line. The live tests build their own models; the verification on CSI's solved
examples (V1-V6) was removed on 30 Nov 2026 together with the examples.
"""
import subprocess
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
RESULTS = TESTS / "results"
LIVE = ["live_edit", "live_word", "live_rebar", "live_sections", "live_sap5", "live_sap5c", "live_slabs",
        "live_autoload", "live_wind", "live_props85", "live_86", "live_811", "live_815", "live_88",
        "live_812", "live_813", "live_followups", "live_819", "live_818", "live_817"]


def last_result(log: Path) -> str:
    if not log.exists():
        return "NO LOG"
    lines = [x.strip() for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    results = [x for x in lines if x.startswith("RESULT=")]
    # the last RESULT= line decides: an earlier success marker cannot pass a run, and text an interpreter or COM
    # writes while it exits (after RESULT=OK) cannot fail one
    return results[-1] if results else (lines[-1][:200] if lines else "EMPTY")


def main() -> int:
    suites = LIVE
    RESULTS.mkdir(parents=True, exist_ok=True)
    rows, bad = [], []
    t_all = time.perf_counter()
    for name in suites:
        bat = TESTS / f"run_{name}.bat"
        if not bat.exists():
            rows.append(f"{name:18} FAIL (missing {bat.name})")
            bad.append(name)
            continue
        log = RESULTS / f"{name}.txt"
        previous = log.stat().st_mtime_ns if log.exists() else None
        t0 = time.perf_counter()
        print(f"running {name} ...", flush=True)
        try:
            run = subprocess.run(["cmd", "/c", bat.name, "--hidden"], cwd=TESTS, timeout=3 * 3600, check=False)
        except subprocess.TimeoutExpired:
            rows.append(f"{name:18} TIMEOUT after 3 h")
            bad.append(name)
            break  # the native child may still be running
        res = last_result(log)
        fresh = log.exists() and log.stat().st_mtime_ns != previous
        ok = run.returncode == 0 and fresh and res == "RESULT=OK"
        if not ok:
            res = f"exit={run.returncode}, fresh_log={fresh}, last line={res}"
        rows.append(f"{name:18} {'OK  ' if ok else 'FAIL'} {res}  ({(time.perf_counter() - t0) / 60:.1f} min)")
        if not ok:
            bad.append(name)
        print(rows[-1], flush=True)
    summary = [f"Regression {time.strftime('%Y-%m-%d %H:%M')}, {len(suites)} suites, "
               f"{(time.perf_counter() - t_all) / 60:.0f} min", *rows,
               f"failed: {bad}" if bad else "all suites OK", "RESULT=" + ("OK" if not bad else "FAILED")]
    (RESULTS / "regression_summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary), flush=True)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
