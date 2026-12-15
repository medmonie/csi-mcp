"""Roadmap 8.23 (Dec 2026): section cuts as an action (results.py already reads their forces).

API: SapModel.SectCut (E S F): SetByGroup (a group of objects whose forces cross the cut), SetByQuad (a group and
the four corners of a cutting quadrilateral), SetResultLocation (the point forces are reported about, or the
default), SetResultsSide, SetLocalAxesAnalysis (Z, Y, X angles, degrees), SetLocalAxesAngleDesign, Delete; read back
with GetCutInfo, GetQuad, GetResultLocation, GetResultsSide, GetLocalAxesAnalysis. Type codes (SetByGroup MyType):
1 analysis, 2 wall design, 3 spandrel design, 4 slab design - confirmed by tests/live_823.py.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import ALLOW_UNLOCK, DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, _refresh_view, action, bridge
from csi_bridge import CSIReadBackError, CSIValidationError, Software, UnitPreset, api_call, as_list, describe_units
from model_read import _r, _try
from modelling import _start_edit

CUT_TYPES = {"analysis": 1, "wall": 2, "spandrel": 3, "slab": 4}
SIDES = {"positive": 1, "negative": 2}


class SectionCutP(Params):
    software: Software = SOFTWARE
    name: str = Field(min_length=1, max_length=80, description="section cut name")
    operation: Literal["define", "delete"] = Field(default="define", description="define (default) | delete")
    group: str | None = Field(default=None, description=(
        "define: the group whose objects' forces the cut sums (the cut is the group's boundary unless quad is "
        "given)"))
    quad: list[list[float]] | None = Field(default=None, min_length=4, max_length=4, description=(
        "the four corners [[x, y, z], ...] of the cutting plane (a quadrilateral); the forces of the group's "
        "objects crossing it are summed"))
    extra_quads: list[list[list[float]]] | None = Field(default=None, max_length=50, description=(
        "more cutting quadrilaterals for the same cut (with quad), each four [x, y, z] corners - e.g. the walls of "
        "a core (SectCut.AddQuad)"))
    advanced_axes: dict[str, Any] | None = Field(default=None, description=(
        "analysis cut advanced local axes: {axis_reference: {direction: ['+Z', '+X']} or {vector: [x, y, z]}, "
        "plane_reference: {...}, plane: 12 | 13 | 21 | 23 | 31 | 32, coordinate_system: 'Global'}"))
    cut_type: Literal["analysis", "wall", "spandrel", "slab"] = Field(default="analysis", description=(
        "analysis (default) | wall / spandrel / slab: a design cut (forces in design convention)"))
    result_point: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "[x, y, z] the forces are reported about; omitted = the program's default (the centroid)"))
    side: Literal["positive", "negative"] | None = Field(default=None, description=(
        "which side's forces are reported; omitted = the program's"))
    local_axes: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "analysis cut local axes: angles [about Z, about Y, about X] in degrees"))
    design_angle: float | None = Field(default=None, description="design cut: local axis angle in degrees")
    replace: bool = Field(default=False, description="change an existing cut")
    units: UnitPreset = UNITS
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _check(self) -> "SectionCutP":
        if self.operation == "define" and not self.group:
            raise ValueError("define needs group (the objects whose forces the cut sums)")
        if self.quad and any(len(c) != 3 for c in self.quad):
            raise ValueError("quad: four [x, y, z] corners")
        if self.extra_quads:
            if not self.quad:
                raise ValueError("extra_quads go with quad")
            if any(len(q) != 4 or any(len(c) != 3 for c in q) for q in self.extra_quads):
                raise ValueError("extra_quads: each four [x, y, z] corners")
        if self.advanced_axes is not None and self.cut_type != "analysis":
            raise ValueError("advanced_axes applies to analysis cuts")
        if self.operation == "delete" and any(v is not None for v in (self.group, self.quad, self.result_point,
                                                                       self.side, self.local_axes,
                                                                       self.design_angle)):
            raise ValueError("delete takes only the name")
        if self.design_angle is not None and self.cut_type == "analysis":
            raise ValueError("design_angle applies to design cuts (wall / spandrel / slab)")
        if self.local_axes is not None and self.cut_type != "analysis":
            raise ValueError("local_axes applies to analysis cuts")
        return self


def read_cut(sap: Any, name: str) -> dict[str, Any] | None:
    info = _try(sap, "SectCut.GetCutInfo", name)
    if not info:
        return None
    inv = {v: k for k, v in CUT_TYPES.items()}
    out: dict[str, Any] = {"name": name, "group": str(info[0]), "cut_type": inv.get(int(info[1]), int(info[1])),
                           "quads": int(info[2])}
    if int(info[2]):
        q = _try(sap, "SectCut.GetQuad", name, 1)
        if q:
            out["quad"] = [[_r(x), _r(y), _r(z)] for x, y, z in zip(as_list(q[0]), as_list(q[1]), as_list(q[2]))]
        if int(info[2]) > 1:
            out["extra_quads"] = []
            for i in range(2, int(info[2]) + 1):
                q = _try(sap, "SectCut.GetQuad", name, i)
                if q:
                    out["extra_quads"].append([[_r(x), _r(y), _r(z)] for x, y, z in zip(
                        as_list(q[0]), as_list(q[1]), as_list(q[2]))])
    loc = _try(sap, "SectCut.GetResultLocation", name)
    if loc:
        out["result_point"] = "default" if loc[0] else [_r(loc[1]), _r(loc[2]), _r(loc[3])]
    side = _try(sap, "SectCut.GetResultsSide", name)
    if side:
        out["side"] = {v: k for k, v in SIDES.items()}.get(int(side[0]), int(side[0]))
    if out["cut_type"] == "analysis":
        ax = _try(sap, "SectCut.GetLocalAxesAnalysis", name)
        if ax:
            out["local_axes"] = [_r(ax[0]), _r(ax[1]), _r(ax[2])]
    else:
        ang = _try(sap, "SectCut.GetLocalAxesAngleDesign", name)
        if ang:
            out["design_angle"] = _r(ang[0])
    return out


@action("define_section_cut", "Define (or delete) a section cut: the forces of a group's objects summed at its "
        "boundary or across a cutting quadrilateral, as an analysis cut or a wall / spandrel / slab design cut, "
        "with the point they are reported about, the side and the local axes. Forces: get_results result_type "
        "section_cuts / section_cuts_design. Answers with the cut read back.", "Definitions", "edit", SectionCutP)
def define_section_cut(p: SectionCutP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        existing = bridge.name_list(sap, "SectCut")
        there = p.name in existing
        if p.operation == "delete":
            if not there:
                raise CSIValidationError(f"Section cut '{p.name}' is not defined.", hint=f"Defined: {existing[:30]}")
            plan: dict[str, Any] = {"delete": p.name, "before": read_cut(sap, p.name)}
            if p.dry_run:
                return _dry(plan, model_locked=bridge.is_locked(sap))
            snap, was_locked = _start_edit(p, sap, "before_section_cut", "delete a section cut")
            api_call("SectCut.Delete", sap.SectCut.Delete, p.name)
            gone = p.name not in bridge.name_list(sap, "SectCut")
            if not gone:
                raise CSIReadBackError(f"Section cut '{p.name}' is still in the model after Delete.")
            return {**plan, "deleted": True, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
        if there and not p.replace:
            raise CSIValidationError(f"Section cut '{p.name}' already exists.", hint="replace: true to change it.")
        groups = bridge.name_list(sap, "GroupDef")
        if p.group not in groups:
            raise CSIValidationError(f"Group '{p.group}' is not defined.", hint="set_group makes one.")
        plan = {"section_cut": p.name, "group": p.group, "cut_type": p.cut_type, "quad": p.quad,
                "result_point": p.result_point or "default", "side": p.side, "existed": there,
                "units": describe_units(p.units)}
        if p.dry_run:
            return _dry(plan, model_locked=bridge.is_locked(sap))
        snap, was_locked = _start_edit(p, sap, "before_section_cut", "define a section cut")
        sc = sap.SectCut
        if p.quad:
            xs, ys, zs = ([c[i] for c in p.quad] for i in range(3))
            api_call("SectCut.SetByQuad", sc.SetByQuad, p.name, p.group, CUT_TYPES[p.cut_type], xs, ys, zs)
            for q in p.extra_quads or []:
                api_call("SectCut.AddQuad", sc.AddQuad, p.name, *([c[i] for c in q] for i in range(3)))
        else:
            api_call("SectCut.SetByGroup", sc.SetByGroup, p.name, p.group, CUT_TYPES[p.cut_type])
        if p.result_point:
            api_call("SectCut.SetResultLocation", sc.SetResultLocation, p.name, False, *p.result_point)
        if p.side:
            api_call("SectCut.SetResultsSide", sc.SetResultsSide, p.name, SIDES[p.side])
        if p.local_axes:
            api_call("SectCut.SetLocalAxesAnalysis", sc.SetLocalAxesAnalysis, p.name, *p.local_axes)
        if p.advanced_axes is not None:
            from objects_p2 import AxesRef, _ref
            a = p.advanced_axes
            ao, ad, av = _ref(AxesRef(**a["axis_reference"]))
            po, pd, pv = _ref(AxesRef(**a["plane_reference"]))
            cs = a.get("coordinate_system", "Global")
            api_call("SectCut.SetLocalAxesAdvancedAnalysis", sc.SetLocalAxesAdvancedAnalysis, p.name, True, ao, cs,
                     ad, ["", ""], av, int(a.get("plane", 12)), po, cs, pd, ["", ""], pv)
        if p.design_angle is not None:
            api_call("SectCut.SetLocalAxesAngleDesign", sc.SetLocalAxesAngleDesign, p.name, p.design_angle)
        _refresh_view(sap)
        back = read_cut(sap, p.name)
    if not back:
        raise CSIReadBackError(f"Section cut '{p.name}' could not be read back after it was defined.")
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    wrong: dict[str, Any] = {}
    if back.get("group") != p.group:
        wrong["group"] = back.get("group")
    if back.get("cut_type") != p.cut_type:
        wrong["cut_type"] = back.get("cut_type")
    if p.result_point and back.get("result_point") != [round(v, 9) for v in p.result_point] and not (
            isinstance(back.get("result_point"), list)
            and all(abs(a - b) < 1e-6 for a, b in zip(back["result_point"], p.result_point))):
        wrong["result_point"] = back.get("result_point")
    if p.side and back.get("side") != p.side:
        wrong["side"] = back.get("side")
    if wrong:
        out["not_kept_as_given"] = wrong
    return out
