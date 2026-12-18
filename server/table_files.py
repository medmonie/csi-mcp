"""Table files (18 Dec 2026): the DatabaseTables file calls and File.ExportFile. Measured live on ETABS 24, SAFE 24
and SAP2000 27.1 (tests/diag_table_files.py, tests/live_table_files.py).

export_table_files writes, per table, what the program itself writes:
- csv: DatabaseTables.GetTableForDisplayCSVFile (display fields; results tables with the cases / combinations
  selected for this call, the program's selection put back afterwards).
- xml: GetTableForDisplayXMLString (with or without the XML schema), written to a .xml file.
- editing_csv: GetTableForEditingCSVFile: only the importable fields, the file import_table_csv takes back.
- model_file (ETABS / SAFE): File.ExportFile of the whole model as a text model (.e2k / .f2k) or database tables in
  Excel, Access, text or XML (the files import_model_file reads). SAP2000 has no ExportFile.
- excel_window: ShowTablesInExcel opens the tables in Excel on the screen (no file).

import_table_csv: SetTableForEditingCSVFile + ApplyEditedTables. The file replaces the whole table. Measured on all
three: a file without the table's name field was applied with one import error and still deleted rows the model had
added (load pattern MCP_FILE gone in ETABS and SAFE), so the header is checked first (unknown fields, the first
field present) and rows the file leaves out are deleted only with allow_row_deletion. The pending edit is cancelled
when the program refuses, and the table is read back: every name in the file must be in it.

The editing CSV file of ETABS / SAFE names some fields by their display names ('Is Auto Load' for IsAuto):
import_table_csv takes either spelling. SAFE 24 answers GetAvailableTables with 1 after AreaObj.AddByCoord until
the model is saved, so table actions there need a saved model. ETABS 24's text export renames the open model to
the .e2k (the other kinds keep its name): the answer says so.

Measured: the display CSV call answers -96 for a key the program does not have (ETABS / SAFE have no 'Joint
Coordinates' table) and writes no file; a separator other than ',' is honoured.
"""
from __future__ import annotations

import contextlib
import csv
import io
import os
from pathlib import Path
from typing import Any, Iterator, Literal

from pydantic import Field

import safety
from actions import (ALLOW_UNLOCK, DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, ActionFailed, Params, _dry, _lock,
                     _refresh_view, _selection, _status_core, _take_snapshot, action, bridge)
from csi_bridge import CSIApiError, CSIValidationError, Software, UnitPreset, api_call, describe_units, user_path
from db_edit import _apply, read_table
from tables_edit import _resolve

MODEL_KINDS = {"text": (1, {"ETABS": ".e2k", "SAFE": ".f2k"}), "excel": (2, ".xlsx"), "access": (3, ".mdb"),
               "tables_text": (4, ".txt"), "xml": (5, ".xml")}
EXT = {"csv": ".csv", "xml": ".xml", "editing_csv": ".csv"}


class ExportFilesP(Params):
    software: Software = SOFTWARE
    format: Literal["csv", "xml", "editing_csv", "model_file", "excel_window"] = Field(description=(
        "csv: each table as the program writes it to a CSV file | xml: each table as XML | editing_csv: only the "
        "importable fields, the file import_table_csv takes back[[EF: | model_file: the whole model as a text model "
        "or database tables (File.ExportFile)]] | excel_window: open the tables in Excel on the screen (no file)"))
    table_keys: list[str] = Field(default=[], max_length=100, description=(
        "the tables (keys as list_available_tables gives them); not for model_file"))
    fields: list[str] = Field(default=[], max_length=200, description="csv / xml: only these field keys (one table)")
    group: str = Field(default="All", description="csv / xml: only the objects of this group")
    load_cases_or_combos: list[str] | None = Field(default=None, description=(
        "csv / xml / excel_window: cases / combinations for results tables; default all"))
    include_schema: bool = Field(default=False, description="xml: put the XML schema before the data")
    separator: str = Field(default=",", min_length=1, max_length=1, pattern=r'^[^"\r\n]$',
                           description="csv / editing_csv: the delimiter")
    model_file_kind: Literal["text", "excel", "access", "tables_text", "xml"] = Field(default="text", description=(
        "[[EF:model_file: text (.e2k / .f2k), excel (.xlsx), access (.mdb), tables_text (.txt) or xml]]"))
    units: UnitPreset = UNITS
    output_path: str | None = Field(default=None, description=(
        "csv / xml / editing_csv: the folder for the files (one per table: <model>_<table>[_edit].csv / .xml); "
        "model_file: the file. "
        "Default: new time-stamped files in Documents\\CsiMcp\\exports"))
    overwrite: bool = Field(default=False, description="replace existing files at output_path")


