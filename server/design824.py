"""Roadmap 8.24 (Dec 2026): design operations the design interfaces have beyond code / combinations / run / read.

One action, design_operations, one operation per call (all from the designer - D1):
- reset_overwrites: every design overwrite of the kind back to the program's default (Design*.ResetOverwrites).
- set_design_section: members designed with a named section (Design*.SetDesignSection, last_analysis = the analysis
  section) - the section is the designer's choice, never Claude's.
- set_auto_select_null: members with an auto-select section stop being auto-selected (Design*.SetAutoSelectNull).
- target_displacements / target_periods: steel and composite design's drift / period targets (SetTargetDispl /
  SetTargetPeriod), read back with GetTargetDispl / GetTargetPeriod.
Letters: the libraries that have the call (type libraries of 26 Nov); live_824 confirms.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, _take_snapshot, action, bridge
from csi_bridge import CSIReadBackError, CSIValidationError, Software, UnitPreset, api_call, as_list, describe_units
from design import COLL, KIND_OPTIONS, _design, _has_method
from model_read import _names, _r, _try

OPS = ("reset_overwrites", "set_design_section", "set_auto_select_null", "target_displacements", "target_periods",
       "delete_results", "rename_request", "request_combinations", "request_auto_combination", "request_groups",
       "rename_strip", "delete_strip")
# coverage plan phase 2 (G13): design results, concrete shell design requests, design strips
REQUEST_OPS = {"rename_request": "ChangeName", "request_combinations": "SetCombo",
               "request_auto_combination": "SetAutoCombo", "request_groups": "SetGroup"}
STRIP_OPS = {"rename_strip": "ChangeName", "delete_strip": "Delete"}
OP_METHOD = {"reset_overwrites": "ResetOverwrites", "set_design_section": "SetDesignSection",
             "set_auto_select_null": "SetAutoSelectNull", "target_displacements": "SetTargetDispl",
             "target_periods": "SetTargetPeriod", "delete_results": "DeleteResults"}
ITEM_OBJECT, ITEM_GROUP = 0, 1


class TargetDispl(Params):
    load_case: str = Field(description="the load case the target applies to")
    point: str = Field(description="the point whose displacement is targeted")
    displacement: float = Field(gt=0, description="target displacement (length)")


class TargetPeriod(Params):
    mode: int = Field(ge=1, description="mode number")
    period: float = Field(gt=0, description="target period (time)")


class DesignOpP(Params):
    software: Software = SOFTWARE
    kind: Literal[tuple(COLL)] = Field(description="design kind (as get_design_settings)")  # type: ignore[valid-type]
    operation: Literal[OPS] = Field(description=(  # type: ignore[valid-type]
        "reset_overwrites | set_design_section (members + section) | set_auto_select_null (members) | "
        "target_displacements (items) | target_periods (modal_case + items) | delete_results | concrete_shell: "
        "rename_request / request_combinations / request_auto_combination (load cases) / request_groups "
        "(request + new_name / items)[[EF: | concrete_slab: rename_strip / delete_strip (strip + new_name)]]"))
    request: str | None = Field(default=None, description="concrete_shell: the design request")
    strip: str | None = Field(default=None, description="[[EF:concrete_slab: the design strip]]")
    new_name: str | None = Field(default=None, description="rename_request / rename_strip: the new name")
    items: list[str] | None = Field(default=None, max_length=2000, description=(
        "request_combinations: combinations | request_auto_combination: load cases | request_groups: groups"))
    names: list[str] | None = Field(default=None, max_length=5000, description="set_design_section / "
                                                                               "set_auto_select_null: frames")
    group: str | None = Field(default=None, description="or a group's frames")
    section: str | None = Field(default=None, description=(
        "set_design_section: an existing frame section, named by the designer"))
    last_analysis: bool = Field(default=False, description=(
        "set_design_section: true = go back to the section of the last analysis (section is then not needed)"))
    target_displacements: list[TargetDispl] | None = Field(default=None, max_length=500, description=(
        "target_displacements: the drift targets (replace the kind's list)"))
    modal_case: str | None = Field(default=None, description="target_periods: the modal case")
    target_periods: list[TargetPeriod] | None = Field(default=None, max_length=500, description=(
        "target_periods: the period targets (replace the kind's list)"))
    active: bool = Field(default=True, description=(
        "target_displacements / target_periods: the targets are active (one flag for the list, as the API has)"))
    units: UnitPreset = UNITS
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _check(self) -> "DesignOpP":
        o = self.operation
        if o in ("set_design_section", "set_auto_select_null") and not (self.names or self.group):
            raise ValueError(f"{o} needs names or group")
        if o == "set_design_section" and not self.section and not self.last_analysis:
            raise ValueError("set_design_section needs section (from the designer) or last_analysis: true")
        if o == "target_displacements" and not self.target_displacements:
            raise ValueError("target_displacements needs the items")
        if o == "target_periods" and (not self.target_periods or not self.modal_case):
            raise ValueError("target_periods needs modal_case and the items")
        if o in REQUEST_OPS:
            if self.kind != "concrete_shell" or not self.request:
                raise ValueError(f"{o} is for kind concrete_shell with request")
            if o == "rename_request" and not self.new_name:
                raise ValueError("rename_request needs new_name")
            if o != "rename_request" and not self.items:
                raise ValueError(f"{o} needs items")
        if o in STRIP_OPS:
            if self.kind != "concrete_slab" or not self.strip:
                raise ValueError(f"{o} is for kind concrete_slab with strip")
            if o == "rename_strip" and not self.new_name:
                raise ValueError("rename_strip needs new_name")
        return self


def read_targets(sap: Any, kind: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    coll = COLL[kind]
    d = _try(sap, f"{coll}.GetTargetDispl")
    if d:
        out["target_displacements"] = {"active": bool(d[4]), "items": [
            {"load_case": str(a), "point": str(b), "displacement": _r(c)}
            for a, b, c in zip(as_list(d[1]), as_list(d[2]), as_list(d[3]))]}
    t = _try(sap, f"{coll}.GetTargetPeriod")
    if t:
        out["target_periods"] = {"modal_case": str(t[1]), "active": bool(t[4]), "items": [
            {"mode": int(a), "period": _r(b)} for a, b in zip(as_list(t[2]), as_list(t[3]))]}
    return out


@action("design_operations", "Design operations from the designer, one per call: reset a kind's design overwrites; "
        "design members with a named section (or the last analysis section); stop auto-selection for members; "
        "steel / composite drift and period targets; delete a kind's design results; concrete shell design requests "
        "(rename, combinations, groups)[[EF:; rename / delete design strips]]. Answers with what reads back.", "Design", "edit", DesignOpP,
        options={"kind": KIND_OPTIONS})
def design_operations(p: DesignOpP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    obj = _design(sap, p.kind)
    if p.operation in REQUEST_OPS or p.operation in STRIP_OPS:
        return _named_design_item(p, sap, obj)
    meth = OP_METHOD[p.operation]
    if p.operation == "reset_overwrites" and p.software == "SAP2000":
        # SAP2000 27.1 answers ResetOverwrites with a blocking message box ("Reset design defaults ...? Any current
        # design results will be deleted.") that someone must close (live_823, 7 Dec)
        raise CSIValidationError("SAP2000 opens a confirmation box for ResetOverwrites that blocks the API call.",
                                 hint="In SAP2000: Design > Steel Frame Design > Reset All Overwrites (or the "
                                      "kind's menu); or set the overwrites you want with set_design_settings.")
    if not _has_method(obj, meth):
        raise CSIValidationError(f"{p.operation} is not available for {p.kind.replace('_', ' ')} design in "
                                 f"{p.software}: {COLL[p.kind]} has no {meth}.",
                                 hint="get_design_settings shows what this design kind holds.")
    with bridge.units_scope(sap, p.units):
        plan: dict[str, Any] = {"kind": p.kind, "operation": p.operation, "units": describe_units(p.units)}
        targets: list[tuple[str, int]] = []
        if p.operation in ("set_design_section", "set_auto_select_null"):
            if p.group:
                if p.group not in bridge.name_list(sap, "GroupDef"):
                    raise CSIValidationError(f"Group '{p.group}' is not defined.")
                targets.append((p.group, ITEM_GROUP))
            if p.names:
                miss = sorted(set(p.names) - set(_names(sap, "FrameObj")))
                if miss:
                    raise CSIValidationError(f"Not frames in the model: {miss[:20]}.")
                targets += [(n, ITEM_OBJECT) for n in p.names]
            plan["members"] = {"names": (p.names or [])[:50], "group": p.group}
        if p.operation == "set_design_section" and p.section:
            if p.section not in bridge.name_list(sap, "PropFrame"):
                raise CSIValidationError(f"Frame section '{p.section}' is not defined.")
            plan["section"] = p.section
        if p.operation == "target_displacements":
            cases = set(bridge.name_list(sap, "LoadCases"))
            pts = set(_names(sap, "PointObj"))
            bad = [t.load_case for t in p.target_displacements or [] if t.load_case not in cases] + [
                t.point for t in p.target_displacements or [] if t.point not in pts]
            if bad:
                raise CSIValidationError(f"Unknown load cases / points: {sorted(set(bad))[:20]}.")
            plan["target_displacements"] = [t.model_dump() for t in p.target_displacements or []]
        if p.operation == "target_periods":
            if p.modal_case not in bridge.name_list(sap, "LoadCases"):
                raise CSIValidationError(f"Load case '{p.modal_case}' is not defined.")
            plan["target_periods"] = {"modal_case": p.modal_case,
                                      "items": [t.model_dump() for t in p.target_periods or []]}
        if p.operation.startswith("target_"):
            plan["before"] = read_targets(sap, p.kind)
        if p.dry_run:
            return _dry(plan, model_locked=bridge.is_locked(sap))
        # like set_design_settings: design settings change without unlocking the model (no analysis results lost)
        snap = _take_snapshot(p.software, sap, "before_design_operation") if p.snapshot else None
        f = getattr(obj, meth)
        label = f"{COLL[p.kind]}.{meth}"
        if p.operation in ("reset_overwrites", "delete_results"):
            api_call(label, f)
        elif p.operation == "set_design_section":
            for n, it in targets:
                api_call(label, f, n, p.section or "", p.last_analysis, it)
        elif p.operation == "set_auto_select_null":
            for n, it in targets:
                api_call(label, f, n, it)
        elif p.operation == "target_displacements":
            items = p.target_displacements or []
            api_call(label, f, len(items), [t.load_case for t in items], [t.point for t in items],
                     [t.displacement for t in items], p.active)
        else:
            items = p.target_periods or []
            api_call(label, f, len(items), p.modal_case, [t.mode for t in items], [t.period for t in items],
                     p.active)
        out: dict[str, Any] = {**plan, **({"snapshot": snap} if snap else {})}
        if p.operation.startswith("target_"):
            out["after"] = read_targets(sap, p.kind)
            got = out["after"].get(p.operation)
            if got is None and p.operation == "target_periods" and p.software == "SAP2000":
                # SAP2000 27.1: SetTargetPeriod returns 0 but GetTargetPeriod returns non-zero, before and after
                # (live_823, 7 Dec) - the value is set, it cannot be read back through the API
                out["read_back_note"] = ("SAP2000 27.1 does not return target periods through the API "
                                         "(GetTargetPeriod fails); check them in Design > Steel Frame Design > "
                                         "Lateral Displacement / Time Period Targets.")
            elif got is None:
                raise CSIReadBackError(f"{p.operation} could not be read back.")
            expected_items = p.target_displacements if p.operation == "target_displacements" else p.target_periods
            if got is not None and len(got["items"]) != len(expected_items or []):
                out["not_kept_as_given"] = {p.operation: got}
        elif p.operation == "set_design_section" and p.names and _has_method(obj, "GetDesignSection"):
            back = {n: (str(g[0]) if (g := _try(sap, f"{COLL[p.kind]}.GetDesignSection", n)) else None)
                    for n in p.names[:200]}
            out["design_sections"] = back
            if p.section and any(v != p.section for v in back.values()):
                out["not_kept_as_given"] = {k: v for k, v in back.items() if v != p.section}
    return out


STRIP_LABEL = {"ChangeName": "DesignConcreteSlab.DesignStrip.ChangeName",
               "Delete": "DesignConcreteSlab.DesignStrip.Delete"}


def _named_design_item(p: DesignOpP, sap: Any, obj: Any) -> dict[str, Any]:
    """Concrete shell design requests (DesignConcreteShell.DesignRequest) and design strips
    (DesignConcreteSlab.DesignStrip): rename, set the lists, delete; read back by name lists."""
    from design import shell_requests
    if p.operation in REQUEST_OPS:
        sub, name, meth = obj.DesignRequest, p.request, REQUEST_OPS[p.operation]
        names = [r["name"] for r in shell_requests(sap)]
        label = f"DesignConcreteShell.DesignRequest.{meth}"
    else:
        sub = getattr(obj, "DesignStrip", None)
        if sub is None:
            raise CSIValidationError(f"{p.software} has no design strips (DesignConcreteSlab.DesignStrip).")
        name, meth = p.strip, STRIP_OPS[p.operation]
        g = _try(sap, "DesignConcreteSlab.DesignStrip.GetNameList")
        names = [str(x) for x in as_list(g[1])] if g else []
        label = STRIP_LABEL.get(meth, f"DesignConcreteSlab.DesignStrip.{meth}")
    if name not in names:
        raise CSIValidationError(f"'{name}' is not defined.", hint=f"Defined: {names[:40]}")
    if p.new_name and p.new_name in names:
        raise CSIValidationError(f"'{p.new_name}' already exists.")
    if p.operation == "request_combinations":
        bad = sorted(set(p.items or []) - set(bridge.try_name_list(sap, ["RespCombo"])[0] or []))
    elif p.operation == "request_auto_combination":
        bad = sorted(set(p.items or []) - set(bridge.name_list(sap, "LoadCases")))
    elif p.operation == "request_groups":
        bad = sorted(set(p.items or []) - set(bridge.name_list(sap, "GroupDef")))
    else:
        bad = []
    if bad:
        raise CSIValidationError(f"Not defined: {bad[:20]}.")
    plan = {"kind": p.kind, "operation": p.operation, "name": name, "new_name": p.new_name, "items": p.items}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap = _take_snapshot(p.software, sap, "before_design_operation") if p.snapshot else None
    f = getattr(sub, meth)
    if p.operation in ("rename_request", "rename_strip"):
        api_call(label, f, name, p.new_name)
    elif p.operation == "delete_strip":
        api_call(label, f, name)
    else:
        api_call(label, f, name, list(p.items or []))
    out: dict[str, Any] = {**plan, **({"snapshot": snap} if snap else {})}
    if p.operation in REQUEST_OPS:
        out["design_requests"] = shell_requests(sap)
    else:
        g = _try(sap, "DesignConcreteSlab.DesignStrip.GetNameList")
        out["strips"] = [str(x) for x in as_list(g[1])] if g else None
    return out
