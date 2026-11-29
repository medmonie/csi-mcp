r"""Live test for 0.26.0 (roadmap 8.15): call_api_read, the read-only raw API, against values the test set itself.
Output: tests\results\live_815.txt (ends RESULT=OK).

In each program (new model, kN_m_C): material ST, frame section W1, three frames with W1.
  - list SapModel: typed, FrameObj among the sub-interfaces; list FrameObj: GetSection with parameters, no Set*
  - FrameObj.GetSection(F1) -> PropName W1, return code 0, outputs named from the type library
  - FrameObj.Count() -> 3 (value); FrameObj.GetNameList -> 3 names, max_items 2 cuts the array (total 3)
  - PropMaterial.GetNameList contains ST; SapModel.GetPresentUnits -> a value
  - LoadCases.StaticLinear listing has GetLoads; a nested call LoadCases.StaticLinear.GetLoads('DEAD' / 'Dead')
  - refused: FrameObj.SetSection, DatabaseTables.GetTableForDisplayCSVFile; F1 still W1 afterwards
  - units: PointObj.GetCoordCartesian of the frame's end point in kN_m_C (x = 6) and kN_mm_C (x = 6000)
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "live_815_output"
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import FAILED, bridge, check, com, finish, show  # noqa: E402,I001

args = [a for a in sys.argv[1:] if not a.startswith("--")]
targets = [a.upper() for a in args] or ["SAP2000", "ETABS", "SAFE"]
EXT = {"ETABS": ".edb", "SAP2000": ".sdb", "SAFE": ".fdb"}
U = "kN_m_C"


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def raw(S, label, expect_error=False, **kw):
    return show(label, "call_api_read", {**S, **kw}, limit=600, expect_error=expect_error)


def run(sw):
    S = {"software": sw}
    nm = {**S, "units": U, "file_path": str(OUT / f"l815_{sw}{EXT[sw]}"), "discard_open_model": True,
          "overwrite": True}
    if sw != "SAP2000":
        nm.update(kind="grid_only", stories=1, story_height=3.0, spacing_x=6.0, spacing_y=6.0)
    show("new model", "new_model", nm, limit=200)
    show("steel", "define_material", {**S, "units": U, "name": "ST", "type": "steel", "E": 2.0e8, "poisson": 0.3,
                                      "unit_weight": 0.0, "fy": 345000.0, "fu": 450000.0}, limit=150)
    show("W", "define_frame_section", {**S, "units": U, "name": "W1", "shape": "i_section", "material": "ST",
                                       "depth": 0.4, "width": 0.2, "flange_thickness": 0.015,
                                       "web_thickness": 0.01}, limit=150)
    r = show("frames", "create_frames", {**S, "units": U, "section": "W1", "frames": [
        {"start": [0, 0, 3], "end": [6, 0, 3], "name": "F1"}, {"start": [6, 0, 3], "end": [12, 0, 3], "name": "F2"},
        {"start": [0, 6, 3], "end": [6, 6, 3], "name": "F3"}]}, limit=300)
    made = {c["name"]: c["points"] for c in r.get("created", [])} if ok(r) else {}
    f1 = "F1" if "F1" in made else (sorted(made)[0] if made else "F1")

    root = raw(S, "list SapModel")
    check("SapModel listing: typed, FrameObj a sub-interface", ok(root) and root.get("typed")
          and "FrameObj" in root.get("sub_interfaces", []), {k: root.get(k) for k in ("typed", "sub_interfaces")}
          if ok(root) else root)
    lst = raw(S, "list FrameObj", path="FrameObj")
    names = [m["method"] for m in lst.get("readable_methods", [])] if ok(lst) else []
    gs = next((m for m in lst.get("readable_methods", []) if m["method"] == "GetSection"), None) if ok(lst) else None
    check("FrameObj listing: GetSection with parameters, no Set*", gs and gs["parameters"]
          and not any(n.startswith("Set") for n in names), gs)

    r = raw(S, "GetSection", path="FrameObj", method="GetSection", args=[f1])
    outs = r.get("outputs") if ok(r) else None
    check("GetSection(F1) = W1, code 0, named outputs", ok(r) and r.get("return_code") == 0 and isinstance(outs, dict)
          and "W1" in outs.values(), r)
    r = raw(S, "Count", path="FrameObj", method="Count")
    check("FrameObj.Count = 3", ok(r) and r.get("value") == 3, r)
    r = raw(S, "GetNameList", path="FrameObj", method="GetNameList", max_items=2)
    vals = list(r["outputs"].values()) if ok(r) and isinstance(r.get("outputs"), dict) else (r.get("outputs") or [])
    cut = next((v for v in vals if isinstance(v, dict) and "total" in v), None)
    check("GetNameList: 3 names, array cut at 2 (total 3)", ok(r) and 3 in vals and cut and cut["total"] == 3
          and len(cut["first"]) == 2, r)
    r = raw(S, "materials", path="PropMaterial", method="GetNameList")
    vals = list(r["outputs"].values()) if ok(r) and isinstance(r.get("outputs"), dict) else []
    check("PropMaterial.GetNameList has ST", any(isinstance(v, list) and "ST" in v for v in vals), r)
    r = raw(S, "units", method="GetPresentUnits")
    check("SapModel.GetPresentUnits answers a value", ok(r) and "value" in r, r)

    r = raw(S, "list StaticLinear", path="LoadCases.StaticLinear")
    check("LoadCases.StaticLinear listing has GetLoads", ok(r) and any(m["method"] == "GetLoads"
                                                                       for m in r["readable_methods"]), r)
    case = "DEAD" if sw == "SAP2000" else "Dead"
    r = raw(S, "GetLoads", path="LoadCases.StaticLinear", method="GetLoads", args=[case])
    check(f"LoadCases.StaticLinear.GetLoads({case}) code 0", ok(r) and r.get("return_code") == 0, r)

    for label, kw in (("SetSection refused", {"path": "FrameObj", "method": "SetSection", "args": [f1, "X"]}),
                      ("CSV file refused", {"path": "DatabaseTables", "method": "GetTableForDisplayCSVFile"}),
                      ("unknown path refused", {"path": "NoSuchThing"})):
        r = raw(S, label, expect_error=True, **kw)
        check(label, isinstance(r, Exception), r)
    r = raw(S, "GetSection again", path="FrameObj", method="GetSection", args=[f1])
    check("F1 still W1", ok(r) and "W1" in (r.get("outputs") or {}).values(), r)

    pj = made.get(f1, [None, None])[1]
    if pj:
        a = raw(S, "end point m", path="PointObj", method="GetCoordCartesian", args=[pj])
        b = raw(S, "end point mm", path="PointObj", method="GetCoordCartesian", args=[pj], units="kN_mm_C")
        xa = (list(a["outputs"].values()) if ok(a) and isinstance(a.get("outputs"), dict) else [None])[0]
        xb = (list(b["outputs"].values()) if ok(b) and isinstance(b.get("outputs"), dict) else [None])[0]
        check("units: x = 6 m = 6000 mm", xa is not None and xb is not None and abs(xa - 6) < 1e-6
              and abs(xb - 6000) < 1e-3, (xa, xb))
    else:
        check("frame end point known", False, made)


if OUT.exists():
    shutil.rmtree(OUT, ignore_errors=True)
OUT.mkdir(parents=True, exist_ok=True)
for sw in targets:
    print(f"\n################ {sw}", flush=True)
    t0 = len(FAILED)
    try:
        com(bridge.launch_new, sw, visible=True)
        run(sw)
    except Exception as exc:  # noqa: BLE001
        FAILED.append(f"{sw}: {type(exc).__name__}: {exc}")
        print("EXCEPTION", exc, flush=True)
    finally:
        try:
            print(com(bridge.disconnect, sw, True, False), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("close", exc, flush=True)
    print(f"{sw}: {'OK' if len(FAILED) == t0 else 'FAILED'}", flush=True)
sys.exit(finish())
