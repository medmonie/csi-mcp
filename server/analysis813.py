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
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import ALLOW_UNLOCK, DRY_RUN, SOFTWARE, Params, _dry, action, bridge
from csi_bridge import CSIApiError, CSIError, CSIValidationError, COMError, Software, api_call, as_list

SOLVER = {"standard": 0, "advanced": 1, "multithreaded": 2}
PROCESS = {"auto": 0, "gui": 1, "separate": 2}
# PointElm.GetObj object type (live_813, 29 Nov, all three programs): 1 = point object, 3 = mesh point of an area
# object. Other codes are reported as numbers until measured.
OBJ_TYPE = {1: "point", 3: "area"}
ELM = {"points": ("PointElm", "ESF"), "areas": ("AreaElm", "ESF"), "links": ("LinkElm", "S"),
       "solids": ("SolidElm", "S")}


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
    kind: Literal["points", "areas", "links", "solids"] = Field(default="points", description=(
        "points | areas[[S: | links | solids]] - analysis-model elements of this kind"))
    object_names: list[str] | None = Field(default=None, max_length=5000, description=(
        "only the elements of these objects; omitted = all"))
    max_rows: int = Field(default=200, ge=1, le=20000, description="element rows returned (counts cover all)")


@action("get_analysis_elements", "Map the analysis model to the objects: which mesh elements (points, areas[[S:, "
        "links, solids]]) belong to which object, with the element's points for areas[[S: / links / solids]]. Needs the "
        "analysis model (run_analysis first). Frame elements have no API (their results give the element names).",
        "Analysis", "read", ElmP, options={"kind": {"links": "S", "solids": "S"}})
def get_analysis_elements(p: ElmP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    coll, progs = ELM[p.kind]
    obj = getattr(sap, coll, None)
    if obj is None:
        raise CSIValidationError(f"{coll} is not in {p.software}'s API.")
    names = bridge.name_list(sap, coll)
    if not names:
        raise CSIValidationError("The analysis model has no elements of this kind.",
                                 hint="Run the analysis first (run_analysis), which builds the analysis model.")
    want = set(p.object_names) if p.object_names else None
    rows, by_obj, errors = [], {}, []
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
        if p.kind in ("areas", "links", "solids") and hasattr(obj, "GetPoints"):
            try:
                g = api_call(f"{coll}.GetPoints", obj.GetPoints, n)
                row["points"] = ([str(g[0]), str(g[1])] if p.kind == "links"
                                 else [str(x) for x in as_list(g[1] if p.kind == "areas" else g[0])])
            except (CSIError, COMError, IndexError, TypeError):
                pass
        by_obj.setdefault(owner, []).append(str(n))
        rows.append(row)
    out = {"kind": p.kind, "source": f"{coll}.GetNameList / GetObj", "elements": len(rows),
           "objects": len(by_obj), "rows": rows[:p.max_rows], "truncated": len(rows) > p.max_rows,
           "elements_per_object": {k: len(v) for k, v in list(by_obj.items())[:p.max_rows]}}
    if want is not None:
        out["objects_without_elements"] = sorted(want - set(by_obj))[:200]
    if errors:
        out["errors"] = errors[:20]
    return out
