r"""What changed in the ETABS API with the installed ETABS (30 Nov: v23.3.2) against the 23.2 type-library dump.

    tests\run_diag_etabs_2332.bat       Output tests\results\diag_etabs_2332.txt

A  Static: the registered ETABSv1 type library is read straight from its file (no comtypes cache, so a stale cache
   of the previous version cannot hide anything). Every interface / method is compared with docs\api\ETABSv1.json
   (dumped from ETABS 23.2) -> ADDED / REMOVED members, and the members the MCP found missing are listed one by one.
B  Runtime (new hidden ETABS, blank model, nothing saved): program version; the measured 23.2 refusals tried
   again - a one-joint (grounded) link, AreaObj.SetLoadUniformToFrame. (30 Nov on 23.3.2 the concrete shell design
   was also still refused on a copy of CSI's EN 2-2004 Example 001; the examples were removed afterwards.)
"""
from __future__ import annotations

import json
import sys
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

# members the MCP reported missing / refused on ETABS 23.2 (interface, member)
WATCH = [("cDesignShearWall", "GetCode"), ("cDesignShearWall", "SetCode"), ("cDesignShearWall", "StartDesign"),
         ("cDesignShearWall", "DeleteResults"), ("cDesignShearWall", "GetResultsAvailable"),
         ("cDesignShearWall", "GetComboStrength"), ("cDesignShearWall", "SetComboStrength"),
         ("cDesignShearWall", "GetPreference"), ("cDesignShearWall", "SetPreference"),
         ("cDesignConcrete", "GetComboStrength"), ("cDesignConcrete", "SetComboStrength"),
         ("cDesignConcreteShell", "StartDesign"),
         ("cCaseBuckling", "SetLoads"), ("cCaseBuckling", "SetCase"), ("cCaseBuckling", "SetParameters"),
         ("cCaseDirectHistoryNonlinear", "SetCase"), ("cCaseDirectHistoryNonlinear", "SetLoads"),
         ("cCaseDirectHistoryLinear", "SetCase"), ("cCaseDirectHistoryLinear", "SetLoads"),
         ("cCaseModalHistoryNonlinear", "SetCase"), ("cCaseModalHistoryNonlinear", "SetLoads"),
         ("cLoadCases", "SteadyState"), ("cLoadCases", "PSD"), ("cCaseSteadyState", "SetCase"),
         ("cPropMaterial", "SetMPTimeDependent"), ("cPropMaterial", "SetTimeDep"),
         ("cAreaObj", "SetAutoMesh"), ("cAreaObj", "SetLoadUniformToFrame"), ("cAreaObj", "SetLoadStrain"),
         ("cFrameObj", "SetLoadStrain"), ("cFrameObj", "SetLoadGravity"), ("cPointObj", "SetLocalAxes"),
         ("cPropFrame", "SetSDSection"), ("cPropFrameSDShape", "SetSolidRect"),
         ("cSolidObj", "AddByCoord"), ("cEditArea", "Merge"), ("cEditArea", "Divide"),
         ("cAnalysisResults", "JointRespSpec"), ("cAnalysisResults", "StepLabel"),
         ("cAnalysisResults", "AreaStrainShellLayered"), ("cLinkObj", "AddByPoint")]


def find_typelib() -> tuple[str, str] | None:
    """(version key, path) of the registered type library named ETABSv1, newest version first."""
    hits = []
    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "TypeLib") as root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            guid = winreg.EnumKey(root, i)
            with winreg.OpenKey(root, guid) as g:
                for j in range(winreg.QueryInfoKey(g)[0]):
                    ver = winreg.EnumKey(g, j)
                    try:
                        name = winreg.QueryValue(g, ver)
                    except OSError:
                        continue
                    if "ETABSv1" not in (name or "") and "ETABS" not in (name or ""):
                        continue
                    for plat in ("win64", "win32"):
                        try:
                            path = winreg.QueryValue(g, f"{ver}\\0\\{plat}")
                            hits.append((ver, path, name, guid))
                            break
                        except OSError:
                            pass
    for h in hits:
        print("registered:", h)
    hits = [h for h in hits if "ETABSv1" in h[2] or h[1].lower().endswith(("etabsv1.tlb", "etabsv1.dll"))]
    return (hits[-1][0], hits[-1][1]) if hits else None


