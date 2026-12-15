"""Non-uniform area loads p(x, y, z) = A*x + B*y + C*z + D, hydrostatic pressure on walls and tanks (0.36.0).

ETABS / SAFE: their API has no non-uniform shell load setter (no joint patterns, no surface pressure), but the
editable database table 'Area Load Assignments - Non-uniform' holds Assign > Shell Loads > Non-uniform (measured,
ETABS 24 / SAFE 24): UniqueName, LoadPattern, Dir (Local-1 / Local-2 / Local-3 / Global-X / Global-Y / Gravity /
... Proj), A, B, C (force / length^3), D (force / length^2), Restriction (Use All Values / Zero Negative Values /
Zero Positive Values; 'None' refused). The table is in the present units.
SAP2000: a joint pattern by XYZ on the areas' joints (PointObj.SetPatternByXYZ), then AreaObj.SetLoadSurfacePressure
with value 1 and that pattern; the face gives the side the pressure pushes on.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

import db_edit
from actions import ALLOW_UNLOCK, DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, _refresh_view, action, bridge
from csi_bridge import CSIApiError, CSIValidationError, Software, UnitPreset, api_call, as_list, describe_units
from modelling import GROUP, NAMES, _start_edit, _targets
from programs import sap2000 as sap_api

TABLE = "Area Load Assignments - Non-uniform"
DIRS = {"local_1": "Local-1", "local_2": "Local-2", "local_3": "Local-3", "global_x": "Global-X",
        "global_y": "Global-Y", "gravity": "Gravity", "global_x_proj": "Global-X Proj",
        "global_y_proj": "Global-Y Proj", "gravity_proj": "Gravity Proj"}
RESTRICT = {"all": "Use All Values", "positive_only": "Zero Negative Values", "negative_only": "Zero Positive Values"}
RESTRICT_BACK = {v: k for k, v in RESTRICT.items()}


class NonUniformP(Params):
    software: Software = SOFTWARE
    area_names: list[str] | None = NAMES
    group: str | None = GROUP
    load_pattern: str = Field(description="an existing load pattern")
    method: Literal["hydrostatic", "linear"] = Field(description=(
        "hydrostatic: p = unit_weight x (fluid_level - z) below the fluid surface, 0 above (walls, tanks, "
        "retaining walls) | linear: p = A*x + B*y + C*z + D"))
    unit_weight: float | None = Field(default=None, gt=0, description=(
        "hydrostatic: unit weight of the fluid, force / length^3 of the units (water 10 kN/m3); from the user"))
    fluid_level: float | None = Field(default=None, description="hydrostatic: Z of the free surface (length units)")
    a: float = Field(default=0.0, description="linear: A (force / length^3)")
    b: float = Field(default=0.0, description="linear: B (force / length^3)")
    c: float = Field(default=0.0, description="linear: C (force / length^3)")
    d: float = Field(default=0.0, description="linear: D (force / length^2)")
    restriction: Literal["all", "positive_only", "negative_only"] = Field(default="all", description=(
        "linear: keep all values | positive_only (negative values set to 0) | negative_only"))
    direction: Literal["local_3", "local_1", "local_2", "global_x", "global_y", "gravity", "global_x_proj",
                       "global_y_proj", "gravity_proj"] = Field(default="local_3", description=(
        "load direction; local_3 = normal to the shell (a positive value pushes toward +3)[[S: | SAP2000: local_3 "
        "only (surface pressure)]]"))
    reverse: bool = Field(default=False, description=(
        "push toward -3 (the other face) instead of +3: the side of the wall the fluid is on"))
    joint_pattern: str | None = Field(default=None, max_length=60, description=(
        "[[S:SAP2000: joint pattern name (default <load_pattern>_NU)]]"))
    replace: bool = Field(default=True, description="replace the areas' earlier non-uniform load of this pattern")
    units: UnitPreset = UNITS
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _check(self) -> "NonUniformP":
        if self.method == "hydrostatic" and (self.unit_weight is None or self.fluid_level is None):
            raise ValueError("hydrostatic needs unit_weight and fluid_level (from the user)")
        if self.method == "linear" and not any((self.a, self.b, self.c, self.d)):
            raise ValueError("linear needs at least one of a, b, c, d")
        return self


def rule(p: NonUniformP) -> tuple[float, float, float, float, str]:
    """(A, B, C, D, restriction) in the given units, signs applied (reverse = toward -3)."""
    if p.method == "hydrostatic":
        a, b, c, d, r = 0.0, 0.0, -float(p.unit_weight), float(p.unit_weight) * float(p.fluid_level), "positive_only"
    else:
        a, b, c, d, r = p.a, p.b, p.c, p.d, p.restriction
    if p.reverse and p.software != "SAP2000":   # SAP2000: the face carries the side, the pattern stays positive
        a, b, c, d = -a, -b, -c, -d
        r = {"positive_only": "negative_only", "negative_only": "positive_only"}.get(r, r)
    return a, b, c, d, r


def value_at(a: float, b: float, c: float, d: float, r: str, xyz: tuple[float, float, float]) -> float:
    v = a * xyz[0] + b * xyz[1] + c * xyz[2] + d
    if r == "positive_only":
        return max(v, 0.0)
    if r == "negative_only":
        return min(v, 0.0)
    return v


def _corners(sap: Any, area: str) -> list[tuple[str, tuple[float, float, float]]]:
    o = api_call("AreaObj.GetPoints", sap.AreaObj.GetPoints, area, 0, [])
    out = []
    for n in as_list(o[1]):
        c = api_call("PointObj.GetCoordCartesian", sap.PointObj.GetCoordCartesian, str(n), 0.0, 0.0, 0.0)
        out.append((str(n), (float(c[0]), float(c[1]), float(c[2]))))
    return out


def read_nonuniform(sap: Any, sw: str) -> list[dict[str, Any]]:
    """Every non-uniform area load: {area, pattern, dir, corners: [(xyz, value)]} in the present units."""
    out: list[dict[str, Any]] = []
    if sw in ("ETABS", "SAFE"):
        try:
            _, _, rows = db_edit.read_table(sap, TABLE)
        except Exception:  # noqa: BLE001
            return []
        finally:
            try:
                sap.DatabaseTables.CancelTableEditing()
            except Exception:  # noqa: BLE001
                pass
        for r in rows:
            try:
                a, b, c, d = (float(r[k]) for k in "ABCD")
                res = RESTRICT_BACK.get(r.get("Restriction", ""), "all")
                cs = _corners(sap, r["UniqueName"])
            except Exception:  # noqa: BLE001
                continue
            outline = []
            for i, (_, p1) in enumerate(cs):                 # the rule along the edges (kinks of a restriction)
                p2 = cs[(i + 1) % len(cs)][1]
                for k in range(8):
                    q = tuple(u + (w - u) * k / 8 for u, w in zip(p1, p2))
                    outline.append((q, value_at(a, b, c, d, res, q)))
            out.append({"area": r["UniqueName"], "pattern": r["LoadPattern"], "dir": r["Dir"],
                        "rule": {"A": a, "B": b, "C": c, "D": d, "restriction": res},
                        "corners": [(xyz, value_at(a, b, c, d, res, xyz)) for _, xyz in cs], "outline": outline})
        return out
    for area in bridge.name_list(sap, "AreaObj"):
        for s in sap_api.get_surface_pressure(sap, area):
            jp = s.get("joint_pattern") or ""
            try:
                cs = _corners(sap, area)
            except CSIApiError:
                continue
            vals = [(xyz, float(s["value"]) * ((sap_api.pattern_value(sap, n, jp) or 0.0) if jp else 1.0))
                    for n, xyz in cs]
            out.append({"area": area, "pattern": s["pattern"], "dir": f"face {s['face']}",
                        "rule": {"joint_pattern": jp or None, "value": s["value"]}, "corners": vals})
    return out


@action("assign_nonuniform_area_load", "Non-uniform area load p = A*x + B*y + C*z + D, or hydrostatic pressure "
        "(fluid unit weight and free-surface level) on walls / tanks / slabs[[EF: (Assign > Shell Loads > "
        "Non-uniform, through the editable database table)]][[S: (a joint pattern and surface pressure)]]. Reads the "
        "load back with the values at the corners. Values come from the user.", "Modelling", "edit", NonUniformP,
        fields={"joint_pattern": "S"})
def assign_nonuniform_area_load(p: NonUniformP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    pats = bridge.name_list(sap, "LoadPatterns")
    if p.load_pattern not in pats:
        raise CSIValidationError(f"Load pattern '{p.load_pattern}' is not defined.", hint=f"Defined: {pats[:40]}")
    if p.software == "SAP2000" and p.direction != "local_3":
        raise CSIValidationError("SAP2000 takes a non-uniform area load as surface pressure, normal to the shell: "
                                 "use direction local_3 (reverse for the other face).")
    areas = _targets(sap, "AreaObj", p.area_names, p.group, "areas")
    a, b, c, d, r = rule(p)
    jp = p.joint_pattern or f"{p.load_pattern}_NU"
    plan: dict[str, Any] = {"load_pattern": p.load_pattern, "method": p.method, "areas": len(areas),
                            "first_areas": areas[:20], "rule": {"A": a, "B": b, "C": c, "D": d, "restriction": r,
                                                                "p": "A*x + B*y + C*z + D"},
                            "direction": DIRS[p.direction] if p.software != "SAP2000" else
                            ("face top (pushes toward -3)" if p.reverse else "face bottom (pushes toward +3)"),
                            "units": describe_units(p.units)}
    if p.software == "SAP2000":
        plan["joint_pattern"] = jp
    else:
        plan["route"] = f"database table '{TABLE}'"
    if p.dry_run:
        locked = bridge.is_locked(sap)
        return _dry(plan, model_locked=locked, needs_allow_unlock=bool(locked) and not p.allow_unlock)
    snap, was_locked = _start_edit(p, sap, "before_nonuniform_load", "assign non-uniform area loads")
    with bridge.units_scope(sap, p.units):
        if p.software == "SAP2000":
            if jp not in sap_api.pattern_names(sap):
                sap_api.define_pattern(sap, jp)
            joints = sorted({n for ar in areas for n, _ in _corners(sap, ar)})
            for n in joints:
                sap_api.set_pattern_xyz(sap, n, 0, jp, a, b, c, d, r, True)
            for ar in areas:
                sap_api.set_surface_pressure(sap, ar, p.load_pattern, sap_api.FACE_CODES["top" if p.reverse
                                                                                          else "bottom"],
                                             1.0, jp, p.replace)
            edit = {"joint_pattern": jp, "joints": len(joints)}
        else:
            mine = set(areas)
            rows = [{"UniqueName": ar, "LoadPattern": p.load_pattern, "Dir": DIRS[p.direction], "A": repr(a),
                     "B": repr(b), "C": repr(c), "D": repr(d), "Restriction": RESTRICT[r]} for ar in areas]
            edit = db_edit.edit_table(sap, TABLE, rows, drop=lambda row: p.replace and row.get("UniqueName") in mine
                                      and row.get("LoadPattern") == p.load_pattern)
        back = [x for x in read_nonuniform(sap, p.software) if x["area"] in set(areas)
                and x["pattern"] == p.load_pattern]
    _refresh_view(sap)
    vals = [v for x in back for _, v in x["corners"]]
    out = {**plan, "edit": edit, "assigned": len({x["area"] for x in back}),
           "read_back": [{"area": x["area"], "dir": x["dir"], "corner_values": [round(v, 6) for _, v in x["corners"]]}
                         for x in back[:20]],
           "value_range": [min(vals), max(vals)] if vals else None, "model_was_unlocked": was_locked}
    if p.software == "SAP2000":
        cut = [x["area"] for x in back if r != "all" and
               min(a * q[0] + b * q[1] + c * q[2] + d for q, _ in x["corners"]) < -1e-9 <
               max(a * q[0] + b * q[1] + c * q[2] + d for q, _ in x["corners"])]
        if cut:
            out["note"] = (f"SAP2000 interpolates the joint pattern linearly between each area object's own joints, "
                           f"so where the zero line (free surface) cuts an area the cut-off is lost and the load is "
                           f"too large ({len(cut)} areas: {cut[:10]}): divide the areas (set_area_mesh method divide) "
                           f"so the free surface falls on joints, then assign again.")
    if len({x["area"] for x in back}) != len(areas):
        out["message"] = "Some areas did not take the load; see read_back."
    if snap:
        out["snapshot"] = snap
    return out
