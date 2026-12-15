"""Roadmap 8.26 (Dec 2026): functions beyond define_function's user points.

- Code response spectra: Func.FuncRS.Set<code> - SAP2000 27.1 has about 35 codes, ETABS / SAFE the Italian NTC 2008
  / 2018 only. As for automatic loads (autoload.py), the codes and their parameter names and types are read from the
  program's type library at run time; describe_code_spectrum lists them so the designer's values can be asked for
  (rule D1: every value from the designer). The function's points are read back (Func.GetValues).
- SAP2000 functions from a text file (FuncRS / FuncTH / FuncPSD / FuncSS SetFromFile) and periodic time histories
  (FuncTH.SetSine / SetCosine / SetRamp / SetSawtooth / SetTriangular / SetUserPeriodic).
Codes for other programs' spectra (ETABS / SAFE tables) are not here: the API has only NTC there.
"""
from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import Field, model_validator

from actions import SoftwareP, _dry, action, bridge
from autoload import _ctype_kind, norm, resolve_code
from csi_bridge import CSIReadBackError, CSIValidationError, api_call, as_list, user_path
from model_read import _r, _try
from modelling import _start_edit
from objects import _EditNoUnitsP, _EditP

NOT_SPECTRA = {"user", "fromfile"}


def _sig(obj: Any) -> dict[str, list[tuple[str, str, int]]]:
    specs = None
    for get in (lambda: type(obj)._methods_, lambda: type(obj)._type_._methods_):
        try:
            specs = get()
            break
        except Exception:  # noqa: BLE001
            continue
    if not specs:
        raise CSIValidationError("The program's FuncRS object lists no methods.")
    out: dict[str, list[tuple[str, str, int]]] = {}
    for sp in specs:
        params = []
        for at, pf in zip(sp[2], sp[3]):
            pname = pf[1] if len(pf) > 1 else ""
            if pname != "pRetVal":
                params.append((pname, _ctype_kind(at), int(pf[0])))
        out[sp[1]] = params
    return out


def spectrum_codes(sap: Any) -> dict[str, dict[str, Any]]:
    """{code: {'set', 'get', 'params': [(name, kind, flags)]}} - the highest _n form of each Set<code>."""
    import re
    sig = _sig(sap.Func.FuncRS)
    codes: dict[str, dict[str, Any]] = {}
    for name, params in sig.items():
        if not name.startswith("Set"):
            continue
        m = re.match(r"^(.*?)(?:_(\d+))?$", name[3:])
        code, ver = m.group(1), int(m.group(2) or 0)
        if norm(code) in NOT_SPECTRA:
            continue
        if code not in codes or ver > codes[code]["ver"]:
            get = "Get" + name[3:]
            codes[code] = {"set": name, "get": get if get in sig else None, "ver": ver,
                           "params": [x for x in params if x[0] != "Name"]}
    return codes


class DescribeSpectrumP(SoftwareP):
    code: str | None = Field(default=None, description="a code to describe; omitted = the list of codes")


@action("describe_code_spectrum", "List the codes the program offers for code response-spectrum functions, or for "
        "one code the parameters its API call takes (names and types) - to ask the designer for them before "
        "define_code_spectrum.", "Definitions", "read", DescribeSpectrumP)
