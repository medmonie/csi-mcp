"""Roadmap 8.13 (0.27.0): analysis control - solver options, deleting results, analysis-model element mapping.

API (type libraries ETABS 23.2, SAP2000 27.1, SAFE 23.3, docs/api/*.json; not yet probed live):
- Analyze.SetSolverOption_3(SolverType, SolverProcessType, NumberParallelRuns, ResponseFileSizeMaxMB,
  NumberAnalysisThreads, StiffCase) / GetSolverOption_3 (same, by ref) in all three. CSI codes: SolverType 0 standard,
  1 advanced, 2 multi-threaded; SolverProcessType 0 auto, 1 GUI process, 2 separate process; StiffCase '' = the
  unstressed state. Values come from the user (no defaults chosen here).
- Analyze.DeleteResults(Name, All) in all three: All true deletes every case's results (Name ignored).
- Analysis-model elements: PointElm.GetNameList / GetObj(Name) -> object, object type; AreaElm.GetNameList /
  GetObj / GetPoints (all three); LinkElm and SolidElm (SAP2000 only). There is no FrameElm interface in any of
  the three type libraries, so frame elements are not mapped (their results carry the element name already).
Coverage plan phase 3 (G22, Dec 2026, measured on ETABS 24 and SAP2000 27.1): LineElm (all three) and PlaneElm
(SAP2000) map frame and plane elements too; GetObj of a line element answers object, object type and the relative
distances of its ends along the object. Per-element reads answer return code 1 when nothing of that kind is
assigned (SAP2000 LineElm.GetModifiers / GetReleases / GetInsertionPoint / GetTransformationMatrix on a plain
frame), reported as null. PointElm.CountLoadForce / CountLoadDispl / CountConstraint take (Count, Name, LoadPat):
Name '' = all elements. IsSpringCoupled answers return code 1 for an uncoupled spring.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import ALLOW_UNLOCK, DRY_RUN, SOFTWARE, Params, _dry, action, bridge
from csi_bridge import (CSIApiError, CSIError, CSIValidationError, COMError, Software, api_call, api_value,
                        as_list)

SOLVER = {"standard": 0, "advanced": 1, "multithreaded": 2}
PROCESS = {"auto": 0, "gui": 1, "separate": 2}
# PointElm.GetObj object type (live_813, 29 Nov, all three programs): 1 = point object, 3 = mesh point of an area
# object. Other codes are reported as numbers until measured.
OBJ_TYPE = {1: "point", 3: "area"}
ELM = {"points": ("PointElm", "ESF"), "areas": ("AreaElm", "ESF"), "links": ("LinkElm", "S"),
       "solids": ("SolidElm", "S"), "lines": ("LineElm", "ESF"), "planes": ("PlaneElm", "S")}
# coverage plan phase 3 (G22): element details. detail -> {kind: (method, extra args after Name, programs)}
_E = 0     # ItemTypeElm: the element itself
DETAILS: dict[str, dict[str, tuple[str, tuple[Any, ...], str]]] = {
    "property": {
        "lines": ("LineElm.GetProperty", (), "ESF"), "areas": ("AreaElm.GetProperty", (), "ESF"),
        "links": ("LinkElm.GetProperty", (), "S"), "planes": ("PlaneElm.GetProperty", (), "S"),
        "solids": ("SolidElm.GetProperty", (), "S"),
    },
    "local_axes": {
        "lines": ("LineElm.GetLocalAxes", (), "ESF"), "areas": ("AreaElm.GetLocalAxes", (), "ESF"),
        "links": ("LinkElm.GetLocalAxes", (), "S"), "planes": ("PlaneElm.GetLocalAxes", (), "S"),
        "solids": ("SolidElm.GetLocalAxes", (), "S"),
    },
    "transformation": {
        "lines": ("LineElm.GetTransformationMatrix", (), "ESF"),
        "areas": ("AreaElm.GetTransformationMatrix", (), "ESF"),
        "links": ("LinkElm.GetTransformationMatrix", (), "S"),
        "planes": ("PlaneElm.GetTransformationMatrix", (), "S"),
        "solids": ("SolidElm.GetTransformationMatrix", (), "S"),
    },
    "modifiers": {"lines": ("LineElm.GetModifiers", (), "ESF"), "areas": ("AreaElm.GetModifiers", (), "ESF")},
    "material_overwrite": {
        "lines": ("LineElm.GetMaterialOverwrite", (), "ESF"), "areas": ("AreaElm.GetMaterialOverwrite", (), "ESF"),
    },
    "material_temperature": {
        "lines": ("LineElm.GetMatTemp", (), "S"), "areas": ("AreaElm.GetMatTemp", (), "S"),
        "planes": ("PlaneElm.GetMatTemp", (), "S"), "solids": ("SolidElm.GetMatTemp", (), "S"),
    },
    "releases": {"lines": ("LineElm.GetReleases", (), "ESF")},
    "end_offsets": {"lines": ("LineElm.GetEndLengthOffset", (), "ESF")},
    "insertion_point": {"lines": ("LineElm.GetInsertionPoint", (), "ESF")},
    "tc_limits": {"lines": ("LineElm.GetTCLimits", (), "ESF")},
    "pdelta_force": {"lines": ("LineElm.GetPDeltaForce", (), "S")},
    "offsets": {"areas": ("AreaElm.GetOffsets", (), "ESF")},
    "thickness": {"areas": ("AreaElm.GetThickness", (), "ESF")},
    "frequency_dependent": {"links": ("LinkElm.GetPropertyFD", (), "S")},
    "connectivity": {"points": ("PointElm.GetConnectivity", (), "ESF")},
    "constraint": {"points": ("PointElm.GetConstraint", (_E,), "ESF")},
    "spring_coupled": {"points": ("PointElm.IsSpringCoupled", (), "ESF")},
    "coupled_spring": {"points": ("PointElm.GetSpringCoupled", (), "ESF")},
    "merge_number": {"points": ("PointElm.GetMergeNumber", (), "S")},
    "cylindrical": {"points": ("PointElm.GetCoordCylindrical", (0.0, 0.0, 0.0, "Global"), "S")},
    "spherical": {"points": ("PointElm.GetCoordSpherical", (0.0, 0.0, 0.0, "Global"), "S")},
}
LOADS: dict[str, list[tuple[str, str]]] = {
    "lines": [
        ("LineElm.GetLoadDistributed", "ESF"), ("LineElm.GetLoadPoint", "ESF"), ("LineElm.GetLoadTemperature", "ESF"),
        ("LineElm.GetLoadDeformation", "S"), ("LineElm.GetLoadGravity", "S"), ("LineElm.GetLoadStrain", "S"),
        ("LineElm.GetLoadTargetForce", "S"),
    ],
    "areas": [
        ("AreaElm.GetLoadUniform", "ESF"), ("AreaElm.GetLoadTemperature", "ESF"), ("AreaElm.GetLoadGravity", "S"),
        ("AreaElm.GetLoadPorePressure", "S"), ("AreaElm.GetLoadStrain", "S"), ("AreaElm.GetLoadSurfacePressure", "S"),
    ],
    "points": [("PointElm.GetLoadDispl", "ESF")],
    "links": [
        ("LinkElm.GetLoadDeformation", "S"), ("LinkElm.GetLoadGravity", "S"), ("LinkElm.GetLoadTargetForce", "S"),
    ],
    "planes": [
        ("PlaneElm.GetLoadGravity", "S"), ("PlaneElm.GetLoadPorePressure", "S"), ("PlaneElm.GetLoadRotate", "S"),
        ("PlaneElm.GetLoadStrain", "S"), ("PlaneElm.GetLoadSurfacePressure", "S"),
        ("PlaneElm.GetLoadTemperature", "S"), ("PlaneElm.GetLoadUniform", "S"),
    ],
    "solids": [
        ("SolidElm.GetLoadGravity", "S"), ("SolidElm.GetLoadPorePressure", "S"), ("SolidElm.GetLoadStrain", "S"),
        ("SolidElm.GetLoadSurfacePressure", "S"), ("SolidElm.GetLoadTemperature", "S"),
    ],
}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}


def read_solver(sap: Any) -> dict[str, Any]:
    o = api_call("Analyze.GetSolverOption_3", sap.Analyze.GetSolverOption_3, 0, 0, 0, 0, 0, "")
    inv_s = {v: k for k, v in SOLVER.items()}
    inv_p = {v: k for k, v in PROCESS.items()}
    return {"solver": inv_s.get(int(o[0]), int(o[0])), "process": inv_p.get(int(o[1]), int(o[1])),
            "parallel_runs": int(o[2]), "response_file_size_mb": int(o[3]), "analysis_threads": int(o[4]),
            "stiffness_case": str(o[5] or "")}


class SolverP(Params):
    software: Software = SOFTWARE
    solver: Literal["standard", "advanced", "multithreaded"] | None = Field(default=None, description=(
        "standard | advanced | multithreaded; omitted = unchanged"))
    process: Literal["auto", "gui", "separate"] | None = Field(default=None, description=(
        "run the solver in: auto | gui (the program's process) | separate (its own process); omitted = unchanged"))
    parallel_runs: int | None = Field(default=None, ge=-64, le=64, description=(
        "number of load cases run in parallel, as the program takes it; omitted = unchanged"))
    response_file_size_mb: int | None = Field(default=None, ge=-10_000_000, le=10_000_000, description=(
        "maximum size of a response file in MB as the program stores it (new models read -102399, the program's "
        "own default code); omitted = unchanged"))
    analysis_threads: int | None = Field(default=None, ge=-1024, le=1024, description=(
        "solver threads as the program stores it (new models read -20, the program's automatic setting); "
        "omitted = unchanged"))
    stiffness_case: str | None = Field(default=None, max_length=80, description=(
        "case whose stiffness is used for the stiffness-based output, '' = unstressed; omitted = unchanged"))
    dry_run: bool = DRY_RUN

    @model_validator(mode="after")
    def _some(self) -> "SolverP":
        if all(getattr(self, k) is None for k in ("solver", "process", "parallel_runs", "response_file_size_mb",
                                                  "analysis_threads", "stiffness_case")):
            raise ValueError("give at least one solver option")
        return self


@action("set_solver_options", "Solver options of the analysis: solver type (standard / advanced / multi-threaded), "
        "process (auto / GUI / separate), parallel runs, response file size, solver threads and the stiffness case. "
        "Only the options given change; answers with all options read back.", "Analysis", "edit", SolverP)
def set_solver_options(p: SolverP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    before = read_solver(sap)
    if p.stiffness_case:
        cases = bridge.name_list(sap, "LoadCases")
        if p.stiffness_case not in cases:
            raise CSIValidationError(f"No load case '{p.stiffness_case}'.", hint=f"Cases: {cases[:30]}")
    want = {k: getattr(p, k) for k in before if getattr(p, k) is not None}
    new = {**before, **want}
    for k, table in (("solver", SOLVER), ("process", PROCESS)):
        if new[k] not in table:
            raise CSIValidationError(f"The model's {k} code {new[k]} is unknown; give {k} as well.")
    plan = {"before": before, "change": want}
    if p.dry_run:
        return _dry(plan)
    api_call("Analyze.SetSolverOption_3", sap.Analyze.SetSolverOption_3, SOLVER[new["solver"]],
             PROCESS[new["process"]], int(new["parallel_runs"]), int(new["response_file_size_mb"]),
             int(new["analysis_threads"]), str(new["stiffness_case"]))
    back = read_solver(sap)
    out = {**plan, "read_back": back}
    diff = {k: {"given": v, "read_back": back[k]} for k, v in want.items() if back[k] != v}
    if diff:
        out["not_kept_as_given"] = diff
    return out


class DeleteResultsP(Params):
    software: Software = SOFTWARE
    cases: list[str] | None = Field(default=None, max_length=500, description=(
        "load cases whose results are deleted; omitted = all results"))
    allow_unlock: bool = ALLOW_UNLOCK
    dry_run: bool = DRY_RUN


@action("delete_results", "Delete analysis results - of the cases given, or all - without changing anything else. "
        "Needs allow_unlock: true (the user's go-ahead) when the model has results. The model's lock is not changed "
        "by this (measured: still locked after deleting all results). Answers with the case status before and "
        "after.", "Analysis", "edit", DeleteResultsP)
def delete_results(p: DeleteResultsP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    status = bridge.case_status(sap)
    if p.cases:
        unknown = [c for c in p.cases if c not in status]
        if unknown:
            raise CSIValidationError(f"Unknown load cases: {unknown}.", hint=f"Cases: {list(status)[:30]}")
    locked = bridge.is_locked(sap)
    if locked is None:
        raise CSIApiError("GetModelIsLocked", detail="cannot verify the lock state before deleting results")
    plan = {"cases": p.cases or "all", "status_before": {c: status[c] for c in (p.cases or status)},
            "model_locked": locked}
    if p.dry_run:
        return _dry(plan, needs_allow_unlock=locked and not p.allow_unlock)
    if locked and not p.allow_unlock:
        raise CSIValidationError("The model has analysis results; deleting them cannot be undone.",
                                 hint="Ask the user, then repeat with allow_unlock: true.")
    if p.cases:
        for c in dict.fromkeys(p.cases):
            api_call(f"Analyze.DeleteResults('{c}')", sap.Analyze.DeleteResults, c, False)
    else:
        api_call("Analyze.DeleteResults(all)", sap.Analyze.DeleteResults, "", True)
    after = bridge.case_status(sap)
    still = [c for c in (p.cases or list(after)) if after.get(c) == "Finished"]
    out = {**plan, "status_after": {c: after.get(c) for c in (p.cases or after)},
           "model_locked_after": bool(bridge.is_locked(sap))}
    if still:
        out["not_kept_as_given"] = {"still_finished": still}
    return out


class ElmP(Params):
    software: Software = SOFTWARE
    kind: Literal["points", "areas", "lines", "links", "solids", "planes"] = Field(default="points", description=(
        "points | areas | lines (frame elements)[[S: | links | solids | planes]] - analysis-model elements of this "
        "kind"))
    details: list[Literal[tuple(DETAILS) + ("loads",)]] = Field(default=[], description=(  # type: ignore[valid-type]
        "per element, read also: " + " | ".join(DETAILS) + " | loads (the element's own loads; with load_pattern "
        "only that pattern's). Which apply depends on the kind; others are listed as not_applicable"))
    load_pattern: str | None = Field(default=None, description=(
        "loads: only this pattern; points: also counts of joint force / displacement loads in it"))
    object_names: list[str] | None = Field(default=None, max_length=5000, description=(
        "only the elements of these objects; omitted = all"))
    max_rows: int = Field(default=200, ge=1, le=20000, description="element rows returned (counts cover all)")


@action("get_analysis_elements", "Map the analysis model to the objects (mesh QA): which mesh elements (points, "
        "areas, lines[[S:, links, solids, planes]]) belong to which object, with their points, and on request each "
        "element's property, local axes, transformation, modifiers, releases, offsets, thickness, connectivity, "
        "constraints and loads, plus counts. Needs the analysis model: run_analysis first[[S: (or "
        "create_analysis_model)]].",
        "Analysis", "read", ElmP, options={"kind": {"links": "S", "solids": "S", "planes": "S"}})
def get_analysis_elements(p: ElmP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    coll, progs = ELM[p.kind]
    obj = getattr(sap, coll, None)
    if obj is None:
        raise CSIValidationError(f"{coll} is not in {p.software}'s API.")
    try:
        names = bridge.name_list(sap, coll)
    except CSIApiError:      # an empty element list answers return code 1 (LineElm, SAP2000 27.1)
        names = []
    if not names:
        raise CSIValidationError("The analysis model has no elements of this kind.",
                                 hint="Run the analysis first (run_analysis), which builds the analysis model.")
    want = set(p.object_names) if p.object_names else None
    rows, by_obj, errors = [], {}, []
    letter = LETTER.get(bridge.connection(p.software).software, "")
    na = sorted(d for d in p.details if d != "loads" and (p.kind not in DETAILS[d]
                                                           or letter not in DETAILS[d][p.kind][2]))
    for n in names:
        try:
            o = api_call(f"{coll}.GetObj", obj.GetObj, n)
        except (CSIError, COMError) as exc:
            errors.append(f"{n}: {exc}"[:200])
            continue
        owner = str(o[0])
        if want is not None and owner not in want:
            continue
        row: dict[str, Any] = {"element": str(n), "object": owner}
        if p.kind == "points" and len(o) > 1:
            row["object_type"] = OBJ_TYPE.get(int(o[1]), int(o[1]))
        if p.kind == "lines" and len(o) > 3:
            row.update(object_type=int(o[1]), relative_i=round(float(o[2]), 6), relative_j=round(float(o[3]), 6))
        if p.kind in ("areas", "links", "solids", "lines", "planes") and hasattr(obj, "GetPoints"):
            try:
                g = api_call(f"{coll}.GetPoints", obj.GetPoints, n)
                row["points"] = ([str(g[0]), str(g[1])] if p.kind in ("links", "lines")
                                 else [str(x) for x in as_list(g[1] if p.kind in ("areas", "planes") else g[0])])
            except (CSIError, COMError, IndexError, TypeError):
                pass
        if p.details and len(rows) < p.max_rows:
            row.update(_details(sap, p, coll, str(n), na))
        by_obj.setdefault(owner, []).append(str(n))
        rows.append(row)
    out = {"kind": p.kind, "source": f"{coll}.GetNameList / GetObj", "elements": len(rows),
           "objects": len(by_obj), "rows": rows[:p.max_rows], "truncated": len(rows) > p.max_rows,
           "elements_per_object": {k: len(v) for k, v in list(by_obj.items())[:p.max_rows]}}
    if want is not None:
        out["objects_without_elements"] = sorted(want - set(by_obj))[:200]
    if na:
        out["not_applicable"] = na
    out["counts"] = _counts(sap, p, coll)
    if errors:
        out["errors"] = errors[:20]
    return out


def _clean(g: Any) -> Any:
    if g is None:
        return None
    out = []
    for v in g if isinstance(g, (list, tuple)) else [g]:
        if isinstance(v, (list, tuple)):
            out.append([round(x, 9) if isinstance(x, float) else x for x in as_list(v)])
        else:
            out.append(round(v, 9) if isinstance(v, float) else v)
    return out[0] if len(out) == 1 else out


def _details(sap: Any, p: ElmP, coll: str, name: str, na: list[str]) -> dict[str, Any]:
    from model_read import _try
    letter = LETTER.get(bridge.connection(p.software).software, "")
    out: dict[str, Any] = {}
    for d in p.details:
        if d == "loads":
            loads = {}
            for meth, progs in LOADS.get(p.kind, []):
                if letter not in progs:
                    continue
                g = _try(sap, meth, name, _E)
                if g and int(g[0] or 0):
                    if p.load_pattern:
                        pats = [str(x) for x in as_list(g[2])] if len(g) > 2 else []
                        if p.load_pattern not in pats:
                            continue
                    loads[meth.split(".GetLoad")[1].lower()] = _clean(g)
            out["loads"] = loads
        elif d not in na:
            meth, extra, _ = DETAILS[d][p.kind]
            out[d] = _clean(_try(sap, meth, name, *extra))
    return out


def _value(sap: Any, path: str) -> int | None:
    """Count-style calls answer the number itself (api_value), not a return code."""
    try:
        func = sap
        for part in path.split("."):
            func = getattr(func, part)
        return int(api_value(path, func))
    except (CSIError, COMError, AttributeError, TypeError, ValueError):
        return None


def _counts(sap: Any, p: ElmP, coll: str) -> dict[str, Any]:
    from model_read import _try
    c: dict[str, Any] = {}
    n = _value(sap, {"PointElm": "PointElm.Count", "AreaElm": "AreaElm.Count", "LineElm": "LineElm.Count",
                     "LinkElm": "LinkElm.Count", "PlaneElm": "PlaneElm.Count", "SolidElm": "SolidElm.Count"}[coll])
    if n is not None:
        c["elements"] = n
    if p.kind == "points":
        for k, m in (("restrained", "PointElm.CountRestraint"), ("with_springs", "PointElm.CountSpring")):
            v = _value(sap, m)
            if v is not None:
                c[k] = v
        g = _try(sap, "PointElm.CountConstraint", 0, "")
        if g:
            c["constraint_assignments"] = int(g[0])
        if p.load_pattern:
            for k, m in (("force_loads", "PointElm.CountLoadForce"), ("displacement_loads", "PointElm.CountLoadDispl")):
                g = _try(sap, m, 0, "", p.load_pattern)
                if g:
                    c[k] = int(g[0])
    return c