def _keys(sap: Any, wanted: list[str]) -> list[dict[str, Any]]:
    return [_resolve(sap, k) for k in dict.fromkeys(wanted)]


@contextlib.contextmanager
def _selected(sap: Any, names: list[str] | None) -> Iterator[list[str]]:
    """Cases / combinations selected for display during the block; the user's selection is put back.

    The list yielded collects the warnings, also those of the restore (read it after the block). As in
    actions._read_selected: a selection that cannot be read first is never changed, and a restore problem after a
    failure never hides the failure."""
    cases, combos = _selection(sap, names)
    cases = [c for c in cases if not c.startswith("~")]
    prev_cases, prev_combos = bridge.display_selection(sap)
    if prev_cases is None or prev_combos is None:
        raise CSIApiError("display selection", detail="cannot snapshot both selections before changing them")
    warnings: list[str] = []
    if set(prev_cases) == set(cases) and set(prev_combos) == set(combos):
        yield warnings
        return
    warnings += bridge.set_display_selection(sap, cases, combos)
    try:
        yield warnings
    except BaseException:
        with contextlib.suppress(Exception):
            bridge.restore_display_selection(sap, prev_cases, prev_combos)
        raise
    warnings += bridge.restore_display_selection(sap, prev_cases, prev_combos)


def _target(p: ExportFilesP, stem: str, suffix: str, model: str | None) -> Path:
    text = str(Path(user_path(p.output_path)) / f"{safety.safe_stem(stem)}{suffix}") if p.output_path else None
    return safety.output_target(text, suffix, p.overwrite, "exports", stem, model, CSIValidationError)


@action("export_table_files", "Write database tables to files the way the program writes them: CSV "
        "(GetTableForDisplayCSVFile), XML (GetTableForDisplayXMLString) or the editable CSV that import_table_csv "
        "takes back (GetTableForEditingCSVFile)[[EF:, or the whole model as .e2k / .f2k, Excel, Access, text or XML "
        "tables (File.ExportFile)]]; or open them in Excel on the screen (ShowTablesInExcel). The model is not "
        "changed.", "Output", "read", ExportFilesP, long_running=True, options={"format": {"model_file": "EF"}},
        fields={"model_file_kind": "EF"}, edits_when=lambda p: p.format in ("model_file", "excel_window"))
def export_table_files(p: ExportFilesP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    model = _status_core(p.software, counts=False).get("model_file")
    dt = sap.DatabaseTables
    if p.format == "model_file":
        if p.software == "SAP2000":
            raise CSIValidationError("SAP2000 has no File.ExportFile in its API.",
                                     hint="Use format csv / xml / editing_csv per table.")
        kind, ext = MODEL_KINDS[p.model_file_kind]
        ext = ext[p.software] if isinstance(ext, dict) else ext
        if p.output_path:
            path = safety.output_target(p.output_path, ext, p.overwrite, "exports", "", model, CSIValidationError)
        else:
            path = safety.output_target(None, ext, False, "exports", Path(model or f"{p.software}_model").stem,
                                        model, CSIValidationError)
        api_call("File.ExportFile", sap.File.ExportFile, str(path), kind)
        if not path.is_file():
            raise CSIApiError("File.ExportFile", detail=f"answered success but wrote no {path.name}")
        out = {"written": str(path), "kind": p.model_file_kind, "bytes": path.stat().st_size,
               "imports_back_with": "import_model_file"}
        now = bridge.model_filename(sap, p.software)
        if model and now and Path(now).suffix.lower() != Path(model).suffix.lower():
            # measured, ETABS 24: the text export renames the open model to the .e2k (the other kinds do not)
            out.update(model_file_now=now, note=(
                f"{p.software} now names the open model {Path(now).name}, as its own text export does. Save it as "
                f"{Path(model).name} (open_or_save_model action 'save' with that file_path) to keep working on the "
                f"{Path(model).suffix} file."))
        return out
    if not p.table_keys:
        raise CSIValidationError("table_keys is needed for this format.")
    if p.fields and len(p.table_keys) > 1:
        raise CSIValidationError("fields applies to one table; give one table key with it.")
    tables = _keys(sap, p.table_keys)
    if p.format == "editing_csv":
        bad = [t["key"] for t in tables if t["import_type"] not in (1, 2, 3)]
        if bad:
            raise CSIValidationError(f"Not importable (results tables have no editing form): {bad}.")
    out, warnings = [], []
    with bridge.units_scope(sap, p.units):
        sel = _selected(sap, p.load_cases_or_combos) if p.format != "editing_csv" else contextlib.nullcontext([])
        with sel as warn:
            if p.format == "excel_window":
                api_call("DatabaseTables.ShowTablesInExcel", dt.ShowTablesInExcel, [t["key"] for t in tables], 0)
                return {"shown_in_excel": [t["key"] for t in tables], "units": describe_units(p.units),
                        "note": "Excel shows nothing for a table without rows (CSI help)."}
            for t in tables:
                key = t["key"]
                stem = f"{Path(model or p.software).stem}_{key}" + ("_edit" if p.format == "editing_csv" else "")
                path = _target(p, stem, EXT[p.format], model)
                if p.format == "csv":
                    api_call("DatabaseTables.GetTableForDisplayCSVFile", dt.GetTableForDisplayCSVFile, key,
                             list(p.fields), p.group, 0, str(path), p.separator)
                elif p.format == "editing_csv":
                    api_call("DatabaseTables.GetTableForEditingCSVFile", dt.GetTableForEditingCSVFile, key, "", 0,
                             str(path), p.separator)
                else:
                    outs = api_call("DatabaseTables.GetTableForDisplayXMLString", dt.GetTableForDisplayXMLString,
                                    key, list(p.fields), p.group, p.include_schema, 0, "")
                    text = next((o for o in reversed(outs) if isinstance(o, str)), "")
                    with safety.staged_file(path, p.overwrite) as tmp:
                        Path(tmp).write_text(text, encoding="utf-8")
                if not path.is_file():
                    raise CSIApiError(key, detail="the program answered success but wrote no file (a table without "
                                      "rows?)")
                rows = None
                if p.format != "xml":
                    with contextlib.suppress(OSError, csv.Error):
                        rows = max(0, sum(1 for r in csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")),
                                                                 delimiter=p.separator) if r) - 1)
                out.append({"table_key": key, "file": str(path), "bytes": path.stat().st_size,
                            **({"rows": rows} if rows is not None else {})})
        warnings += warn          # after the block: it holds the restore's warnings too
    return {"format": p.format, "units": describe_units(p.units), "files": out,
            **({"warnings": warnings} if warnings else {})}


