r"""Probe what the CSI API can import (raw API, not MCP actions). NEW instances; files in tests\results\diag_import.

ETABS / SAFE: File.ExportFile each eFileTypeIO kind, then File.ImportFile it into a blank model (Type 1 = new model,
Type 2 = add to the open model); also a hand-written DXF / IFC through every kind. SAP2000: lists cFile methods
(no ImportFile / ExportFile) and opens .$2k / .s2k / .xlsx / .mdb / .dxf through File.OpenFile.

    run_diag_import.bat [ETABS] [SAP2000] [SAFE] [--hidden]   Output: tests\results\diag_import.txt
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "diag_import"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["ETABS", "SAFE", "SAP2000"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
KINDS = {1: ("TextFile", {"ETABS": ".e2k", "SAFE": ".f2k"}), 2: ("DBTablesExcel", ".xlsx"),
         3: ("DBTablesAccess", ".mdb"), 4: ("DBTablesText", ".txt"), 5: ("DBTablesXML", ".xml")}

DXF = """0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nBEAMS\n10\n0.0\n20\n0.0\n30\n0.0\n11\n6.0\n21\n0.0\n31\n0.0
0\nLINE\n8\nCOLUMNS\n10\n0.0\n20\n0.0\n30\n0.0\n11\n0.0\n21\n0.0\n31\n3.0\n0\nENDSEC\n0\nEOF\n"""
IFC = """ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');
FILE_NAME('t.ifc','2026-12-18T00:00:00',(''),(''),'','','');\nFILE_SCHEMA(('IFC2X3'));\nENDSEC;\nDATA;
#1=IFCCARTESIANPOINT((0.,0.,0.));\nENDSEC;\nEND-ISO-10303-21;\n"""


def counts(sap):
    out = {}
    for c in ("PointObj", "FrameObj", "AreaObj"):
        try:
            r = com(getattr(sap, c).GetNameList)
            out[c] = int(r[0])
        except Exception as exc:  # noqa: BLE001
            out[c] = f"err {exc}"
    try:
        out["stories"] = int(com(sap.Story.GetNameList)[0])
    except Exception:  # noqa: BLE001
        pass
    return out


def call(label, fn, *a):
    try:
        r = com(fn, *a)
    except Exception as exc:  # noqa: BLE001
        r = f"EXC {type(exc).__name__}: {exc}"
    print(f"  {label}: {r}", flush=True)
    return r


def blank(sap):
    com(sap.InitializeNewModel, 6)
    com(sap.File.NewBlank)


