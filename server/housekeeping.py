r"""Coverage plan phase 1 (0.36.0): model housekeeping and engineering quick wins.

- manage_definitions: rename / delete named definitions (materials, sections, springs, links, tendons, load
  patterns, cases, combinations, groups, functions, constraints, diaphragms, pier / spandrel labels, grid / coordinate
  systems, mass sources, joint patterns, named property sets), clear a group, set the default mass source, convert a
  function to user. Delete checks the references first (members using a section, sections using a material, cases
  using a pattern, combinations using a case / combination) and refuses a definition in use.
- get_project_info / set_project_info: project information items, the user comment (SAP2000), merge tolerance and
  present coordinate system (SAP2000).
- set_imperfections: Analyze.ModifyUndeformedGeometry (scaled displacements of a case) and
  ModifyUndeformedGeometryModeShape (a mode / buckling shape scaled to a maximum displacement) - initial geometric
  imperfections for second-order analysis (AISC 360 Appendix 1, EN 1993-1-1 5.3); reset puts the original geometry
  back. create_analysis_model builds the analysis model (mesh) without running.
- get_design_details: rebar selection preferences (concrete beams / columns, shear wall piers / spandrels), seismic
  framing types, steel design detail tables per member (SAP2000 GetDetailResultsValue / Text), design combination
  auto-generation flags (SAP2000).
- modify_combination: remove items, change / add factors, type and note (SAP2000 also rename).
- add_quick_material (SAP2000): a code-grade material in one call (PropMaterial.AddQuick; grades measured).
- tree_suspended: ETABS / SAFE TreeSuspendUpdateData around bulk edits.
"""
from __future__ import annotations

import contextlib
import math
from typing import Any, Iterator, Literal

from pydantic import Field, model_validator

from actions import ALLOW_UNLOCK, DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, action, bridge
from csi_bridge import (CSIApiError, CSIReadBackError, CSIValidationError, Software, UnitPreset, api_call, as_list,
                        describe_units)
from model_read import _try, read_areas, read_combos, read_frames, read_load_cases, read_materials
from modelling import _start_edit

# --------------------------------------------------------------------------- tree suspend (ETABS / SAFE)


@contextlib.contextmanager
def tree_suspended(sap: Any, software: str) -> Iterator[None]:
    """ETABS / SAFE: suspend the model explorer tree's updates during a bulk edit (TreeSuspendUpdateData), resume
    after - also on error. SAP2000 has no tree to suspend: no-op."""
    if software == "SAP2000" or not hasattr(sap, "TreeSuspendUpdateData"):
        yield
        return
    was = _try(sap, "TreeIsUpdateSuspended")
    already = bool(was and was[0])
    if not already:
        _try(sap, "TreeSuspendUpdateData", True)
    try:
        yield
    finally:
        if not already:
            _try(sap, "TreeResumeUpdateData")


# --------------------------------------------------------------------------- definitions

# kind: (collection path, programs, operations)
KINDS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "material": ("PropMaterial", "ESF", ("rename", "delete")),
    "frame_section": ("PropFrame", "ESF", ("rename", "delete")),
    "area_section": ("PropArea", "ESF", ("rename", "delete")),
    "link_property": ("PropLink", "ESF", ("rename", "delete")),
    "tendon_section": ("PropTendon", "ESF", ("rename", "delete")),
    "cable_section": ("PropCable", "S", ("rename", "delete")),
    "solid_property": ("PropSolid", "S", ("rename", "delete")),
    "rebar_size": ("PropRebar", "S", ("rename", "delete")),
    "point_spring": ("PropPointSpring", "EF", ("rename", "delete")),
    "line_spring": ("PropLineSpring", "EF", ("rename", "delete")),
    "area_spring": ("PropAreaSpring", "EF", ("rename", "delete")),
    "load_pattern": ("LoadPatterns", "ESF", ("rename", "delete")),
    "load_case": ("LoadCases", "ESF", ("rename", "delete")),
    "combination": ("RespCombo", "ESF", ("rename", "delete")),
    "group": ("GroupDef", "ESF", ("rename", "delete", "clear")),
    "function": ("Func", "ESF", ("rename", "delete", "convert_to_user")),
    "generalized_displacement": ("GDispl", "ESF", ("rename", "delete")),
    "constraint": ("ConstraintDef", "ESF", ("rename", "delete")),
    "diaphragm": ("Diaphragm", "EF", ("rename", "delete")),
    "pier_label": ("PierLabel", "E", ("rename", "delete")),
    "spandrel_label": ("SpandrelLabel", "E", ("rename", "delete")),
    "grid_system": ("GridSys", "EF", ("rename", "delete")),
    "coordinate_system": ("CoordSys", "S", ("rename", "delete")),
    "mass_source": ("SourceMass", "S", ("rename", "delete", "set_default")),
    "joint_pattern": ("PatternDef", "S", ("rename", "delete")),
    "frame_modifier_set": ("NamedAssign.ModifierFrame", "S", ("rename", "delete")),
    "area_modifier_set": ("NamedAssign.ModifierArea", "S", ("rename", "delete")),
    "cable_modifier_set": ("NamedAssign.ModifierCable", "S", ("rename", "delete")),
    "frame_release_set": ("NamedAssign.ReleaseFrame", "S", ("rename", "delete")),
    # coverage plan phase 4 (G23): NamedDisplay.ChangeName / Delete (named displays are made in the program; the
    # API has no call to create one)
    "named_display": ("NamedDisplay", "S", ("rename", "delete")),
}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}
# measured / documented: SAP2000 and ETABS rename a combination only in SAP2000; LoadCases.ChangeName everywhere
ONLY = {("combination", "rename"): "S", ("group", "rename"): "S", ("group", "clear"): "S",
        ("constraint", "rename"): "S"}