def read_typelib(path: str) -> dict[str, set[str]]:
    from comtypes import typeinfo
    tlib = typeinfo.LoadTypeLibEx(path)
    out: dict[str, set[str]] = {}
    for i in range(tlib.GetTypeInfoCount()):
        ti = tlib.GetTypeInfo(i)
        name = ti.GetDocumentation(-1)[0]
        ta = ti.GetTypeAttr()
        if ta.typekind not in (typeinfo.TKIND_INTERFACE, typeinfo.TKIND_DISPATCH):
            continue
        names = set()
        for j in range(ta.cFuncs):
            fd = ti.GetFuncDesc(j)
            names.add(ti.GetDocumentation(fd.memid)[0])
        out[name] = names
    return out


def static_part():
    print("################ A. type library", flush=True)
    found = find_typelib()
    if not found:
        print("no ETABSv1 type library registered")
        return
    ver, path = found
    p = Path(path)
    print(f"ETABSv1 type library {ver}: {path} ({time.ctime(p.stat().st_mtime) if p.exists() else 'file missing'})")
    new = read_typelib(path)
    old_json = json.loads((ROOT / "docs" / "api" / "ETABSv1.json").read_text(encoding="utf-8"))
    old = {k: set(v["methods"]) | set(v["properties"]) for k, v in old_json.items()}
    added, removed = [], []
    for iface in sorted(set(new) | set(old)):
        n, o = new.get(iface, set()), old.get(iface, set())
        if iface not in old:
            added.append(f"NEW INTERFACE {iface}: {sorted(n)}")
            continue
        if iface not in new:
            removed.append(f"INTERFACE GONE {iface}")
            continue
        for m in sorted(n - o):
            added.append(f"{iface}.{m}")
        for m in sorted(o - n):
            removed.append(f"{iface}.{m}")
    print(f"interfaces now {len(new)} (23.2 dump {len(old)}); members now {sum(map(len, new.values()))} "
          f"(23.2 dump {sum(map(len, old.values()))})")
    print(f"ADDED since 23.2 ({len(added)}):")
    for a in added:
        print("  +", a)
    print(f"REMOVED since 23.2 ({len(removed)}):")
    for r in removed:
        print("  -", r)
    print("WATCHED members (23.2 -> now):")
    for iface, m in WATCH:
        print(f"  {iface}.{m}: 23.2 {'yes' if m in old.get(iface, set()) else 'no'} / now "
              f"{'yes' if m in new.get(iface, set()) else 'no'}")
    print("cDesignShearWall members now:", sorted(new.get("cDesignShearWall", set())))


def runtime_part():
    print("\n################ B. runtime (new hidden ETABS)", flush=True)
    import server  # noqa: F401 - COM thread + bridge
    from actions import bridge
    from csi_bridge import api_call
    from live_common import com
    com(bridge.launch_new, "ETABS", visible=False)
    try:
        sap = bridge.sap_model("ETABS")
        print("version:", com(lambda: api_call("SapModel.GetVersion", sap.GetVersion)))
        dsw = sap.DesignShearWall
        print("DesignShearWall attributes (cached wrapper):",
              sorted(a for a in dir(dsw) if not a.startswith("_") and a[0].isupper()))
        # 2. grounded link and uniform-to-frame on a blank model
        def blank():
            api_call("SapModel.InitializeNewModel", sap.InitializeNewModel, 6)   # kN, m, C
            api_call("File.NewBlank", sap.File.NewBlank)
            r1 = sap.LinkObj.AddByCoord(0, 0, 0, 0, 0, 0, "", True, "Default", "G1")
            a = sap.AreaObj.AddByCoord(4, [0, 5, 5, 0], [0, 0, 5, 5], [3, 3, 3, 3], "", "Default", "A1")
            r2 = sap.AreaObj.SetLoadUniformToFrame("A1", "Dead", 2.0, 10, 2, True, "Global", 0)
            return {"grounded link AddByCoord (23.2: 1)": r1, "area AddByCoord": a,
                    "SetLoadUniformToFrame (23.2: -100)": r2}
        print("blank-model probes:", com(blank))
    finally:
        com(bridge.disconnect, "ETABS", True, False)


if __name__ == "__main__":
    static_part()
    try:
        runtime_part()
    except Exception as exc:  # noqa: BLE001
        print("runtime part failed:", type(exc).__name__, exc)
    print("DIAG_DONE", flush=True)
    import os
    os._exit(0)
