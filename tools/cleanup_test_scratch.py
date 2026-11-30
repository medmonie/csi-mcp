r"""Remove the scratch the live tests and V6 left behind (30 Nov 2026), after checking for leftover V6 runners.

    python tools\cleanup_test_scratch.py [--dry-run]      (run_cleanup_tests.bat writes tests\results\cleanup.txt)

Checks for cmd / python processes whose command line names run_verify_v6*.bat or verify_v6.py (old V6 loops that hung
on exit), and the CSI scratch instances V6 recorded (tests\results\verify\v6\pid_*.txt) - nothing else.
Deletes (scratch only; results, logs, CSVs and the saved V6 tables stay):
  tests\results\verify\v6\models, probe, output and its current_* / pid_* / progress_* files
  tests\results\<live|diag|difu>...-xxxxxxxx  (temporary model folders of the live tests)
  tests\results\cancel_test.*, combo_probe*.*  (analysis files of two probes)
  tests\results\_csi_mcp_snapshots
The CSI Solved Examples folder is never touched.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "tests" / "results"
V6 = RES / "verify" / "v6"
DRY = "--dry-run" in sys.argv
TEMP_DIR = re.compile(r"^(live|diag|difu)[a-z0-9_]*-[a-z0-9_]{8}$", re.I)
EXE = {"ETABS": "ETABS.exe", "SAP2000": "SAP2000.exe", "SAFE": "SAFE.exe"}


def size(p):
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def processes_clear():
    ps = ("$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process | "
          "Where-Object { $_.CommandLine -match 'run_verify_v6|verify_v6\\.py' } | "
          "Select-Object ProcessId, Name, CommandLine | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=120, check=True).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        print(f"process list failed: {exc}")
        return False
    procs = json.loads(out) if out else []
    procs = procs if isinstance(procs, list) else [procs]
    procs = [p for p in procs if p["ProcessId"] != os.getpid() and p["Name"].lower() in ("cmd.exe", "python.exe")
             and "cleanup_test_scratch" not in (p["CommandLine"] or "")]      # not this script, nor its PowerShell
    safe = True
    for p in procs:
        print(f"Possible active V6 runner: {p['Name']} PID {p['ProcessId']}. Verify its ownership before cleanup.")
        safe = False
    for f in V6.glob("pid_*.txt"):
        prog = f.stem.split("_")[1].upper()
        for pid in f.read_text().split():
            if not pid.isdigit() or prog not in EXE:
                continue
            txt = subprocess.run(["tasklist", "/FO", "CSV", "/NH", "/FI", f"PID eq {pid}"], capture_output=True,
                                 text=True, timeout=30, check=True).stdout
            if EXE[prog].lower() in txt.lower():
                print(f"Possible active {EXE[prog]} PID {pid}. The historical PID file cannot establish ownership.")
                safe = False
    return safe


def targets():
    out = [V6 / "models", V6 / "probe", V6 / "output"]
    out += [f for pat in ("current_*.txt", "pid_*.txt", "progress_*.json") for f in V6.glob(pat)]
    if RES.exists():
        out += [d for d in RES.iterdir() if d.is_dir() and TEMP_DIR.match(d.name)]
        out += [f for pat in ("cancel_test.*", "combo_probe*.*") for f in RES.glob(pat)]
        out.append(RES / "_csi_mcp_snapshots")
    return [t for t in out if t.exists()]


def main():
    print(("DRY RUN - nothing is changed\n" if DRY else "") + f"folder: {ROOT}")
    if os.name == "nt" and not processes_clear() and not DRY:
        return 1
    total, failed = 0, []
    for t in targets():
        if not t.resolve().is_relative_to(ROOT / "tests" / "results") or getattr(t.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            failed.append(f"Unsafe scratch path: {t}")
            continue
        n = size(t)
        print(f"remove {t.relative_to(ROOT)}  ({n / 1e6:.1f} MB)")
        if DRY:
            total += n
            continue
        try:
            shutil.rmtree(t) if t.is_dir() else t.unlink()
            total += n
        except OSError as exc:
            failed.append(f"{t.relative_to(ROOT)}: {exc}")
    print(f"\n{'would free' if DRY else 'freed'} about {total / 1e9:.2f} GB")
    for f in failed:
        print("NOT REMOVED (in use?):", f)
    print("CLEANUP_DONE")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
