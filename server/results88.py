"""Roadmap 8.8 (0.27.0): generalized displacement definitions. The new result types themselves (link forces /
deformations / joint forces, joint velocities / accelerations relative and absolute, shell joint forces, assembled
joint mass, generalized displacements, SAP2000 solid stresses / strains / joint forces) are rows of results.RESULTS,
read by get_results.

API (type libraries ETABS 23.2, SAP2000 27.1, SAFE 23.3, docs/api/*.json; not yet probed live):
- GDispl.Add(Name, MyType) - MyType 1 translational, 2 rotational; GDispl.SetPoint(Name, Point, SF[6]) - scale
  factors on U1, U2, U3, R1, R2, R3 of that point; GetPoint(Name) -> n, points, U1..R3; GetTypeOAPI(Name) -> type;
  Delete(Name); DeletePoint(Name, Point). Results.GeneralizedDispl(Name) -> GD, case, step type / number, DType,
  Value.
Which points and factors make up a generalized displacement is the designer's input (D1).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, action, bridge
from csi_bridge import CSIValidationError, api_call, as_list, describe_units
from modelling import _start_edit
from objects import _EditP

GD_TYPE = {"translational": 1, "rotational": 2}
GD_NAME = {v: k for k, v in GD_TYPE.items()}


class GDPoint(Params):
    point: str = Field(min_length=1, max_length=80)
    factors: list[float] = Field(min_length=6, max_length=6, description="scale factors on U1, U2, U3, R1, R2, R3")


class GDispP(_EditP):
    name: str = Field(min_length=1, max_length=80)
    operation: Literal["define", "delete", "set_type"] = Field(default="define", description=(
        "define (create or replace the definition) | delete | set_type (change an existing one's gd_type, keeping its "
        "points)"))
    gd_type: Literal["translational", "rotational"] = Field(default="translational", description=(
        "translational (result a length) | rotational (result an angle)"))
    points: list[GDPoint] = Field(default_factory=list, max_length=500, description=(
        "points and their six scale factors [U1, U2, U3, R1, R2, R3]; e.g. relative drift between two points: "
        "upper point [1, 0, 0, 0, 0, 0] and lower point [-1, 0, 0, 0, 0, 0]"))

    @model_validator(mode="after")
    def _need_points(self) -> "GDispP":
        if self.operation == "define" and not self.points:
            raise ValueError("define needs points")
        return self


def read_gdispl(sap: Any, name: str) -> dict[str, Any]:
    typ = api_call("GDispl.GetTypeOAPI", sap.GDispl.GetTypeOAPI, name)[0]
    out = api_call("GDispl.GetPoint", sap.GDispl.GetPoint, name)
    pts = as_list(out[1])
    comps = [as_list(out[i]) for i in range(2, 8)]
    return {"type": GD_NAME.get(typ, typ),
            "points": [{"point": str(pt), "factors": [float(c[i]) for c in comps]} for i, pt in enumerate(pts)]}


@action("define_generalized_displacement", "Define (or delete) a generalized displacement: a named combination of "
        "joint displacements / rotations x scale factors, e.g. the relative drift between two points. Its values "
        "come from get_results result_type generalized_displacements. Answers with the definition read back.",
        "Definitions", "edit", GDispP)
def define_generalized_displacement(p: GDispP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    existing = bridge.name_list(sap, "GDispl")
    exists = p.name in existing
    if p.operation == "set_type":
        if not exists:
            raise CSIValidationError(f"No generalized displacement '{p.name}'.", hint=f"Defined: {existing[:30]}")
        before = read_gdispl(sap, p.name)
        plan0 = {"name": p.name, "operation": "set_type", "type": p.gd_type, "before": before}
        if p.dry_run:
            return _dry(plan0, model_locked=bridge.is_locked(sap))
        snap, was_locked = _start_edit(p, sap, "before_generalized_displacement", "change generalized displacements")
        # SetTypeOAPI rescales the factors in ETABS / SAFE (1 -> 1000) and SetPoint then adds a second entry
        # (probe_cov2): delete and define again with the new type and the same factors
        api_call("GDispl.Delete", sap.GDispl.Delete, p.name)
        api_call("GDispl.Add", sap.GDispl.Add, p.name, GD_TYPE[p.gd_type])
        for x in before["points"]:
            api_call("GDispl.SetPoint", sap.GDispl.SetPoint, p.name, x["point"], list(x["factors"]))
        back = read_gdispl(sap, p.name)
        out = {**plan0, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
        if back["type"] != p.gd_type or back["points"] != before["points"]:
            out["not_kept_as_given"] = {"type": back["type"], "points_kept": back["points"] == before["points"]}
        return out
    if p.operation == "delete" and not exists:
        raise CSIValidationError(f"No generalized displacement '{p.name}'.", hint=f"Defined: {existing[:30]}")
    if p.operation == "define":
        known = set(bridge.name_list(sap, "PointObj"))
        missing = [x.point for x in p.points if x.point not in known]
        if missing:
            raise CSIValidationError(f"Points not in the model: {missing[:20]}.")
    plan = {"name": p.name, "operation": p.operation, "replaces": exists, "type": p.gd_type,
            "points": [x.model_dump() for x in p.points], "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_generalized_displacement", "change generalized displacements")
    with bridge.units_scope(sap, p.units):
        if exists:
            api_call("GDispl.Delete", sap.GDispl.Delete, p.name)
        if p.operation == "delete":
            gone = p.name not in bridge.name_list(sap, "GDispl")
            out = {**plan, "deleted": gone, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
            if not gone:
                out["not_kept_as_given"] = {"deleted": False}
            return out
        api_call("GDispl.Add", sap.GDispl.Add, p.name, GD_TYPE[p.gd_type])
        for x in p.points:
            api_call("GDispl.SetPoint", sap.GDispl.SetPoint, p.name, x.point, list(x.factors))
        back = read_gdispl(sap, p.name)
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    want = {x.point: [float(f) for f in x.factors] for x in p.points}
    got = {x["point"]: x["factors"] for x in back["points"]}
    diff = {k: {"given": v, "read_back": got.get(k)} for k, v in want.items()
            if got.get(k) is None or any(abs(a - b) > 1e-9 * max(1.0, abs(a)) for a, b in zip(v, got[k]))}
    if back["type"] != p.gd_type:
        diff["type"] = {"given": p.gd_type, "read_back": back["type"]}
    if diff:
        out["not_kept_as_given"] = diff
    return out
