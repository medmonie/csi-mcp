r"""Can the ETABS shear wall design code be set through the API? (2 Dec 2026, ETABS 23.3.2)

    tests\run_diag_shearwall_code.bat       Output tests\results\diag_shearwall_code.txt

DesignShearWall has no GetCode / SetCode (23.2 and 23.3.2). The code shows only in the preference table keys
('Shear Wall Design Preferences - <code>'). This probe, on a new hidden ETABS with a blank model (nothing saved):
1. lists every table key about shear walls or design codes, with its import type and fields;
2. searches the fields of all tables for a field that names a code;
3. reads the shear wall preference tables for editing and tries to import one under the key of another code
   (ACI 318-19), then lists the keys again;
4. sets the concrete frame code (DesignConcrete.SetCode ACI 318-19) and lists the shear wall keys again, to see
   whether the wall code follows the frame code.
Each step reports return codes and what the program answers; nothing is decided from guesses.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

OTHER = "ACI 318-19"


def keys(sap) -> list[tuple[str, int]]:
    r = sap.DatabaseTables.GetAvailableTables()
    return list(zip(r[1], r[3], strict=False))


def all_keys(sap) -> list[str]:
    r = sap.DatabaseTables.GetAllTables()
    return list(r[1])


def fields(sap, key: str) -> list[tuple]:
    r = sap.DatabaseTables.GetAllFieldsInTable(key)
    # [version, n, keys, names, descriptions, units, importable, ret]
    return list(zip(r[2], r[3], r[4], r[6], strict=False)) if r[-1] == 0 else [("ret", r[-1])]


def wall_keys(sap) -> list[str]:
    return [k for k, _ in keys(sap) if "shear wall" in k.lower()]


def run(sap) -> None:
    from csi_bridge import api_call
    print("version:", api_call("SapModel.GetVersion", sap.GetVersion))
    api_call("SapModel.InitializeNewModel", sap.InitializeNewModel, 6)          # kN, m, C
    print("NewGridOnly:", sap.File.NewGridOnly(2, 3.0, 3.0, 3, 3, 6.0, 6.0))
    print("DesignShearWall members:", sorted(a for a in dir(sap.DesignShearWall)
                                             if not a.startswith("_") and a[0].isupper()))
    print("DesignConcrete.GetCode:", sap.DesignConcrete.GetCode())

    print("\n## 1. table keys about shear walls or codes (key, import type)")
    avail = keys(sap)
    for k, t in avail:
        low = k.lower()
        if "shear wall" in low or "code" in low or ("design preferences" in low and "concrete" in low):
            print(f"  {k!r} import_type={t}")
            for f in fields(sap, k):
                print("      field:", f)
    every = all_keys(sap)
    print(f"all table keys: {len(every)}; available now: {len(avail)}")
    print("all keys with 'shear wall':", [k for k in every if "shear wall" in k.lower()])

    print("\n## 2. fields that name a code, in any available table")
    for k, _ in avail:
        try:
            for f in fields(sap, k):
                if len(f) > 1 and "code" in f"{f[0]} {f[1]}".lower():
                    print(f"  {k!r}: {f}")
        except Exception as exc:  # noqa: BLE001
            print(f"  {k!r}: {type(exc).__name__} {exc}")

    print("\n## 3. import a wall preference table under another code's key")
    wk = [k for k in wall_keys(sap) if "preferences" in k.lower()]
    print("wall preference keys before:", wk)
    for k in wk:
        r = sap.DatabaseTables.GetTableForEditingArray(k, "", 0, [], 0, [])
        print(f"  read {k!r}: ret {r[-1]}, fields {list(r[2])}, rows {r[3]}, data {list(r[4])[:40]}")
    concrete = next((k for k in wk if "masonry" not in k.lower() and "composite" not in k.lower()), None)
    if concrete:
        r = sap.DatabaseTables.GetTableForEditingArray(concrete, "", 0, [], 0, [])
        version, fkeys, n, data = r[0], list(r[2]), r[3], list(r[4])
        target = f"Shear Wall Design Preferences - {OTHER}"
        print(f"target key {target!r} in all keys: {target in every}")
        s = sap.DatabaseTables.SetTableForEditingArray(target, version, fkeys, n, data)
        print("  SetTableForEditingArray(target):", s)
        a = sap.DatabaseTables.ApplyEditedTables(True, 0, 0, 0, 0, "")
        print("  ApplyEditedTables:", list(a))
        sap.DatabaseTables.CancelTableEditing()
    print("wall keys after the import:", wall_keys(sap))

    print("\n## 4. concrete frame code set, wall keys again")
    print("  DesignConcrete.SetCode:", sap.DesignConcrete.SetCode(OTHER))
    print("  DesignConcrete.GetCode:", sap.DesignConcrete.GetCode())
    print("  wall keys now:", wall_keys(sap))
    for k in ("Concrete Frame Design Preferences - " + OTHER,):
        print(f"  {k!r} available: {k in [x for x, _ in keys(sap)]}")


def main() -> None:
    import server  # noqa: F401 - COM thread + bridge
    from actions import bridge
    from live_common import com
    com(bridge.launch_new, "ETABS", visible=False)
    try:
        com(lambda: run(bridge.sap_model("ETABS")))
    finally:
        com(bridge.disconnect, "ETABS", True, False)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print("probe failed:", type(exc).__name__, exc)
    print("DIAG_DONE", flush=True)
    import os
    os._exit(0)
