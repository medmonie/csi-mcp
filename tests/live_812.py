r"""Live test for roadmap 8.12 (0.27.0): SAP2000 aluminum and cold-formed steel design. Not run yet when written.
Output: tests\results\live_812.txt (ends RESULT=OK).

For each kind, a 3 m tension member (tube 100 x 100 x 5 mm, pinned / roller) under P = 50 kN (case TENS, combination
C1 = 1.0 TENS chosen by the test as the designer would):
- aluminum_frame, code 'AA 2020' (material: the program's aluminum, Fty / Ftu read back with PropMaterial.GetOAluminum):
  hand D/C = max(P / (0.90 Fty Ag), P / (0.75 Ftu Ag))  (AA 2020 D.2: yielding on the gross, rupture on the net area)
- cold_formed_frame, code 'AISI-16' (material: the program's cold-formed steel, Fy read back): hand D/C = P / (0.90 Fy Ag)
  (AISI S100-16 D2 yielding, LRFD; rupture 0.75 Fu An does not govern for Fu / Fy > 1.2)
Also: the code read back, the combination read back, run_design answers, get_design_results gives the member.
A tube may not be a section the cold-formed code designs; if the program reports the member as not designed, the
check says so (a finding, not a pass).
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "results").mkdir(exist_ok=True)
OUT = Path(tempfile.mkdtemp(prefix="live812-", dir=HERE / "results"))
os.environ["CSI_MCP_OUTPUT"] = str(OUT)

from live_common import bridge, check, com, finish, show  # noqa: E402,I001

U = "kN_m_C"
P = 50.0
B, T = 0.1, 0.005
AG = B * B - (B - 2 * T) ** 2
# code strings as SAP2000 27.1 names them (live_812, 29 Nov: 'AA 2020' accepted, cold-formed default reads 'AISI-16')
CASES = {"aluminum_frame": ("aluminum", "AA 2020", "GetOAluminum", 6.9e7, 0.33, 26.6),
         "cold_formed_frame": ("cold_formed", "AISI-16", "GetOColdFormed", 2.0e8, 0.3, 77.0)}


def ok(r):
    return isinstance(r, dict) and not r.get("_error") and not isinstance(r, Exception)


def part(kind):
    mat_type, code, getter, e, nu, gam = CASES[kind]
    S = {"software": "SAP2000"}
    show(f"new model {kind}", "new_model", {**S, "units": U, "file_path": str(OUT / f"l812_{kind}.sdb"),
                                            "discard_open_model": True, "overwrite": True}, limit=200)
    show("material", "define_material", {**S, "units": U, "name": "MAT", "type": mat_type, "E": e, "poisson": nu,
                                          "unit_weight": gam}, limit=300)
    r = show("material values", "call_api_read", {**S, "units": U, "path": "PropMaterial", "method": getter,
                                                  "args": ["MAT"]}, limit=800)
    vals = r.get("outputs", {}) if ok(r) else {}
    if kind == "cold_formed_frame":
        # cold-formed design designs cold-formed shapes only (a tube got no result, 29 Nov) -> lipped channel
        sec = show("cold C", "define_frame_section", {**S, "units": U, "name": "TB", "shape": "cold_c",
                                                      "material": "MAT", "depth": 0.2, "width": 0.075,
                                                      "web_thickness": 0.002, "lip_depth": 0.02,
                                                      "corner_radius": 0.004}, limit=600)
    else:
        sec = show("tube", "define_frame_section", {**S, "units": U, "name": "TB", "shape": "tube", "material": "MAT",
                                                    "depth": B, "width": B, "flange_thickness": T, "web_thickness": T},
                   limit=600)
    ag = (sec.get("read_back") or {}).get("properties", {}).get("area") if ok(sec) else None
    ag = ag or AG
    fr = show("member", "create_frames", {**S, "units": U, "section": "TB",
                                          "frames": [{"start": [0, 0, 0], "end": [3, 0, 0], "name": "M1"}]}, limit=300)
    a, b = fr["created"][0]["points"] if ok(fr) else ("", "")
    show("pin", "assign_point_properties", {**S, "point_names": [a], "restraint": "pinned"}, limit=150)
    show("roller", "assign_point_properties", {**S, "point_names": [b], "restraint": [False, True, True, True, False,
                                                                                    False]}, limit=150)
    show("TENS", "define_load_pattern", {**S, "name": "TENS", "type": "other", "self_weight_multiplier": 0.0},
         limit=150)
    show("P", "assign_point_or_frame_load", {**S, "units": U, "target_type": "point", "object_names": [b],
                                             "load_pattern": "TENS", "direction": "X", "values": [P]}, limit=200)
    show("C1", "define_combination", {**S, "name": "C1", "type": "linear_add",
                                      "items": [{"name": "TENS", "factor": 1.0}]}, limit=300)
    r = show("design settings", "set_design_settings", {**S, "kind": kind, "code": code,
                                                        "strength_combinations": {"C1": True}}, limit=1200)
    check(f"{kind}: code {code} and C1 set", ok(r), r)
    st = show("read settings", "get_design_settings", {**S, "kind": kind}, limit=1500)
    check(f"{kind}: code read back {code}", ok(st) and st.get("code") == code, st.get("code") if ok(st) else st)
    check(f"{kind}: C1 selected", ok(st) and "C1" in st.get("combinations", {}).get("strength", []),
          st.get("combinations") if ok(st) else st)
    show("save", "open_or_save_model", {**S, "action": "save"}, limit=150)
    show("run", "run_analysis", {**S}, limit=1500)
    r = show("design", "run_design", {**S, "kind": kind}, limit=1500)
    check(f"{kind}: design ran", ok(r), r)
    res = show("results", "get_design_results", {**S, "kind": kind}, limit=2000)
    rows = [x for x in (res.get("steel", []) if ok(res) else []) if x.get("Frame") == "M1"]
    ratio = rows[0]["Ratio"] if rows else None
    if kind == "aluminum_frame":
        fty, ftu = vals.get("Fty"), vals.get("Ftu")
        hand = max(P / (0.90 * fty * ag), P / (0.75 * ftu * ag)) if fty and ftu else None
        basis = f"Fty {fty}, Ftu {ftu}"
    else:
        fy = vals.get("FY")
        hand = P / (0.90 * fy * ag) if fy else None
        basis = f"Fy {fy}"
    print(f"INFO {kind}: Ag {ag:.6f} m2, {basis} kN/m2, hand D/C {hand}, program {ratio}, row {rows[:1]}", flush=True)
    check(f"{kind}: member M1 has a design result", ratio is not None and ratio > 0, res if not rows else rows[0])
    check(f"{kind}: D/C = hand within 2 %", ratio is not None and hand and abs(ratio - hand) <= 0.02 * hand,
          (ratio, hand))


print("\n################ SAP2000", flush=True)
try:
    com(bridge.launch_new, "SAP2000", visible="--hidden" not in sys.argv)
    for k in CASES:
        part(k)
except Exception as exc:  # noqa: BLE001
    import traceback
    print("EXCEPTION", type(exc).__name__, exc, traceback.format_exc()[-2000:], flush=True)
    check("SAP2000 ran to the end", False, exc)
finally:
    try:
        print(com(bridge.disconnect, "SAP2000", True, False), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("close", exc, flush=True)
sys.exit(finish())
