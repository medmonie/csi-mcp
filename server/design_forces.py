"""0.28.0 (roadmap 8.19): get_design_forces - the forces the program's design uses per member and design combination
(SapModel.DesignResults.DesignForces): beams, columns, braces (all three), piers and spandrels (ETABS / SAFE).

Read only. The forces come from the program's last design (run_design first): the design combinations it used and
its design sign convention (P, V2, V3, T, M2, M3; frames at the design stations, piers / spandrels at Top / Bottom or
Left / Right). Units per call.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

import safety
from actions import SOFTWARE, UNITS, Params, action, bridge
from csi_bridge import CSIApiError, CSIValidationError, Software, UnitPreset, api_call, as_list, describe_units
from table_tools import py, records

FRAME_KIND = {"beam": "BeamDesignForces", "column": "ColumnDesignForces", "brace": "BraceDesignForces"}
WALL_KIND = {"pier": "PierDesignForces", "spandrel": "SpandrelDesignForces"}
COMPS = ["P", "V2", "V3", "T", "M2", "M3"]


class DesignForcesP(Params):
    software: Software = SOFTWARE
    kind: Literal["beam", "column", "brace", "pier", "spandrel"] = Field(description=(
        "beam | column | brace[[EF: | pier | spandrel]] - the member type as the design sees it"))
    names: list[str] | None = Field(default=None, max_length=2000, description=(
        "frames (beam / column / brace)[[EF: or pier / spandrel labels]]; default all"))
    group: str | None = Field(default=None, description="beam / column / brace: a group's frames instead of names")
    story: str | None = Field(default=None, description="[[EF: pier / spandrel: one story; default all stories]]")
    combos: list[str] | None = Field(default=None, description=(
        "keep only these design combinations (ETABS rows read '<combination> - <n>'); default all"))
    max_rows: int = Field(default=200, ge=1, le=5000, description="rows returned; statistics cover all")
    export: Literal["auto", "csv", "xlsx", "none"] = Field(default="auto", description=(
        "write all rows to a file: auto (default) = CSV when the rows are cut | csv | xlsx | none"))
    units: UnitPreset = UNITS


def _forces(sap: Any) -> Any:
    try:
        return sap.DesignResults.DesignForces
    except AttributeError as exc:
        raise CSIValidationError("DesignResults.DesignForces is not in this program's API.") from exc


def _frame_rows(df: Any, method: str, name: str, item: int) -> list[dict[str, Any]]:
    # (Name, NumberResults, FrameName, ComboName, Station, P, V2, V3, T, M2, M3, ItemType)
    o = api_call(f"DesignResults.DesignForces.{method}", getattr(df, method), name, 0, [], [], [], [], [], [], [], [],
                 [], item)
    n = int(o[0] or 0)
    cols = [as_list(o[i]) for i in range(1, 10)]
    if any(len(c) < n for c in cols):
        raise CSIApiError(f"DesignForces.{method}", detail=f"arrays shorter than {n}")
    return [{"Frame": str(cols[0][i]), "Combo": str(cols[1][i]), "Station": float(cols[2][i]),
             **{k: float(cols[3 + j][i]) for j, k in enumerate(COMPS)}} for i in range(n)]


def _wall_rows(df: Any, method: str, label: str, story: str) -> list[dict[str, Any]]:
    # (Label, Story, NumberResults, Story, Label, ComboName, Location, P, V2, V3, T, M2, M3)
    o = api_call(f"DesignResults.DesignForces.{method}", getattr(df, method), label, story, 0, [], [], [], [], [], [],
                 [], [], [], [])
    n = int(o[0] or 0)
    cols = [as_list(o[i]) for i in range(1, 11)]
    if any(len(c) < n for c in cols):
        raise CSIApiError(f"DesignForces.{method}", detail=f"arrays shorter than {n}")
    key = "Pier" if method.startswith("Pier") else "Spandrel"
    return [{"Story": str(cols[0][i]), key: str(cols[1][i]), "Combo": str(cols[2][i]), "Location": str(cols[3][i]),
             **{k: float(cols[4 + j][i]) for j, k in enumerate(COMPS)}} for i in range(n)]


@action("get_design_forces", "The forces the program's design uses, per member and design combination (run_design "
        "first): beams, columns and braces at the design stations[[EF:, piers and spandrels at their ends]]; P, V2, "
        "V3, T, M2, M3 in the design sign convention, with the governing max / min of each. Read only.", "Design",
        "read", DesignForcesP, options={"kind": {"pier": "EF", "spandrel": "EF"}},
        fields={"story": "EF"})
def get_design_forces(p: DesignForcesP) -> dict[str, Any]:
    import pandas as pd
    sap = bridge.sap_model(p.software)
    if not bridge.is_locked(sap):
        raise CSIValidationError("The model has no analysis results.", hint="run_analysis, then run_design.")
    df_api = _forces(sap)
    rows: list[dict[str, Any]] = []
    with bridge.units_scope(sap, p.units):
        if p.kind in FRAME_KIND:
            if p.story:
                raise CSIValidationError("story applies to piers / spandrels only.")
            m = FRAME_KIND[p.kind]
            calls = [(n, 0) for n in dict.fromkeys(p.names)] if p.names else [(p.group or "All", 1)]
            for name, item in calls:
                try:
                    rows += _frame_rows(df_api, m, name, item)
                except CSIApiError as exc:
                    exc.hint = (f"Is {name} designed as a {p.kind}? run_design first." if item == 0 else
                                f"No {p.kind} design forces: run_design first (the design kind of these members).")
                    raise
        else:
            if p.group:
                raise CSIValidationError("group applies to beams / columns / braces; give pier / spandrel names.")
            m = WALL_KIND[p.kind]
            for label in dict.fromkeys(p.names or [""]):
                rows += _wall_rows(df_api, m, label, p.story or "")
    if p.combos:
        # ETABS 23.2 names the rows '<combination> - <n>' (live_819, 29 Nov: 'C1 - 1'); SAP2000 uses the name itself
        want = set(p.combos)
        rows = [r for r in rows if r["Combo"] in want or r["Combo"].rsplit(" - ", 1)[0] in want]
    out: dict[str, Any] = {"software": p.software, "kind": p.kind, "source": f"DesignResults.DesignForces.{m}",
                           "units": describe_units(p.units), "total_rows": len(rows)}
    if not rows:
        out.update(rows=[], note="No design forces for this selection (run_design first; check the member type "
                                 "and the names).")
        return out
    frame = pd.DataFrame(rows)
    where = [c for c in ("Frame", "Pier", "Spandrel", "Story", "Combo", "Station", "Location") if c in frame.columns]
    gov = {}
    for c in COMPS:
        i_max, i_min = frame[c].idxmax(), frame[c].idxmin()
        gov[c] = {"max": py(frame.at[i_max, c]), "max_at": {k: py(frame.at[i_max, k]) for k in where},
                  "min": py(frame.at[i_min, c]), "min_at": {k: py(frame.at[i_min, k]) for k in where}}
    out["combinations"] = sorted(frame["Combo"].unique().tolist())
    out["governing"] = gov
    out["rows"] = records(frame, p.max_rows)
    out["truncated"] = len(frame) > p.max_rows
    fmt = {"auto": "csv" if len(frame) > p.max_rows else None, "none": None}.get(p.export, p.export)
    out["export_path"] = (str(safety.export_frame(frame, f"{p.software}_{p.kind}_design_forces", fmt,
                                                  auto=p.export == "auto")) if fmt else None)
    return out