def describe_code_spectrum(p: DescribeSpectrumP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    codes = spectrum_codes(sap)
    if not p.code:
        return {"software": p.software, "codes": sorted(codes),
                "note": "Every value is the designer's; describe one code to see its parameters."}
    c = resolve_code(list(codes), p.code)
    spec = codes[c]
    return {"software": p.software, "code": c, "api_call": f"Func.FuncRS.{spec['set']}",
            "parameters": [{"name": n, "type": k, "optional": bool(f & 16)} for n, k, f in spec["params"]],
            "note": "Option / type parameters are the program's codes (integers as in its define dialog order); "
                    "the damping ratio is a ratio (0.05)."}


class CodeSpectrumP(_EditP):
    name: str = Field(min_length=1, max_length=80, description="function name")
    code: str = Field(description="a code from describe_code_spectrum")
    parameters: dict[str, Any] = Field(description=(
        "the code's parameters by the names describe_code_spectrum gives, all from the designer"))
    replace: bool = Field(default=False, description="change an existing function")


def _cast(kind: str, v: Any, name: str) -> Any:
    try:
        if kind == "float":
            if isinstance(v, bool):
                raise ValueError
            val = float(v)
            if not math.isfinite(val):
                raise ValueError
            return val
        if kind == "int":
            if isinstance(v, bool):
                raise ValueError
            val = float(v)
            if not math.isfinite(val) or val != int(val):
                raise ValueError
            return int(val)
        if kind == "bool":
            if not isinstance(v, bool):
                raise ValueError
            return v
        if kind == "str":
            return str(v)
    except (TypeError, ValueError):
        raise CSIValidationError(f"Parameter '{name}' needs a {kind} value, got {v!r}.") from None
    return v


def read_points(sap: Any, name: str, limit: int = 200) -> list[list[float]]:
    g = _try(sap, "Func.GetValues", name)
    if not g:
        return []
    return [[_r(a), _r(b)] for a, b in list(zip(as_list(g[1]), as_list(g[2])))[:limit]]


@action("define_code_spectrum", "Create or change a code response-spectrum function with the designer's parameters "
        "for any code the program offers (describe_code_spectrum lists the codes and each code's parameters). "
        "Answers with the parameters and the spectrum points read back.", "Definitions", "edit", CodeSpectrumP)
def define_code_spectrum(p: CodeSpectrumP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    codes = spectrum_codes(sap)
    c = resolve_code(list(codes), p.code)
    spec = codes[c]
    given = {norm(k): (k, v) for k, v in p.parameters.items()}
    args, missing, skipped_opt = [], [], None
    for pname, kind, flags in spec["params"]:
        hit = given.pop(norm(pname), None)
        if hit is None:
            if flags & 16:              # optional in the library: the program's default
                if skipped_opt is None:
                    skipped_opt = pname
                continue
            missing.append(pname)
            continue
        if skipped_opt is not None:
            raise CSIValidationError(
                f"{c}: parameter '{pname}' cannot be set when earlier optional parameter '{skipped_opt}' is omitted.",
                hint="Give all earlier optional parameters in order, or omit the later ones.")
        args.append(_cast(kind, hit[1], pname))
    if missing:
        raise CSIValidationError(f"{c} needs {missing} (from the designer).", hint="describe_code_spectrum lists them.")
    if given:
        raise CSIValidationError(f"Not parameters of {c}: {[k for k, _ in given.values()]}.",
                                 hint=f"Parameters: {[n for n, _, _ in spec['params']]}")
    names = bridge.name_list(sap, "Func")
    there = p.name in names
    if there and not p.replace:
        raise CSIValidationError(f"Function '{p.name}' already exists.", hint="replace: true to change it.")
    plan = {"function": p.name, "code": c, "api_call": f"Func.FuncRS.{spec['set']}",
            "parameters": dict(zip([n for n, _, _ in spec["params"]], args)), "existed": there}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_code_spectrum", "define a code spectrum")
    with bridge.units_scope(sap, p.units):
        api_call(f"Func.FuncRS.{spec['set']}", getattr(sap.Func.FuncRS, spec["set"]), p.name, *args)
        back: dict[str, Any] = {"points": read_points(sap, p.name)}
        if spec["get"]:
            g = _try(sap, f"Func.FuncRS.{spec['get']}", p.name)
            if g:
                back["parameters"] = dict(zip([n for n, _, _ in spec["params"]], (
                    v if isinstance(v, str) else _r(v) for v in g)))
    if not back["points"]:
        raise CSIReadBackError(f"Function '{p.name}' has no points after {spec['set']}.")
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    wrong = {k: v for k, v in (back.get("parameters") or {}).items()
             if k in plan["parameters"] and isinstance(v, float) and isinstance(plan["parameters"][k], (int, float))
             and abs(v - float(plan["parameters"][k])) > 1e-9 + 1e-6 * abs(v)}
    if wrong:
        out["not_kept_as_given"] = wrong
    return out


# --------------------------------------------------------------------------- SAP2000: from file, periodic

FILE_FUNCS = {"response_spectrum": "FuncRS", "time_history": "FuncTH", "power_spectral_density": "FuncPSD",
              "steady_state": "FuncSS"}
PERIODIC = ("sine", "cosine", "ramp", "sawtooth", "triangular", "user_periodic")


class SpecialFuncP(_EditNoUnitsP):
    name: str = Field(min_length=1, max_length=80, description="function name")
    source: Literal["file", "periodic"] = Field(description="file: values from a text file | periodic: a periodic "
                                                            "time history")
    kind: Literal["response_spectrum", "time_history", "power_spectral_density", "steady_state"] = Field(
        default="time_history", description="file: which function type")
    file_path: str | None = Field(default=None, description="file: the text file (full path)")
    header_lines: int = Field(default=0, ge=0, description="file: lines to skip at the top")
    prefix_characters: int = Field(default=0, ge=0, description="file: characters to skip at the start of each line")
    points_per_line: int = Field(default=1, ge=1, description="file: values per line")
    value_type: int = Field(default=1, ge=1, le=2, description=(
        "file: the program's ValueType code (time history: 1 = time and value, 2 = values at equal steps; "
        "response spectrum: 1 = frequency vs value, 2 = period vs value - check the read-back points)"))
    free_format: bool = Field(default=True, description="file: free format (true) or fixed width")
    time_step: float | None = Field(default=None, gt=0, description="file, values at equal steps: the time step")
    damping_ratio: float = Field(default=0.05, ge=0, lt=1, description="file, response spectrum: damping ratio")
    shape: Literal[PERIODIC] | None = Field(default=None, description=(  # type: ignore[valid-type]
        "periodic: sine | cosine | ramp | sawtooth | triangular | user_periodic"))
    period: float | None = Field(default=None, gt=0, description="periodic: period (time)")
    steps_per_cycle: int | None = Field(default=None, ge=1, description="sine / cosine: steps per cycle")
    cycles: int | None = Field(default=None, ge=1, description="periodic: number of cycles")
    amplitude: float | None = Field(default=None, description="periodic: amplitude")
    ramp_time: float | None = Field(default=None, gt=0, description="ramp: time to reach the amplitude")
    max_time: float | None = Field(default=None, gt=0, description="ramp: total time")
    ramp_up_time: float | None = Field(default=None, gt=0, description="sawtooth: ramp time")
    points: list[list[float]] | None = Field(default=None, min_length=2, max_length=5000, description=(
        "user_periodic: one cycle as [[time, value], ...]"))
    replace: bool = Field(default=False, description="change an existing function")

    @model_validator(mode="after")
    def _check(self) -> "SpecialFuncP":
        if self.source == "file":
            if not self.file_path:
                raise ValueError("file needs file_path")
            if self.shape is not None:
                raise ValueError("shape applies to periodic functions")
            return self
        if self.shape is None or self.kind != "time_history":
            raise ValueError("periodic needs shape (and is a time history)")
        need = {"sine": ("period", "steps_per_cycle", "cycles", "amplitude"),
                "cosine": ("period", "steps_per_cycle", "cycles", "amplitude"),
                "ramp": ("ramp_time", "amplitude", "max_time"),
                "sawtooth": ("period", "ramp_up_time", "cycles", "amplitude"),
                "triangular": ("period", "cycles", "amplitude"), "user_periodic": ("cycles", "points")}[self.shape]
        miss = [k for k in need if getattr(self, k) is None]
        if miss:
            raise ValueError(f"{self.shape} needs {', '.join(miss)}")
        if self.points is not None and any(len(pt) != 2 for pt in self.points):
            raise ValueError("points: each item must be [time, value]")
        return self


@action("define_special_function", "SAP2000 functions beyond user points: from a text file (response spectrum, "
        "time history, PSD, steady state) or a periodic time history (sine, cosine, ramp, sawtooth, triangular, "
        "user periodic), with the designer's values. Answers with the function's points read back.",
        "Definitions", "edit", SpecialFuncP, programs="S")
def define_special_function(p: SpecialFuncP) -> dict[str, Any]:
    from safety import check_input_file
    from pathlib import Path
    sap = bridge.sap_model(p.software)
    names = bridge.name_list(sap, "Func")
    there = p.name in names
    if there and not p.replace:
        raise CSIValidationError(f"Function '{p.name}' already exists.", hint="replace: true to change it.")
    plan: dict[str, Any] = {"function": p.name, "source": p.source, "kind": p.kind, "existed": there}
    if p.source == "file":
        f = Path(user_path(p.file_path or ""))
        if not f.is_file():
            raise CSIValidationError(f"File not found: {f}")
        check_input_file(f)
        plan["file"] = str(f)
    else:
        plan["shape"] = p.shape
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_function", "define a function")
    fn = sap.Func
    if p.source == "file":
        obj = getattr(fn, FILE_FUNCS[p.kind])
        label = f"Func.{FILE_FUNCS[p.kind]}"
        if p.kind == "response_spectrum":
            api_call(f"{label}.SetFromFile", obj.SetFromFile, p.name, plan["file"], p.header_lines, p.damping_ratio,
                     p.value_type)
        elif p.kind == "time_history":
            api_call(f"{label}.SetFromFile_1", obj.SetFromFile_1, p.name, plan["file"], p.header_lines,
                     p.prefix_characters, p.points_per_line, p.value_type, p.free_format, 10,
                     p.time_step or 0.02)
        else:
            api_call(f"{label}.SetFromFile", obj.SetFromFile, p.name, plan["file"], p.header_lines,
                     p.prefix_characters, p.points_per_line, p.value_type, p.free_format)
    else:
        th, label = fn.FuncTH, "Func.FuncTH"
        if p.shape == "sine":
            api_call(f"{label}.SetSine", th.SetSine, p.name, p.period, p.steps_per_cycle, p.cycles, p.amplitude)
        elif p.shape == "cosine":
            api_call(f"{label}.SetCosine", th.SetCosine, p.name, p.period, p.steps_per_cycle, p.cycles, p.amplitude)
        elif p.shape == "ramp":
            api_call(f"{label}.SetRamp", th.SetRamp, p.name, p.ramp_time, p.amplitude, p.max_time)
        elif p.shape == "sawtooth":
            api_call(f"{label}.SetSawtooth", th.SetSawtooth, p.name, p.period, p.ramp_up_time, p.cycles, p.amplitude)
        elif p.shape == "triangular":
            api_call(f"{label}.SetTriangular", th.SetTriangular, p.name, p.period, p.cycles, p.amplitude)
        else:
            pts = p.points or []
            api_call(f"{label}.SetUserPeriodic", th.SetUserPeriodic, p.name, p.cycles, len(pts),
                     [x[0] for x in pts], [x[1] for x in pts])
    pts = read_points(sap, p.name)
    if not pts:
        raise CSIReadBackError(f"Function '{p.name}' has no points after it was defined.",
                               hint="A file the program could not read gives no points: check the file layout.")
    back: dict[str, Any] = {"points": pts, "number_of_points_shown": len(pts)}
    if p.source == "file":
        back["file_settings"] = _file_settings(sap, p.kind, p.name)
    return {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}


# coverage plan phase 4 (G23): how a file function reads its file, as the program keeps it (measured, SAP2000 27.1)
FROM_FILE = {"response_spectrum": "Func.FuncRS.GetFromFile", "time_history": "Func.FuncTH.GetFromFile_1",
             "power_spectral_density": "Func.FuncPSD.GetFromFile", "steady_state": "Func.FuncSS.GetFromFile"}
FROM_FILE_OLD = "Func.FuncTH.GetFromFile"      # SAP2000 builds without the time step (_1)


def _file_settings(sap: Any, kind: str, name: str) -> dict[str, Any] | None:
    g = _try(sap, FROM_FILE.get(kind, ""), name) if kind in FROM_FILE else None
    if g is None and kind == "time_history":
        g = _try(sap, FROM_FILE_OLD, name)
    if not g:
        return None
    if kind == "response_spectrum":
        return {"file": str(g[0]), "header_lines": int(g[1]), "damping_ratio": float(g[2]), "value_type": int(g[3])}
    out = {"file": str(g[0]), "header_lines": int(g[1]), "prefix_characters": int(g[2]),
           "points_per_line": int(g[3]), "value_type": int(g[4]), "free_format": bool(g[5]), "fixed_width": int(g[6])}
    if kind == "time_history" and len(g) > 7:
        out["time_step"] = float(g[7])
    elif len(g) > 7:
        out["frequency_type_in_file"] = int(g[7])
    return out
