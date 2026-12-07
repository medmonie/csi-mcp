"""Phase 6: the programs' own design - configure, run, read results (decision D1).

Claude never picks a design code, combinations or design values: the code is the one set in the model (read and
stated in every answer) or the one the designer names in the request; preferences (phi factors, deflection limits,
seismic design category, Sds ...) and overwrites change only when the designer gives the values. Default design
combinations are generated only when the designer asks for them.

Preferences and overwrites are edited in the program's own named tables (e.g. 'Concrete Frame Design Preferences -
ACI 318-19'), so every code's own fields are available without a per-code mapping; the field names are the
program's. Results come from the design API (summaries per member) and the program's design tables, exported to
CSV / XLSX; diagrams and charts go into export_report (section 'design').
"""
from __future__ import annotations

import contextlib
from typing import Any, Literal

from pydantic import Field, model_validator

import safety
from actions import ActionFailed, DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, _take_snapshot, action, bridge
from csi_bridge import COMError, CSIApiError, CSIError, CSIReadBackError, CSIValidationError, Software, UnitPreset, \
    api_call, as_list, describe_units
from db_edit import read_table, write_table
from model_read import _names, _try

Kind = Literal["steel_frame", "concrete_frame", "concrete_slab", "shear_wall", "composite_beam", "aluminum_frame",
               "cold_formed_frame", "composite_column", "concrete_shell"]
KIND_PROGRAMS = {"steel_frame": "ESF", "concrete_frame": "ESF", "concrete_slab": "EF", "shear_wall": "E",
                 "composite_beam": "E", "aluminum_frame": "S", "cold_formed_frame": "S",
                 "composite_column": "EF", "concrete_shell": "ESF"}
# 0.30.0 (roadmap 8.20): DesignCompositeColumn (ETABS / SAFE type libraries; ETABS 23.2 design): GetCode / SetCode,
# Get/SetComboStrength, Get/SetGroup, StartDesign, GetSummaryResults (Name, n, FrameName, FrameType, DesignSect, Status,
# PMMCombo, PMMRatio, PRatio, MMajRatio, MMinRatio, VMajCombo, VMajRatio, VMinCombo, VMinRatio, ItemType).
# DesignConcreteShell (E S F): GetCode / SetCode, DesignRequest (Add / GetRequestList / GetGroupList / GetComboList),
# StartDesign; no summary call - results come from the program's concrete shell design tables.
# 0.27.0 (roadmap 8.12): SAP2000 DesignAluminum / DesignColdFormed have the same calls as DesignSteel (type library:
# GetCode / SetCode, Get/SetComboStrength, Get/SetComboDeflection, Get/SetGroup, StartDesign, GetSummaryResults
# (Name, n, FrameName, Ratio, RatioType, Location, ComboName, ErrorSummary, WarningSummary, ItemType), VerifyPassed,
# VerifySections, GetDesignSection, DeleteResults); codes AA 2020 / 2015, AA ASD / LRFD 2000, Eurocode 9 2007 and
# AISI 16, AISI ASD / LRFD 96, EuroCold06. SAP2000 27.1 code strings (live_812, 29 Nov): 'AA 2020' (default
# 'AA 2015'), cold-formed default 'AISI-16'.
STEEL_LIKE = ("steel_frame", "aluminum_frame", "cold_formed_frame")
COLL = {"steel_frame": "DesignSteel", "concrete_frame": "DesignConcrete", "concrete_slab": "DesignConcreteSlab",
        "shear_wall": "DesignShearWall", "composite_beam": "DesignCompositeBeam", "aluminum_frame": "DesignAluminum",
        "cold_formed_frame": "DesignColdFormed", "composite_column": "DesignCompositeColumn",
        "concrete_shell": "DesignConcreteShell"}
# ETABS / SAFE: 'Steel Frame Design Preferences - ...'; SAP2000: 'Preferences - Steel Design - ...'
TABLE_WORDS = {"steel_frame": ("steel frame design", "steel design"),
               "concrete_frame": ("concrete frame design", "concrete design"),
               "concrete_slab": ("concrete slab design", "slab design"),
               "shear_wall": ("shear wall design", "wall design"), "composite_beam": ("composite beam design",),
               "aluminum_frame": ("aluminum design", "aluminum frame design"),
               "cold_formed_frame": ("cold formed design", "cold-formed design", "cold formed frame design"),
               "composite_column": ("composite column",),   # key "Composite Column Summary - <code>"
               "concrete_shell": ("concrete shell design", "shell design")}
STEEL_RATIO = {1: "PMM", 2: "major shear", 3: "minor shear", 4: "major beam-column capacity", 5: "minor beam-column "
               "capacity", 6: "other"}
KIND_DOC = ("steel_frame | concrete_frame[[EF: | concrete_slab (strips) | composite_beam | composite_column (filled / "
            "encased composite columns)]][[E: | shear_wall (piers / spandrels)]][[S: | aluminum_frame | "
            "cold_formed_frame]] | concrete_shell (shell reinforcement and shear by design request)")
KIND_OPTIONS = {"concrete_slab": "EF", "composite_beam": "EF", "shear_wall": "E", "aluminum_frame": "S",
                "cold_formed_frame": "S", "composite_column": "EF"}
COMBO_KINDS = (*STEEL_LIKE, "concrete_frame", "composite_column")
# RespCombo.AddDesignDefaultCombos(steel, concrete, aluminum, cold-formed) is in all three type libraries;
# AddDesignDefaultCombos_1 adds composite beam and composite column (SAFE 23.3, ETABS 23.3.2; not ETABS 23.2).
DEFAULT_COMBO_FLAG = {"steel_frame": 0, "concrete_frame": 1, "aluminum_frame": 2, "cold_formed_frame": 3,
                      "composite_beam": 4, "composite_column": 5}


def _has_method(obj: Any, name: str) -> bool:
    try:
        return callable(getattr(obj, name))
    except Exception:  # noqa: BLE001 - comtypes raises AttributeError (or a COM error) for a method the library lacks
        return False


def _design(sap: Any, kind: str) -> Any:
    obj = getattr(sap, COLL[kind], None)
    if obj is None:
        raise CSIValidationError(f"{kind.replace('_', ' ')} design is not in this program's API.")
    return obj


