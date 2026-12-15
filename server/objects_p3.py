"""Coverage plan phase 3 (Dec 2026): gaps G10, G18, G19, G20 - object identity, mesh edits, SAP2000 specialist
definitions and external analysis results. Measured live on ETABS 24 and SAP2000 27.1 (tests/live_cov3.py).

edit_object_identity (G10):
- rename: <Obj>.ChangeName (points, frames, areas, links, tendons; SAP2000 cables and solids). Measured: answers 0
  and the object list carries the new name at once.
- set_guid: <Obj>.SetGUID; '' makes the program generate a new GUID (measured in ETABS and SAP2000), read back by
  GetGUID.
- select: <Obj>.SetSelected for links, tendons, cables and solids (select_objects covers points, frames, areas);
  select_edges: AreaObj.SetSelectedEdge (SAP2000; ETABS 24 answers 1).

edit_mesh_objects (G18):
- add_edge_points (SAP2000): AreaObj.SetSelectedEdge then EditArea.PointAdd (a point at the edge midpoint).
- remove_points (SAP2000): the area and the points selected, then EditArea.PointRemove.
- merge_to_user_mesh (ETABS, SAFE): the floors selected, then EditArea.MergeToCreateUserMesh (needs two or more).
- divide_solids (SAP2000): EditSolid.Divide(Name, n1, n2, n3) - the solid is replaced by the pieces.

define_sap_extras (G19, G20; SAP2000):
- reference_line: GenRefLine.SetLine / SetLinePlanPoints / SetLineElevPoints (curve type 0 = straight segments,
  1 circular, 2 highway, 3 parabolic need three points or more); delete_reference_line: GenRefLine.Delete;
  reference_line_to_bridge_layout: GenRefLine.ConvertLineToBLL.
- schedule: Scheduler.Add / SetScheduleParameters (read back by GetScheduleParameters); rename_schedule,
  delete_schedule. The task table itself goes through edit_database_table (tables 'Schedule 1-3').
- joint_spectrum_set: NamedSet.SetJointRespSpec (response spectra of joints from a time-history case).
- external_results: an external-results case (LoadCases.ExternalResults.SetCase / SetNumberSteps), the stations of
  each frame (ExternalAnalysisResults.PresetFrameCases / SetFrameStations) and the forces per step
  (SetFrameForce), read back by GetFrameForce; delete_external_forces: DeleteFrameForces / DeleteAllFrameForces.
Not offered (measured on SAP2000 27.1): the ...WithGUID load overloads write the load but every load reads back the
same GUID text ('CSIMDIForm.SAP2000Form.GUID') and DeleteLoad...WithGUID removes nothing; AutoSeastate.SetNone
answers 1 for every pattern type tried (offshore seastate needs the CSiBridge / offshore licence). Bridge response
named sets need bridge objects (CSiBridge).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, _refresh_view, action, bridge
from csi_bridge import CSIValidationError, api_call, as_list, describe_units
from model_read import _names, _try
from modelling import _start_edit
from objects import MAX, _EditNoUnitsP, _EditP

COLL = {"point": "PointObj", "frame": "FrameObj", "area": "AreaObj", "link": "LinkObj", "tendon": "TendonObj",
        "cable": "CableObj", "solid": "SolidObj", "design_strip": "DesignConcreteSlab.DesignStrip"}
RENAME = {"point": "PointObj.ChangeName", "frame": "FrameObj.ChangeName", "area": "AreaObj.ChangeName",
          "link": "LinkObj.ChangeName", "tendon": "TendonObj.ChangeName", "cable": "CableObj.ChangeName",
          "solid": "SolidObj.ChangeName", "design_strip": "DesignConcreteSlab.DesignStrip.ChangeName"}
SET_GUID = {"point": "PointObj.SetGUID", "frame": "FrameObj.SetGUID", "area": "AreaObj.SetGUID",
            "link": "LinkObj.SetGUID", "tendon": "TendonObj.SetGUID", "cable": "CableObj.SetGUID",
            "solid": "SolidObj.SetGUID", "design_strip": "DesignConcreteSlab.DesignStrip.SetGUID"}
GET_GUID = {"point": "PointObj.GetGUID", "frame": "FrameObj.GetGUID", "area": "AreaObj.GetGUID",
            "link": "LinkObj.GetGUID", "tendon": "TendonObj.GetGUID", "cable": "CableObj.GetGUID",
            "solid": "SolidObj.GetGUID", "design_strip": "DesignConcreteSlab.DesignStrip.GetGUID"}
SELECT = {"link": "LinkObj.SetSelected", "tendon": "TendonObj.SetSelected", "cable": "CableObj.SetSelected",
          "solid": "SolidObj.SetSelected", "area": "AreaObj.SetSelected", "point": "PointObj.SetSelected",
          "frame": "FrameObj.SetSelected"}
# object type -> program letters (tendon GUID is SAP2000 only in the type libraries)
# design strips (ETABS / SAFE, coverage plan phase 5): rename and GUID; a GUID must be in GUID form or '' (a
# text such as 'abc' answers return code 1 - measured on ETABS 24 / SAFE 24)
KINDS = {"point": "ESF", "frame": "ESF", "area": "ESF", "link": "ESF", "tendon": "ESF", "cable": "S", "solid": "S",
         "design_strip": "EF"}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}


def _call(sap: Any, path: str, *args: Any) -> Any:
    func = sap
    for part in path.split("."):
        func = getattr(func, part)
    return api_call(path, func, *args)


class Ident(Params):
    name: str = Field(description="the object")
    new_name: str | None = Field(default=None, max_length=64, description="rename: the new name")
    guid: str | None = Field(default=None, max_length=64, description="set_guid: the GUID; '' = a new one")
    edge: int | None = Field(default=None, ge=1, le=64, description="select_edges: the area edge number")


class IdentityP(_EditNoUnitsP):
    operation: Literal["rename", "set_guid", "select", "select_edges"] = Field(description=(
        "rename | set_guid | select (links, tendons[[S:, cables, solids]] and others by name)[[S: | select_edges "
        "(area edges, e.g. before edit_mesh_objects add_edge_points)]]"))
    object_type: Literal["point", "frame", "area", "link", "tendon", "cable", "solid", "design_strip"] = Field(
        description="point | frame | area | link | tendon[[S: | cable | solid]][[EF: | design_strip (rename, GUID)]]")
    items: list[Ident] = Field(min_length=1, max_length=MAX, description="objects with their new name / GUID / edge")
    deselect: bool = Field(default=False, description="select / select_edges: deselect instead")

    @model_validator(mode="after")
    def _check(self) -> "IdentityP":
        need = {"rename": "new_name", "set_guid": "guid", "select_edges": "edge"}.get(self.operation)
        miss = [i.name for i in self.items if need and getattr(i, need) is None]
        if miss:
            raise ValueError(f"{self.operation} needs {need} for {miss[:10]}")
        if self.object_type == "design_strip" and self.operation not in ("rename", "set_guid"):
            raise ValueError("design strips take rename and set_guid")
        if self.operation == "select_edges" and self.object_type != "area":
            raise ValueError("select_edges applies to areas")
        if self.operation == "rename":
            new = [i.new_name for i in self.items]
            if len(set(new)) != len(new):
                raise ValueError("new names must differ")
        return self


def _strips(sap: Any) -> list[str]:
    g = _try(sap, "DesignConcreteSlab.DesignStrip.GetNameList")
    return [str(x) for x in as_list(g[1])] if g else []


@action("edit_object_identity", "Rename objects, set their GUID (blank = a new one), or select links, tendons[[S:, "
        "cables, solids or area edges]] by name.", "Objects", "edit", IdentityP,
        options={"object_type": {"cable": "S", "solid": "S", "design_strip": "EF"}, "operation": {"select_edges": "S"}})
def edit_object_identity(p: IdentityP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    letter = LETTER.get(bridge.connection(p.software).software, "")
    if letter not in KINDS[p.object_type]:
        raise CSIValidationError(f"{p.object_type} objects are not in {p.software}.")
    coll = COLL[p.object_type]
    have = set(_strips(sap) if p.object_type == "design_strip" else _names(sap, coll))
    miss = sorted({i.name for i in p.items} - have)
    if miss:
        raise CSIValidationError(f"Not in the model ({p.object_type}s): {miss[:20]}.")
    if p.operation == "rename":
        taken = sorted({str(i.new_name) for i in p.items} & (have - {i.name for i in p.items}))
        if taken:
            raise CSIValidationError(f"Names already used by other {p.object_type}s: {taken[:20]}.")
    plan = {"operation": p.operation, "object_type": p.object_type, "objects": len(p.items)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    changes_model = p.operation in ("rename", "set_guid")
    snap, was_locked = (_start_edit(p, sap, "before_identity", f"{p.operation} objects") if changes_model
                        else (None, False))
    done: list[dict[str, Any]] = []
    for i in p.items:
        if p.operation == "rename":
            _call(sap, RENAME[p.object_type], i.name, i.new_name)
            done.append({"name": i.name, "new_name": i.new_name})
        elif p.operation == "set_guid":
            _call(sap, SET_GUID[p.object_type], i.name, i.guid)
            g = _try(sap, GET_GUID[p.object_type], i.name)
            done.append({"name": i.name, "guid": str(g[0]) if g else None})
        elif p.operation == "select":
            _call(sap, SELECT[p.object_type], i.name, not p.deselect, 0)
            done.append({"name": i.name})
        else:
            api_call("AreaObj.SetSelectedEdge", sap.AreaObj.SetSelectedEdge, i.name, i.edge, not p.deselect)
            done.append({"name": i.name, "edge": i.edge})
    out: dict[str, Any] = {**plan, "done": done[:500]}
    if p.operation == "rename":
        now = set(_strips(sap) if p.object_type == "design_strip" else _names(sap, coll))
        bad = [d for d in done if d["new_name"] not in now or d["name"] in now]
        if bad:
            out["not_kept_as_given"] = bad[:50]
    if p.operation == "set_guid":
        bad = [d for d, i in zip(done, p.items) if i.guid and (d["guid"] or "").lower() != i.guid.lower()]
        if bad:
            out["not_kept_as_given"] = bad[:50]
    if changes_model:
        out.update(model_was_unlocked=was_locked, **({"snapshot": snap} if snap else {}))
    _refresh_view(sap)
    return out


# --------------------------------------------------------------------------- mesh objects (G18)

MESH_OPS = {"add_edge_points": "S", "remove_points": "S", "merge_to_user_mesh": "EF", "divide_solids": "S"}


class EdgeRef(Params):
    area: str = Field(description="the area")
    edge: int = Field(ge=1, le=64, description="its edge number (1 = from its first to its second point)")


class MeshEditP(_EditNoUnitsP):
    operation: Literal[tuple(MESH_OPS)] = Field(description=(  # type: ignore[valid-type]
        "[[S:add_edge_points (a point at the middle of area edges) | remove_points (corner points of an area) | "
        "divide_solids (n1 x n2 x n3 pieces)]][[EF:merge_to_user_mesh (two or more floors into one object with "
        "an internal user mesh)]]"))
    edges: list[EdgeRef] | None = Field(default=None, max_length=MAX, description="add_edge_points: the edges")
    area: str | None = Field(default=None, description="remove_points: the area")
    points: list[str] | None = Field(default=None, max_length=64, description="remove_points: its points to remove")
    areas: list[str] | None = Field(default=None, max_length=MAX, description="merge_to_user_mesh: the floors")
    solids: list[str] | None = Field(default=None, max_length=MAX, description="divide_solids: the solids")
    divisions: list[int] = Field(default=[2, 2, 2], min_length=3, max_length=3, description=(
        "divide_solids: [n1 (faces 2-4), n2 (faces 1-3), n3 (faces 5-6)]"))

    @model_validator(mode="after")
    def _check(self) -> "MeshEditP":
        need = {"add_edge_points": ["edges"], "remove_points": ["area", "points"], "merge_to_user_mesh": ["areas"],
                "divide_solids": ["solids"]}[self.operation]
        miss = [f for f in need if not getattr(self, f)]
        if miss:
            raise ValueError(f"{self.operation} needs {', '.join(miss)}")
        if self.operation == "merge_to_user_mesh" and len(set(self.areas or [])) < 2:
            raise ValueError("merge_to_user_mesh needs two or more areas")
        if any(n < 1 or n > 100 for n in self.divisions):
            raise ValueError("divisions are 1 to 100")
        return self


@action("edit_mesh_objects", "Edit object meshing: [[S:add a point at area edge midpoints, remove area corner "
        "points, divide solids]][[EF:merge floors into one object with a user mesh]]. Answers with the result.",
        "Geometry", "edit", MeshEditP, programs="ESF",
        options={"operation": MESH_OPS})
def edit_mesh_objects(p: MeshEditP) -> dict[str, Any]:
    from geometry import _restore, _selection
    sap = bridge.sap_model(p.software)
    areas = set(_names(sap, "AreaObj"))
    ask = ([e.area for e in p.edges or []] + ([p.area] if p.area else []) + list(p.areas or []))
    miss = sorted(set(ask) - areas)
    if miss:
        raise CSIValidationError(f"Not in the model (areas): {miss[:20]}.")
    if p.solids:
        miss = sorted(set(p.solids) - set(_names(sap, "SolidObj")))
        if miss:
            raise CSIValidationError(f"Not in the model (solids): {miss[:20]}.")
    if p.operation == "remove_points":
        corners = set(as_list(api_call("AreaObj.GetPoints", sap.AreaObj.GetPoints, p.area)[1]))
        bad = sorted(set(p.points or []) - {str(c) for c in corners})
        if bad:
            raise CSIValidationError(f"Not points of area {p.area}: {bad}.", hint=f"Its points: {sorted(corners)}")
        if len(corners) - len(set(p.points or [])) < 3:
            raise CSIValidationError("An area keeps at least three points.")
    plan = {"operation": p.operation}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_mesh_edit", p.operation)
    saved = _selection(sap)
    out: dict[str, Any] = dict(plan)
    try:
        if p.operation == "divide_solids":
            made = {}
            for n in p.solids or []:
                o = api_call("EditSolid.Divide", sap.EditSolid.Divide, n, *p.divisions, 0, [])
                made[n] = [str(x) for x in as_list(o[-1])]
            out.update(new_solids={k: v[:200] for k, v in made.items()}, pieces=sum(len(v) for v in made.values()))
        else:
            api_call("SelectObj.ClearSelection", sap.SelectObj.ClearSelection)
            if p.operation == "add_edge_points":
                before = set(_names(sap, "PointObj"))
                for e in p.edges or []:
                    api_call("AreaObj.SetSelectedEdge", sap.AreaObj.SetSelectedEdge, e.area, e.edge, True)
                api_call("EditArea.PointAdd", sap.EditArea.PointAdd)
                out["new_points"] = sorted(set(_names(sap, "PointObj")) - before)[:500]
                out["area_points"] = {a: [str(x) for x in as_list(_try(sap, "AreaObj.GetPoints", a)[1])]
                                      for a in dict.fromkeys(e.area for e in p.edges or [])}
            elif p.operation == "remove_points":
                api_call("AreaObj.SetSelected", sap.AreaObj.SetSelected, p.area, True, 0)
                for q in p.points or []:
                    api_call("PointObj.SetSelected", sap.PointObj.SetSelected, q, True)
                api_call("EditArea.PointRemove", sap.EditArea.PointRemove)
                g = _try(sap, "AreaObj.GetPoints", p.area)
                out["area_points"] = [str(x) for x in as_list(g[1])] if g else None
                if g is None:
                    out["note"] = "the program deleted the area (too few points were left)"
            else:
                before = set(_names(sap, "AreaObj"))
                for a in p.areas or []:
                    api_call("AreaObj.SetSelected", sap.AreaObj.SetSelected, a, True, 0)
                api_call("EditArea.MergeToCreateUserMesh", sap.EditArea.MergeToCreateUserMesh)
                now = set(_names(sap, "AreaObj"))
                out.update(areas_removed=sorted(before - now)[:200], areas_added=sorted(now - before)[:200])
    finally:
        _restore(sap, saved)
    _refresh_view(sap)
    out.update(model_was_unlocked=was_locked, **({"snapshot": snap} if snap else {}))
    return out


# --------------------------------------------------------------------------- SAP2000 specialist (G19, G20)

EXTRA_KINDS = ("reference_line", "delete_reference_line", "reference_line_to_bridge_layout", "schedule",
               "rename_schedule", "delete_schedule", "joint_spectrum_set", "external_results",
               "delete_external_forces")
CURVES = {"straight": 0, "circular": 1, "highway": 2, "parabolic": 3, "bezier": 4, "bspline": 5,
          "bezier_child": 6, "bspline_child": 7}
SPEC_DIR = {"U1": 1, "U2": 2, "U3": 3, "R1": 4, "R2": 5, "R3": 6}


class LinePoint(Params):
    at: list[float] = Field(min_length=2, max_length=2, description="plan: [x, y] | elevation: [station, z]")
    curve: Literal[tuple(CURVES)] = Field(default="straight", description=(  # type: ignore[valid-type]
        "curve at this point: straight | circular | highway | parabolic | bezier | bspline (and *_child)"))
    values: list[float] = Field(default=[0.0, 0.0, 0.0], min_length=3, max_length=3, description=(
        "the curve's values 1-3 (circular / highway: [radius, length, 0]; parabolic: [angle, rate, 0])"))


class FrameForces(Params):
    frame: str = Field(description="the frame")
    stations: list[float] = Field(min_length=1, max_length=200, description="result stations from the I end (L)")
    steps: list[list[list[float]]] = Field(min_length=1, max_length=200, description=(
        "per step: per station [P, V2, V3, T, M2, M3] (F, F L)"))


class SapExtrasP(_EditP):
    kind: Literal[EXTRA_KINDS] = Field(description=(  # type: ignore[valid-type]
        "reference_line | delete_reference_line | reference_line_to_bridge_layout | schedule | rename_schedule | "
        "delete_schedule | joint_spectrum_set | external_results | delete_external_forces"))
    name: str = Field(default="", max_length=80, description=(
        "the reference line, schedule, named set or external-results case ('' with delete_external_forces = all)"))
    new_name: str | None = Field(default=None, max_length=80, description="rename_schedule: the new name")
    plan_points: list[LinePoint] | None = Field(default=None, max_length=500, description="reference_line: plan")
    elevation_points: list[LinePoint] | None = Field(default=None, max_length=500, description=(
        "reference_line: elevation (station, z); omitted = level"))
    discretization: list[float] = Field(default=[1.0, 10.0], min_length=2, max_length=2, description=(
        "reference_line: [max segment length, max angle deg]"))
    coordinate_system: str = Field(default="Global", description="reference_line / joint_spectrum_set")
    first_station: float = Field(default=0.0, description="reference_line_to_bridge_layout: station of the start")
    offset: list[float] = Field(default=[0.0, 0.0, 0.0], min_length=3, max_length=3, description=(
        "reference_line_to_bridge_layout: [dx, dy, dz]"))
    parameters: dict[str, Any] | None = Field(default=None, description=(
        "schedule: the nonlinear parameters as GetScheduleParameters names them (Unloading, GeoNonLin, MaxTotal, "
        "MaxNull, MaxIterCS, MaxIterNR, ItConvTol, UseEvStep, EvLumpTol, LSPerIter, LSTol, LSStepFact, StageSave, "
        "StageMinIns, StageMinTD, TimeDepMat, TFMaxIter, TFTol, TFAccelFact, TFNoStop); omitted ones unchanged"))
    load_case: str | None = Field(default=None, description="joint_spectrum_set: the time-history case")
    joints: list[str] | None = Field(default=None, max_length=MAX, description="joint_spectrum_set: the joints")
    direction: Literal[tuple(SPEC_DIR)] = Field(default="U1", description=(  # type: ignore[valid-type]
        "joint_spectrum_set: U1..R3"))
    spectrum: Literal["frequency", "period"] = Field(default="period", description="joint_spectrum_set: abscissa")
    ordinate: Literal["displacement", "velocity", "pseudo_velocity", "acceleration", "pseudo_acceleration"] = Field(
        default="pseudo_acceleration", description="joint_spectrum_set: ordinate")
    damping: list[float] = Field(default=[0.05], min_length=1, max_length=20, description=(
        "joint_spectrum_set: damping ratios"))
    frequencies: list[float] = Field(default=[], max_length=500, description=(
        "joint_spectrum_set: user frequencies (Hz) added to the default and structural ones"))
    widening: float = Field(default=0.0, ge=0, description="joint_spectrum_set: spectrum widening ratio")
    scale: float = Field(default=1.0, description="joint_spectrum_set: ordinate scale factor")
    first_step: int = Field(default=1, ge=1, description="external_results: first step")
    last_step: int | None = Field(default=None, ge=1, description="external_results: last step (default = steps)")
    forces: list[FrameForces] | None = Field(default=None, max_length=MAX, description=(
        "external_results: frame forces by step and station"))

    @model_validator(mode="after")
    def _check(self) -> "SapExtrasP":
        k = self.kind
        if k != "delete_external_forces" and not self.name:
            raise ValueError(f"{k} needs name")
        if k == "reference_line" and (not self.plan_points or len(self.plan_points) < 2):
            raise ValueError("reference_line needs two or more plan_points")
        if k == "rename_schedule" and not self.new_name:
            raise ValueError("rename_schedule needs new_name")
        if k == "joint_spectrum_set" and (not self.load_case or not self.joints):
            raise ValueError("joint_spectrum_set needs load_case and joints")
        if k == "external_results":
            for f in self.forces or []:
                for s in f.steps:
                    if len(s) != len(f.stations) or any(len(v) != 6 for v in s):
                        raise ValueError(f"{f.frame}: each step gives [P, V2, V3, T, M2, M3] for every station")
        return self


ORD = {"displacement": 0, "velocity": 1, "pseudo_velocity": 2, "acceleration": 3, "pseudo_acceleration": 4}
PARAMS = ("Unloading", "GeoNonLin", "MaxTotal", "MaxNull", "MaxIterCS", "MaxIterNR", "ItConvTol", "UseEvStep",
          "EvLumpTol", "LSPerIter", "LSTol", "LSStepFact", "StageSave", "StageMinIns", "StageMinTD", "TimeDepMat",
          "TFMaxIter", "TFTol", "TFAccelFact", "TFNoStop")


@action("define_sap_extras", "SAP2000 specialist definitions: general reference lines (to a bridge layout line), "
        "construction schedules, joint response-spectrum named sets, external analysis results for frame design.",
        "Definitions", "edit", SapExtrasP, programs="S")
def define_sap_extras(p: SapExtrasP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    plan = {"kind": p.kind, "name": p.name, "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_sap_extras", p.kind)
        out = {**plan, **_sap_extras(sap, p)}
    _refresh_view(sap)
    out.update(model_was_unlocked=was_locked, **({"snapshot": snap} if snap else {}))
    return out


def _schedules(sap: Any) -> list[str]:
    """Scheduler.GetNameList answers return code 1 when there is no schedule (measured, SAP2000 27.1)."""
    g = _try(sap, "Scheduler.GetNameList")
    return [str(x) for x in as_list(g[1])] if g else []


def _ref_lines(sap: Any) -> list[str]:
    g = _try(sap, "GenRefLine.GetNameList")
    return [str(x) for x in as_list(g[1])] if g else []


def _line_pts(pts: list[LinePoint]) -> tuple[Any, ...]:
    return (len(pts), [CURVES[q.curve] for q in pts], [q.values[0] for q in pts], [q.values[1] for q in pts],
            [q.values[2] for q in pts], [q.at[0] for q in pts], [q.at[1] for q in pts])


def _sap_extras(sap: Any, p: SapExtrasP) -> dict[str, Any]:
    k = p.kind
    if k in ("delete_reference_line", "reference_line_to_bridge_layout"):
        if p.name not in _ref_lines(sap):
            raise CSIValidationError(f"Reference line '{p.name}' is not defined.")
    if k == "reference_line":
        gr = sap.GenRefLine
        api_call("GenRefLine.SetLine", gr.SetLine, p.name, *p.discretization, p.coordinate_system, -1, True)
        api_call("GenRefLine.SetLinePlanPoints", gr.SetLinePlanPoints, p.name, *_line_pts(p.plan_points or []))
        elev = p.elevation_points or [LinePoint(at=[0.0, 0.0]), LinePoint(at=[1.0, 0.0])]
        if p.elevation_points:
            api_call("GenRefLine.SetLineElevPoints", gr.SetLineElevPoints, p.name, *_line_pts(elev))
        g = _try(sap, "GenRefLine.GetLinePlanPoints", p.name, 0, [], [], [], [], [], [], p.coordinate_system)
        e = _try(sap, "GenRefLine.GetLineElevPoints", p.name, 0, [], [], [], [], [], [], p.coordinate_system)
        return {"plan_read_back": [[float(x), float(y)] for x, y in zip(as_list(g[5]), as_list(g[6]))] if g else None,
                "elevation_read_back": ([[float(s), float(z)] for s, z in zip(as_list(e[5]), as_list(e[6]))]
                                        if e else None)}
    if k == "delete_reference_line":
        api_call("GenRefLine.Delete", sap.GenRefLine.Delete, p.name)
        return {"reference_lines": _ref_lines(sap)[:200]}
    if k == "reference_line_to_bridge_layout":
        api_call("GenRefLine.ConvertLineToBLL", sap.GenRefLine.ConvertLineToBLL, p.name, p.first_station,
                 p.coordinate_system, *p.offset)
        return {"converted": p.name}
    if k == "schedule":
        sc = sap.Scheduler
        if p.name not in _schedules(sap):
            api_call("Scheduler.Add", sc.Add, p.name)
        if p.parameters:
            bad = sorted(set(p.parameters) - set(PARAMS))
            if bad:
                raise CSIValidationError(f"Unknown schedule parameters: {bad}.", hint=f"Known: {list(PARAMS)}")
            cur = list(api_call("Scheduler.GetScheduleParameters", sc.GetScheduleParameters, p.name))[:len(PARAMS)]
            new = [type(c)(p.parameters[n]) if n in p.parameters else c for n, c in zip(PARAMS, cur)]
            api_call("Scheduler.SetScheduleParameters", sc.SetScheduleParameters, p.name, *new)
        g = api_call("Scheduler.GetScheduleParameters", sc.GetScheduleParameters, p.name)
        out = {"parameters_read_back": dict(zip(PARAMS, list(g)[:len(PARAMS)]))}
        if p.parameters:
            off = {n: out["parameters_read_back"][n] for n in p.parameters
                   if str(out["parameters_read_back"][n]) != str(type(out["parameters_read_back"][n])(p.parameters[n]))}
            if off:
                out["not_kept_as_given"] = off
        return out
    if k in ("rename_schedule", "delete_schedule"):
        if p.name not in _schedules(sap):
            raise CSIValidationError(f"Schedule '{p.name}' is not defined.")
        if k == "rename_schedule":
            api_call("Scheduler.ChangeName", sap.Scheduler.ChangeName, p.name, p.new_name)
        else:
            api_call("Scheduler.Delete", sap.Scheduler.Delete, p.name)
        return {"schedules": _schedules(sap)[:200]}
    if k == "joint_spectrum_set":
        if p.load_case not in bridge.name_list(sap, "LoadCases"):
            raise CSIValidationError(f"Load case '{p.load_case}' is not defined.")
        miss = sorted(set(p.joints or []) - set(_names(sap, "PointObj")))
        if miss:
            raise CSIValidationError(f"Not in the model (points): {miss[:20]}.")
        api_call("NamedSet.SetJointRespSpec", sap.NamedSet.SetJointRespSpec, p.name, p.load_case, len(p.joints or []),
                 list(p.joints or []), p.coordinate_system, SPEC_DIR[p.direction],
                 0 if p.spectrum == "frequency" else 1, ORD[p.ordinate], True, True, len(p.frequencies),
                 list(p.frequencies), len(p.damping), list(p.damping), 0, p.widening, 0, p.scale)
        g = api_call("NamedSet.GetJointRespSpec", sap.NamedSet.GetJointRespSpec, p.name)
        return {"read_back": {"load_case": str(g[0]), "joints": [str(x) for x in as_list(g[2])][:200],
                              "direction": int(g[4]), "damping": [float(x) for x in as_list(g[12])],
                              "scale": float(g[16])}}
    if k == "external_results":
        return _external(sap, p)
    if p.name:                                           # delete_external_forces of one frame
        if p.name not in set(_names(sap, "FrameObj")):
            raise CSIValidationError(f"Frame '{p.name}' is not in the model.")
        api_call("ExternalAnalysisResults.DeleteFrameForces", sap.ExternalAnalysisResults.DeleteFrameForces, p.name)
        return {"deleted_for": p.name}
    api_call("ExternalAnalysisResults.DeleteAllFrameForces", sap.ExternalAnalysisResults.DeleteAllFrameForces)
    return {"deleted_for": "all frames"}


def _external(sap: Any, p: SapExtrasP) -> dict[str, Any]:
    nsteps = max([len(f.steps) for f in p.forces or []] or [1])
    last = p.last_step or (p.first_step + nsteps - 1)
    frames = set(_names(sap, "FrameObj"))
    miss = sorted({f.frame for f in p.forces or []} - frames)
    if miss:
        raise CSIValidationError(f"Not in the model (frames): {miss[:20]}.")
    if p.name not in bridge.name_list(sap, "LoadCases"):
        api_call("LoadCases.ExternalResults.SetCase", sap.LoadCases.ExternalResults.SetCase, p.name)
    api_call("LoadCases.ExternalResults.SetNumberSteps", sap.LoadCases.ExternalResults.SetNumberSteps, p.name,
             p.first_step, last)
    ext = sap.ExternalAnalysisResults
    read: dict[str, Any] = {}
    off: list[str] = []
    for f in p.forces or []:
        api_call("ExternalAnalysisResults.PresetFrameCases", ext.PresetFrameCases, f.frame, 1, [p.name])
        api_call("ExternalAnalysisResults.SetFrameStations", ext.SetFrameStations, f.frame, list(f.stations))
        for i, step in enumerate(f.steps):
            cols = [[float(st[j]) for st in step] for j in range(6)]
            api_call("ExternalAnalysisResults.SetFrameForce", ext.SetFrameForce, f.frame, p.name,
                     p.first_step + i, *cols)
            g = _try(sap, "ExternalAnalysisResults.GetFrameForce", f.frame, p.name, p.first_step + i, 0, [], [], [],
                     [], [], [])
            got = [[float(x) for x in as_list(g[j + 1])] for j in range(6)] if g else None
            if got != cols:
                off.append(f"{f.frame} step {p.first_step + i}")
            if i == 0:
                read[f.frame] = {"stations": len(f.stations), "first_step_read_back": got}
    out: dict[str, Any] = {"case": p.name, "steps": [p.first_step, last], "frames": read}
    if off:
        out["not_kept_as_given"] = off[:50]
    return out