class ImportCsvP(Params):
    software: Software = SOFTWARE
    table_key: str = Field(description="the importable table the file holds (list_available_tables)")
    file_path: str = Field(description=(
        ".csv / .txt with the table's editing field names on the first line, e.g. a file from export_table_files "
        "format editing_csv. It REPLACES the whole table"))
    separator: str = Field(default=",", min_length=1, max_length=1, pattern=r'^[^"\r\n]$',
                           description="the file's delimiter")
    allow_row_deletion: bool = Field(default=False, description=(
        "true only after the user agreed: rows of the table the file leaves out are deleted from the model"))
    units: UnitPreset = Field(default="kN_m_C", description="the units of the numbers in the file")
    snapshot: bool = SNAPSHOT
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN


def _name(v: Any) -> str:
    return str(v or "").strip().lower()


def _identity(fields: list[str], rows: list[dict[str, str]]) -> list[str]:
    """The shortest leading run of fields that tells every row of the table apart (all fields when none does).

    The first field alone is not a row key in many tables (ETABS 'Frame Assignments - Section Properties' starts
    with Story; 'Load Combination Definitions' repeats Name on every row), so names compared on it alone miss
    the rows a file leaves out."""
    for k in range(1, len(fields) + 1):
        keys = [tuple(_name(r.get(f)) for f in fields[:k]) for r in rows]
        if len(set(keys)) == len(keys):
            return fields[:k]
    return list(fields)


def _editing_header(sap: Any, key: str) -> list[str]:
    """The header of the editing CSV file the program writes for this table ([] when it cannot)."""
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".csv")
    os.close(fd)
    try:
        api_call("DatabaseTables.GetTableForEditingCSVFile", sap.DatabaseTables.GetTableForEditingCSVFile, key, "", 0,
                 tmp, ",")
        with open(tmp, encoding="utf-8-sig") as fh:
            return [h.strip() for h in next(csv.reader(fh), [])]
    except (CSIApiError, OSError, AttributeError, csv.Error):
        return []
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


@action("import_table_csv", "Import one database table from a CSV file through the program "
        "(SetTableForEditingCSVFile + ApplyEditedTables). The file replaces the whole table: its header is checked "
        "first, rows it leaves out are deleted only with allow_row_deletion, dry_run shows names added / kept / "
        "deleted, the import log is reported and the table is read back.", "Bulk editing", "edit", ImportCsvP,
        long_running=True)