def ef(sw, sap):
    show("new", "new_model", {"software": sw, "units": "kN_m_C", "file_path": str(OUT / f"src_{sw}{EXT[sw]}"),
                              "discard_open_model": True, "overwrite": True, "kind": "steel_deck" if sw == "ETABS"
                              else "grid_only", "stories": 2, "story_height": 3.0, "spacing_x": 6.0,
                              "spacing_y": 6.0}, limit=200)
    if sw == "SAFE":
        com(sap.AreaObj.AddByCoord, 4, [0, 6, 6, 0], [0, 0, 6, 6], [0, 0, 0, 0], "", "Default", "S1", "Global")
        com(sap.FrameObj.AddByCoord, 0, 0, 0, 6, 0, 0, "", "Default", "B1", "Global")
    com(sap.File.Save, str(OUT / f"src_{sw}{EXT[sw]}"))
    src = counts(sap)
    print("source model:", src, flush=True)
    print("cFile methods:", sorted(m for m in dir(sap.File) if not m.startswith("_") and m[0].isupper()), flush=True)
    files = {}
    for k, (name, ext) in KINDS.items():
        e = ext[sw] if isinstance(ext, dict) else ext
        f = OUT / f"exp_{sw}_{name}{e}"
        if f.exists():
            f.unlink()
        r = call(f"ExportFile {name} -> {f.name}", sap.File.ExportFile, str(f), k)
        print(f"    exists={f.exists()} size={f.stat().st_size if f.exists() else 0}", flush=True)
        if f.exists():
            files[k] = f
    for k, f in files.items():
        name = KINDS[k][0]
        blank(sap)
        r = call(f"ImportFile {f.name} as {name}, Type 1 (new model)", sap.File.ImportFile, str(f), k, 1)
        print("    after:", counts(sap), flush=True)
    # Type 2: add to existing (import the text file into the open source model)
    if 1 in files and "--skip-add" not in sys.argv:   # measured, SAFE 24 hidden: Type 2 never returned
        com(sap.File.OpenFile, str(OUT / f"src_{sw}{EXT[sw]}"))
        before = counts(sap)
        r = call("ImportFile TextFile Type 2 (add to existing)", sap.File.ImportFile, str(files[1]), 1, 2)
        print("    before:", before, "after:", counts(sap), flush=True)
    # an existing model file through ImportFile
    blank(sap)
    call(f"ImportFile {EXT[sw]} model as TextFile", sap.File.ImportFile, str(OUT / f"src_{sw}{EXT[sw]}"), 1, 1)
    print("    after:", counts(sap), flush=True)
    # foreign formats
    for nm, text in (("t.dxf", DXF), ("t.ifc", IFC)):
        f = OUT / nm
        f.write_text(text)
        for k, (name, _) in KINDS.items():
            blank(sap)
            call(f"ImportFile {nm} as {name}", sap.File.ImportFile, str(f), k, 1)
            print("    after:", counts(sap), flush=True)
    for k in (0, 6, 7, 10):
        blank(sap)
        call(f"ImportFile t.dxf with FileType {k} (outside the enum)", sap.File.ImportFile, str(OUT / "t.dxf"), k, 1)
        print("    after:", counts(sap), flush=True)
    for nm in ("t.dxf", "t.ifc"):
        blank(sap)
        call(f"OpenFile {nm}", sap.File.OpenFile, str(OUT / nm))
        print("    after:", counts(sap), flush=True)
    # OpenFile of a text model
    if 1 in files:
        blank(sap)
        call(f"OpenFile {files[1].name}", sap.File.OpenFile, str(files[1]))
        print("    after:", counts(sap), flush=True)


def sap2000(sw, sap):
    print("cFile methods:", sorted(m for m in dir(sap.File) if not m.startswith("_") and m[0].isupper()), flush=True)
    print("has ImportFile:", hasattr(sap.File, "ImportFile"), "has ExportFile:", hasattr(sap.File, "ExportFile"))
    show("new", "new_model", {"software": sw, "units": "kN_m_C", "file_path": str(OUT / f"src_{sw}.sdb"),
                              "discard_open_model": True, "overwrite": True, "kind": "frame_2d", "stories": 2,
                              "bays_x": 2, "spacing_x": 6.0}, limit=200)
    com(sap.File.Save, str(OUT / "src_SAP2000.sdb"))
    src = counts(sap)
    print("source model:", src, flush=True)
    print("folder after save:", sorted(p.name for p in OUT.glob("src_SAP2000*")), flush=True)
    two = OUT / "src_SAP2000.$2k"
    cands = []
    if two.exists():
        s2k = OUT / "copy_SAP2000.s2k"
        shutil.copy(two, s2k)
        cands += [two, s2k]
    for nm, text in (("t.dxf", DXF), ("t.ifc", IFC)):
        (OUT / nm).write_text(text)
        cands.append(OUT / nm)
    for f in cands:
        blank(sap)
        call(f"OpenFile {f.name}", sap.File.OpenFile, str(f))
        print("    after:", counts(sap), flush=True)


for sw in targets:
    print(f"\n################ {sw}", flush=True)
    try:
        com(bridge.launch_new, sw, visible="--hidden" not in sys.argv)
        sap = bridge.sap_model(sw)
        try:
            (sap2000 if sw == "SAP2000" else ef)(sw, sap)
        except Exception as exc:  # noqa: BLE001
            import traceback
            print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc(), flush=True)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
sys.exit(finish())