def _code_from_preferences(sap: Any, kind: str) -> str | None:
    """The code(s) named in the kind's preferences table keys ('Shear Wall Design Preferences - <code>'); None when
    there is none. Reads what the model holds - never picks a code. ETABS 23.2 lists one table per wall type
    (measured 30 Nov on CSI's ACI 318-14 Wall-001: 'ACI 318-14', 'ACI 530-11 Masonry', 'AISC 360-22 Composite'), and
    its wall design checks each pier with the code of its type, so all of them are stated."""
    words = TABLE_WORDS[kind]
    with contextlib.suppress(CSIError, COMError):
        keys = [t["key"] for t in bridge.available_tables(sap)
                if any(w in t["key"].lower() for w in words) and "preference" in t["key"].lower()]
        codes = sorted({k.rsplit(" - ", 1)[1].strip() for k in keys if " - " in k})
        if codes:
            return " / ".join(codes)
    return None


def read_code(sap: Any, kind: str) -> str | None:
    obj = _design(sap, kind)
    if not hasattr(obj, "GetCode"):
        # slab design has no code call of its own: ETABS / SAFE design slabs with the concrete design code.
        # ETABS DesignShearWall has no GetCode (V6, 30 Nov: all 48 CSI wall examples were refused as "no code"):
        # the code is read from the shear wall preferences table the model holds.
        if kind == "concrete_slab":
            return read_code(sap, "concrete_frame")
        return _code_from_preferences(sap, kind) if kind == "shear_wall" else None
    try:
        return str(api_call(f"{COLL[kind]}.GetCode", obj.GetCode)[0])
    except (CSIError, COMError, IndexError, TypeError):
        return None


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def design_tables(sap: Any, kind: str, code: str | None, what: str) -> list[dict[str, Any]]:
    """Tables of this design kind: what = preferences | overwrites | results (the rest)."""
    words = TABLE_WORDS[kind]
    out = []
    for t in bridge.available_tables(sap):
        k = t["key"].lower()
        if not any(w in k for w in words):
            continue
        is_pref, is_over = "preference" in k, "overwrite" in k
        if (what == "preferences" and not is_pref) or (what == "overwrites" and not is_over) or (
                what == "results" and (is_pref or is_over)):
            continue
        out.append(t)
    if code and what in ("preferences", "overwrites"):
        hit = [t for t in out if _norm(code) in _norm(t["key"])]
        out = hit or out
    return out


def _one_table(sap: Any, kind: str, code: str | None, what: str) -> dict[str, Any]:
    ts = design_tables(sap, kind, code, what)
    if not ts:
        raise CSIValidationError(f"No {kind.replace('_', ' ')} design {what} table is available for code {code!r}.",
                                 hint="list_available_tables searches the keys; the program shows these tables for "
                                      "the code set in the model.")
    return ts[0]


def combo_table(sap: Any, kind: str) -> str | None:
    """ETABS keeps concrete-frame and shear-wall design combinations only in '<Kind> Design Load Combination Data'
    (measured, ETABS 23.2: no GetComboStrength there). The program lists the table once the model has members of
    that kind; a selection made before is kept and shows then."""
    words = TABLE_WORDS[kind]
    for t in bridge.available_tables(sap):
        k = t["key"].lower()
        if "load combination data" in k and any(w in k for w in words):
            return t["key"]
    return None


def _combos(sap: Any, kind: str) -> dict[str, Any]:
    obj = _design(sap, kind)
    out: dict[str, Any] = {}
    for label, meth in (("strength", "GetComboStrength"), ("deflection", "GetComboDeflection")):
        if hasattr(obj, meth):
            try:
                o = api_call(f"{COLL[kind]}.{meth}", getattr(obj, meth))
                out[label] = [str(x) for x in as_list(o[1])]
            except (CSIError, COMError, IndexError, TypeError):
                pass
    if "strength" not in out and hasattr(obj, "SetComboStrength"):
        key = combo_table(sap, kind)
        if key is None:
            out["strength"] = []
            out["note"] = (f"The program lists the {kind.replace('_', ' ')} design combinations once the model has "
                           "members of that kind; none can be read yet.")
            out["unconfirmed"] = True
        else:
            try:
                _, _, rows = read_table(sap, key)
            except (CSIError, COMError) as exc:
                out["strength"] = []
                out["note"], out["unconfirmed"] = f"'{key}' could not be read: {str(exc)[:200]}", True
            else:
                out["strength"] = []
                for r in rows:
                    label = (r.get("ComboType") or "strength").strip().lower() or "strength"
                    out.setdefault(label, [])
                    if r.get("ComboName"):
                        out[label].append(str(r["ComboName"]))
                out["source"] = key
    return out


def shell_requests(sap: Any) -> list[dict[str, Any]]:
    """Concrete shell design requests: name, groups (area groups designed) and combinations."""
    req = getattr(getattr(sap, "DesignConcreteShell", None), "DesignRequest", None)
    if req is None:
        return []
    def last(o: Any) -> list[str]:
        # measured (diag_820, ETABS 23.2 / SAP2000 27.1): count n with an array of n + 1 items, the first None
        if not o:
            return []
        n = int(o[0] or 0)
        items = list(as_list(o[1]))
        return [str(x) for x in (items[-n:] if n else []) if x is not None]
    o = _try(sap, "DesignConcreteShell.DesignRequest.GetRequestList", 0, [])
    out = []
    for name in last(o):
        g = _try(sap, "DesignConcreteShell.DesignRequest.GetGroupList", name, 0, [])
        c = _try(sap, "DesignConcreteShell.DesignRequest.GetComboList", name, 0, [])
        out.append({"name": name, "groups": last(g), "combinations": last(c)})
    return out


