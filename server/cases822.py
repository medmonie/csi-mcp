"""Roadmap 8.22 (Dec 2026): load-case options that define_load_case / define_advanced_load_case leave at the
program's defaults. One action, set_load_case_options, changes them on an existing case of the right type.

API routes (type libraries of 26 Nov; letters = programs whose library has the setter; confirmed by tests/live_822.py):
- ResponseSpectrum.SetEccentricity (E S F): accidental eccentricity ratio of the case.
- ResponseSpectrum.SetDiaphragmEccentricityOverride (S): eccentricity (length) per diaphragm.
- ResponseSpectrum / ModHistLinear SetDampOverrides, SetDampInterpolated (S): damping per mode, or interpolated by
  period / frequency (DampType 5 / 6, read back with GetDampType).
- ResponseSpectrum.SetModalComb_1 (S): the parameters of the modal combination the case already has (GMC f1 / f2,
  periodic + rigid combination, td) - the method itself is define_load_case's.
- ResponseSpectrum.SetSignMethod (E F, from ETABS 24 / SAFE 24; not in SAP2000 27): sign of the results - codes measured
  on ETABS 24.0.0 (15 Dec 2026) against its 'Load Case Definitions - Response Spectrum' table: 0 Unsigned, 1 Dominant
  Mode, 2 Governing Sign Group, 3 User-Specified Mode (with the mode number); 4 is refused.
- ModalEigen.SetParameters (E S F): shift and cut-off frequency, convergence tolerance, automatic shifting.
- StaticNonlinear / StaticNonlinearStaged SetSolControlParameters, SetHingeUnloading, SetTargetForceParameters
  (E S F).
- DirHistNonlinear / ModHistNonlinear SetSolControlParameters (S); ModHistLinear.SetMotionType (S).
- Moving.SetDirectionalFactors (S).
Every value comes from the designer; the program's own defaults stay for anything not given.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import ALLOW_UNLOCK, DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, action, bridge
from csi_bridge import CSIValidationError, LOAD_CASE_TYPES, Software, UnitPreset, api_call, \
    as_list, describe_units, has_v24_method
from model_read import _r, _try
from modelling import _start_edit

HINGE_UNLOADING = {"unload_entire_structure": 1, "apply_local_redistribution": 2, "restart_using_secant": 3}
DAMP_BY = {"period": 5, "frequency": 6}
PERIODIC_RIGID = {"srss": 1, "absolute": 2}     # SetModalComb_1 PeriodicRigidCombType
MOTION = {"transient": 1, "periodic": 2}
SIGN_METHOD = {"unsigned": 0, "dominant_mode": 1, "governing_sign_group": 2, "user_mode": 3}


class DiaphEcc(Params):
    diaphragm: str = Field(description="an existing diaphragm")
    eccentricity: float = Field(description="eccentricity (length) for this diaphragm")


class ModeDamp(Params):
    mode: int = Field(ge=1, description="mode number")
    damping: float = Field(ge=0, lt=1, description="damping ratio (0.05 = 5 %)")


class DampInterpolated(Params):
    by: Literal["period", "frequency"] = Field(description="interpolate by period or by frequency")
    points: list[list[float]] = Field(min_length=1, max_length=200, description=(
        "[[period or frequency, damping ratio], ...] in increasing period / frequency"))

    @model_validator(mode="after")
    def _check(self) -> "DampInterpolated":
        if any(len(x) != 2 or x[0] < 0 or not 0 <= x[1] < 1 for x in self.points):
            raise ValueError("points: [x, damping ratio] pairs, x >= 0, 0 <= damping < 1")
        xs = [x[0] for x in self.points]
        if xs != sorted(xs) or len(set(xs)) != len(xs):
            raise ValueError("points: increasing period / frequency, no repeats")
        return self


class ModalCombParams(Params):
    f1: float = Field(default=1.0, gt=0, description="GMC f1 (frequency, cycles / time) - CQC / GMC: program's 1")
    f2: float = Field(default=0.0, ge=0, description="GMC f2 (frequency) - default 0")
    periodic_rigid: Literal["srss", "absolute"] = Field(default="srss", description=(
        "how periodic and rigid response parts combine: srss (default) | absolute"))
    td: float = Field(default=60.0, gt=0, description="td for the double-sum method (time), default 60")


class EigenParams(Params):
    shift_frequency: float = Field(default=0.0, ge=0, description="eigenvalue shift frequency (cycles / time)")
    cutoff_frequency: float = Field(default=0.0, ge=0, description="cut-off frequency radius (0 = none)")
    tolerance: float = Field(default=1e-9, gt=0, lt=1, description="convergence tolerance")
    automatic_shifting: bool = Field(default=True, description="allow automatic frequency shifting")


class NLSolution(Params):
    max_total_steps: int = Field(ge=1, description="maximum total steps per stage")
    max_null_steps: int = Field(ge=0, description="maximum null (zero) steps")
    max_constant_stiffness_iterations: int = Field(ge=0, description="maximum constant-stiffness iterations per step")
    max_newton_iterations: int = Field(ge=0, description="maximum Newton-Raphson iterations per step")
    convergence_tolerance: float = Field(gt=0, lt=1, description="iteration convergence tolerance (relative)")
    event_stepping: bool = Field(default=True, description="use event-to-event stepping")
    event_tolerance: float = Field(default=0.01, gt=0, lt=1, description="event lumping tolerance (relative)")
    max_line_searches: int = Field(default=20, ge=0, description="maximum line searches per iteration")
    line_search_tolerance: float = Field(default=0.1, gt=0, lt=1, description="line-search acceptance tolerance")
    line_search_step_factor: float = Field(default=1.618, gt=1, description="line-search step factor")


class DHSolution(Params):
    max_substep: float = Field(gt=0, description="maximum substep size (time)")
    min_substep: float = Field(gt=0, description="minimum substep size (time)")
    max_constant_stiffness_iterations: int = Field(ge=0, description="maximum constant-stiffness iterations per step")
    max_newton_iterations: int = Field(ge=0, description="maximum Newton-Raphson iterations per step")
    convergence_tolerance: float = Field(gt=0, lt=1, description="iteration convergence tolerance (relative)")
    event_stepping: bool = Field(default=False, description="use event-to-event stepping")
    event_tolerance: float = Field(default=0.01, gt=0, lt=1, description="event lumping tolerance")
    max_line_searches: int = Field(default=20, ge=0, description="maximum line searches per iteration")
    line_search_tolerance: float = Field(default=0.1, gt=0, lt=1, description="line-search acceptance tolerance")
    line_search_step_factor: float = Field(default=1.618, gt=1, description="line-search step factor")

    @model_validator(mode="after")
    def _check_substep(self) -> "DHSolution":
        if self.min_substep > self.max_substep:
            raise ValueError("min_substep must not exceed max_substep")
        return self


class FNASolution(Params):
    static_period: float = Field(ge=0, description="static period (time; 0 = none)")
    max_substep: float = Field(ge=0, description="maximum substep size (time; 0 = program's)")
    min_substep: float = Field(ge=0, description="minimum substep size (time)")
    force_tolerance: float = Field(gt=0, lt=1, description="relative force convergence tolerance")
    energy_tolerance: float = Field(gt=0, lt=1, description="relative energy convergence tolerance")
    max_iterations: int = Field(ge=1, description="maximum iteration limit")
    min_iterations: int = Field(ge=1, description="minimum iteration limit")
    convergence_factor: float = Field(gt=0, le=1, description="convergence factor")

    @model_validator(mode="after")
    def _check_bounds(self) -> "FNASolution":
        if self.min_iterations > self.max_iterations:
            raise ValueError("min_iterations must not exceed max_iterations")
        if self.max_substep > 0 and self.min_substep > self.max_substep:
            raise ValueError("min_substep must not exceed max_substep")
        return self


class TargetForce(Params):
    tolerance: float = Field(gt=0, lt=1, description="relative convergence tolerance")
    max_iterations: int = Field(ge=1, description="maximum iterations per stage")
    acceleration_factor: float = Field(gt=0, description="acceleration factor")
    continue_if_not_converged: bool = Field(default=False, description="continue analysis if not converged")


class Directional(Params):
    vertical: float = Field(ge=0, description="vertical factor")
    braking: float = Field(ge=0, description="braking factor")
    centrifugal: float = Field(ge=0, description="centrifugal factor")


class StagedSaved(Params):
    option: Literal["end_of_final_stage", "end_of_each_stage", "start_and_end_of_each_stage",
                    "two_or_more_times"] = Field(description="results saved for the staged case")
    min_steps: int = Field(default=1, ge=1, description="two_or_more_times: minimum steps for instantaneous load")
    min_steps_time_dependent: int = Field(default=1, ge=1, description="two_or_more_times: minimum steps for "
                                                                       "time-dependent items")


class PropDamping(Params):
    by: Literal["coefficients", "period", "frequency"] = Field(description=(
        "coefficients (mass a, stiffness b) | period / frequency (two points with damping ratios)"))
    mass_coefficient: float = Field(default=0.0, ge=0, description="coefficients: a")
    stiffness_coefficient: float = Field(default=0.0, ge=0, description="coefficients: b")
    point_1: list[float] | None = Field(default=None, min_length=2, max_length=2, description=(
        "period / frequency: [period or frequency, damping ratio]"))
    point_2: list[float] | None = Field(default=None, min_length=2, max_length=2, description="the second point")


class PSDDamping(Params):
    frequency_units: Literal["hz", "rpm"] = Field(default="hz", description="hz | rpm")
    points: list[list[float]] = Field(min_length=1, max_length=200, description=(
        "[[frequency, mass coefficient, stiffness coefficient], ...] hysteretic damping by frequency"))


STAGED_SAVED = {"end_of_final_stage": 0, "end_of_each_stage": 1, "start_and_end_of_each_stage": 2,
                "two_or_more_times": 3}
PROP_DAMP = {"coefficients": 1, "period": 2, "frequency": 3}
DESIGN_ACTION = {"program_determined": 0, "non_composite": 1, "short_term_composite": 2, "long_term_composite": 3,
                 "staged": 4, "construction": 5, "other": 6}


class CaseOptionsP(Params):
    software: Software = SOFTWARE
    name: str = Field(description="an existing load case")
    units: UnitPreset = UNITS
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT
    eccentricity: float | None = Field(default=None, ge=0, lt=1, description=(
        "response spectrum: accidental eccentricity ratio (e.g. 0.05)"))
    sign_method: Literal["unsigned", "dominant_mode", "governing_sign_group", "user_mode"] | None = Field(
        default=None, description=(
            "[[EF:response spectrum: sign of the results - unsigned | dominant_mode | governing_sign_group | "
            "user_mode (with sign_user_mode); ETABS / SAFE 24 and later]]"))
    sign_user_mode: int | None = Field(default=None, ge=1, description=(
        "[[EF:response spectrum, sign_method user_mode: the mode whose sign the results take]]"))
    diaphragm_eccentricities: list[DiaphEcc] | None = Field(default=None, max_length=500, description=(
        "[[S:response spectrum: eccentricity (length) per diaphragm, overriding the ratio]]"))
    damping_overrides: list[ModeDamp] | None = Field(default=None, max_length=1000, description=(
        "[[S:response spectrum / linear modal history: damping ratio per mode]]"))
    damping_interpolated: DampInterpolated | None = Field(default=None, description=(
        "[[S:response spectrum / linear modal history: damping interpolated by period or frequency]]"))
    modal_combination_parameters: ModalCombParams | None = Field(default=None, description=(
        "[[S:response spectrum: parameters of its modal combination (GMC f1 / f2, periodic + rigid, td)]]"))
    eigen_parameters: EigenParams | None = Field(default=None, description="modal eigen: solver parameters")
    solution_control: NLSolution | None = Field(default=None, description=(
        "nonlinear static / staged construction: solution control"))
    hinge_unloading: Literal["unload_entire_structure", "apply_local_redistribution", "restart_using_secant"] | None \
        = Field(default=None, description="nonlinear static / staged: hinge unloading method")
    target_force: TargetForce | None = Field(default=None, description=(
        "nonlinear static / staged: target-force iteration parameters"))
    direct_solution_control: DHSolution | None = Field(default=None, description=(
        "[[S:nonlinear direct-integration history: solution control]]"))
    fna_solution_control: FNASolution | None = Field(default=None, description=(
        "[[S:nonlinear modal (FNA) history: solution control]]"))
    motion_type: Literal["transient", "periodic"] | None = Field(default=None, description=(
        "[[S:linear modal history: transient | periodic]]"))
    directional_factors: Directional | None = Field(default=None, description=(
        "[[S:moving load: vertical, braking, centrifugal factors]]"))
    mass_source: str | None = Field(default=None, description=(
        "nonlinear static / staged construction[[S: / nonlinear direct history]]: the mass source ('' = from the "
        "previous case or the default)"))
    staged_results_saved: StagedSaved | None = Field(default=None, description=(
        "staged construction: which results are saved"))
    proportional_damping: PropDamping | None = Field(default=None, description=(
        "[[S:linear modal history: mass and stiffness proportional damping]]"))
    psd_damping: PSDDamping | None = Field(default=None, description=(
        "[[S:power spectral density: hysteretic damping interpolated by frequency]]"))
    design_action: Literal[tuple(DESIGN_ACTION)] | None = Field(default=None, description=(  # type: ignore[valid-type]
        "[[S:any case: the design action of the case - " + " | ".join(DESIGN_ACTION) + "]]"))

    @model_validator(mode="after")
    def _check(self) -> "CaseOptionsP":
        given = [k for k in OPTION_CASES if getattr(self, k) is not None]
        if not given:
            raise ValueError("give at least one option: " + ", ".join(OPTION_CASES))
        if (self.sign_method == "user_mode") != (self.sign_user_mode is not None):
            raise ValueError("sign_user_mode goes with sign_method user_mode (and user_mode needs it)")
        if self.damping_overrides is not None and self.damping_interpolated is not None:
            raise ValueError("damping_overrides or damping_interpolated, not both")
        if self.damping_overrides:
            modes = [m.mode for m in self.damping_overrides]
            if len(set(modes)) != len(modes):
                raise ValueError("damping_overrides: each mode once")
        return self


# option -> case types (LOAD_CASE_TYPES names) it applies to
OPTION_CASES = {
    "eccentricity": ("ResponseSpectrum",), "sign_method": ("ResponseSpectrum",),
    "diaphragm_eccentricities": ("ResponseSpectrum",),
    "damping_overrides": ("ResponseSpectrum", "LinearHistory"),
    "damping_interpolated": ("ResponseSpectrum", "LinearHistory"),
    "modal_combination_parameters": ("ResponseSpectrum",), "eigen_parameters": ("Modal",),
    "solution_control": ("NonlinearStatic", "StagedConstruction"),
    "hinge_unloading": ("NonlinearStatic", "StagedConstruction"),
    "target_force": ("NonlinearStatic", "StagedConstruction"),
    "direct_solution_control": ("NonlinearDynamic",), "fna_solution_control": ("NonlinearHistory",),
    "motion_type": ("LinearHistory",), "directional_factors": ("MovingLoad",),
    "mass_source": ("NonlinearStatic", "StagedConstruction", "NonlinearDynamic"),
    "staged_results_saved": ("StagedConstruction",), "proportional_damping": ("LinearHistory",),
    "psd_damping": ("PowerSpectralDensity",), "design_action": tuple(LOAD_CASE_TYPES.values()),
}
NL_IFACE = {"NonlinearStatic": "StaticNonlinear", "StagedConstruction": "StaticNonlinearStaged"}
HIST_IFACE = {"ResponseSpectrum": "ResponseSpectrum", "LinearHistory": "ModHistLinear"}


def case_type(sap: Any, name: str) -> tuple[str, int]:
    t = _try(sap, "LoadCases.GetTypeOAPI_1", name) or _try(sap, "LoadCases.GetTypeOAPI", name)
    if not t:
        raise CSIValidationError(f"Load case '{name}' not found.", hint="list_definitions lists the load cases.")
    code, sub = int(t[0]), int(t[1])
    if code == 2 and sub in (2, 3):     # SAP2000: nonlinear static sub types staged / multistep (probe_cov2)
        code = {2: 16, 3: 17}[sub]
    return LOAD_CASE_TYPES.get(code, str(code)), sub


def read_case_options(sap: Any, name: str, kind: str, sub: int, software: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    sw_v24 = kind == "ResponseSpectrum" and has_v24_method(sap, software, sap.LoadCases.ResponseSpectrum,
                                                            "GetSignMethod")
    if kind == "ResponseSpectrum":
        e = _try(sap, "LoadCases.ResponseSpectrum.GetEccentricity", name)
        if e:
            out["eccentricity"] = _r(e[0])
        sg = _try(sap, "LoadCases.ResponseSpectrum.GetSignMethod", name) if sw_v24 else None
        if sg:
            out["sign_method"] = {v: k for k, v in SIGN_METHOD.items()}.get(int(sg[0]), int(sg[0]))
            if int(sg[0]) == SIGN_METHOD["user_mode"]:
                out["sign_user_mode"] = int(sg[1])
        d = _try(sap, "LoadCases.ResponseSpectrum.GetDiaphragmEccentricityOverride", name)
        if d and int(d[0]):
            out["diaphragm_eccentricities"] = [{"diaphragm": str(a), "eccentricity": _r(b)}
                                               for a, b in zip(as_list(d[1]), as_list(d[2]))]
        m = _try(sap, "LoadCases.ResponseSpectrum.GetModalComb_1", name)
        if m and len(m) >= 5:
            out["modal_combination_parameters"] = {"type_code": int(m[0]), "f1": _r(m[1]), "f2": _r(m[2]),
                                                   "periodic_rigid_code": int(m[3]), "td": _r(m[4])}
    if kind in HIST_IFACE:
        iface = HIST_IFACE[kind]
        dt = _try(sap, f"LoadCases.{iface}.GetDampType", name)
        if dt:
            out["damping_type_code"] = int(dt[0])
            code = int(dt[0])
            if code in DAMP_BY.values():
                g = _try(sap, f"LoadCases.{iface}.GetDampInterpolated", name)
                if g:
                    out["damping_interpolated"] = [[_r(a), _r(b)] for a, b in zip(as_list(g[2]), as_list(g[3]))]
            g = _try(sap, f"LoadCases.{iface}.GetDampOverrides", name)
            if g and int(g[0]):
                out["damping_overrides"] = [{"mode": int(a), "damping": _r(b)}
                                            for a, b in zip(as_list(g[1]), as_list(g[2]))]
    if kind == "LinearHistory":
        mt = _try(sap, "LoadCases.ModHistLinear.GetMotionType", name)
        if mt:
            out["motion_type"] = {v: k for k, v in MOTION.items()}.get(int(mt[0]), int(mt[0]))
    if kind == "Modal" and sub == 1:
        g = _try(sap, "LoadCases.ModalEigen.GetParameters", name)
        if g:
            out["eigen_parameters"] = {"shift_frequency": _r(g[0]), "cutoff_frequency": _r(g[1]),
                                       "tolerance": float(g[2]), "automatic_shifting": int(g[3]) == 1}
        n = _try(sap, "LoadCases.ModalEigen.GetNumberModes", name)
        if n:
            out["number_of_modes"] = {"max": int(n[0]), "min": int(n[1])}
    if kind in NL_IFACE:
        iface = NL_IFACE[kind]
        g = _try(sap, f"LoadCases.{iface}.GetSolControlParameters", name)
        if g:
            keys = list(NLSolution.model_fields)
            out["solution_control"] = {k: (bool(v) if k == "event_stepping" else _r(v)) for k, v in zip(keys, g)}
        h = _try(sap, f"LoadCases.{iface}.GetHingeUnloading", name)
        if h:
            # 0 = not a method code: the three programs read every value back as 0 (live_822, 7 Dec)
            out["hinge_unloading"] = {v: k for k, v in HINGE_UNLOADING.items()}.get(int(h[0]), int(h[0]))
        t = _try(sap, f"LoadCases.{iface}.GetTargetForceParameters", name)
        if t:
            out["target_force"] = {"tolerance": _r(t[0]), "max_iterations": int(t[1]),
                                   "acceleration_factor": _r(t[2]), "continue_if_not_converged": bool(t[3])}
        # the staged case's GetResultsSaved has other outputs: read as staged_results_saved below
        s = _try(sap, f"LoadCases.{iface}.GetResultsSaved", name) if kind == "NonlinearStatic" else None
        if s and len(s) >= 4:
            out["results_saved"] = {"multiple_states": bool(s[0]), "min_states": int(s[1]),
                                    "max_states": int(s[2]), "positive_only": bool(s[3])}
    if kind == "NonlinearDynamic":
        g = _try(sap, "LoadCases.DirHistNonlinear.GetSolControlParameters", name)
        if g:
            out["direct_solution_control"] = {k: (bool(v) if k == "event_stepping" else _r(v))
                                              for k, v in zip(DHSolution.model_fields, g)}
    if kind == "NonlinearHistory":
        g = _try(sap, "LoadCases.ModHistNonlinear.GetSolControlParameters", name)
        if g:
            out["fna_solution_control"] = {k: _r(v) for k, v in zip(FNASolution.model_fields, g)}
    ms_iface = {"NonlinearStatic": "StaticNonlinear", "StagedConstruction": "StaticNonlinearStaged",
                "NonlinearDynamic": "DirHistNonlinear"}.get(kind)
    if ms_iface:
        g = _try(sap, f"LoadCases.{ms_iface}.GetMassSource", name)
        if g:
            out["mass_source"] = str(g[0])
    if kind == "StagedConstruction":
        g = _try(sap, "LoadCases.StaticNonlinearStaged.GetResultsSaved", name)
        if g:
            out["staged_results_saved"] = {"option": {v: k for k, v in STAGED_SAVED.items()}.get(int(g[0]), int(g[0])),
                                           "min_steps": int(g[1]), "min_steps_time_dependent": int(g[2])}
    if kind == "LinearHistory":
        g = _try(sap, "LoadCases.ModHistLinear.GetDampProportional", name)
        if g:
            out["proportional_damping"] = [_r(x) for x in g[:7]]
    if kind == "PowerSpectralDensity":
        g = _try(sap, "LoadCases.PSD.GetDampInterpolated", name)
        if g:
            out["psd_damping"] = {"units_code": int(g[0]), "points": [[_r(a), _r(b), _r(c)] for a, b, c in zip(
                as_list(g[2]), as_list(g[3]), as_list(g[4]))]}
    g = _try(sap, "LoadCases.GetDesignAction", name)
    if g:
        out["design_action"] = {"option": int(g[0]), "code": int(g[1])}
    if kind == "MovingLoad":
        g = _try(sap, "LoadCases.Moving.GetDirectionalFactors", name)
        if g:
            out["directional_factors"] = {"vertical": _r(g[0]), "braking": _r(g[1]), "centrifugal": _r(g[2])}
    return out


@action("set_load_case_options", "Options of an existing load case that define_load_case leaves at the program's "
        "defaults, from the designer: response spectrum eccentricity[[EF:, sign method]][[S:, diaphragm eccentricities, damping per "
        "mode or interpolated, modal-combination parameters]]; modal eigen solver parameters; nonlinear static / "
        "staged solution control, hinge unloading and target force[[S:; nonlinear direct / FNA history solution "
        "control; modal history motion type and proportional damping; PSD damping; moving-load directional factors; "
        "design action]]; mass source and staged results saved. Answers with the options read "
        "back.", "Definitions", "edit", CaseOptionsP,
        fields={"sign_method": "EF", "sign_user_mode": "EF", "diaphragm_eccentricities": "S", "damping_overrides": "S", "damping_interpolated": "S",
                "modal_combination_parameters": "S", "direct_solution_control": "S", "fna_solution_control": "S",
                "motion_type": "S", "directional_factors": "S", "proportional_damping": "S", "psd_damping": "S",
                "design_action": "S"})
def set_load_case_options(p: CaseOptionsP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        kind, sub = case_type(sap, p.name)
        wrong = [k for k, kinds in OPTION_CASES.items() if getattr(p, k) is not None and kind not in kinds]
        if wrong:
            raise CSIValidationError(
                f"Load case '{p.name}' is {kind}; " + "; ".join(
                    f"{k} applies to {' / '.join(OPTION_CASES[k])}" for k in wrong) + ".",
                hint="Leave those options out, or name a case of that type.")
        if p.eigen_parameters is not None and sub != 1:
            raise CSIValidationError(f"'{p.name}' is a Ritz modal case; eigen_parameters apply to eigen cases.")
        if p.diaphragm_eccentricities:
            # ETABS / SAFE: Diaphragm; SAP2000: a diaphragm is a joint constraint (ConstraintDef)
            have = set(bridge.try_name_list(sap, ["Diaphragm"])[0] or []) | set(
                bridge.try_name_list(sap, ["ConstraintDef"])[0] or [])
            miss = [d.diaphragm for d in p.diaphragm_eccentricities if d.diaphragm not in have]
            if miss:
                raise CSIValidationError(f"Diaphragms not defined: {miss}", hint="define_diaphragm makes one.")
        before = read_case_options(sap, p.name, kind, sub, p.software)
        if p.sign_method and not has_v24_method(sap, p.software, sap.LoadCases.ResponseSpectrum, "SetSignMethod"):
            raise CSIValidationError("This program version has no ResponseSpectrum.SetSignMethod (it came with "
                                     "ETABS 24 / SAFE 24).", hint="Set the sign in the load case form.")
        if p.modal_combination_parameters and "modal_combination_parameters" not in before:
            raise CSIValidationError(f"The modal combination of '{p.name}' could not be read.")
        given = {k: (v.model_dump() if hasattr(v, "model_dump") else
                     [x.model_dump() for x in v] if isinstance(v, list) else v)
                 for k in OPTION_CASES if (v := getattr(p, k)) is not None}
        plan = {"case": p.name, "case_type": kind, "options": given, "before": before,
                "units": describe_units(p.units)}
        if p.dry_run:
            return _dry(plan, model_locked=bridge.is_locked(sap))
        snap, was_locked = _start_edit(p, sap, "before_case_options", "change load case options")
        _apply(sap, p, kind, before)
        after = read_case_options(sap, p.name, kind, sub, p.software)
    out = {**plan, "after": after, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    if p.hinge_unloading and after.get("hinge_unloading") == 0:
        out["hinge_unloading_note"] = (
            "set (return code 0), but GetHingeUnloading answers 0 for every method in SAP2000 27.1, ETABS 23.3.2 "
            "and SAFE 23.3 (live_822, 7 Dec): not confirmed by a read-back - check the case in the program")
    differs = _compare(p, after)
    if differs:
        out["not_kept_as_given"] = differs
    return out


def _apply(sap: Any, p: CaseOptionsP, kind: str, before: dict[str, Any] | None = None) -> None:
    lc, n = sap.LoadCases, p.name
    rs = lc.ResponseSpectrum
    if p.eccentricity is not None:
        api_call("LoadCases.ResponseSpectrum.SetEccentricity", rs.SetEccentricity, n, p.eccentricity)
    if p.sign_method is not None:
        api_call("LoadCases.ResponseSpectrum.SetSignMethod", rs.SetSignMethod, n, SIGN_METHOD[p.sign_method],
                 p.sign_user_mode or 1)
    for d in p.diaphragm_eccentricities or []:
        api_call("LoadCases.ResponseSpectrum.SetDiaphragmEccentricityOverride", rs.SetDiaphragmEccentricityOverride,
                 n, d.diaphragm, d.eccentricity)
    if kind in HIST_IFACE and (p.damping_overrides or p.damping_interpolated):
        iface = HIST_IFACE[kind]
        obj = getattr(lc, iface)
        if p.damping_overrides:
            api_call(f"LoadCases.{iface}.SetDampOverrides", obj.SetDampOverrides, n, len(p.damping_overrides),
                     [m.mode for m in p.damping_overrides], [m.damping for m in p.damping_overrides])
        elif p.damping_interpolated is not None:
            di = p.damping_interpolated
            api_call(f"LoadCases.{iface}.SetDampInterpolated", obj.SetDampInterpolated, n, DAMP_BY[di.by],
                     len(di.points), [x[0] for x in di.points], [x[1] for x in di.points])
    if p.modal_combination_parameters:
        mc = p.modal_combination_parameters
        mc_before = (before or {}).get("modal_combination_parameters")
        type_code = mc_before["type_code"] if mc_before else None
        if type_code is None:
            cur = _try(sap, "LoadCases.ResponseSpectrum.GetModalComb_1", n)
            if not cur:
                raise CSIValidationError(f"The modal combination of '{n}' could not be read.")
            type_code = int(cur[0])
        api_call("LoadCases.ResponseSpectrum.SetModalComb_1", rs.SetModalComb_1, n, int(type_code), mc.f1, mc.f2,
                 PERIODIC_RIGID[mc.periodic_rigid], mc.td)
    if p.eigen_parameters:
        e = p.eigen_parameters
        api_call("LoadCases.ModalEigen.SetParameters", lc.ModalEigen.SetParameters, n, e.shift_frequency,
                 e.cutoff_frequency, e.tolerance, 1 if e.automatic_shifting else 0)
    if kind in NL_IFACE:
        iface = NL_IFACE[kind]
        obj = getattr(lc, iface)
        if p.solution_control:
            s = p.solution_control
            api_call(f"LoadCases.{iface}.SetSolControlParameters", obj.SetSolControlParameters, n,
                     s.max_total_steps, s.max_null_steps, s.max_constant_stiffness_iterations,
                     s.max_newton_iterations, s.convergence_tolerance, s.event_stepping, s.event_tolerance,
                     s.max_line_searches, s.line_search_tolerance, s.line_search_step_factor)
        if p.hinge_unloading:
            api_call(f"LoadCases.{iface}.SetHingeUnloading", obj.SetHingeUnloading, n,
                     HINGE_UNLOADING[p.hinge_unloading])
        if p.target_force:
            t = p.target_force
            api_call(f"LoadCases.{iface}.SetTargetForceParameters", obj.SetTargetForceParameters, n, t.tolerance,
                     t.max_iterations, t.acceleration_factor, t.continue_if_not_converged)
    if p.direct_solution_control:
        s2 = p.direct_solution_control
        api_call("LoadCases.DirHistNonlinear.SetSolControlParameters", lc.DirHistNonlinear.SetSolControlParameters, n,
                 s2.max_substep, s2.min_substep, s2.max_constant_stiffness_iterations, s2.max_newton_iterations,
                 s2.convergence_tolerance, s2.event_stepping, s2.event_tolerance, s2.max_line_searches,
                 s2.line_search_tolerance, s2.line_search_step_factor)
    if p.fna_solution_control:
        f = p.fna_solution_control
        api_call("LoadCases.ModHistNonlinear.SetSolControlParameters", lc.ModHistNonlinear.SetSolControlParameters, n,
                 f.static_period, f.max_substep, f.min_substep, f.force_tolerance, f.energy_tolerance,
                 f.max_iterations, f.min_iterations, f.convergence_factor)
    if p.motion_type:
        api_call("LoadCases.ModHistLinear.SetMotionType", lc.ModHistLinear.SetMotionType, n, MOTION[p.motion_type])
    if p.mass_source is not None:
        iface = {"NonlinearStatic": "StaticNonlinear", "StagedConstruction": "StaticNonlinearStaged",
                 "NonlinearDynamic": "DirHistNonlinear"}[kind]
        api_call(f"LoadCases.{iface}.SetMassSource", getattr(lc, iface).SetMassSource, n, p.mass_source)
    if p.staged_results_saved:
        r = p.staged_results_saved
        api_call("LoadCases.StaticNonlinearStaged.SetResultsSaved", lc.StaticNonlinearStaged.SetResultsSaved, n,
                 STAGED_SAVED[r.option], r.min_steps, r.min_steps_time_dependent)
    if p.proportional_damping:
        d = p.proportional_damping
        p1, p2 = d.point_1 or [0.0, 0.0], d.point_2 or [0.0, 0.0]
        api_call("LoadCases.ModHistLinear.SetDampProportional", lc.ModHistLinear.SetDampProportional, n,
                 PROP_DAMP[d.by], d.mass_coefficient, d.stiffness_coefficient, p1[0], p2[0], p1[1], p2[1])
    if p.psd_damping:
        d3 = p.psd_damping
        api_call("LoadCases.PSD.SetDampInterpolated", lc.PSD.SetDampInterpolated, n,
                 1 if d3.frequency_units == "hz" else 2, len(d3.points), [x[0] for x in d3.points],
                 [x[1] for x in d3.points], [x[2] for x in d3.points])
    if p.design_action:
        code = DESIGN_ACTION[p.design_action]
        api_call("LoadCases.SetDesignAction", lc.SetDesignAction, n, 0 if code == 0 else 1, code or 3)
    if p.directional_factors:
        d2 = p.directional_factors
        api_call("LoadCases.Moving.SetDirectionalFactors", lc.Moving.SetDirectionalFactors, n, d2.vertical,
                 d2.braking, d2.centrifugal)


def _close(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) <= 1e-9 + 1e-6 * abs(float(b))
    except (TypeError, ValueError):
        return a == b


def _compare(p: CaseOptionsP, after: dict[str, Any]) -> dict[str, Any]:
    """Options the program reads back differently (an option it does not read back is left unconfirmed)."""
    wrong: dict[str, Any] = {}
    if p.eccentricity is not None and "eccentricity" in after and not _close(after["eccentricity"], p.eccentricity):
        wrong["eccentricity"] = after["eccentricity"]
    if p.sign_method and "sign_method" in after and (after["sign_method"] != p.sign_method or (
            p.sign_user_mode is not None and after.get("sign_user_mode") != p.sign_user_mode)):
        wrong["sign_method"] = {k: after.get(k) for k in ("sign_method", "sign_user_mode")}
    if p.damping_overrides and "damping_overrides" in after:
        got = {d["mode"]: d["damping"] for d in after["damping_overrides"]}
        if any(not _close(got.get(m.mode), m.damping) for m in p.damping_overrides):
            wrong["damping_overrides"] = after["damping_overrides"]
    if p.damping_interpolated and "damping_type_code" in after \
            and after["damping_type_code"] != DAMP_BY[p.damping_interpolated.by]:
        wrong["damping_type_code"] = after["damping_type_code"]
    for key, model in (("solution_control", p.solution_control), ("target_force", p.target_force),
                       ("direct_solution_control", p.direct_solution_control),
                       ("fna_solution_control", p.fna_solution_control),
                       ("directional_factors", p.directional_factors)):
        if model is not None and key in after:
            bad = {k: after[key].get(k) for k, v in model.model_dump().items() if not _close(after[key].get(k), v)}
            if bad:
                wrong[key] = bad
    if p.hinge_unloading and "hinge_unloading" in after and after["hinge_unloading"] not in (p.hinge_unloading, 0):
        wrong["hinge_unloading"] = after["hinge_unloading"]
    # ETABS 24's StaticNonlinear.GetMassSource returns an error (the staged one reads back): left unconfirmed there
    if p.mass_source is not None and "mass_source" in after and after["mass_source"] != p.mass_source:
        wrong["mass_source"] = after["mass_source"]
    if p.staged_results_saved and "staged_results_saved" in after and (
            after["staged_results_saved"]["option"] != p.staged_results_saved.option):
        wrong["staged_results_saved"] = after["staged_results_saved"]
    if p.motion_type and "motion_type" in after and after["motion_type"] != p.motion_type:
        wrong["motion_type"] = after["motion_type"]
    if p.eigen_parameters and "eigen_parameters" in after:
        e, got = p.eigen_parameters, after["eigen_parameters"]
        if not (_close(got["shift_frequency"], e.shift_frequency) and _close(got["cutoff_frequency"],
                e.cutoff_frequency) and abs(float(got["tolerance"]) - e.tolerance) <= 1e-6 * e.tolerance
                and got["automatic_shifting"] == e.automatic_shifting):
            wrong["eigen_parameters"] = got
    return wrong