def import_table_csv(p: ImportCsvP) -> dict[str, Any]:
    path = Path(user_path(p.file_path))
    if path.suffix.lower() not in (".csv", ".txt"):
        raise CSIValidationError("file_path must be a .csv or .txt file.")
    if not path.is_file():
        raise CSIValidationError(f"File not found: {path}")
    try:
        safety.check_input_file(path)
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise CSIValidationError(f"Cannot read {path.name}: {exc}") from exc
    lines = [r for r in csv.reader(io.StringIO(text), delimiter=p.separator) if any(c.strip() for c in r)]
    if not lines:
        raise CSIValidationError(f"{path.name} is empty.")
    header = [h.strip() for h in lines[0]]
    sap = bridge.sap_model(p.software)
    t = _resolve(sap, p.table_key)
    key, itype = t["key"], t["import_type"]
    if itype not in (1, 2, 3):
        raise CSIValidationError(f"'{key}' is a results table (not importable).")
    with bridge.units_scope(sap, p.units):
        version, fields, rows = read_table(sap, key)
    # measured, ETABS / SAFE 24: the program's own editing CSV file names some fields by their display names ('Is
    # Auto Load' for IsAuto); both spellings are taken, matched through the file the program writes for this table
    alias = {f.lower(): f for f in fields}
    alias.update({h.lower(): f for h, f in zip(_editing_header(sap, key), fields)})
    unknown = [h for h in header if h.lower() not in alias]
    header = [alias.get(h.lower(), h) for h in header]
    if unknown or not header or header[0] != fields[0]:
        raise CSIValidationError(
            f"The header of {path.name} does not fit '{key}'" + (f": unknown fields {unknown}" if unknown else
                                                                 f": the first field must be '{fields[0]}'") + ".",
            hint=f"Editing fields: {fields}. export_table_files format editing_csv writes the table as it is "
                 "(measured: a file without the name field still deletes rows).")
    ident = _identity(fields, rows)
    left_out = [f for f in ident if f not in header]
    if left_out and rows:
        raise CSIValidationError(
            f"{path.name} leaves out {left_out}, which (with {ident[0]}) identify the rows of '{key}': rows deleted "
            "by the import could not be found.", hint=f"Give the fields {ident} in the file.")
    col = [header.index(f) for f in ident]

    def file_key(r: list[str]) -> tuple[str, ...]:
        return tuple(_name(r[i]) if i < len(r) else "" for i in col)

    file_keys = [file_key(r) for r in lines[1:] if r]
    table_keys = [tuple(_name(r.get(f)) for f in ident) for r in rows]
    file_set, table_set = set(file_keys), set(table_keys)
    deleted = sorted(" / ".join(k) for k in table_set - file_set)
    added = sorted(" / ".join(k) for k in file_set - table_set)
    file_names = [" / ".join(k) for k in file_keys]
    diff = {"rows_in_table": len(rows), "rows_in_file": len(lines) - 1, "fields_in_file": header,
            "fields_left_to_program_defaults": [f for f in fields if f not in header],
            "row_key_fields": ident, "names_added": added[:50], "names_deleted": deleted[:50],
            "names_kept": len(file_set & table_set)}
    head = {"table_key": key, "import_type": itype, "file": str(path), "units": describe_units(p.units)}
    locked = bool(bridge.is_locked(sap))
    if p.dry_run:
        problems = (["the file leaves out rows of the table: they are deleted (allow_row_deletion)"]
                    if deleted and not p.allow_row_deletion else [])
        return {**head, **_dry(diff, model_locked=locked,
                               needs_allow_unlock=bool(locked and itype == 2 and not p.allow_unlock)),
                "problems": problems}
    if deleted and not p.allow_row_deletion:
        raise CSIValidationError(f"The file leaves out {len(deleted)} names of '{key}' ({deleted[:10]}); importing "
                                 "it deletes them from the model.",
                                 hint="Add them to the file, or pass allow_row_deletion: true once the user agrees.")
    if locked and itype == 2 and not p.allow_unlock:
        raise CSIValidationError(f"'{key}' can be imported only into an unlocked model; the model is locked "
                                 "(analysed).", hint="Pass allow_unlock: true (analysis results are deleted).")
    snap = _take_snapshot(p.software, sap, "before_table_csv") if p.snapshot else None
    was_locked = _lock(sap, p.allow_unlock, "import a table") if itype == 2 else False
    dt = sap.DatabaseTables
    with bridge.units_scope(sap, p.units):
        try:
            api_call("DatabaseTables.SetTableForEditingCSVFile", dt.SetTableForEditingCSVFile, key, version,
                     str(path), p.separator)
            res = _apply(sap)
        except Exception:
            with contextlib.suppress(Exception):
                api_call("CancelTableEditing", dt.CancelTableEditing)
            raise
        _, _, after = read_table(sap, key)
    _refresh_view(sap)
    now = {" / ".join(_name(r.get(f)) for f in ident) for r in after}
    missing = sorted(set(file_names) - now)
    receipt = {**head, **diff, "applied": True, **res, "rows_in_table_now": len(after),
               "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    if missing:
        raise ActionFailed({**receipt, "names_not_found_after_import": missing[:20],
                            "message": "The program applied the file but the table does not hold every name in it.",
                            "hint": "Inspect the table and the snapshot before retrying."})
    return receipt