def read_settings(sap: Any, sw: str, kind: str, units: str) -> dict[str, Any]:
    code = read_code(sap, kind)
    out: dict[str, Any] = {"kind": kind, "code": code, "combinations": _combos(sap, kind),
                           "units": describe_units(units)}
    obj = _design(sap, kind)
    if hasattr(obj, "GetGroup"):
        with contextlib.suppress(CSIError, COMError, IndexError, TypeError):
            out["design_groups"] = [str(x) for x in as_list(api_call(f"{COLL[kind]}.GetGroup", obj.GetGroup)[1])]
    if hasattr(obj, "GetResultsAvailable"):
        with contextlib.suppress(Exception):
            out["results_available"] = bool(obj.GetResultsAvailable())
    if kind == "concrete_shell":
        out["design_requests"] = shell_requests(sap)
    try:
        t = _one_table(sap, kind, code, "preferences")
        with bridge.units_scope(sap, units):
            _, fields, rows = read_table(sap, t["key"])
        out["preferences_table"] = t["key"]
        out["preferences"] = rows[0] if len(rows) == 1 else rows[:200]
    except (CSIError, COMError) as exc:
        out["preferences_note"] = str(exc)[:300]
    over = design_tables(sap, kind, code, "overwrites")
    if over:
        out["overwrites_tables"] = [t["key"] for t in over]
    return out


# --------------------------------------------------------------------------- settings

class _KindP(Params):
    software: Software = SOFTWARE
    kind: Kind = Field(description=KIND_DOC)
    units: UnitPreset = UNITS


@action("get_design_settings", "The design set-up the model holds for one design kind: the code (as set in the "
        "model), design combinations, design groups, whether results exist, and the code's preferences (the "
        "program's own table and field names, e.g. phi factors, deflection limits, seismic design category). Read "
        "this before running design and state the code in answers.", "Design", "read", _KindP,
        options={"kind": KIND_OPTIONS})
