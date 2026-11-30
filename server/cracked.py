"""Cracked slab analysis (0.31.0, ETABS and SAFE): the cracking analysis options and nonlinear cracked load cases.

The CSI API has no setters for either (docs/api/methods.csv: no "crack" member). Both programs keep them in the
same database tables (diag_crack, 29 Nov 2026, on a copy of SAFE's own Example 16, S16.FDB):
- 'Analysis Options - Cracking Analysis Options' (one row: ReinfSource Quick | User and Designed, top / bottom bar
  size and spacing for Quick, minimum tension / compression ratios);
- 'Area Assignments - Floor Cracking' / 'Frame Assignments - Floor Cracking' (Consider Yes / No per object; an
  object not listed: SAFE considers it, ETABS does not - an ETABS cracked case equals the linear one until the floors
  are set considered; SAFE keeps no imported 'No', so not_considered is refused there - diag_crack2);
- 'Load Case Definitions - Nonlinear Static': CrackedOpt Short Term | Long Term, LongTermOpt User Specified,
  CreepCoeff, ShrnkStrain (Example 16: creep 2.5, shrinkage 0.00025).
Results: joint displacements of the case (get_results) and the cracked stiffness factors per element in the
'Shell Element Cracked Section Modifiers' / 'Frame Element Cracked Section Modifiers' tables.
Every value comes from the designer (D1). Every action: dry_run, snapshot, read-back, not_kept_as_given.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from actions import _dry, action, bridge
from csi_bridge import CSIValidationError
from db_edit import edit_table, read_table
from model_read import _try
from modelling import _start_edit
from objects import _EditP

OPTIONS = "Analysis Options - Cracking Analysis Options"
CASES = "Load Case Definitions - Nonlinear Static"
CONSIDER = {"areas": "Area Assignments - Floor Cracking", "frames": "Frame Assignments - Floor Cracking"}
SOURCE = {"quick": "Quick", "user_and_designed": "User and Designed"}
TERM = {"short_term": "Short Term", "long_term": "Long Term"}
TOL = 1e-6


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _same(a: Any, b: Any) -> bool:
    x, y = _num(a), _num(b)
    if x is not None and y is not None:
        return abs(x - y) <= TOL * max(1.0, abs(x), abs(y))
    return str(a or "").strip().casefold() == str(b or "").strip().casefold()


# --------------------------------------------------------------------------- options

class CrackOptionsP(_EditP):
    reinforcement_source: Literal["quick", "user_and_designed"] = Field(description=(
        "quick: the bars given here everywhere | user_and_designed: the slab reinforcement the model holds (user "
        "assigned, else designed)"))
    top_bar_size: str | None = Field(default=None, description="quick: top bar name as in the model's bar sizes")
    top_spacing: float | None = Field(default=None, gt=0, description="quick: top bar spacing (length units)")
    bottom_bar_size: str | None = Field(default=None, description="quick: bottom bar name")
    bottom_spacing: float | None = Field(default=None, gt=0, description="quick: bottom bar spacing (length units)")
    minimum_tension_ratio: float = Field(ge=0, le=0.1, description="minimum tension reinforcement ratio")
    minimum_compression_ratio: float = Field(ge=0, le=0.1, description="minimum compression reinforcement ratio")
    considered: dict[Literal["areas", "frames"], list[str]] | None = Field(default=None, description=(
        "objects set to be considered for floor cracking, e.g. {areas: [...], frames: [...]} (ETABS considers "
        "none until set)"))
    not_considered: dict[Literal["areas", "frames"], list[str]] | None = Field(default=None, description=(
        "objects set NOT to be considered (ETABS only)"))

    @model_validator(mode="after")
    def _check(self) -> "CrackOptionsP":
        bars = (self.top_bar_size, self.top_spacing, self.bottom_bar_size, self.bottom_spacing)
        if self.reinforcement_source == "quick" and any(b is None for b in bars):
            raise ValueError("quick needs top_bar_size, top_spacing, bottom_bar_size and bottom_spacing (the "
                             "designer's bars)")
        if self.reinforcement_source == "user_and_designed" and any(b is not None for b in bars):
            raise ValueError("bar sizes and spacings apply to quick only")
        both = {(k, n) for k, v in (self.considered or {}).items() for n in v} & \
            {(k, n) for k, v in (self.not_considered or {}).items() for n in v}
        if both:
            raise ValueError(f"objects both considered and not considered: {sorted(both)}")
        return self


def read_options(sap: Any) -> dict[str, Any]:
    _, _, rows = read_table(sap, OPTIONS)
    r = rows[0] if rows else {}
    src = {v.casefold(): k for k, v in SOURCE.items()}.get(str(r.get("ReinfSource", "")).casefold(),
                                                           r.get("ReinfSource"))
    out: dict[str, Any] = {"reinforcement_source": src,
                           "minimum_tension_ratio": _num(r.get("MinTenRat")),
                           "minimum_compression_ratio": _num(r.get("MinCompRat"))}
    if src == "quick":
        out.update(top_bar_size=r.get("TopBarSize"), top_spacing=_num(r.get("TopSpacing")),
                   bottom_bar_size=r.get("BotBarSize"), bottom_spacing=_num(r.get("BotSpacing")))
    return out


def _considered(sap: Any, sw: str, kind: str, names: list[str]) -> dict[str, bool]:
    """Consider flag per object as the table holds it. An object missing from the table takes the program's
    default (diag_crack2): SAFE 23.3 considers every floor, ETABS 23.2 none (its cracked case then equals the
    linear one)."""
    try:
        _, _, rows = read_table(sap, CONSIDER[kind])
    except Exception:  # noqa: BLE001 - an empty table is a valid state
        rows = []
    flag = {str(r.get("UniqueName")): str(r.get("Consider", "Yes")).casefold() != "no" for r in rows}
    return {n: flag.get(n, sw == "SAFE") for n in names}


@action("set_cracking_analysis_options", "Set the cracking options of cracked load cases (rebar source / bars, "
        "minimum ratios) and which floors / beams crack (ETABS: none until set considered). ETABS, SAFE (tables).", "Definitions",
        "edit", CrackOptionsP, programs="EF")
def set_cracking_analysis_options(p: CrackOptionsP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        before = read_options(sap)
    if p.reinforcement_source == "quick":
        try:
            _, _, bars = read_table(sap, "Reinforcing Bar Sizes")
        except Exception:  # noqa: BLE001
            bars = []
        names = {str(b.get("Name")) for b in bars}
        missing = [b for b in (p.top_bar_size, p.bottom_bar_size) if names and str(b) not in names]
        if missing:
            raise CSIValidationError(f"Bar sizes not defined in the model: {missing}.",
                                     hint=f"Bar sizes: {sorted(names)[:40]}")
    if p.software == "SAFE" and p.not_considered:
        raise CSIValidationError("SAFE 23.3 does not keep 'No' imported in its floor cracking tables (measured: the "
                                 "import is accepted, the table stays empty and the slab still cracks).",
                                 hint="Set it in SAFE (Assign > floor cracking), or leave the objects considered.")
    objs: dict[str, dict[str, bool]] = {}
    for flag, groups in ((True, p.considered or {}), (False, p.not_considered or {})):
        for kind, names in groups.items():
            have = set(bridge.try_name_list(sap, ["AreaObj" if kind == "areas" else "FrameObj"])[0] or [])
            unknown = [n for n in names if n not in have]
            if unknown:
                raise CSIValidationError(f"{kind} not in the model: {unknown[:20]}.")
            objs.setdefault(kind, {}).update({n: flag for n in names})
    want = {k: v for k, v in p.model_dump().items() if k in (
        "reinforcement_source", "top_bar_size", "top_spacing", "bottom_bar_size", "bottom_spacing",
        "minimum_tension_ratio", "minimum_compression_ratio") and v is not None}
    plan = {"options": want, "before": before, **({"floor_cracking": objs} if objs else {}),
            "units": p.units}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    row = {"ReinfSource": SOURCE[p.reinforcement_source], "MinTenRat": repr(p.minimum_tension_ratio),
           "MinCompRat": repr(p.minimum_compression_ratio)}
    if p.reinforcement_source == "quick":
        row.update(TopBarSize=str(p.top_bar_size), TopSpacing=repr(p.top_spacing),
                   BotBarSize=str(p.bottom_bar_size), BotSpacing=repr(p.bottom_spacing))
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_cracking_options", "set the cracking analysis options")
        edits = {"options": edit_table(sap, OPTIONS, [row], drop=lambda r: True)}
        for kind, flags in objs.items():
            edits[kind] = edit_table(sap, CONSIDER[kind], [
                {"UniqueName": n, "Consider": "Yes" if v else "No"} for n, v in flags.items()],
                drop=lambda r, f=flags: str(r.get("UniqueName")) in f)
        back = read_options(sap)
        back_objs = {kind: _considered(sap, p.software, kind, list(flags)) for kind, flags in objs.items()}
    out: dict[str, Any] = {**plan, "read_back": back, **({"floor_cracking_read_back": back_objs} if objs else {}),
                           "table_edits": edits, "model_was_unlocked": was_locked,
                           **({"snapshot": snap} if snap else {}),
                           "note": "Run the nonlinear cracked load cases again for these options to take effect."}
    bad = {k: {"given": v, "read_back": back.get(k)} for k, v in want.items() if not _same(v, back.get(k))}
    bad.update({f"{kind}:{n}": {"given": v, "read_back": back_objs[kind].get(n)}
                for kind, flags in objs.items() for n, v in flags.items() if back_objs[kind].get(n) != v})
    if bad:
        out["not_kept_as_given"] = bad
    return out


# --------------------------------------------------------------------------- load case

class CrackLoad(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pattern: str = Field(min_length=1, description="load pattern name")
    factor: float = Field(description="scale factor")


class CrackCaseP(_EditP):
    name: str = Field(min_length=1, max_length=64, description="load case name")
    loads: list[CrackLoad] = Field(min_length=1, max_length=50, description="load patterns with scale factors")
    term: Literal["short_term", "long_term"] = Field(description=(
        "short_term: cracked stiffness only | long_term: with creep and shrinkage (user specified)"))
    creep_coefficient: float | None = Field(default=None, ge=0, le=10, description="long_term: creep coefficient")
    shrinkage_strain: float | None = Field(default=None, ge=-0.01, le=0.01, description=(
        "long_term: free shrinkage strain as the program's case form takes it (CSI's Example 16 enters 0.00025)"))
    initial_case: str | None = Field(default=None, description="nonlinear case to start from (default: unstressed)")
    replace: bool = Field(default=False, description="replace an existing nonlinear static case of this name")

    @model_validator(mode="after")
    def _check(self) -> "CrackCaseP":
        lt = (self.creep_coefficient, self.shrinkage_strain)
        if self.term == "long_term" and any(x is None for x in lt):
            raise ValueError("long_term needs creep_coefficient and shrinkage_strain (the designer's values)")
        if self.term == "short_term" and any(x is not None for x in lt):
            raise ValueError("creep_coefficient / shrinkage_strain apply to long_term only")
        return self


def _case_type(sap: Any, name: str) -> int | None:
    o = _try(sap, "LoadCases.GetTypeOAPI", name, 0, 0)
    return int(o[0]) if o else None


def read_cracked_case(sap: Any, name: str) -> dict[str, Any]:
    _, _, rows = read_table(sap, CASES)
    mine = [r for r in rows if str(r.get("Name")) == name]
    if not mine:
        return {"found": False}
    r0 = mine[0]
    term = {v.casefold(): k for k, v in TERM.items()}.get(str(r0.get("CrackedOpt", "")).casefold())
    out: dict[str, Any] = {"found": True, "term": term or (r0.get("CrackedOpt") or None),
                           "loads": [{"pattern": r.get("LoadName"), "factor": _num(r.get("LoadSF"))}
                                     for r in mine if r.get("LoadName")],
                           "initial_case": (r0.get("NonlinCase") if str(r0.get("NonlinCase")) not in ("", "None")
                                            else None)}
    if term == "long_term":
        out.update(long_term_option=r0.get("LongTermOpt"), creep_coefficient=_num(r0.get("CreepCoeff")),
                   shrinkage_strain=_num(r0.get("ShrnkStrain")))
    return out


@action("define_cracked_load_case", "Define a nonlinear cracked load case (short term, or long term with creep "
        "and shrinkage). ETABS, SAFE (tables). Results: get_results; 'Shell Element Cracked Section Modifiers'.",
        "Definitions", "edit", CrackCaseP,
        programs="EF")
def define_cracked_load_case(p: CrackCaseP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    cases = bridge.name_list(sap, "LoadCases")
    existing = next((name for name in cases if name.casefold() == p.name.casefold()), None)
    if existing is not None and existing != p.name:
        raise CSIValidationError(f"Use the existing case spelling '{existing}' to replace it.")
    existed = existing is not None
    if existed and not p.replace:
        raise CSIValidationError(f"Load case '{p.name}' exists.", hint="replace: true changes it.")
    if existed and _case_type(sap, p.name) != 2:
        raise CSIValidationError(f"Load case '{p.name}' is not a nonlinear static case.",
                                 hint="Use a new name, or delete that case in the program first.")
    pats = set(bridge.name_list(sap, "LoadPatterns"))
    missing = [ld.pattern for ld in p.loads if ld.pattern not in pats]
    if missing:
        raise CSIValidationError(f"Load patterns not defined: {missing}.")
    if p.initial_case and p.initial_case not in cases:
        raise CSIValidationError(f"Initial case '{p.initial_case}' is not defined.", hint=f"Cases: {cases[:30]}")
    plan = {"case": p.name, "existed": existed, "term": p.term, "loads": [ld.model_dump() for ld in p.loads],
            **({"creep_coefficient": p.creep_coefficient, "shrinkage_strain": p.shrinkage_strain}
               if p.term == "long_term" else {}), **({"initial_case": p.initial_case} if p.initial_case else {})}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    rows: list[dict[str, Any]] = []
    for k, ld in enumerate(p.loads):
        r: dict[str, Any] = {"Name": p.name, "LoadType": "Load", "LoadName": ld.pattern, "LoadSF": repr(ld.factor)}
        if k == 0:
            r.update(InitialCond="Nonlinear Case" if p.initial_case else "Unstressed",
                     NonlinCase=p.initial_case or "None", GeoNonlin="None", ResultsType="Final State",
                     CrackedOpt=TERM[p.term])
            if p.term == "long_term":
                r.update(LongTermOpt="User Specified", CreepCoeff=repr(p.creep_coefficient),
                         ShrnkStrain=repr(p.shrinkage_strain))
        rows.append(r)
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_cracked_case", "define a cracked load case")
        edit = edit_table(sap, CASES, rows, drop=lambda r: str(r.get("Name")) == p.name)
        back = read_cracked_case(sap, p.name)
    out: dict[str, Any] = {**plan, "read_back": back, "table_edit": edit, "model_was_unlocked": was_locked,
                           **({"snapshot": snap} if snap else {})}
    bad: dict[str, Any] = {}
    if back.get("term") != p.term:
        bad["term"] = {"given": p.term, "read_back": back.get("term")}
    if back.get("initial_case") != p.initial_case:
        bad["initial_case"] = {"given": p.initial_case, "read_back": back.get("initial_case")}
    given = [(ld.pattern, ld.factor) for ld in p.loads]
    got = [(x["pattern"], x["factor"]) for x in back.get("loads", [])]
    if len(given) != len(got) or any(a != c or not _same(b, d) for (a, b), (c, d) in zip(given, got)):
        bad["loads"] = {"given": given, "read_back": got}
    if p.term == "long_term":
        for k in ("creep_coefficient", "shrinkage_strain"):
            if not _same(getattr(p, k), back.get(k)):
                bad[k] = {"given": getattr(p, k), "read_back": back.get(k)}
    if bad:
        out["not_kept_as_given"] = bad
    return out

