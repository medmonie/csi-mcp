"""Phase 0 edit-safety and output policy: output folder, table export, change log, model snapshots.

Output folder: CSI_MCP_OUTPUT, else %USERPROFILE%\\Documents\\CsiMcp
    exports\\        full tables written when a query is cut to max_rows (or when asked)
    reports\\        PDFs from export_report (default location)
    change_log.jsonl one line per edit action that ran (not dry runs)
Snapshots go next to the model: <model folder>\\_csi_mcp_snapshots\\<model>_<yyyymmdd-hhmmss>[_label].<ext>
"""
from __future__ import annotations

import contextlib
import datetime as dt
import logging
import os
import re
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pydantic_core

from windows_lock import exclusive

log = logging.getLogger("csi_mcp.safety")

MAX_LOG_LINE = 64_000    # characters of one change_log.jsonl line


def output_root() -> Path:
    root = Path(os.environ.get("CSI_MCP_OUTPUT") or (Path.home() / "Documents" / "CsiMcp"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")


@contextmanager
def staged_file(target: Path, overwrite: bool = False):
    """Publish a completed sibling file without truncating an existing destination on failure."""
    fd, filename = tempfile.mkstemp(dir=target.parent, suffix=target.suffix)
    os.close(fd)
    tmp = Path(filename)
    try:
        yield tmp
        if overwrite:
            os.replace(tmp, target)
        elif os.name == "nt":
            os.rename(tmp, target)  # Windows refuses an existing destination atomically.
        else:
            os.link(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def safe_stem(text: str, limit: int = 60) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", text.strip()).strip("._") or "table"
    return stem[:limit]


def check_input_file(path: Path) -> None:
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Input exceeds the 64 MiB file limit.")
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        with zipfile.ZipFile(path) as book:
            if sum(entry.file_size for entry in book.infolist()) > 128 * 1024 * 1024:
                raise ValueError("Workbook exceeds the 128 MiB uncompressed limit.")


def _csv_text(value):
    """Prefix text Excel would run as a formula; numbers kept as text (e.g. '-1.5', '+3') stay as they are."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def literal_cells(workbook):
    for sheet in workbook:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"


def export_frame(df: Any, stem: str, fmt: str, folder: Path | None = None, auto: bool = False) -> Path:
    """Write a DataFrame as CSV (UTF-8 with BOM, opens cleanly in Excel), XLSX (openpyxl) or JSON records.
    auto: nobody asked for this file (an answer was cut to max_rows): it is named ..._auto_<time> and removed again
    after CSI_MCP_KEEP_EXPORT_DAYS (prune_exports)."""
    own = folder is None
    folder = folder or (output_root() / "exports")
    folder.mkdir(parents=True, exist_ok=True)
    if own:
        prune_exports(folder)
    path = folder / f"{safe_stem(stem)}{'_auto' if auto else ''}_{stamp()}.{fmt}"
    with staged_file(path) as tmp:
        if fmt == "csv":
            df.map(_csv_text).rename(columns=_csv_text).to_csv(tmp, index=False, encoding="utf-8-sig")
        elif fmt == "xlsx":
            import pandas as pd
            if len(df) > 1_048_575:
                raise ValueError(f"{len(df)} rows do not fit one Excel sheet (1,048,575); use export csv.")
            with pd.ExcelWriter(tmp, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name=safe_stem(stem, 31))
                literal_cells(writer.book)
        elif fmt == "json":
            df.to_json(tmp, orient="records", indent=1, force_ascii=False, double_precision=15)
        else:
            raise ValueError("Unknown export format.")
    return path


# --------------------------------------------------------------------------- retention (audit 5 Dec, L13)
# What the server writes by itself must not grow without limit. Only files it named itself are ever removed:
#   change_log.jsonl      rotated at MAX_LOG_BYTES to change_log.1.jsonl ... .5.jsonl (the oldest is dropped)
#   exports\               the AUTOMATIC table exports (written because an answer was cut to max_rows; named
#                         <table>_auto_<time>.csv) older than CSI_MCP_KEEP_EXPORT_DAYS (default 30; 0 = keep
#                         all); an export that was asked for (export: csv / xlsx / json,
#                         export_tables_to_excel) stays
#   _csi_mcp_snapshots\   the newest CSI_MCP_KEEP_SNAPSHOTS copies per model are kept (default 20; 0 = keep all)
# Reports and files written to an output_path the user gave are never touched.
MAX_LOG_BYTES = 10 << 20
LOG_GENERATIONS = 5
_AUTO_EXPORT = re.compile(r"_auto_\d{8}-\d{6}-\d{6}(?:_\d+)?\.(?:csv|json|xlsx)$")
_pruned_exports = False


def _keep(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def _rotate_log(path: Path) -> None:
    if not path.is_file() or path.stat().st_size < MAX_LOG_BYTES:
        return
    for n in range(LOG_GENERATIONS, 0, -1):
        older = path.with_name(f"{path.stem}.{n}{path.suffix}")
        newer = path if n == 1 else path.with_name(f"{path.stem}.{n - 1}{path.suffix}")
        if newer.is_file():
            os.replace(newer, older)


def prune_exports(folder: Path) -> int:
    """Remove this server's automatic exports older than the limit; once per process. Returns files removed."""
    global _pruned_exports
    days = _keep("CSI_MCP_KEEP_EXPORT_DAYS", 30)
    if _pruned_exports or not days:
        return 0
    _pruned_exports = True
    limit, removed = dt.datetime.now().timestamp() - days * 86400, 0
    try:
        for f in folder.iterdir():
            if f.is_file() and not f.is_symlink() and _AUTO_EXPORT.search(f.name) and f.stat().st_mtime < limit:
                try:
                    f.unlink()
                    removed += 1
                except OSError:
                    continue          # open in Excel: left for the next start
    except OSError as exc:
        log.warning("exports not pruned: %s", exc)
    if removed:
        log.info("removed %d automatic exports older than %d days from %s", removed, days, folder)
    return removed


def prune_snapshots(folder: Path, stem: str, suffix: str) -> list[str]:
    """Keep the newest snapshots of one model; returns the names removed (oldest first)."""
    keep = _keep("CSI_MCP_KEEP_SNAPSHOTS", 20)
    if not keep:
        return []
    own = re.compile(re.escape(stem) + r"_(\d{8}-\d{6}-\d{6})(?:_[A-Za-z0-9._-]{1,40})?" + re.escape(suffix) + "$", re.I)
    # oldest first by the time in the name: the copies carry the model file's own modification time
    files = sorted((f for f in folder.iterdir() if f.is_file() and not f.is_symlink() and own.fullmatch(f.name)),
                   key=lambda f: own.fullmatch(f.name).group(1))
    removed = []
    for f in files[:-keep]:
        try:
            f.unlink()
            removed.append(f.name)
        except OSError:
            continue
    return removed


def log_change(entry: dict[str, Any]) -> None:
    """Append one JSON line to the change log; never raises (logging must not break an edit)."""
    try:
        line = {"time": dt.datetime.now().isoformat(timespec="seconds"), **entry}
        text = _log_json(line)
        if len(text) > MAX_LOG_LINE:      # e.g. 20 000 table rows: keep the entry, shorten its two big parts
            for part in ("params", "outcome"):
                as_text = _log_json(line.get(part))
                if len(as_text) > MAX_LOG_LINE // 4:
                    line[part] = {"shortened": True, "characters": len(as_text), "start": as_text[:MAX_LOG_LINE // 4]}
            text = _log_json(line)
        path = output_root() / "change_log.jsonl"
        # The three editions share this file: one writer at a time, so two of them cannot rotate it together or
        # mix their lines. The line is still written when the lock cannot be had in 2 s - a log line is never
        # dropped for it (the plain non-blocking lock would drop it whenever two editions log at the same moment).
        with contextlib.ExitStack() as held:
            try:
                held.enter_context(exclusive("change-log", wait_ms=2000, abandoned_ok=True))
            except Exception as exc:  # noqa: BLE001
                log.warning("change log written without its lock: %s", exc)
            _rotate_log(path)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(text + "\n")
    except Exception as exc:  # noqa: BLE001
        log.warning("change log not written: %s", exc)


def _log_json(value: Any) -> str:
    """One JSON text: other objects as str, NaN / inf as null (a line with a bare NaN is not valid JSON)."""
    return pydantic_core.to_json(value, fallback=str, inf_nan_mode="null").decode()


def snapshot_file(model_path: str, label: str = "") -> dict[str, Any]:
    """Copy the model file as last saved on disk. The open program is not touched (no Save As)."""
    src = Path(model_path)
    if not src.is_file():
        raise FileNotFoundError(f"model file not found on disk: {src}")
    folder = src.parent / "_csi_mcp_snapshots"
    folder.mkdir(exist_ok=True)
    name = f"{src.stem}_{stamp()}" + (f"_{safe_stem(label, 40)}" if label else "") + src.suffix
    dest = folder / name
    with staged_file(dest) as tmp:
        shutil.copy2(src, tmp)
    saved = dt.datetime.fromtimestamp(src.stat().st_mtime).isoformat(timespec="seconds")
    out = {"snapshot": str(dest), "model_file": str(src), "model_last_saved": saved,
           "note": "The snapshot is the model as last saved; changes not yet saved in the program are not in it."}
    try:
        dropped = prune_snapshots(folder, src.stem, src.suffix)
    except OSError as exc:
        log.warning("old snapshots not pruned: %s", exc)
        dropped = []
    if dropped:
        out["older_snapshots_removed"] = len(dropped)
    return out


# --------------------------------------------------------------------------- output paths (audit M4, 0.22.3)
# A custom output_path may make a NEW file anywhere except system and application-data folders (TEMP allowed); it
# may OVERWRITE an existing file only inside these folders: the output folder, the model's folder, Documents, Desktop
# (also the OneDrive ones) and any folder in CSI_MCP_OUTPUT_DIRS (';'-separated). So `overwrite: true` cannot replace
# e.g. claude_desktop_config.json under AppData.
_NEVER = ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "WINDIR",
          "SYSTEMROOT")


def _under(path: Path, roots: list[Path]) -> bool:
    for r in roots:
        try:
            path.relative_to(r)
            return True
        except ValueError:
            continue
    return False


def _env_dirs(names: tuple[str, ...]) -> list[Path]:
    out = []
    for n in names:
        v = os.environ.get(n)
        if v:
            out.append(Path(v).resolve())
    return out


def overwrite_roots(model_file: str | None = None) -> list[Path]:
    home = Path.home()
    roots = [output_root().resolve(), (home / "Documents").resolve(), (home / "Desktop").resolve()]
    for od in _env_dirs(("ONEDRIVE", "ONEDRIVECOMMERCIAL", "ONEDRIVECONSUMER")):
        roots += [od / "Documents", od / "Desktop"]
    if model_file:
        roots.append(Path(model_file).resolve().parent)
    for extra in (os.environ.get("CSI_MCP_OUTPUT_DIRS") or "").split(";"):
        if extra.strip():
            roots.append(Path(extra.strip()).expanduser().resolve())
    return roots


def output_target(text: str | None, suffix: str, overwrite: bool, default_folder: str, stem: str,
                  model_file: str | None = None, error: type[Exception] = ValueError) -> Path:
    """Where an export goes: output_path checked (suffix, folder, system folders, overwrite scope), else a new
    time-stamped file in the output folder that never collides."""
    from csi_bridge import user_path
    if not text:
        folder = output_root() / default_folder
        folder.mkdir(parents=True, exist_ok=True)
        base = f"{safe_stem(stem)}_{stamp()}"
        path, n = folder / f"{base}{suffix}", 2
        while path.exists():
            path, n = folder / f"{base}_{n}{suffix}", n + 1
        return path
    path = Path(user_path(text)).resolve()
    if path.suffix.lower() != suffix:
        raise error(f"output_path must end in {suffix}")
    if not path.parent.is_dir():
        raise error(f"Folder does not exist: {path.parent}")
    # TEMP / TMP live inside AppData\Local on Windows: new files may go there (not overwrite, see below)
    if _under(path, _env_dirs(_NEVER)) and not _under(path, [output_root().resolve(), *_env_dirs(("TEMP", "TMP"))]):
        raise _err(error, f"{path.parent} is a system or application-data folder; exports are not written there.",
                   "Choose a project folder, Documents or Desktop.")
    if _hidden_home(path):
        raise _err(error, f"{path.parent} is a hidden folder of the user profile (e.g. .claude, .ssh); exports are "
                   "not written there.", "Choose a project folder, Documents or Desktop.")
    if path.name.startswith(".") and _same_dir(path.parent, Path.home()):
        raise _err(error, f"{path.name} would be a hidden file in the user profile folder, where tools keep their "
                   "settings (e.g. .claude.json); exports are not written there.",
                   "Choose a project folder, Documents or Desktop, or a name that does not start with a dot.")
    if path.exists():
        if not overwrite:
            raise _err(error, f"{path} exists.", "Give another output_path, or overwrite: true.")
        if not _under(path, overwrite_roots(model_file)):
            raise _err(error, f"overwrite is allowed only in the output folder, the model's folder, Documents, "
                       f"Desktop or a folder in CSI_MCP_OUTPUT_DIRS; {path} is outside them.",
                       "Give a new file name, or ask the user to add the folder to CSI_MCP_OUTPUT_DIRS.")
    return path


def _hidden_home(path: Path) -> bool:
    """A folder under the user profile whose name starts with a dot (.claude, .codex, .ssh ...): tool and
    credential settings, never an export destination (audit L4)."""
    try:
        rel = path.resolve().relative_to(Path.home().resolve())
    except ValueError:
        return False
    return any(part.startswith(".") for part in rel.parts[:-1])


def _same_dir(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def _err(error: type[Exception], message: str, hint: str) -> Exception:
    try:
        return error(message, hint=hint)        # CSI errors take a hint
    except TypeError:
        return error(f"{message} {hint}")
