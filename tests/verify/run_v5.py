r"""V5 (roadmap 8.16): the full regression run for a release - every live test and every verification on CSI's
examples, one after another, with one summary (0.27.0; 0.31.0 adds live_817 - live_crack and verify_v4_sap).

    tests\run_verify_v5.bat [--quick]       (about 1.5-2 hours; --quick: the live tests only, no V1 / V2 / V3 / V4)
    Output: tests\results\v5_summary.txt (ends RESULT=OK), each suite's own log as usual

Each suite runs as its own .bat (a new CSI instance per suite, so one failure does not spoil the next); the summary
takes each log's last RESULT= / TOTAL line. CSI's example models are copied, never opened in place (V1-V4 rules).
"""
import subprocess
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
RESULTS = TESTS / "results"
LIVE = ["live_edit", "live_word", "live_rebar", "live_sections", "live_sap5", "live_sap5c", "live_slabs",
        "live_autoload", "live_wind", "live_diagrams", "live_props85", "live_86", "live_811", "live_815", "live_88",
        "live_812", "live_813", "live_followups", "live_819", "live_818", "live_817", "live_820", "live_crack"]
VISIBLE = {"live_820"}
VERIFY = ["verify_v1", "verify_v2", "verify_v4", "verify_v4_safe", "verify_v4_sap", "verify_v3"]


def last_result(log: Path) -> str:
    if not log.exists():
        return "NO LOG"
    lines = [x.strip() for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    res = [x for x in lines if x.startswith("RESULT=") or x.startswith("TOTAL ")]
    return " | ".join(res[-2:]) if res else (lines[-1][:200] if lines else "EMPTY")


def main() -> int:
    suites = LIVE + ([] if "--quick" in sys.argv else VERIFY)
    rows, bad = [], []
    t_all = time.perf_counter()
    for name in suites:
        bat = TESTS / f"run_{name}.bat"
        if not bat.exists():
            rows.append(f"{name:18} SKIPPED (no {bat.name})")
            continue
        t0 = time.perf_counter()
        print(f"running {name} ...", flush=True)
        try:
            # live_820: SAP2000 27.1 runs concrete shell design only with its window shown (measured 29 Nov)
            extra = [] if name in VISIBLE else ["--hidden"]
            subprocess.run(["cmd", "/c", str(bat), *extra], cwd=TESTS, timeout=3 * 3600, check=False)
        except subprocess.TimeoutExpired:
            rows.append(f"{name:18} TIMEOUT after 3 h")
            bad.append(name)
            continue
        res = last_result(RESULTS / f"{name}.txt")
        ok = "RESULT=OK" in res
        rows.append(f"{name:18} {'OK  ' if ok else 'FAIL'} {res}  ({(time.perf_counter() - t0) / 60:.1f} min)")
        if not ok:
            bad.append(name)
        print(rows[-1], flush=True)
    summary = [f"V5 regression {time.strftime('%Y-%m-%d %H:%M')}, {len(suites)} suites, "
               f"{(time.perf_counter() - t_all) / 60:.0f} min", *rows,
               f"failed: {bad}" if bad else "all suites OK", "RESULT=" + ("OK" if not bad else "FAILED")]
    (RESULTS / "v5_summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary), flush=True)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