def _coll(sap: Any, path: str) -> Any:
    obj = sap
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


def _list(sap: Any, path: str) -> list[str]:
    o = api_call(f"{path}.GetNameList", _coll(sap, path).GetNameList)
    return [str(n) for n in as_list(o[1]) if n not in (None, "")]


def _usage(sap: Any, sw: str, kind: str, names: list[str]) -> dict[str, list[str]]:
    """Where each definition is used (the references the delete would break); {} for kinds not checked."""
    want = set(names)
    used: dict[str, list[str]] = {n: [] for n in names}
    if kind == "frame_section":
        for f in read_frames(sap, sw):
            if f["section"] in want:
                used[f["section"]].append(f"frame {f['name']}")
    elif kind == "area_section":
        for a in read_areas(sap, sw):
            if a["property"] in want:
                used[a["property"]].append(f"area {a['name']}")
    elif kind == "material":
        for s in _list(sap, "PropFrame"):
            m = _try(sap, "PropFrame.GetMaterial", s)
            if m and str(m[0]) in want:
                used[str(m[0])].append(f"frame section {s}")
        from model_read import read_area_sections
        for a in read_area_sections(sap, sw, None):
            if a.get("material") in want:
                used[a["material"]].append(f"area section {a['name']}")
    elif kind == "load_pattern":
        for c in read_load_cases(sap, None):
            for ld in c.get("loads") or []:
                if ld.get("type") in ("Load", "LoadPattern", None) and ld.get("name") in want:
                    used[ld["name"]].append(f"load case {c['name']}")
    elif kind in ("load_case", "combination"):
        for c in read_combos(sap, None):
            for it in c["items"]:
                if it["name"] in want and it["kind"] == ("combination" if kind == "combination" else "case"):
                    used[it["name"]].append(f"combination {c['name']}")
    elif kind == "group":
        for g in names:
            o = _try(sap, "GroupDef.GetAssignments", g)
            if o and int(o[0]):
                used[g].append(f"{int(o[0])} objects (deleting a group does not delete them)")
    return {k: v for k, v in used.items() if v}


class DefinitionsP(Params):
    software: Software = SOFTWARE
    kind: Literal[tuple(KINDS)] = Field(description=" | ".join(KINDS))  # type: ignore[valid-type]
    operation: Literal["rename", "delete", "clear", "set_default", "convert_to_user"] = Field(description=(
        "rename (name -> new_name; references follow) | delete (names; refused while in use) | clear (group: "
        "empty it, objects stay) | set_default (mass source) | convert_to_user (function: from a code / file "
        "function to a user table)"))
    name: str | None = Field(default=None, min_length=1, description="rename / clear / set_default / "
                                                                     "convert_to_user: the definition")
    new_name: str | None = Field(default=None, min_length=1, description="rename: the new name")
    names: list[str] | None = Field(default=None, min_length=1, max_length=500, description="delete: definitions")
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _need(self) -> "DefinitionsP":
        if self.operation == "rename" and not (self.name and self.new_name):
            raise ValueError("rename needs name and new_name")
        if self.operation == "delete" and not (self.names or self.name):
            raise ValueError("delete needs names")
        if self.operation in ("clear", "set_default", "convert_to_user") and not self.name:
            raise ValueError(f"{self.operation} needs name")
        return self


@action("manage_definitions", "Rename or delete named definitions (sections, patterns, cases, groups ...). Kinds: materials, frame / area "
        "sections, springs, links, tendons[[S:, cables, solids, rebar sizes]], load patterns, load cases, "
        "combinations, groups, functions, generalized displacements, constraints[[EF:, diaphragms, grid systems]][[E:, "
        "pier / spandrel labels]][[S:, coordinate systems, mass sources, joint patterns, named modifier / release "
        "sets, named displays]]. Delete checks the "
        "references first (members using a section, sections using a material, cases using a pattern, "
        "combinations using a case) and refuses what is in use. Also: [[S:clear a group, set the default mass "
        "source, ]]convert a function to user. Answers with the names before and after.", "Definitions", "edit",
        DefinitionsP, options={"kind": {k: v[1] for k, v in KINDS.items() if v[1] != "ESF"},
                               "operation": {"clear": "S", "set_default": "S"}})
