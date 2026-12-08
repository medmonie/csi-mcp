"""Roadmap 8.21 (Dec 2026): auto-select section lists and area-section design settings.

API routes (type libraries of 26 Nov; confirmed per program by tests/diag_821.py):
- PropFrame.SetAutoSelectSteel (E S F), SetAutoSelectAluminum / SetAutoSelectColdFormed (S): a frame section of type
  Auto holding a list of existing sections and a starting section ("Median" = the program's default); read back with
  the matching GetAutoSelect*. Design then picks from the list (steel design optimisation) - the list is the
  designer's, never Claude's.
- PropArea.SetWallAutoSelectList (E F): the same for wall sections.
- PropArea.SetShellDesign (E S F): rebar material, layout (one / two layers) and the design covers of a shell
  section, used by the program's shell / slab design; GetShellDesign reads it back.
- PropArea.SetNotionalSize (S): notional size for time-dependent (creep / shrinkage) behaviour.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, _refresh_view, action, bridge
from csi_bridge import CSIReadBackError, api_call, as_list, describe_units
from definitions import _DefNoUnitsP, _DefP, _check_new, _finish, _need
from model_read import _r, _try
from modelling import _start_edit

AUTO_KINDS = {"steel": ("PropFrame", "SetAutoSelectSteel", "GetAutoSelectSteel"),
              "aluminum": ("PropFrame", "SetAutoSelectAluminum", "GetAutoSelectAluminum"),
              "cold_formed": ("PropFrame", "SetAutoSelectColdFormed", "GetAutoSelectColdFormed"),
              "wall": ("PropArea", "SetWallAutoSelectList", "GetWallAutoSelectList")}


class AutoSelectP(_DefNoUnitsP):
    kind: Literal["steel", "aluminum", "cold_formed", "wall"] = Field(default="steel", description=(
        "steel (default)[[S: | aluminum | cold_formed]][[EF: | wall (wall area sections)]]: which list"))
    sections: list[str] = Field(min_length=1, max_length=500, description=(
        "existing sections the design may pick from (frame sections; wall: wall area sections), from the designer"))
    start_section: str | None = Field(default=None, description=(
        "the section design starts from: one of the list; omitted = 'Median' (the program's default) for frame "
        "lists, the first section for walls"))

    @model_validator(mode="after")
    def _check(self) -> "AutoSelectP":
        if len(set(self.sections)) != len(self.sections):
            raise ValueError("sections: each section once")
        if self.name in self.sections:
            raise ValueError("the list cannot hold itself")
        if self.start_section and self.start_section not in self.sections and self.start_section != "Median":
            raise ValueError("start_section must be one of the sections (or 'Median')")
        return self


def _same(got: Any, given: float) -> bool:
    """A length or factor read back equals the one given (read-backs are rounded to 6 decimals)."""
    return isinstance(got, (int, float)) and abs(float(got) - float(given)) <= 1e-6 * (1.0 + abs(float(given)))


def read_auto_select(sap: Any, kind: str, name: str) -> dict[str, Any] | None:
    coll, _, getter = AUTO_KINDS[kind]
    g = _try(sap, f"{coll}.{getter}", name)
    if not g:
        return None
    if kind == "wall":                     # (AutoSelectList, StartingProperty)
        return {"sections": [str(x) for x in as_list(g[0])], "start_section": str(g[1])}
    return {"sections": [str(x) for x in as_list(g[1])], "start_section": str(g[2])}   # (n, names, start, ...)


@action("define_auto_select_list", "Create or change an auto-select section list (the sections design may pick "
        "from, e.g. for steel design optimisation): [[ESF:steel frame sections]][[S:, aluminum or cold-formed "
        "frame sections]][[EF:, or wall area sections]], with the starting section - all from the designer. Answers "
        "with the list read back.", "Definitions", "edit", AutoSelectP,
        options={"kind": {"aluminum": "S", "cold_formed": "S", "wall": "EF"}})
def define_auto_select_list(p: AutoSelectP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    coll, setter, _ = AUTO_KINDS[p.kind]
    for s in p.sections:
        _need(sap, coll, s, "Section")
    existed = _check_new(sap, coll, p.name, p.replace, "Section")
    start = p.start_section or ("Median" if p.kind != "wall" else p.sections[0])
    plan = {"list": p.name, "kind": p.kind, "sections": p.sections, "start_section": start, "existed": existed}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_auto_select", "define an auto-select list")
    obj = getattr(sap, coll)
    if p.kind == "wall":
        # ETABS: the list belongs to a wall property of type 2 (auto-select list); SetWallAutoSelectList on a name
        # that is not one returns 1 (live_821, 7 Dec). Made from the first listed wall's material and thickness.
        w = api_call("PropArea.GetWall", sap.PropArea.GetWall, p.sections[0])
        api_call("PropArea.SetWall", sap.PropArea.SetWall, p.name, 2, int(w[1]), str(w[2]), float(w[3]))
        api_call(f"{coll}.{setter}", getattr(obj, setter), p.name, list(p.sections), start)
    else:
        api_call(f"{coll}.{setter}", getattr(obj, setter), p.name, len(p.sections), list(p.sections), start)
    _refresh_view(sap)
    back = read_auto_select(sap, p.kind, p.name)
    if not back or sorted(back["sections"]) != sorted(p.sections):
        raise CSIReadBackError(f"Auto-select list '{p.name}' reads back as {back}.",
                               hint="The program may refuse sections of another material type; check the list.")
    out = _finish(p, plan, back, was_locked, snap)
    if back["start_section"] != start:
        out["not_kept_as_given"] = {"start_section": back["start_section"]}
    return out


# --------------------------------------------------------------------------- area section design settings

LAYOUT = {"default": 0, "one_layer": 1, "two_layers": 2}
NOTIONAL = {"auto": "Auto", "user": "User", "none": "None"}


class NotionalSize(Params):
    type: Literal["auto", "user", "none"] = Field(description="auto (from the section) | user (value) | none")
    value: float = Field(default=0.0, ge=0, description="user: the notional size (length) or auto: its scale factor")


class ShellDesignP(_DefP):
    rebar_material: str | None = Field(default=None, description=(
        "rebar material for the section's shell / slab design (an existing rebar material)"))
    layout: Literal["default", "one_layer", "two_layers"] | None = Field(default=None, description=(
        "rebar layout: default (the program's) | one_layer | two_layers (covers then apply)"))
    cover_top_1: float | None = Field(default=None, ge=0, description="design cover, top, direction 1 (to bar centre)")
    cover_top_2: float | None = Field(default=None, ge=0, description="design cover, top, direction 2")
    cover_bottom_1: float | None = Field(default=None, ge=0, description="design cover, bottom, direction 1")
    cover_bottom_2: float | None = Field(default=None, ge=0, description="design cover, bottom, direction 2")
    notional_size: NotionalSize | None = Field(default=None, description=(
        "[[S:notional size for creep / shrinkage of time-dependent concrete]]"))
    replace: bool = Field(default=True, description="the section exists already (always true here)")

    @model_validator(mode="after")
    def _check(self) -> "ShellDesignP":
        design = [self.rebar_material, self.layout, self.cover_top_1, self.cover_top_2, self.cover_bottom_1,
                  self.cover_bottom_2]
        if all(v is None for v in design) and self.notional_size is None:
            raise ValueError("give the shell design settings (rebar_material, layout, covers) and / or notional_size")
        if any(v is not None for v in design) and (self.rebar_material is None or self.layout is None):
            raise ValueError("shell design: rebar_material and layout are both needed")
        covers = [self.cover_top_1, self.cover_top_2, self.cover_bottom_1, self.cover_bottom_2]
        if self.layout in ("one_layer", "two_layers") and any(c is None for c in covers):
            raise ValueError("one_layer / two_layers: give the four covers")
        return self


def read_shell_design(sap: Any, name: str) -> dict[str, Any] | None:
    g = _try(sap, "PropArea.GetShellDesign", name)
    if not g:
        return None
    inv = {v: k for k, v in LAYOUT.items()}
    return {"rebar_material": str(g[0]), "layout": inv.get(int(g[1]), int(g[1])), "cover_top_1": _r(g[2]),
            "cover_top_2": _r(g[3]), "cover_bottom_1": _r(g[4]), "cover_bottom_2": _r(g[5])}


@action("set_area_section_design", "Shell design settings of an area section, from the designer: rebar material, "
        "rebar layout and design covers (used by the program's shell / slab design)[[S:; notional size for creep and "
        "shrinkage]]. Answers with the settings read back.", "Definitions", "edit", ShellDesignP,
        fields={"notional_size": "S"})
def set_area_section_design(p: ShellDesignP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        _need(sap, "PropArea", p.name, "Area section")
        if p.rebar_material:
            _need(sap, "PropMaterial", p.rebar_material, "Material")
        before = read_shell_design(sap, p.name)
        plan: dict[str, Any] = {"section": p.name, "before": before, "units": describe_units(p.units)}
        if p.rebar_material:
            plan["shell_design"] = {"rebar_material": p.rebar_material, "layout": p.layout,
                                    "covers": [p.cover_top_1, p.cover_top_2, p.cover_bottom_1, p.cover_bottom_2]}
        if p.notional_size:
            plan["notional_size"] = p.notional_size.model_dump()
        if p.dry_run:
            return _dry(plan, model_locked=bridge.is_locked(sap))
        snap, was_locked = _start_edit(p, sap, "before_shell_design", "change area section design settings")
        pa = sap.PropArea
        if p.rebar_material:
            old = before or {}
            covers = [c if c is not None else old.get(k, 0.0) or 0.0 for c, k in (
                (p.cover_top_1, "cover_top_1"), (p.cover_top_2, "cover_top_2"),
                (p.cover_bottom_1, "cover_bottom_1"), (p.cover_bottom_2, "cover_bottom_2"))]
            api_call("PropArea.SetShellDesign", pa.SetShellDesign, p.name, p.rebar_material, LAYOUT[p.layout],
                     *covers)
        if p.notional_size:
            api_call("PropArea.SetNotionalSize", pa.SetNotionalSize, p.name, NOTIONAL[p.notional_size.type],
                     p.notional_size.value)
        back: dict[str, Any] = {"shell_design": read_shell_design(sap, p.name)}
        if p.notional_size:
            g = _try(sap, "PropArea.GetNotionalSize", p.name)
            back["notional_size"] = {"type": str(g[0]), "value": _r(g[1])} if g else None
    out = _finish(p, plan, back, was_locked, snap)
    wrong: dict[str, Any] = {}
    sd = back["shell_design"] or {}
    if p.rebar_material:
        covers_differ = any(getattr(p, k) is not None and not _same(sd.get(k), getattr(p, k))
                            for k in ("cover_top_1", "cover_top_2", "cover_bottom_1", "cover_bottom_2"))
        if sd.get("rebar_material") != p.rebar_material or sd.get("layout") != p.layout or covers_differ:
            wrong["shell_design"] = sd
    ns = back.get("notional_size")
    if p.notional_size:
        # the value is compared when the designer gave one (user size; auto with its scale factor)
        value_given = p.notional_size.type == "user" or "value" in p.notional_size.model_fields_set
        if not ns or ns["type"].lower() != p.notional_size.type or (
                p.notional_size.type != "none" and value_given and not _same(ns.get("value"), p.notional_size.value)):
            wrong["notional_size"] = ns
    if wrong:
        out["not_kept_as_given"] = wrong
    return out