def get_design_settings(p: _KindP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    return read_settings(sap, p.software, p.kind, p.units)


class RowUpdateD(Params):
    match: dict[str, str | float | int | bool] = Field(min_length=1, description="field: value selecting the rows")
    set: dict[str, str | float | int | bool] = Field(min_length=1, description="field: new value (from the designer)")


class ShellRequest(Params):
    name: str = Field(min_length=1, description="design request name")
    groups: list[str] = Field(min_length=1, description="area groups to design")
    combinations: list[str] = Field(min_length=1, description="load combinations to design for")


class DesignSetP(_KindP):
    code: str | None = Field(default=None, description=(
        "design code exactly as the designer names it in the request (e.g. 'ACI 318-19', 'AISC 360-16'); never "
        "chosen by Claude. Omit to keep the model's code"))
    preferences: dict[str, str | float | int | bool] | None = Field(default=None, description=(
        "preference fields to change, {field: value} with the program's field names (get_design_settings lists "
        "them); values from the designer"))
    strength_combinations: dict[str, bool] | None = Field(default=None, description=(
        "select / deselect combinations for strength design: {combination: true | false}"))
    deflection_combinations: dict[str, bool] | None = Field(default=None, description=(
        "steel[[S: / aluminum / cold-formed]]: select / deselect combinations for deflection checks"))
    auto_generate_combinations: bool | None = Field(default=None, description=(
        "[[S:SAP2000: let the program generate its default design combinations (only when the designer asks)]]"))
    add_default_combinations: bool | None = Field(default=None, description=(
        "true: the program adds its own default design combinations for this kind (from the code and the load "
        "patterns in the model; RespCombo.AddDesignDefaultCombos) - only when the designer asks for the program's "
        "default combinations. Kinds: steel_frame, concrete_frame[[S:, aluminum_frame, cold_formed_frame]]"
        "[[EF:, composite_beam, composite_column]]"))
    design_groups: dict[str, bool] | None = Field(default=None, description="steel[[S: / aluminum / cold-formed]][[EF: / composite column]]: groups selected for design")
    shell_design_request: ShellRequest | None = Field(default=None, description=(
        "concrete_shell: add or replace a design request - the area groups to design and the combinations (from "
        "the designer)"))
    overwrites: list[RowUpdateD] | None = Field(default=None, max_length=2000, description=(
        "member overwrites in the code's overwrites table: rows matched by fields (e.g. {'UniqueName': '12'}) get "
        "the values given (from the designer)"))
    # no allow_unlock: design settings change without unlocking the model (measured in ETABS and SAP2000, 0.22.0;
    # audit M5 - it was accepted and never read)
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT

    @model_validator(mode="after")
    def _some(self) -> "DesignSetP":
        if not any(v is not None for v in (self.code, self.preferences, self.strength_combinations,
                                           self.deflection_combinations, self.auto_generate_combinations,
                                           self.add_default_combinations, self.design_groups, self.overwrites,
                                           self.shell_design_request)):
            raise ValueError("give code, preferences, strength_combinations, deflection_combinations, "
                             "auto_generate_combinations, add_default_combinations, design_groups, "
                             "shell_design_request and / or overwrites")
        if self.add_default_combinations and self.kind not in DEFAULT_COMBO_FLAG:
            raise ValueError(f"add_default_combinations: the program has no default combinations call for "
                             f"{self.kind}; kinds: {', '.join(DEFAULT_COMBO_FLAG)}")
        if self.shell_design_request is not None and self.kind != "concrete_shell":
            raise ValueError("shell_design_request is for kind concrete_shell")
        return self


def _same(a: Any, b: Any) -> bool:
    from tables_edit import same
    return same(a, b)


def _safe_settings(sap: Any, p: "DesignSetP") -> Any:
    try:
        return read_settings(sap, p.software, p.kind, p.units)
    except Exception as exc:  # noqa: BLE001 - reported, the real error is already being raised
        return f"could not be read: {exc}"


def _apply_design_settings(p: "DesignSetP", sap: Any, obj: Any, before: dict[str, Any], pref_key: Any,
                           done: dict[str, Any], applied: list[str]) -> None:
    if p.code is not None and p.code != before["code"]:
        try:
            api_call(f"{COLL[p.kind]}.SetCode", obj.SetCode, p.code)
        except CSIApiError as exc:
            raise CSIValidationError(f"The program refused code '{p.code}'.",
                                     hint="Use the code name exactly as the program lists it (its Design > "
                                          "Preferences dialog), e.g. 'ACI 318-19'.") from exc
        now = read_code(sap, p.kind)
        if not now or _norm(now) != _norm(p.code):
            if before["code"]:
                with contextlib.suppress(Exception):
                    obj.SetCode(before["code"])
            raise CSIValidationError(f"After SetCode('{p.code}') the model reports code '{now}'; the previous code "
                                     "was put back.", hint="Give the code name exactly as the program lists it.")
        done["code"] = now
        applied.append(f"code {now}")
    if p.auto_generate_combinations is not None:
        api_call(f"{COLL[p.kind]}.SetComboAutoGenerate", obj.SetComboAutoGenerate, p.auto_generate_combinations)
        applied.append(f"auto_generate_combinations {p.auto_generate_combinations}")
    if p.add_default_combinations:
        combos_before = set(bridge.try_name_list(sap, ["RespCombo"])[0] or [])
        flags = [False] * 6
        flags[DEFAULT_COMBO_FLAG[p.kind]] = True
        if DEFAULT_COMBO_FLAG[p.kind] < 4:
            api_call("RespCombo.AddDesignDefaultCombos", sap.RespCombo.AddDesignDefaultCombos, *flags[:4])
        else:
            api_call("RespCombo.AddDesignDefaultCombos_1", sap.RespCombo.AddDesignDefaultCombos_1, *flags)
        added = sorted(set(bridge.try_name_list(sap, ["RespCombo"])[0] or []) - combos_before)
        applied.append(f"default design combinations for {p.kind}: {len(added)} added")
        done["default_combinations_added"] = added
        if not added:
            done["default_combinations_note"] = (
                "The program added no combination: they may exist already, or the model has no load patterns of "
                "the types the code combines (dead, live ...).")
    for meth, sel in (("SetComboStrength", p.strength_combinations), ("SetComboDeflection", p.deflection_combinations),
                      ("SetGroup", p.design_groups)):
        for name, on in (sel or {}).items():
            api_call(f"{COLL[p.kind]}.{meth}('{name}')", getattr(obj, meth), name, bool(on))
            applied.append(f"{meth} {name} {bool(on)}")
    if p.shell_design_request is not None:
        rq = p.shell_design_request
        req = obj.DesignRequest
        if rq.name in [r["name"] for r in before.get("design_requests", [])]:
            api_call("DesignConcreteShell.DesignRequest.Delete", req.Delete, rq.name)
        api_call("DesignConcreteShell.DesignRequest.Add", req.Add, rq.name, list(rq.groups), list(rq.combinations),
                 False, [])
        applied.append(f"shell design request {rq.name}")
        got = next((r for r in shell_requests(sap) if r["name"] == rq.name), None)
        if not got or sorted(got["groups"]) != sorted(rq.groups) or sorted(got["combinations"]) != sorted(
                rq.combinations):
            raise CSIReadBackError(f"Shell design request '{rq.name}' reads back as {got}.")
        done["shell_design_request"] = got
    with bridge.units_scope(sap, p.units):
        if p.preferences:
            key = read_settings(sap, p.software, p.kind, p.units).get("preferences_table") or pref_key
            version, fields, rows = read_table(sap, key)
            if len(rows) != 1:
                raise CSIValidationError(f"'{key}' has {len(rows)} rows; give the change as overwrites-style "
                                         "match / set rows instead.")
            from tables_edit import _txt
            row = {**rows[0], **{k: _txt(v) for k, v in p.preferences.items()}}
            done["preferences_import"] = write_table(sap, key, version, fields, [row])
            applied.append(f"preferences {sorted(p.preferences)}")
            _, _, back = read_table(sap, key)
            wrong = {k: back[0].get(k) for k, v in p.preferences.items() if not _same(back[0].get(k), _txt(v))}
            if wrong:
                raise CSIReadBackError(f"Preferences read back differently: {wrong}.",
                                       hint="The program may limit or recode these values; see the table.")
        if p.overwrites:
            code = read_code(sap, p.kind)
            ts = design_tables(sap, p.kind, code, "overwrites")
            if not ts:
                raise CSIValidationError("No overwrites table for this design kind / code.")
            key = ts[0]["key"]
            version, fields, rows = read_table(sap, key)
            from tables_edit import _matches, _txt
            changed = 0
            for u in p.overwrites:
                bad = sorted((set(u.match) | set(u.set)) - set(fields))
                if bad:
                    raise CSIValidationError(f"'{key}' has no fields {bad}.", hint=f"Fields: {fields}")
                hit = [r for r in rows if _matches(r, u.match)]
                if not hit:
                    raise CSIValidationError(f"overwrites {u.match}: no row matches in '{key}'.")
                for r in hit:
                    r.update({k: _txt(v) for k, v in u.set.items()})
                    changed += 1
            done["overwrites_import"] = {**write_table(sap, key, version, fields, rows), "rows_changed": changed,
                                         "table": key}
            applied.append(f"overwrites {changed} rows")


@action("set_design_settings", "Configure design with values the designer gives: the code (named in the request), "
        "preferences (program field names), strength / deflection combinations, design groups, member overwrites"
        "[[S:, or the program's default combinations when asked]]. Changes are checked by reading them back; "
        "design results are cleared by the program.", "Design", "edit", DesignSetP,
        options={"kind": KIND_OPTIONS},
        fields={"auto_generate_combinations": "S"})
def set_design_settings(p: DesignSetP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    obj = _design(sap, p.kind)
    before = read_settings(sap, p.software, p.kind, p.units)
    combos_all = set(bridge.try_name_list(sap, ["RespCombo"])[0] or [])
    for label, sel in (("strength_combinations", p.strength_combinations),
                       ("deflection_combinations", p.deflection_combinations)):
        unknown = sorted(set(sel or {}) - combos_all)
        if unknown:
            raise CSIValidationError(f"{label}: not combinations in the model: {unknown}",
                                     hint=f"Combinations: {sorted(combos_all)[:40]}")
    if p.shell_design_request is not None:
        rq = p.shell_design_request
        unknown = sorted(set(rq.combinations) - combos_all)
        if unknown:
            raise CSIValidationError(f"shell_design_request: not combinations in the model: {unknown}",
                                     hint=f"Combinations: {sorted(combos_all)[:40]}")
        groups = set(bridge.name_list(sap, "GroupDef"))
        unknown = sorted(set(rq.groups) - groups)
        if unknown:
            raise CSIValidationError(f"shell_design_request: groups not defined: {unknown}",
                                     hint=f"Groups: {sorted(groups)[:40]}")
    if p.add_default_combinations and DEFAULT_COMBO_FLAG[p.kind] >= 4 and not _has_method(
            sap.RespCombo, "AddDesignDefaultCombos_1"):
        raise CSIValidationError(
            f"This {p.software} version has no API call for default {p.kind.replace('_', ' ')} combinations "
            "(RespCombo.AddDesignDefaultCombos_1 came with ETABS 23.3.2).",
            hint="Define the combinations with define_combination, or generate them in the program "
                 "(Define > Load Combinations > Add Default Design Combos).")
    # each of these is one call on the kind's design interface; an interface without the call (e.g. concrete frame
    # design has no SetGroup, slab design no SetCode) is refused here, before anything is written - otherwise the
    # request stopped part-way with an AttributeError after the settings before it had been applied
    for label, given, meth in (("code", p.code is not None and p.code != before["code"], "SetCode"),
                               ("strength_combinations", bool(p.strength_combinations), "SetComboStrength"),
                               ("deflection_combinations", bool(p.deflection_combinations), "SetComboDeflection"),
                               ("design_groups", bool(p.design_groups), "SetGroup"),
                               ("auto_generate_combinations", p.auto_generate_combinations is not None,
                                "SetComboAutoGenerate")):
        if given and not _has_method(obj, meth):
            raise CSIValidationError(
                f"{label} cannot be set for {p.kind.replace('_', ' ')} design in {p.software}: its API "
                f"({COLL[p.kind]}) has no {meth}.",
                hint="Leave it out; get_design_settings shows what this design kind holds, and its preferences / "
                     "overwrites tables carry the settings that have no call of their own.")
    pref_key = before.get("preferences_table")
    if p.preferences:
        if not pref_key:
            raise CSIValidationError("No preferences table for this design kind / code.",
                                     hint=before.get("preferences_note", ""))
        fields = list(before["preferences"]) if isinstance(before["preferences"], dict) else \
            list(before["preferences"][0]) if before["preferences"] else []
        bad = sorted(set(p.preferences) - set(fields))
        if bad:
            raise CSIValidationError(f"'{pref_key}' has no fields {bad}.", hint=f"Fields: {fields}")
    plan = {"kind": p.kind, "code_before": before["code"], "code_wanted": p.code,
            "preferences": p.preferences, "strength_combinations": p.strength_combinations,
            "deflection_combinations": p.deflection_combinations, "design_groups": p.design_groups,
            "overwrites": len(p.overwrites or []), "auto_generate_combinations": p.auto_generate_combinations,
            "add_default_combinations": p.add_default_combinations,
            **({"shell_design_request": p.shell_design_request.model_dump()} if p.shell_design_request else {})}
    if p.dry_run:
        return _dry(plan, preferences_table=pref_key)
    snap = _take_snapshot(p.software, sap, "before_design_settings") if p.snapshot else None
    done: dict[str, Any] = {}
    applied: list[str] = []      # steps already written to the model (audit M5)
    try:
        _apply_design_settings(p, sap, obj, before, pref_key, done, applied)
    except Exception as exc:
        if not applied:
            raise                # nothing changed yet: the plain error is the whole story
        raise ActionFailed({"message": f"set_design_settings stopped part-way: {exc}",
                            "error_type": getattr(exc, "error_type", type(exc).__name__),
                            "hint": getattr(exc, "hint", ""),
                            "applied_before_failure": applied, "done": done,
                            "settings_now": _safe_settings(sap, p)}) from exc
    after = read_settings(sap, p.software, p.kind, p.units)
    extra: dict[str, Any] = {}
    if after["combinations"].get("unconfirmed") and (p.strength_combinations or p.deflection_combinations):
        # ETABS: SetComboStrength took the selection (returned 0) but there is nothing to read it from yet
        extra["combinations_not_confirmed"] = after["combinations"].get("note")
    else:
        for label, sel in (("strength", p.strength_combinations), ("deflection", p.deflection_combinations)):
            for name, on in (sel or {}).items():
                if (name in after["combinations"].get(label, [])) != bool(on):
                    raise CSIReadBackError(f"{label} combination '{name}' reads back as "
                                           f"{'selected' if not on else 'not selected'}.")
    return {**plan, "done": done, "settings_now": after, **extra, **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- run

class RunDesignP(_KindP):
    run_analysis_first: bool = Field(default=False, description=(
        "run the analysis first when the model has no results (saves the model)"))
    program_default_combinations: bool = Field(default=False, description=(
        "frames with no strength combinations selected: true only when the designer accepts the program's own "
        "code-generated default design combinations (as the program does when design is run with none selected)"))
    dry_run: bool = DRY_RUN


@action("run_design", "Run the program's design for one kind (code and combinations as set in the model - stated "
        "in the answer). Needs analysis results (run_analysis_first: true runs it). Answers with members designed, "
        "failing members and sections that differ from the analysis sections.", "Design", "edit", RunDesignP,
        long_running=True, options={"kind": KIND_OPTIONS})
def run_design(p: RunDesignP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    obj = _design(sap, p.kind)
    settings = read_settings(sap, p.software, p.kind, p.units)
    if not settings["code"] and p.kind != "concrete_slab":
        raise CSIValidationError("No design code is set in the model for this design kind.",
                                 hint="Ask the designer which code to use, then set_design_settings code.")
    no_combos = p.kind in COMBO_KINDS and not settings["combinations"].get("strength")
    if p.kind == "concrete_shell" and not settings.get("design_requests"):
        raise CSIValidationError("No concrete shell design request is defined (which area groups to design for "
                                 "which combinations).", hint="Ask the designer, then set_design_settings "
                                 "shell_design_request {name, groups, combinations}.")
    if no_combos and not p.program_default_combinations:
        raise CSIValidationError("No strength design combinations are selected.",
                                 hint="Ask the designer which combinations to design for (set_design_settings "
                                      "strength_combinations), or whether the program's default design "
                                      "combinations should be used (program_default_combinations: true).")
    locked = bool(bridge.is_locked(sap))
    plan = {"kind": p.kind, "code": settings["code"], "combinations": settings["combinations"],
            "analysis_results": locked, "will_run_analysis": not locked and p.run_analysis_first,
            **({"uses_program_default_combinations": True} if no_combos else {})}
    if p.dry_run:
        return _dry(plan)
    if not locked:
        if not p.run_analysis_first:
            raise CSIValidationError("The model has no analysis results.",
                                     hint="Run the analysis first (run_analysis), or pass run_analysis_first: true.")
        bridge.save_model(p.software)
        api_call("Analyze.RunAnalysis", sap.Analyze.RunAnalysis)
    meth = "StartSlabDesign" if p.kind == "concrete_slab" else "StartDesign"
    if p.kind == "shear_wall" and not hasattr(obj, meth):
        # measured 30 Nov (V6, CSI's 48 wall examples): ETABS 23.2 and 23.3.2 DesignShearWall have results, rebar
        # preferences and SetComboStrength only - no StartDesign; its results come from a design run in ETABS itself
        raise CSIValidationError(
            "ETABS has no API call that runs shear wall design (DesignShearWall has no StartDesign).",
            hint="Run Design > Shear Wall Design > Start Design in ETABS; get_design_results kind shear_wall then "
                 "reads the pier and spandrel results.")
    if not hasattr(obj, meth):
        raise CSIValidationError(f"{COLL[p.kind]}.{meth} is not in this program's API.")
    import time
    t0 = time.perf_counter()
    try:
        api_call(f"{COLL[p.kind]}.{meth}", getattr(obj, meth))
    except CSIApiError as exc:
        if p.kind == "concrete_shell" and p.software == "ETABS":
            # measured (diag_820): ETABS 23.2 DesignConcreteShell.StartDesign returns 1 on CSI's own verification
            # model (EN 2-2004 Example 001, its design request, after a clean analysis)
            raise CSIValidationError(
                "ETABS (23.2 and 23.3.2) refuses concrete shell design through its API (StartDesign returns an "
                "error, also on CSI's own verification model).", hint="Run Design > Concrete Shell Design in ETABS; "
                "get_design_results kind concrete_shell then reads its result tables.") from exc
        if p.kind == "concrete_shell" and p.software == "SAP2000":
            # measured (V5 run, 29 Nov): SAP2000 27.1 StartDesign returns 1 for concrete shell design when the
            # program runs with its window hidden; the same model designs with the window shown (live_820)
            raise CSIValidationError(
                "SAP2000 refused to start the concrete shell design (StartDesign returned an error). SAP2000 27.1 "
                "does this when it runs with its window hidden.", hint="Show the SAP2000 window (connect with "
                "visible true, or start SAP2000 yourself), then run the design again.") from exc
        raise
    out: dict[str, Any] = {**plan, "runtime_seconds": round(time.perf_counter() - t0, 2)}
    with contextlib.suppress(Exception):
        used = _combos(sap, p.kind)
        if used != settings["combinations"]:
            out["combinations_after_design"] = used
    if hasattr(obj, "VerifyPassed"):
        with contextlib.suppress(CSIError, COMError, IndexError, TypeError):
            v = api_call(f"{COLL[p.kind]}.VerifyPassed", obj.VerifyPassed)
            # VerifyPassed: items that did not pass or were not checked, of them failing, not checked, names
            out.update(not_passed_or_not_checked=int(v[0]), failing=int(v[1]), not_checked=int(v[2]),
                       failing_members=[str(x) for x in as_list(v[3])][:200])
    if hasattr(obj, "VerifySections"):
        with contextlib.suppress(CSIError, COMError, IndexError, TypeError):
            v = api_call(f"{COLL[p.kind]}.VerifySections", obj.VerifySections)
            out["design_section_differs_from_analysis"] = [str(x) for x in as_list(v[1])][:200]
    out["next"] = "get_design_results for the member results; export_report sections ['design'] for tables, " \
                  "charts and D/C diagrams."
    return out


# --------------------------------------------------------------------------- results

def _arr(o: Any, i: int) -> list:
    return list(as_list(o[i])) if o is not None and len(o) > i else []


def _targets_calls(names: list[str] | None, group: str | None) -> list[tuple[str, int]]:
    """(name, ItemType) calls: one group call (ItemType 1) for a group or all frames, else per object."""
    if names is None:
        return [(group or "All", 1)]
    return [(n, 0) for n in names]


def steel_results(sap: Any, calls: list[tuple[str, int]], coll: str = "DesignSteel") -> list[dict[str, Any]]:
    """Steel-like summary (DesignSteel, and SAP2000 DesignAluminum / DesignColdFormed - same layout)."""
    rows = []
    for n, it in calls:
        o = _try(sap, f"{coll}.GetSummaryResults", n, 0, [], [], [], [], [], [], [], it)
        if not o or not o[0]:
            continue
        for i in range(int(o[0])):
            rows.append({"Frame": str(_arr(o, 1)[i]), "Ratio": float(_arr(o, 2)[i]),
                         "RatioType": STEEL_RATIO.get(int(_arr(o, 3)[i]), str(_arr(o, 3)[i])),
                         "Location": float(_arr(o, 4)[i]), "Combo": str(_arr(o, 5)[i]),
                         "Error": str(_arr(o, 6)[i] or ""), "Warning": str(_arr(o, 7)[i] or "")})
    for r in rows:
        ds = _try(sap, f"{coll}.GetDesignSection", r["Frame"])
        if ds:
            r["DesignSection"] = str(ds[0])
    return rows


def concrete_results(sap: Any, calls: list[tuple[str, int]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    beams, cols = [], []
    for n, it in calls:
        o = _try(sap, "DesignConcrete.GetSummaryResultsColumn", n, 0, [], [], [], [], [], [], [], [], [], [], [], [],
                 it)
        if o and o[0]:
            for i in range(int(o[0])):
                cols.append({"Frame": str(_arr(o, 1)[i]), "Option": {1: "check", 2: "design"}.get(
                    int(_arr(o, 2)[i]), str(_arr(o, 2)[i])), "Location": float(_arr(o, 3)[i]),
                    "PMMCombo": str(_arr(o, 4)[i]), "PMMArea": float(_arr(o, 5)[i]),
                    "PMMRatio": float(_arr(o, 6)[i]), "VMajorCombo": str(_arr(o, 7)[i]),
                    "AvMajor": float(_arr(o, 8)[i]), "VMinorCombo": str(_arr(o, 9)[i]),
                    "AvMinor": float(_arr(o, 10)[i]), "Error": str(_arr(o, 11)[i] or ""),
                    "Warning": str(_arr(o, 12)[i] or "")})
            if it == 0:
                continue
        o = _try(sap, "DesignConcrete.GetSummaryResultsBeam", n, 0, [], [], [], [], [], [], [], [], [], [], [], [],
                 [], [], it)
        if o and o[0]:
            for i in range(int(o[0])):
                beams.append({"Frame": str(_arr(o, 1)[i]), "Location": float(_arr(o, 2)[i]),
                              "TopCombo": str(_arr(o, 3)[i]), "TopArea": float(_arr(o, 4)[i]),
                              "BotCombo": str(_arr(o, 5)[i]), "BotArea": float(_arr(o, 6)[i]),
                              "VMajorCombo": str(_arr(o, 7)[i]), "VMajorArea": float(_arr(o, 8)[i]),
                              "TLCombo": str(_arr(o, 9)[i]), "TLArea": float(_arr(o, 10)[i]),
                              "TTCombo": str(_arr(o, 11)[i]), "TTArea": float(_arr(o, 12)[i]),
                              "Error": str(_arr(o, 13)[i] or ""), "Warning": str(_arr(o, 14)[i] or "")})
    return beams, cols


def joint_results(sap: Any, calls: list[tuple[str, int]]) -> list[dict[str, Any]]:
    """8.24: beam-column joint shear and beam / column capacity ratios (DesignConcrete.GetSummaryResultsJoint)."""
    rows: list[dict[str, Any]] = []
    for n, it in calls:
        o = _try(sap, "DesignConcrete.GetSummaryResultsJoint", n, 0, [], [], [], [], [], [], [], [], [], [], [], it)
        if not o or not o[0]:
            continue
        for i in range(int(o[0])):
            rows.append({"Frame": str(_arr(o, 1)[i]), "JointShearComboMajor": str(_arr(o, 2)[i]),
                         "JointShearRatioMajor": float(_arr(o, 3)[i]), "JointShearComboMinor": str(_arr(o, 4)[i]),
                         "JointShearRatioMinor": float(_arr(o, 5)[i]), "BCCapacityComboMajor": str(_arr(o, 6)[i]),
                         "BCCapacityRatioMajor": float(_arr(o, 7)[i]), "BCCapacityComboMinor": str(_arr(o, 8)[i]),
                         "BCCapacityRatioMinor": float(_arr(o, 9)[i]), "Error": str(_arr(o, 10)[i] or ""),
                         "Warning": str(_arr(o, 11)[i] or "")})
    return rows


def frame_ratios(kind: str, rows: dict[str, list[dict[str, Any]]]) -> dict[str, float]:
    """Governing D/C per frame (steel: max ratio; concrete columns: max PMM ratio in check mode)."""
    out: dict[str, float] = {}
    if kind in STEEL_LIKE:
        for r in rows.get("steel", []):
            out[r["Frame"]] = max(out.get(r["Frame"], 0.0), r["Ratio"])
    elif kind == "composite_column":
        for r in rows.get("composite_columns", []):
            key = str(r.get("UniqueName") or r.get("Label") or r.get("Frame") or "?")
            vals = []
            for k, v in r.items():
                if "ratio" in k.lower():
                    with contextlib.suppress(TypeError, ValueError):
                        vals.append(float(v))
            if vals:
                out[key] = max(out.get(key, 0.0), *vals)
    else:
        for r in rows.get("columns", []):
            if r["PMMRatio"] > 0:
                out[r["Frame"]] = max(out.get(r["Frame"], 0.0), r["PMMRatio"])
    return out


class ResultsP(_KindP):
    names: list[str] | None = Field(default=None, max_length=5000, description=(
        "frames (concrete_shell: areas); default all"))
    group: str | None = Field(default=None, description="or a group's frames")
    tables: bool = Field(default=False, description="also list the program's design result tables available now")
    export: Literal["none", "csv", "xlsx"] = Field(default="none", description="write the full results to a file")
    max_rows: int = Field(default=200, ge=1, le=5000, description="rows returned per list")


def punching_results(sap: Any, sw: str) -> list[dict[str, Any]]:
    """Punching shear checks from the program's own design table (ETABS / SAFE: no API getter)."""
    try:
        keys = [t["key"] for t in bridge.available_tables(sap)
                if "punching" in t["key"].lower() and "overwrite" not in t["key"].lower()]
    except Exception:  # noqa: BLE001
        return []
    out: list[dict[str, Any]] = []
    for key in keys[:2]:
        with contextlib.suppress(Exception):
            fields, rows, _ = bridge.read_table(sap, sw, key)
            for r in rows[:2000]:
                rec: dict[str, Any] = {"table": key}
                for f, v in zip(fields, r):
                    try:
                        rec[f] = float(v)
                    except (TypeError, ValueError):
                        rec[f] = v
                out.append(rec)
    return out


def composite_column_results(sap: Any, sw: str, code: str | None, names: list[str] | None) -> list[dict[str, Any]]:
    """Composite column results from the program's 'Composite Column Summary - <code>' table: measured (diag_820,
    ETABS 23.2) DesignCompositeColumn.GetSummaryResults returns no frame names and zero / wrong ratios."""
    rows: list[dict[str, Any]] = []
    for t in design_tables(sap, "composite_column", code, "results"):
        if "summary" not in t["key"].lower():
            continue
        try:
            fields, raw, _ = bridge.read_table(sap, sw, t["key"])
        except (CSIError, COMError):
            continue
        for r in raw:
            rec = dict(zip(fields, r))
            if names and not any(str(rec.get(k)) in names for k in ("UniqueName", "Label", "Frame", "Column")
                                 if k in rec):
                continue
            rec["_table"] = t["key"]
            rows.append(rec)
    return rows


def shell_results(sap: Any, sw: str, kind_code: str | None, names: list[str] | None, max_tables: int = 12
                  ) -> dict[str, list[dict[str, Any]]]:
    """Concrete shell design results from the program's design tables (no API summary call), per table; rows of
    the given areas only when names are given."""
    out = {}
    for t in design_tables(sap, "concrete_shell", kind_code, "results")[:max_tables]:
        try:
            fields, raw, _ = bridge.read_table(sap, sw, t["key"])
        except (CSIError, COMError):
            continue
        rows = [dict(zip(fields, r)) for r in raw]
        if names:
            keys = ("Area", "AreaElem", "Shell", "ShellElem", "UniqueName", "Label")
            rows = [r for r in rows if any(str(r.get(k)) in names for k in keys if k in r)]
        out[t["key"]] = rows
    return out


def gather_results(sap: Any, sw: str, kind: str, names: list[str] | None, group: str | None,
                   units: str) -> dict[str, Any]:
    if names:
        coll = "AreaObj" if kind == "concrete_shell" else "FrameObj"
        missing = sorted(set(names) - set(_names(sap, coll)))
        if missing:
            raise CSIValidationError(f"Not {'areas' if kind == 'concrete_shell' else 'frames'} in the model: "
                                     f"{missing[:20]}.")
    if group:
        groups = bridge.name_list(sap, "GroupDef")
        if group not in groups:
            raise CSIValidationError(f"Group '{group}' is not defined.", hint=f"Groups: {groups[:30]}")
    calls = _targets_calls(names or None, group)
    out: dict[str, Any] = {"kind": kind, "code": read_code(sap, kind), "units": describe_units(units),
                           "combinations": _combos(sap, kind) if kind in COMBO_KINDS else {}}
    with bridge.units_scope(sap, units):
        if kind in STEEL_LIKE:
            out["steel"] = steel_results(sap, calls, COLL[kind])
        elif kind == "concrete_frame":
            out["beams"], out["columns"] = concrete_results(sap, calls)
            out["joints"] = joint_results(sap, calls)
        elif kind == "composite_column":
            out["composite_columns"] = composite_column_results(sap, sw, out["code"], names)
        elif kind == "concrete_shell":
            out["shell_tables"] = shell_results(sap, sw, out["code"], names)
            out["design_requests"] = shell_requests(sap)
        elif kind == "concrete_slab":
            o = _try(sap, "DesignConcreteSlab.GetSummaryResultsFlexureAndShear", *([[]] * 15))
            keys = ("Story", "Strip", "Span", "Location", "FTopCombo", "FTopMoment", "FTopArea", "FBotCombo",
                    "FBotMoment", "FBotArea", "VCombo", "VForce", "VArea", "Status", "Layer")
            out["strips"] = [dict(zip(keys, vals)) for vals in zip(*(as_list(o[i]) for i in range(15)))] if o else []
            o = _try(sap, "DesignConcreteSlab.GetSummaryResultsSpanDefinition", *([[]] * 10))     # 8.24
            keys = ("Story", "Strip", "Span", "SpanLength", "StartDistance", "EndDistance", "X1", "Y1", "X2", "Y2")
            out["spans"] = [dict(zip(keys, vals)) for vals in zip(*(as_list(o[i]) for i in range(10)))] if o else []
            out["punching"] = punching_results(sap, sw)
        elif kind == "shear_wall":
            o = _try(sap, "DesignShearWall.GetPierSummaryResults", *([[]] * 39))
            keys = ("Story", "Pier", "Station", "DesignType", "PierSecType", "EdgeBar", "EndBar", "BarSpacing",
                    "ReinfPercent", "CurrPercent", "DCRatio")
            out["piers"] = [dict(zip(keys, vals)) for vals in zip(*(as_list(o[i]) for i in range(11)))] if o else []
            o = _try(sap, "DesignShearWall.GetSpandrelSummaryResults", *([[]] * 20))     # 8.24
            keys = ("Story", "Spandrel", "Station", "TopRebar", "TopRebarRatio", "TopRebarCombo", "MuTop", "BotRebar",
                    "BotRebarRatio", "BotRebarCombo", "MuBot", "AVert", "AHorz", "ShearCombo", "Vu", "ADiag",
                    "ShearDiagCombo", "VuDiag", "Warning", "Error")
            out["spandrels"] = ([dict(zip(keys, vals)) for vals in zip(*(as_list(o[i]) for i in range(20)))]
                                if o else [])
    return out


@action("get_design_results", "Design results per member from the program's design (run_design first): steel D/C "
        "ratios with type, location, governing combination, design section, errors / warnings; concrete beam "
        "rebar areas (top, bottom, shear, torsion), column PMM area or D/C ratio and shear rebar, beam-column "
        "joint ratios[[EF:; slab strip flexure and shear, span definitions and punching shear; composite column "
        "PMM / axial / moment / shear ratios]][[E:; shear wall piers and spandrels]]; concrete shell reinforcement and shear from the program's shell design tables. States the code, combinations and units; exports to "
        "CSV / XLSX.", "Design", "read", ResultsP,
        options={"kind": KIND_OPTIONS})
def get_design_results(p: ResultsP) -> dict[str, Any]:
    import pandas as pd
    sap = bridge.sap_model(p.software)
    obj = _design(sap, p.kind)
    if hasattr(obj, "GetResultsAvailable"):
        try:
            ok = bool(obj.GetResultsAvailable())
        except Exception:  # noqa: BLE001
            ok = True
        if not ok:
            raise CSIValidationError("No design results: run_design first (after the analysis).")
    data = gather_results(sap, p.software, p.kind, p.names, p.group, p.units)
    lists = [k for k in ("steel", "beams", "columns", "joints", "strips", "spans", "piers", "spandrels",
                         "composite_columns") if k in data]
    out: dict[str, Any] = {k: v for k, v in data.items() if k not in lists}
    files = []
    for k in lists:
        rows = data[k]
        out[f"{k}_count"] = len(rows)
        out[k] = rows[:p.max_rows]
        if len(rows) > p.max_rows:
            out[f"{k}_truncated"] = True
        if p.export != "none" and rows:
            files.append(str(safety.export_frame(pd.DataFrame(rows), f"{p.software}_{p.kind}_{k}", p.export)))
    ratios = frame_ratios(p.kind, data)
    if ratios:
        top = sorted(ratios.items(), key=lambda kv: -kv[1])
        out["governing"] = [{"frame": f, "ratio": round(r, 4)} for f, r in top[:20]]
        out["over_1"] = [f for f, r in top if r > 1.0][:200]
    if "shell_tables" in data:
        st = data["shell_tables"]
        out["shell_tables"] = {k: v[:p.max_rows] for k, v in st.items()}
        out["shell_rows"] = {k: len(v) for k, v in st.items()}
        if p.export != "none":
            for k, v in st.items():
                if v:
                    files.append(str(safety.export_frame(pd.DataFrame(v), f"{p.software}_shell_{k[:40]}", p.export)))
    if files:
        out["export_paths"] = files
    if p.tables:
        out["result_tables"] = [t["key"] for t in design_tables(sap, p.kind, data["code"], "results")]
    return out
