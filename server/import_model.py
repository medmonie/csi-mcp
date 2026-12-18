"""import_model_file: build a model from a file the program's own API reads (18 Dec 2026). Measured live on
ETABS 24, SAFE 24 and SAP2000 27.1 (tests/diag_import.py, tests/live_import.py).

What the API offers (type libraries and the CSI API help of all three):
- ETABS / SAFE: File.ImportFile(FileName, FileType, Type). FileType is eFileTypeIO, which has five members only:
  1 TextFile (.e2k / .f2k), 2 DBTablesExcel, 3 DBTablesAccess, 4 DBTablesText, 5 DBTablesXML. Type 1 = new model,
  2 = add to the open model. File.ExportFile writes the same five kinds.
- SAP2000: cFile has no ImportFile or ExportFile. File.OpenFile imports .s2k / .$2k text files, .xlsx / .xls Excel
  and .mdb Access files (CSI help), next to .sdb models.
- None of the three has DXF, DWG, IFC, CIS/2, SDNF or any other foreign format in its API: those imports are only
  in the programs' File > Import menu.

Measured:
- every kind ETABS / SAFE export imports back as a new model with the same objects (ETABS e2k adds the 2 base
  points of its grid; DB tables match exactly); SAP2000 opens its .$2k (and a copy named .s2k) with the same objects.
- ImportFile answers 0 (success) for a DXF or IFC file passed as TextFile, and for FileType values outside the enum,
  and builds nothing; SAFE also answers 0 for them as DBTablesExcel. So the action reads the model back and fails
  when nothing came in.
- SAFE's File.OpenFile answers 0 for an .f2k and opens an empty model: text files go through ImportFile.
- add to model (Type 2): ETABS merges the e2k into the open model; SAFE 24 never returned (the call hung until the
  program was stopped), so it is refused there.
"""
from __future__ import annotations

import os
from typing import Any, Literal

from pydantic import Field

from actions import DISCARD, DRY_RUN, SOFTWARE, Params, Software, _dry, action, bridge
from csi_bridge import SPECS, CSIReadBackError, CSIValidationError, api_call, user_path

# extension -> (eFileTypeIO, label); the text model kind depends on the program
DB_KINDS = {".xlsx": (2, "database tables, Excel"), ".xls": (2, "database tables, Excel"),
            ".mdb": (3, "database tables, Access"), ".accdb": (3, "database tables, Access"),
            ".txt": (4, "database tables, text"), ".xml": (5, "database tables, XML")}
TEXT_MODEL = {"ETABS": (".e2k", ".$et"), "SAFE": (".f2k",)}
SAP_OPEN = {".s2k": "text model", ".$2k": "text model", ".xlsx": "database tables, Excel",
            ".xls": "database tables, Excel", ".mdb": "database tables, Access"}
FOREIGN = {".dxf": "DXF", ".dwg": "DWG", ".ifc": "IFC", ".stp": "CIS/2 (STEP)", ".step": "CIS/2 (STEP)",
           ".sdnf": "SDNF", ".std": "STAAD", ".r2k": "Revit exchange", ".exr": "Revit exchange",
           ".ism": "ISM", ".dgn": "MicroStation", ".rvt": "Revit", ".nwd": "Navisworks", ".xmi": "XMI"}


def formats(software: str) -> dict[str, str]:
    """Extensions the API imports for this program, with what each one is."""
    if software == "SAP2000":
        return dict(SAP_OPEN)
    return {**{e: "text model" for e in TEXT_MODEL[software]}, **{e: k[1] for e, k in DB_KINDS.items()}}


class ImportP(Params):
    software: Software = SOFTWARE
    file_path: str = Field(description=(
        "[[E:.e2k text model, or database tables the way ETABS exports them: .xlsx / .xls, .mdb / .accdb, .txt, "
        ".xml]][[F:.f2k text model, or database tables the way SAFE exports them: .xlsx / .xls, .mdb / .accdb, "
        ".txt, .xml]][[S:.s2k / .$2k text model, or SAP2000 database tables in .xlsx / .xls / .mdb]]. Not DXF, "
        "DWG or IFC: the CSI API has no import for them"))
    mode: Literal["new_model", "add_to_model"] = Field(default="new_model", description=(
        "new_model: the file becomes the model (the open one is closed)[[E: | add_to_model: merge the file into "
        "the open model]]"))
    discard_open_model: bool = DISCARD
    dry_run: bool = DRY_RUN


def _counts(sap: Any, software: str) -> dict[str, int]:
    out = {}
    for label, coll in (("points", "PointObj"), ("frames", "FrameObj"), ("areas", "AreaObj")):
        out[label] = len(bridge.try_name_list(sap, [coll])[0] or [])
    if software != "SAP2000":
        out["stories"] = len(bridge.try_name_list(sap, ["Story"])[0] or [])
    return out