def manage_definitions(p: DefinitionsP) -> dict[str, Any]:
    path, progs, ops = KINDS[p.kind]
    sw = p.software
    if LETTER[sw] not in progs:
        raise CSIValidationError(f"{p.kind} is not a {sw} definition.")
    if p.operation not in ops or LETTER[sw] not in ONLY.get((p.kind, p.operation), "ESF"):
        hint = ("ETABS / SAFE: define_combination with the new name and delete the old one."
                if (p.kind, p.operation) == ("combination", "rename") else "")
        raise CSIValidationError(f"{p.operation} is not available for {p.kind} in {sw}.", hint=hint)
    sap = bridge.sap_model(sw)
    coll = _coll(sap, path)
    before = _list(sap, path)
    targets = (p.names or [p.name]) if p.operation == "delete" else [p.name]
    missing = [n for n in targets if n not in before]
    if missing:
        raise CSIValidationError(f"Not defined ({p.kind}): {missing[:20]}", hint=f"Defined: {before[:40]}")
    plan: dict[str, Any] = {"kind": p.kind, "operation": p.operation, "targets": targets}
    if p.operation == "rename":
        if p.new_name in before:
            raise CSIValidationError(f"{p.kind} '{p.new_name}' already exists.")
        plan["new_name"] = p.new_name
    in_use: dict[str, list[str]] = {}
    if p.operation == "delete":
        in_use = _usage(sap, sw, p.kind, targets)
        if p.kind == "group":
            plan["members"] = in_use
            in_use = {}
        plan["in_use"] = {k: v[:10] + ([f"... {len(v) - 10} more"] if len(v) > 10 else []) for k, v in in_use.items()}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    if in_use:
        raise CSIValidationError(f"In use, not deleted: {plan['in_use']}.",
                                 hint="Reassign or remove what uses them first (the program would otherwise "
                                      "refuse or reassign silently); the free ones can be deleted on their own.")
    snap, was_locked = _start_edit(p, sap, f"before_{p.operation}_{p.kind}", f"{p.operation} {p.kind}")
    errors: list[str] = []
    with tree_suspended(sap, sw):
        for n in targets:
            try:
                if p.operation == "rename":
                    api_call(f"{path}.ChangeName", coll.ChangeName, n, p.new_name)
                elif p.operation == "delete":
                    api_call(f"{path}.Delete", coll.Delete, n)
                elif p.operation == "clear":
                    api_call(f"{path}.Clear", coll.Clear, n)
                elif p.operation == "set_default":
                    api_call(f"{path}.SetDefault", coll.SetDefault, n)
                else:
                    api_call(f"{path}.ConvertToUser", coll.ConvertToUser, n)
            except CSIApiError as exc:
                errors.append(f"{n}: {exc}"[:200])
    after = _list(sap, path)
    out: dict[str, Any] = {**plan, "model_was_unlocked": was_locked, "count_before": len(before),
                           "count_after": len(after)}
    if p.operation == "rename":
        if p.new_name not in after or p.name in after:
            raise CSIReadBackError(f"Rename did not take: '{p.name}' -> '{p.new_name}' ({errors[:3]}).")
        out["renamed"] = {p.name: p.new_name}
    elif p.operation == "delete":
        out["deleted"] = [n for n in targets if n not in after]
        out["not_deleted"] = [n for n in targets if n in after]
    elif p.operation == "clear":
        o = _try(sap, "GroupDef.GetAssignments", p.name)
        out["members_now"] = int(o[0]) if o else None
    elif p.operation == "set_default":
        d = _try(sap, "SourceMass.GetDefault")
        out["default_now"] = str(d[0]) if d else None
    else:
        t = _try(sap, "Func.GetTypeOAPI", p.name)
        out["function_type_now"] = {"func_type": int(t[0]), "add_type": int(t[1])} if t else None
    if errors:
        out["errors"] = errors[:20]
    if snap:
        out["snapshot"] = snap
    return out


# --------------------------------------------------------------------------- project information

def read_project_info(sap: Any, sw: str) -> dict[str, Any]:
    o = _try(sap, "GetProjectInfo")
    info = {str(k): str(v) for k, v in zip(as_list(o[1]), as_list(o[2]))} if o else {}
    out: dict[str, Any] = {"project_info": info}
    if sw == "SAP2000":
        c = _try(sap, "GetUserComment")
        out["user_comment"] = str(c[0]) if c else None
        cs = _try(sap, "GetPresentCoordSystem")
        out["coordinate_system"] = (str(cs) if isinstance(cs, str) else str(cs[0])) if cs else None
    t = _try(sap, "GetMergeTol")
    out["merge_tolerance"] = float(t[0]) if t else None
    return out


class ProjectInfoReadP(Params):
    software: Software = SOFTWARE
    units: UnitPreset = UNITS


@action("get_project_info", "Project information, [[S:user comment, ]]merge tolerance. Items: company, client, "
        "project, engineer, revision ...[[S:; the present coordinate system]].", "Model", "read",
        ProjectInfoReadP)
