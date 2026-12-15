r"""modify_load_case (0.36.0): change an existing load case in place, keeping what is not named - unlike
define_load_case, which states the whole case.

- loads: change the scale factor of patterns already in the case, add patterns, remove patterns (static cases);
  response spectrum / linear modal history: change the factor of a direction / load already in the case;
- analysis type: linear static <-> nonlinear static, keeping the loads (StaticLinear / StaticNonlinear.SetCase on
  the same name converts it, then SetLoads); P-Delta (nonlinear static geometric nonlinearity) and initial case;
- design type (dead, live ...: the load type the design uses for the case; LoadCases.SetDesignType, option 1 =
  user, 0 = program default) and the case's name (LoadCases.ChangeName).
Other analysis types are made with define_load_case / define_advanced_load_case / define_staged_construction.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import _dry, action, bridge
from csi_bridge import LOAD_PATTERN_TYPES, CSIReadBackError, CSIValidationError, api_call, as_list
from model_read import _try, read_load_cases
from modelling import _start_edit
from objects import _EditNoUnitsP

DESIGN = {v.lower(): k for k, v in LOAD_PATTERN_TYPES.items()}
STATIC = {"LinearStatic": "StaticLinear", "NonlinearStatic": "StaticNonlinear"}
DYN = {"ResponseSpectrum": "ResponseSpectrum", "LinearHistory": "ModHistLinear"}


class ModifyCaseP(_EditNoUnitsP):
    name: str = Field(min_length=1, description="an existing load case")
    factors: dict[str, float] | None = Field(default=None, description=(
        "scale factors to set: static cases {load pattern: factor} (a pattern not in the case is added); response "
        "spectrum {direction U1 / U2 / U3: factor}; linear modal history {load pattern or direction: factor}; from "
        "the user"))
    remove: list[str] | None = Field(default=None, max_length=200, description="static cases: load patterns to take "
                                                                                "out of the case")
    analysis_type: Literal["linear_static", "nonlinear_static"] | None = Field(default=None, description=(
        "change a static case's analysis type, keeping its loads"))
    geometric_nonlinearity: Literal["none", "p_delta", "p_delta_large_displacements"] | None = Field(
        default=None, description="nonlinear static: none | p_delta[[S: | p_delta_large_displacements]]")
    initial_case: str | None = Field(default=None, description=(
        "nonlinear static: start from the end of this nonlinear case ('' = zero initial conditions)"))
    design_type: Literal[tuple(DESIGN)] | Literal["program_default"] | None = Field(  # type: ignore[valid-type]
        default=None, description="the load type design uses for the case: " + " | ".join(DESIGN)
        + " | program_default")
    new_name: str | None = Field(default=None, min_length=1, description="rename the case")

    @model_validator(mode="after")
    def _some(self) -> "ModifyCaseP":
        if not any(v is not None for v in (self.factors, self.remove, self.analysis_type, self.geometric_nonlinearity,
                                           self.initial_case, self.design_type, self.new_name)):
            raise ValueError("give at least one change")
        return self


@action("modify_load_case", "Change an existing load case in place, keeping what is not named: scale factors of its "
        "load patterns (add / remove patterns) or of its spectrum / history loads, the analysis type linear <-> "
        "nonlinear static with its loads, P-Delta and initial case, the design load type (dead, live ...) and the "
        "name. Answers with the case before and after.", "Definitions", "edit", ModifyCaseP,
        options={"geometric_nonlinearity": {"p_delta_large_displacements": "S"}})
def modify_load_case(p: ModifyCaseP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    cases = bridge.try_name_list(sap, ["LoadCases"])[0] or []
    if p.name not in cases:
        raise CSIValidationError(f"Load case '{p.name}' is not defined.", hint=f"Cases: {cases[:40]}")
    if p.new_name and p.new_name in cases:
        raise CSIValidationError(f"Load case '{p.new_name}' already exists.")
    before = read_load_cases(sap, [p.name])[0]
    kind = before["type"]
    target = {"linear_static": "LinearStatic", "nonlinear_static": "NonlinearStatic"}.get(p.analysis_type or "", kind)
    if (p.analysis_type or p.remove) and kind not in STATIC:
        raise CSIValidationError(f"'{p.name}' is a {kind} case: analysis_type / remove work on static cases.",
                                 hint="define_load_case with replace: true restates other cases.")
    if (p.geometric_nonlinearity or p.initial_case is not None) and target != "NonlinearStatic":
        raise CSIValidationError("geometric_nonlinearity / initial_case need a nonlinear static case "
                                 "(analysis_type nonlinear_static converts a linear one).")
    if p.factors and kind not in STATIC and kind not in DYN:
        raise CSIValidationError(f"factors do not apply to a {kind} case.")
    pats = bridge.try_name_list(sap, ["LoadPatterns"])[0] or []
    loads = [dict(x) for x in before.get("loads") or []]
    if kind in STATIC:
        for n in p.remove or []:
            if not any(x["name"] == n for x in loads):
                raise CSIValidationError(f"'{n}' is not in case '{p.name}'.")
        loads = [x for x in loads if x["name"] not in (p.remove or [])]
        for n, f in (p.factors or {}).items():
            hit = next((x for x in loads if x["name"] == n), None)
            if hit:
                hit["factor"] = f
            elif n in pats:
                loads.append({"type": "Load", "name": n, "factor": f})
            else:
                raise CSIValidationError(f"'{n}' is not a load pattern (nor in the case).", hint=f"Patterns: {pats[:30]}")
    elif p.factors:
        g = _try(sap, f"LoadCases.{DYN[kind]}.GetLoads", p.name)
        if not g:
            raise CSIValidationError(f"Cannot read the loads of '{p.name}'.")
        key = 1 if kind == "ResponseSpectrum" else 2           # direction | load name
        names = [str(x) for x in as_list(g[key])]
        miss = [n for n in p.factors if n not in names]
        if miss:
            raise CSIValidationError(f"{miss} not in case '{p.name}' (it has {names}).")
    if p.initial_case:
        if p.initial_case not in cases:
            raise CSIValidationError(f"Initial case '{p.initial_case}' is not defined.")
    plan = {"case": p.name, "type": kind, "new_type": target if target != kind else None,
            "loads": loads if kind in STATIC else None, "factors": p.factors, "design_type": p.design_type,
            "geometric_nonlinearity": p.geometric_nonlinearity, "initial_case": p.initial_case,
            "new_name": p.new_name}
    plan = {k: v for k, v in plan.items() if v is not None}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap), before=before)
    snap, was_locked = _start_edit(p, sap, "before_case", "change a load case")
    lc = sap.LoadCases
    if kind in STATIC and (p.factors or p.remove or target != kind):
        sub = STATIC[target]
        obj = getattr(lc, sub)
        if target != kind:
            api_call(f"LoadCases.{sub}.SetCase", obj.SetCase, p.name)
        api_call(f"LoadCases.{sub}.SetLoads", obj.SetLoads, p.name, len(loads), [x["type"] for x in loads],
                 [x["name"] for x in loads], [float(x["factor"]) for x in loads])
    elif p.factors:
        obj = getattr(lc, DYN[kind])
        g = api_call(f"LoadCases.{DYN[kind]}.GetLoads", obj.GetLoads, p.name)
        if kind == "ResponseSpectrum":
            n, dirs, funcs, sfs, csys, ang = g[0], *(list(as_list(g[i])) for i in range(1, 6))
            sfs = [p.factors.get(str(d), s) for d, s in zip(dirs, sfs)]
            api_call("LoadCases.ResponseSpectrum.SetLoads", obj.SetLoads, p.name, n, dirs, funcs, sfs, csys, ang)
        else:
            n = g[0]
            arr = [list(as_list(g[i])) for i in range(1, len(g))]
            names, sf_i = arr[1], 3
            arr[sf_i] = [p.factors.get(str(nm), s) for nm, s in zip(names, arr[sf_i])]
            api_call("LoadCases.ModHistLinear.SetLoads", obj.SetLoads, p.name, n, *arr)
    if p.geometric_nonlinearity:
        api_call("LoadCases.StaticNonlinear.SetGeometricNonlinearity", lc.StaticNonlinear.SetGeometricNonlinearity,
                 p.name, {"none": 0, "p_delta": 1, "p_delta_large_displacements": 2}[p.geometric_nonlinearity])
    if p.initial_case is not None:
        api_call("LoadCases.StaticNonlinear.SetInitialCase", lc.StaticNonlinear.SetInitialCase, p.name,
                 p.initial_case)
    if p.design_type:
        if p.design_type == "program_default":
            api_call("LoadCases.SetDesignType", lc.SetDesignType, p.name, 0, 1)
        else:
            api_call("LoadCases.SetDesignType", lc.SetDesignType, p.name, 1, DESIGN[p.design_type])
    name = p.name
    if p.new_name:
        api_call("LoadCases.ChangeName", lc.ChangeName, p.name, p.new_name)
        name = p.new_name
    after = read_load_cases(sap, [name])
    after = after[0] if after else None
    bad = []
    if after is None:
        bad.append("case not found after the change")
    else:
        if after["type"] != target:
            bad.append(f"type {after['type']} (expected {target})")
        if kind in STATIC and (p.factors or p.remove):
            got = {x["name"]: x["factor"] for x in after.get("loads") or []}
            want = {x["name"]: round(float(x["factor"]), 6) for x in loads}
            if {k: round(v, 6) for k, v in got.items()} != want:
                bad.append(f"loads {got} (expected {want})")
        if p.design_type and p.design_type != "program_default" and \
                str(after.get("design_type", "")).lower() not in (p.design_type, ""):
            bad.append(f"design type {after.get('design_type')}")
    if bad:
        raise CSIReadBackError(f"Load case '{name}' read back differently: {bad}")
    return {**plan, "before": before, "read_back": after, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}