def _plan(p: ImportP) -> tuple[str, str, int | None]:
    path = user_path(p.file_path)
    ext = os.path.splitext(path)[1].lower()
    known = formats(p.software)
    if ext in FOREIGN:
        raise CSIValidationError(
            f"The {p.software} API cannot import {FOREIGN[ext]} files: only the program's File > Import menu reads "
            f"them, and the API offers no call for it.",
            hint=f"Import it in {p.software} by hand, or give a file the API reads: {', '.join(known)}.")
    if ext not in known:
        raise CSIValidationError(f"{p.software} imports {', '.join(known)} through its API, not '{ext or path}'.",
                                 hint="Text models and database tables as the program exports them.")
    if not os.path.isfile(path):
        raise CSIValidationError(f"File not found: {path}")
    if p.mode == "add_to_model" and p.software != "ETABS":
        raise CSIValidationError(
            f"add_to_model is not available in {p.software}." + (
                " SAP2000 has no ImportFile; File.OpenFile always starts a new model." if p.software == "SAP2000"
                else " Measured on SAFE 24: ImportFile with Type 2 never returns, the program has to be stopped."),
            hint="Use mode new_model.")
    if p.software == "SAP2000":
        return path, known[ext], None
    code = 1 if ext in TEXT_MODEL[p.software] else DB_KINDS[ext][0]
    return path, known[ext], code


@action("import_model_file", "Build a model from a file the program's API imports: [[E:an .e2k text model or "
        "ETABS database tables (Excel / Access / text / XML), File.ImportFile; as a new model or merged into the "
        "open one]][[F:an .f2k text model or SAFE database tables (Excel / Access / text / XML), "
        "File.ImportFile]][[S:an .s2k / .$2k text model or SAP2000 database tables (Excel / Access), "
        "File.OpenFile]]. The model is read back: answers its object counts and fails when nothing came in. The "
        "CSI API has no DXF / DWG / IFC import.", "Model", "edit", ImportP, long_running=True,
        options={"mode": {"add_to_model": "E"}})
def import_model_file(p: ImportP) -> dict[str, Any]:
    path, label, code = _plan(p)
    sap = bridge.sap_model(p.software)
    held = bridge.open_model_label(sap, p.software) if p.mode == "new_model" else None
    if p.dry_run:
        extra = {"closes_without_saving": held, "needs": "discard_open_model: true"} if held else {}
        return _dry({"import": path, "format": label, "mode": p.mode,
                     "call": "File.OpenFile" if code is None else f"File.ImportFile (FileType {code}, "
                                                                  f"Type {1 if p.mode == 'new_model' else 2})",
                     **extra}, problems=["a model is open: discard_open_model: true closes it"] if held and
                    not p.discard_open_model else [])
    if held and not p.discard_open_model:
        raise CSIValidationError(
            f"{p.software} has a model open ({held}); importing as a new model closes it without saving.",
            hint="Save it first if its changes are needed (open_or_save_model action 'save'), then pass "
                 "discard_open_model: true once the user agrees.")
    before = _counts(sap, p.software) if p.mode == "add_to_model" else None
    if code is None:
        api_call("File.OpenFile", sap.File.OpenFile, path)
    else:
        api_call("File.ImportFile", sap.File.ImportFile, path, code, 1 if p.mode == "new_model" else 2)
    after = _counts(sap, p.software)
    # the import has run: the model the program had open is gone (new_model) or the file is merged (add_to_model),
    # so a failure from here on is a read-back error (applied: true), never a refused request
    if p.mode == "new_model" and not any(after[k] for k in ("points", "frames", "areas")):
        raise CSIReadBackError(
            f"{p.software} answered success but the model has no objects: {os.path.basename(path)} is not a "
            f"{label} it reads (measured: it answers success for files it cannot read). The model that was open "
            "before has been closed.",
            hint="Give the file as the program exports it (same table names and columns); reopen the earlier "
                 "model from its file if it is still needed.")
    out: dict[str, Any] = {"imported": path, "format": label, "mode": p.mode, "objects": after}
    if before is not None:
        out["objects_before"] = before
        out["added"] = {k: after[k] - before[k] for k in after}
    # measured, SAFE 24: after an import it names the model after the imported file with an .edb extension, a file
    # that does not exist; only a model file on disk is reported
    name = bridge.model_filename(sap, SPECS[p.software].name)
    name = name if name and os.path.isfile(name) else ""
    out["model_file"] = name or None
    if not name or os.path.splitext(name)[1].lower() not in SPECS[p.software].model_extensions:
        out["note"] = (f"Save the model as {SPECS[p.software].model_extensions[0]} "
                       "(open_or_save_model action 'save' with a file_path) before analysing it.")
    return out