def get_project_info(p: ProjectInfoReadP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        return {"software": p.software, "units": describe_units(p.units), **read_project_info(sap, p.software)}


class ProjectInfoP(Params):
    software: Software = SOFTWARE
    items: dict[str, str] | None = Field(default=None, description=(
        "project information {item: text}; the programs' items are 'Company Name', 'Client Name', 'Project Name', "
        "'Project Number', 'Model Name', 'Model Description', 'Revision Number', 'Frame Type', 'Engineer', "
        "'Checker', 'Supervisor', 'Issue Code', 'Design Code' (other items are refused by the program - measured)"))
    user_comment: str | None = Field(default=None, description=(
        "[[S:text added to the model's user comments / log (Edit > ... Comments and Log)]]"))
    replace_comment: bool = Field(default=False, description="[[S:user_comment replaces the log instead of adding]]")
    merge_tolerance: float | None = Field(default=None, gt=0, description="auto-merge tolerance (length units)")
    coordinate_system: str | None = Field(default=None, description="[[S:present coordinate system (defined)]]")
    units: UnitPreset = UNITS
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _some(self) -> "ProjectInfoP":
        if not any(v is not None for v in (self.items, self.user_comment, self.merge_tolerance,
                                           self.coordinate_system)):
            raise ValueError("give items, user_comment, merge_tolerance or coordinate_system")
        return self


@action("set_project_info", "Set project information[[S:, user comment]] and merge tolerance. Items: company, "
        "client, project, engineer, checker, revision ...[[S:; add to the user comment log, set the present "
        "coordinate system]] - QA traceability inside the model. Answers with the information read back.", "Model", "edit", ProjectInfoP,
        fields={"user_comment": "S", "replace_comment": "S", "coordinate_system": "S"})
def set_project_info(p: ProjectInfoP) -> dict[str, Any]:
    sw = p.software
    if sw != "SAP2000" and (p.user_comment is not None or p.coordinate_system):
        raise CSIValidationError("user_comment and coordinate_system are SAP2000 settings.")
    sap = bridge.sap_model(sw)
    with bridge.units_scope(sap, p.units):
        before = read_project_info(sap, sw)
        if p.coordinate_system:
            systems = _list(sap, "CoordSys")
            if p.coordinate_system not in systems:
                raise CSIValidationError(f"Coordinate system '{p.coordinate_system}' is not defined.",
                                         hint=f"Defined: {systems}")
        plan = {"items": p.items, "user_comment": p.user_comment, "merge_tolerance": p.merge_tolerance,
                "coordinate_system": p.coordinate_system, "units": describe_units(p.units)}
        plan = {k: v for k, v in plan.items() if v is not None}
        if p.dry_run:
            return _dry(plan, now=before)
        snap, was_locked = _start_edit(p, sap, "before_project_info", "set project information")
        for k, v in (p.items or {}).items():
            api_call("SetProjectInfo", sap.SetProjectInfo, k, v)
        if p.user_comment is not None:
            n_lines = max(1, p.user_comment.count("\n") + 1)
            api_call("SetUserComment", sap.SetUserComment, p.user_comment, n_lines, p.replace_comment)
        if p.merge_tolerance is not None:
            api_call("SetMergeTol", sap.SetMergeTol, p.merge_tolerance)
        if p.coordinate_system:
            api_call("SetPresentCoordSystem", sap.SetPresentCoordSystem, p.coordinate_system)
        after = read_project_info(sap, sw)
    dropped = [k for k, v in (p.items or {}).items() if after["project_info"].get(k) != v]
    out = {**plan, "read_back": after, "model_was_unlocked": was_locked}
    if dropped:
        out["not_kept"] = dropped
        out["note"] = ("The program accepted but did not keep these items (it keeps only its own item names): "
                       + ", ".join(dropped))
    if snap:
        out["snapshot"] = snap
    return out


# --------------------------------------------------------------------------- imperfections / analysis model

DIRS = {"x": 1, "y": 2, "z": 3, "resultant": 4}


class ImperfectionP(Params):
    software: Software = SOFTWARE
    method: Literal["mode_shape", "scaled_case", "reset"] = Field(description=(
        "mode_shape: a mode (modal or buckling case) scaled so its largest displacement in `direction` is "
        "max_displacement | scaled_case: the displacements of a static case x scale_factor | reset: back to the "
        "original geometry"))
    case: str | None = Field(default=None, description="mode_shape: a modal / buckling case; scaled_case: a static "
                                                       "case (both need results: run the analysis first)")
    mode: int = Field(default=1, ge=1, description="mode_shape: the mode number")
    max_displacement: float | None = Field(default=None, gt=0, description=(
        "mode_shape: the largest displacement after scaling (length units), from the user / the code, e.g. "
        "H / 500 (AISC 360 App. 1.2) or the EN 1993-1-1 eq. 5.10 amplitude"))
    direction: Literal["x", "y", "z", "resultant"] = Field(default="x", description="mode_shape: x | y | z | "
                                                                                    "resultant")
    scale_factor: float | None = Field(default=None, description="scaled_case: factor on the displacements")
    stage: int = Field(default=-1, description="scaled_case, staged construction: stage number (-1 = last run)")
    units: UnitPreset = UNITS
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _need(self) -> "ImperfectionP":
        if self.method != "reset" and not self.case:
            raise ValueError(f"{self.method} needs case")
        if self.method == "mode_shape" and self.max_displacement is None:
            raise ValueError("mode_shape needs max_displacement (from the user / the design code)")
        if self.method == "scaled_case" and self.scale_factor is None:
            raise ValueError("scaled_case needs scale_factor")
        return self


def _coords(sap: Any) -> dict[str, tuple[float, float, float]]:
    out = {}
    for n in _list(sap, "PointObj"):
        c = _try(sap, "PointObj.GetCoordCartesian", n)
        if c:
            out[n] = (float(c[0]), float(c[1]), float(c[2]))
    return out


@action("set_imperfections", "Geometric imperfections: shift the geometry by a scaled mode / case. Moves the undeformed "
        "geometry by a mode / buckling shape scaled to a maximum displacement (e.g. H / 500) or by a case's "
        "displacements x a factor; reset puts the original geometry back. Needs the case's results (run the "
        "analysis first; no unlock is needed); the program clears the analysis results with the change. Answers with the largest joint shift.[[E: ETABS 24 does not apply the shift through its API (measured: joints move only "
        "vertically); here only reset - use notional load patterns instead.]]",
        "Analysis", "edit", ImperfectionP, options={"method": {"mode_shape": "SF", "scaled_case": "SF"}})
def set_imperfections(p: ImperfectionP) -> dict[str, Any]:
    if p.software == "ETABS" and p.method != "reset":
        # measured, ETABS 24 (cantilever column, modal and static lateral cases): ModifyUndeformedGeometry and
        # ...ModeShape answer 0 but move the joints only vertically (any mode, any direction) and a vertical load then
        # gives no base moment - the geometry is not shifted as asked
        raise CSIValidationError(
            "ETABS 24 does not apply the imperfection through its API as asked (measured: the joints move only "
            "vertically, whatever mode or direction is given).",
            hint="In ETABS use notional loads (a Notional load pattern, Define > Load Patterns) or Analyze > Modify "
                 "Undeformed Geometry in the program; SAP2000 and SAFE apply it here.")
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        if p.case:
            cases = _list(sap, "LoadCases")
            if p.case not in cases:
                raise CSIValidationError(f"Load case '{p.case}' is not defined.", hint=f"Cases: {cases[:40]}")
            st = _try(sap, "Analyze.GetCaseStatus")
            status = dict(zip(as_list(st[1]), as_list(st[2]))) if st else {}
            if status and int(status.get(p.case, 0)) != 4:
                raise CSIValidationError(f"'{p.case}' has no results (status {status.get(p.case)}).",
                                         hint="Run the analysis first (run_analysis); the shape comes from its "
                                              "results.")
        plan = {"method": p.method, "case": p.case, "units": describe_units(p.units)}
        if p.method == "mode_shape":
            plan.update(mode=p.mode, max_displacement=p.max_displacement, direction=p.direction)
        elif p.method == "scaled_case":
            plan.update(scale_factor=p.scale_factor, stage=p.stage)
        if p.dry_run:
            return _dry(plan, model_locked=bridge.is_locked(sap))
        before = _coords(sap)
        # no unlock here: the shape is read from the results, which unlocking would delete (measured, ETABS: return
        # code 1 after an unlock); the program clears the results itself once the geometry changes
        from actions import _take_snapshot
        snap = _take_snapshot(p.software, sap, "before_imperfections") if p.snapshot else None
        was_locked = bool(bridge.is_locked(sap))
        az = sap.Analyze
        if p.method == "mode_shape":
            api_call("Analyze.ModifyUndeformedGeometryModeShape", az.ModifyUndeformedGeometryModeShape, p.case,
                     p.mode, p.max_displacement, DIRS[p.direction], False)
        elif p.method == "scaled_case":
            # measured, SAFE 24: the joints move opposite to the case's displacements (a slab deflecting 8.4 mm down
            # rose by 10 x 8.4 mm with factor 10): the factor is sent negated so the shape follows the case
            sf = -p.scale_factor if p.software == "SAFE" else p.scale_factor
            api_call("Analyze.ModifyUndeformedGeometry", az.ModifyUndeformedGeometry, p.case, sf, p.stage, False)
        else:
            api_call("Analyze.ModifyUndeformedGeometry", az.ModifyUndeformedGeometry, "", 0.0, -1, True)
        after = _coords(sap)
    moved = sorted(((math.dist(before[n], after[n]), n) for n in before if n in after), reverse=True)
    top = [{"joint": n, "shift": round(d, 6), "from": [round(c, 6) for c in before[n]],
            "to": [round(c, 6) for c in after[n]]} for d, n in moved[:5] if d > 0]
    out = {**plan, "joints_moved": sum(1 for d, _ in moved if d > 1e-12), "largest_shifts": top,
           "results_cleared": was_locked}
    if p.method == "mode_shape" and moved:
        k = DIRS[p.direction] - 1
        comp = max((abs(after[n][k] - before[n][k]) if k < 3 else d) for d, n in moved)
        out["largest_shift_in_direction"] = round(comp, 6)
    if snap:
        out["snapshot"] = snap
    return out


class AnalysisModelP(Params):
    software: Software = SOFTWARE
    reopen: bool = Field(default=True, description=(
        "[[EF:save the model and open it again afterwards (default true): measured, the program skips the next "
        "run_analysis after the analysis model was built through the API until the model is reopened]]"))
    dry_run: bool = DRY_RUN


@action("create_analysis_model", "Build the analysis model (mesh) without running. To check the mesh or read "
        "analysis elements before a long run. Needs a saved model[[EF: (it is saved and reopened afterwards so "
        "that the next run works)]]. Answers with the analysis element counts.", "Analysis", "edit", AnalysisModelP,
        fields={"reopen": "EF"})
def create_analysis_model(p: AnalysisModelP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    path = bridge.model_filename(sap, p.software)
    if not path:
        # measured: SAP2000 waits on a hidden 'save the model' prompt for a never-saved model; ETABS needs the file to
        # reopen
        raise CSIValidationError(f"{p.software} builds the analysis model here only for a saved model.",
                                 hint="Save it first (open_or_save_model action='save').")
    if p.dry_run:
        return _dry({"create_analysis_model": True, "model_file": path,
                     **({"save_and_reopen": True} if p.software != "SAP2000" and p.reopen else {})})
    api_call("Analyze.CreateAnalysisModel", sap.Analyze.CreateAnalysisModel)
    counts = {}
    for coll in ("PointElm", "LineElm", "AreaElm", "LinkElm"):
        try:
            o = getattr(sap, coll).Count()
        except Exception:  # noqa: BLE001 - a program without that element kind
            continue
        n = o if isinstance(o, int) else (o[0] if isinstance(o, (list, tuple)) and o else None)
        if isinstance(n, int):
            counts[coll] = n
    out: dict[str, Any] = {"created": True, "analysis_elements": counts}
    if p.software != "SAP2000" and p.reopen:
        api_call("File.Save", sap.File.Save, path)
        api_call("File.OpenFile", sap.File.OpenFile, path)
        out["saved_and_reopened"] = path
    return out


# --------------------------------------------------------------------------- design details

BEAM_PREFS = [f"{z} {w}" for z in ("non_seismic", "seismic") for w in (
    "smallest_long_bar_top", "largest_long_bar_top", "preferred_long_bar_top", "min_bars_top",
    "smallest_long_bar_bottom", "largest_long_bar_bottom", "preferred_long_bar_bottom", "min_bars_bottom",
    "smallest_stirrup", "largest_stirrup", "stirrup_min_spacing", "stirrup_max_spacing")]
COLUMN_PREFS = [f"{z} {w}" for z in ("non_seismic", "seismic") for w in (
    "smallest_long_bar", "largest_long_bar", "smallest_tie", "largest_tie", "min_spacing", "max_spacing")]
PIER_PREFS = [f"{b} {z} {w}" for b, ws in (
    ("vertical", ("smallest_bar", "largest_bar", "preferred_corner_bar", "preferred_middle_bar", "min_spacing",
                  "max_spacing")),
    ("transverse", ("smallest_bar", "largest_bar", "preferred_bar", "min_spacing", "max_spacing",
                    "preferred_arrangement"))) for z in ("unconfined", "confined") for w in ws]
SPANDREL_PREFS = ["horizontal_top_bottom smallest_bar", "horizontal_top_bottom largest_bar",
                  "horizontal_top_bottom preferred_bar", "horizontal_web bar", "horizontal_web min_spacing",
                  "horizontal_web max_spacing", "vertical_ties stirrup_bar", "vertical_ties min_spacing",
                  "vertical_ties max_spacing", "diagonal smallest_bar", "diagonal largest_bar",
                  "diagonal preferred_bar", "diagonal_ties stirrup_bar", "diagonal_ties min_spacing",
                  "diagonal_ties max_spacing"]
ARRANGEMENT = {"1": "straight", "2": "U and straight", "3": "hoops"}
FRAMING = {0: "program determined", 1: "sway special", 2: "sway intermediate", 3: "sway ordinary",
           4: "non-sway"}
AUTO_COMBO = {"steel": "DesignSteel", "concrete": "DesignConcrete", "aluminum": "DesignAluminum",
              "cold_formed": "DesignColdFormed"}


class DesignDetailsP(Params):
    software: Software = SOFTWARE
    what: Literal["rebar_preferences", "seismic_framing", "steel_detail", "auto_combinations"] = Field(description=(
        "[[EF:rebar_preferences: rebar selection rules (concrete beams / columns; ETABS also shear wall "
        "piers / spandrels) | seismic_framing: concrete frame seismic framing type per member]][[S:steel_detail: steel "
        "design detail table values per member (e.g. PMM details, shear details) | auto_combinations: whether "
        "each design kind auto-generates its code combinations]]"))
    names: list[str] | None = Field(default=None, max_length=500, description="frames (steel_detail / "
                                                                              "seismic_framing); default all")
    group: str | None = Field(default=None, description="steel_detail / seismic_framing: a group instead of names")
    table: int = Field(default=2, ge=1, le=30, description=(
        "[[S:steel_detail: the 'Steel Design <n> - ...' table number of the code (2 = PMM details, 3 = shear "
        "details ... as the program's design tables list them)]]"))
    fields: list[str] | None = Field(default=None, max_length=60, description=(
        "[[S:steel_detail: field names of that table (default all of its fields)]]"))
    units: UnitPreset = UNITS


def _prefs(get: Any, labels: list[str], meth: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for i, lab in enumerate(labels, 1):
        try:
            v = api_call(meth, get, i)
        except CSIApiError:
            continue
        val = str(v[0])
        if lab.endswith("arrangement"):
            val = ARRANGEMENT.get(val, val)
        try:
            out[lab] = float(val) if "spacing" in lab or "min_bars" in lab else val
        except ValueError:
            out[lab] = val
    return out


@action("get_design_details", "Design details beyond the summary. [[EF:Rebar selection preferences (concrete "
        "beams / columns; ETABS also shear wall piers / spandrels) and the seismic framing type per concrete frame.]]"
        "[[S:The steel design detail tables per member (PMM details, shear details ... any numbered table of the "
        "code, value or text fields) and whether design combinations are auto-generated per design kind.]]",
        "Design", "read", DesignDetailsP, options={"what": {"rebar_preferences": "EF", "seismic_framing": "EF",
                                                            "steel_detail": "S", "auto_combinations": "S"}},
        fields={"table": "S", "fields": "S"})
def get_design_details(p: DesignDetailsP) -> dict[str, Any]:
    sw = p.software
    ok = {"rebar_preferences": "EF", "seismic_framing": "EF", "steel_detail": "S", "auto_combinations": "S"}[p.what]
    if LETTER[sw] not in ok:
        raise CSIValidationError(f"{p.what} is not available in {sw}.")
    sap = bridge.sap_model(sw)
    with bridge.units_scope(sap, p.units):
        if p.what == "rebar_preferences":
            dc = sap.DesignConcrete
            out: dict[str, Any] = {"beams": _prefs(dc.GetRebarPrefsBeam, BEAM_PREFS, "DesignConcrete.GetRebarPrefsBeam"),
                                   "columns": _prefs(dc.GetRebarPrefsColumn, COLUMN_PREFS,
                                                     "DesignConcrete.GetRebarPrefsColumn")}
            if sw == "ETABS":
                sw_ = sap.DesignShearWall
                out["piers"] = _prefs(sw_.GetRebarPrefsPier, PIER_PREFS, "DesignShearWall.GetRebarPrefsPier")
                out["spandrels"] = _prefs(sw_.GetRebarPrefsSpandrel, SPANDREL_PREFS,
                                          "DesignShearWall.GetRebarPrefsSpandrel")
            return {"software": sw, "what": p.what, "units": describe_units(p.units),
                    "note": "bar sizes are the program's bar names; spacings in length units", **out}
        if p.what == "auto_combinations":
            out = {}
            for k, coll in AUTO_COMBO.items():
                o = _try(sap, f"{coll}.GetComboAutoGenerate")
                if o is not None:
                    out[k] = bool(o[0])
            return {"software": sw, "what": p.what, "auto_generate": out}
        if p.what == "seismic_framing":
            names = p.names or ([p.group] if p.group else None)
            item = 1 if p.group and not p.names else 0
            rows = []
            for n in names or ["ALL"]:
                o = api_call("DesignConcrete.GetSeismicFramingType", sap.DesignConcrete.GetSeismicFramingType, n,
                             0, [], [], 1 if n == "ALL" and not names else item)
                rows += [{"frame": str(f), "framing_type": FRAMING.get(int(t), str(t))}
                         for f, t in zip(as_list(o[1]), as_list(o[2]))]
            return {"software": sw, "what": p.what, "count": len(rows), "frames": rows[:500]}
        return _steel_detail(sap, p)


def _steel_detail(sap: Any, p: DesignDetailsP) -> dict[str, Any]:
    keys = [t["key"] for t in bridge.available_tables(sap)]
    pre = f"Steel Design {p.table} - "
    key = next((k for k in keys if k.startswith(pre)), None)
    if key is None:
        have = sorted(k for k in keys if k.startswith("Steel Design "))
        raise CSIValidationError(f"No '{pre}...' table: run the steel design first, or pick another table.",
                                 hint=f"Steel design tables now: {have[:20]}")
    from autoload import table_fields
    fl = table_fields(sap, key)
    fields = p.fields or [f["field"] for f in fl if f["field"] not in ("Frame", "DesignSect", "DesignType")]
    units = {f["field"]: f["units"] for f in fl}
    if p.names:
        targets = [(n, 0) for n in p.names]
    elif p.group:
        targets = [(p.group, 1)]
    else:
        targets = [("ALL", 1)]
    rows: dict[str, dict[str, Any]] = {}
    skipped = []
    for fld in fields:
        got = False
        for name, it in targets:
            for meth in ("GetDetailResultsValue", "GetDetailResultsText"):
                o = _try(sap, f"DesignSteel.{meth}", name, it, p.table, fld, 0, [], [])
                if o and int(o[0]):
                    for fr, v in zip(as_list(o[1]), as_list(o[2])):
                        rows.setdefault(str(fr), {})[fld] = (round(float(v), 6) if meth.endswith("Value")
                                                              else str(v))
                    got = True
                    break
        if not got:
            skipped.append(fld)
    source = "DesignSteel.GetDetailResultsValue / Text"
    empty = all(v in (0.0, "", None) for r in rows.values() for v in r.values())
    if empty:
        # measured, SAP2000 27: for some codes (e.g. Chinese 2018) the detail calls answer 0 / '' for every field;
        # the same numbers are in the design table itself
        fl_names, trows, _ = bridge.read_table(sap, p.software, key)
        want = {n for n, it in targets if it == 0}
        rows = {}
        for tr in trows:
            rec = dict(zip(fl_names, tr))
            fr = str(rec.get("Frame", ""))
            if want and fr not in want:
                continue
            out_rec = rows.setdefault(fr, {})
            for fld in fields:
                if fld in rec and fld not in out_rec:
                    v = rec[fld]
                    try:
                        out_rec[fld] = round(float(v), 6)
                    except (TypeError, ValueError):
                        out_rec[fld] = v
        skipped = [f for f in fields if not any(f in r for r in rows.values())]
        source = f"database table '{key}' (the detail calls give no values for this design code)"
    return {"software": p.software, "what": "steel_detail", "table": key, "source": source,
            "units": describe_units(p.units),
            "field_units": {f: units.get(f) for f in fields if f not in skipped and units.get(f)},
            "count": len(rows), "frames": [{"frame": k, **v} for k, v in list(rows.items())[:300]],
            **({"fields_without_values": skipped} if skipped else {})}


# --------------------------------------------------------------------------- combinations

COMBO_CODES = {"linear_add": 0, "envelope": 1, "absolute_add": 2, "srss": 3, "range_add": 4}


class ModifyComboP(Params):
    software: Software = SOFTWARE
    name: str = Field(min_length=1, description="an existing combination")
    factors: dict[str, float] | None = Field(default=None, description=(
        "{case or combination: factor} to set (an item not in the combination is added); from the user"))
    remove: list[str] | None = Field(default=None, max_length=200, description="items to take out")
    type: Literal[tuple(COMBO_CODES)] | None = Field(default=None, description=(  # type: ignore[valid-type]
        "[[S:change the type: " + " | ".join(COMBO_CODES) + "]]"))
    note: str | None = Field(default=None, description="[[S:the combination's note]]")
    new_name: str | None = Field(default=None, min_length=1, description="[[S:rename]]")
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _some(self) -> "ModifyComboP":
        if not any(v is not None for v in (self.factors, self.remove, self.type, self.note, self.new_name)):
            raise ValueError("give at least one change")
        return self


def _combo_state(sap: Any, sw: str, name: str) -> dict[str, Any]:
    c = read_combos(sap, [name])[0]
    if sw == "SAP2000":
        n = _try(sap, "RespCombo.GetNote", name)
        c["note"] = str(n[0]) if n else ""
    return c


@action("modify_combination", "Change a load combination in place. Set or add item factors, remove items[[S:, change its type (linear add, envelope, absolute add, SRSS, range add), its note and its name]]. "
        "Answers with the combination before and after.", "Definitions", "edit", ModifyComboP,
        fields={"type": "S", "note": "S", "new_name": "S"})
def modify_combination(p: ModifyComboP) -> dict[str, Any]:
    sw = p.software
    if sw != "SAP2000" and (p.type or p.note is not None or p.new_name):
        raise CSIValidationError("type, note and new_name are changed in place only in SAP2000.",
                                 hint="ETABS / SAFE: define_combination with replace: true restates the "
                                      "combination (type and items).")
    sap = bridge.sap_model(sw)
    combos = bridge.try_name_list(sap, ["RespCombo"])[0] or []
    if p.name not in combos:
        raise CSIValidationError(f"Combination '{p.name}' is not defined.", hint=f"Combinations: {combos[:40]}")
    if p.new_name and p.new_name in combos:
        raise CSIValidationError(f"Combination '{p.new_name}' already exists.")
    before = _combo_state(sap, sw, p.name)
    have = {it["name"]: it for it in before["items"]}
    cases = set(bridge.try_name_list(sap, ["LoadCases"])[0] or [])
    bad = [n for n in (p.factors or {}) if n not in cases and n not in combos]
    if bad:
        raise CSIValidationError(f"Not a load case or combination: {bad}")
    if p.name in (p.factors or {}):
        raise CSIValidationError("A combination cannot contain itself.")
    gone = [n for n in (p.remove or []) if n not in have]
    if gone:
        raise CSIValidationError(f"Not in '{p.name}': {gone}", hint=f"Items: {list(have)}")
    plan = {"combination": p.name, "factors": p.factors, "remove": p.remove, "type": p.type, "note": p.note,
            "new_name": p.new_name}
    plan = {k: v for k, v in plan.items() if v is not None}
    if p.dry_run:
        return _dry(plan, before=before)
    snap, was_locked = _start_edit(p, sap, "before_modify_combination", "modify a combination")
    rc = sap.RespCombo
    for n in p.remove or []:
        kind = 1 if have[n]["kind"] == "combination" else 0
        api_call("RespCombo.DeleteCase", rc.DeleteCase, p.name, kind, n)
    for n, f in (p.factors or {}).items():
        kind = 0 if n in cases else 1
        api_call("RespCombo.SetCaseList", rc.SetCaseList, p.name, kind, n, f)
    if p.type:
        api_call("RespCombo.SetType", rc.SetType, p.name, COMBO_CODES[p.type])
    if p.note is not None:
        api_call("RespCombo.SetNote", rc.SetNote, p.name, p.note)
    name = p.name
    if p.new_name:
        api_call("RespCombo.ChangeName", rc.ChangeName, p.name, p.new_name)
        name = p.new_name
    after = _combo_state(sap, sw, name)
    got = {it["name"]: it["factor"] for it in after["items"]}
    wrong = [n for n, f in (p.factors or {}).items() if got.get(n) is None or abs(float(got[n]) - f) > 1e-9]
    wrong += [n for n in p.remove or [] if n in got]
    if wrong:
        raise CSIReadBackError(f"Combination items read back differently: {wrong}; now {after['items']}")
    out = {**plan, "before": before, "after": after, "model_was_unlocked": was_locked}
    if snap:
        out["snapshot"] = snap
    return out


# --------------------------------------------------------------------------- quick materials (SAP2000)

# measured on SAP2000 27 (PropMaterial.AddQuick: the name the program gives each code)
QUICK = {
    "steel": ["A36", "A53GrB", "A500GrB42", "A500GrB46", "A572Gr50", "A913Gr50", "A992Fy50", "Q235", "Q355",
              "Fe250", "Fe345", "S235", "S275", "S355", "S450"],
    "concrete": ["3000Psi", "4000Psi", "5000Psi", "6000Psi", "3000PsiLW", "4000PsiLW", "5000PsiLW", "6000PsiLW",
                 "C20", "C30", "C40", "M15", "M20", "M25", "M30"],
    "rebar": ["A615Gr40", "A615Gr60", "A615Gr75", "A706", "HPB235", "HRB335", "HRB400", "Mild250", "HYSD415",
              "HYSD500", "HYSD550"],
    "tendon": ["A416Gr250", "A416Gr270"],
}
MAT_TYPE = {"steel": 1, "concrete": 2, "aluminum": 4, "cold_formed": 5, "rebar": 6, "tendon": 7}
ARG = {"steel": 0, "concrete": 1, "aluminum": 2, "cold_formed": 3, "rebar": 4, "tendon": 5}
DEFAULT_ARGS = [7, 2, 1, 1, 2, 2]


class QuickMaterialP(Params):
    software: Software = SOFTWARE
    type: Literal["steel", "concrete", "rebar", "tendon", "aluminum", "cold_formed"] = Field(
        description="steel | concrete | rebar | tendon | aluminum | cold_formed")
    grade: str | None = Field(default=None, description=(
        "the code grade: steel " + ", ".join(QUICK["steel"]) + "; concrete " + ", ".join(QUICK["concrete"])
        + "; rebar " + ", ".join(QUICK["rebar"]) + "; tendon " + ", ".join(QUICK["tendon"])))
    code: int | None = Field(default=None, ge=1, le=60, description=(
        "the program's grade number instead of grade (aluminum / cold-formed, or grades beyond the list)"))
    name: str | None = Field(default=None, description="material name (default: the program's grade name)")
    units: UnitPreset = UNITS
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _one(self) -> "QuickMaterialP":
        if (self.grade is None) == (self.code is None):
            raise ValueError("give grade or code")
        return self


@action("add_quick_material", "Add a code-grade material in one call. The program's own values (ASTM, GB, IS, EN grades: A992Fy50, S355, C30, M25, A615Gr60, HRB400, A416Gr270 ...). Answers with the material read "
        "back.", "Definitions", "edit", QuickMaterialP, programs="S")
def add_quick_material(p: QuickMaterialP) -> dict[str, Any]:
    if p.software != "SAP2000":
        raise CSIValidationError("add_quick_material is SAP2000 (ETABS / SAFE: define_material source library).")
    code = p.code
    if p.grade is not None:
        grades = QUICK.get(p.type, [])
        low = {g.lower(): i for i, g in enumerate(grades, 1)}
        code = low.get(p.grade.lower())
        if code is None:
            raise CSIValidationError(f"Unknown {p.type} grade '{p.grade}'.", hint=f"Grades: {grades} (or give code)")
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        if p.name and p.name in _list(sap, "PropMaterial"):
            raise CSIValidationError(f"Material '{p.name}' already exists.")
        plan = {"type": p.type, "code": code, "grade": p.grade, "name": p.name}
        if p.dry_run:
            return _dry(plan)
        snap, was_locked = _start_edit(p, sap, "before_quick_material", "add a material")
        args = list(DEFAULT_ARGS)
        args[ARG[p.type]] = int(code)
        o = api_call("PropMaterial.AddQuick", sap.PropMaterial.AddQuick, "", MAT_TYPE[p.type], *args, p.name or "")
        made = str(o[0]) if o and o[0] else ""
        if not made or made not in _list(sap, "PropMaterial"):
            raise CSIApiError("PropMaterial.AddQuick", detail=f"no material made for code {code} ({o})")
        rb = read_materials(sap, [made])[0]
    out = {**plan, "material": made, "read_back": rb, "model_was_unlocked": was_locked}
    if snap:
        out["snapshot"] = snap
    return out
