"""Roadmap 8.27 (Dec 2026): object completeness (the Tier 2 gaps of the 7 Dec API review).

API routes (type libraries of 26 Nov; letters = libraries that have them; tests/live_827.py runs them):
- delete_loads (E S F): PointObj.DeleteLoadForce / DeleteLoadDispl; FrameObj.DeleteLoadDistributed / DeleteLoadPoint /
  DeleteLoadTemperature (+ S: DeleteLoadStrain / DeleteLoadDeformation / DeleteLoadGravity); AreaObj.DeleteLoadUniform
  / DeleteLoadUniformToFrame / DeleteLoadTemperature / DeleteLoadWindPressure (+ S: DeleteLoadGravity / Strain /
  SurfacePressure / PorePressure); CableObj.DeleteLoadDistributed (S).
- reset_modifiers (E S F): FrameObj / AreaObj DeleteModifiers.
- set_material_damping (E S F): PropMaterial.SetDamping (modal ratio, viscous / hysteretic mass and stiffness
  coefficients), for time-history damping by material.
- assign_coupled_springs (E S F): PointObj.SetSpringCoupled (21 terms of the symmetric 6 x 6 matrix).
- assign_frame_extras: end skew, fireproofing, load transfer (S: SetEndSkew / SetFireproofing / SetLoadTransfer);
  column splice overwrite (E F: SetColumnSpliceOverwrite).
- assign_area_overwrites (S): AreaObj.SetThickness / SetOffsets (user values per corner or a joint pattern).
- assign_cable_loads (S): CableObj distributed / gravity / temperature / strain / target force / deformation.
- connect_points (S): EditPoint.Connect / Disconnect.
Every value comes from the designer.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, _refresh_view, action, bridge
from csi_bridge import CSIValidationError, api_call, as_list, describe_units
from definitions import _DefNoUnitsP, _need
from model_read import _names, _r, _try
from modelling import _start_edit
from objects import MAX, _EditNoUnitsP, _EditP

ITEM_OBJECT, ITEM_GROUP = 0, 1

# object -> load kind -> (method, programs, extra argument after the load pattern)
LOAD_DELETERS = {
    "point": {"force": ("DeleteLoadForce", "ESF"), "displacement": ("DeleteLoadDispl", "ESF")},
    "frame": {"distributed": ("DeleteLoadDistributed", "ESF"), "point": ("DeleteLoadPoint", "ESF"),
              "temperature": ("DeleteLoadTemperature", "ESF"), "strain": ("DeleteLoadStrain", "S"),
              "deformation": ("DeleteLoadDeformation", "S"), "gravity": ("DeleteLoadGravity", "S")},
    "area": {"uniform": ("DeleteLoadUniform", "ESF"), "uniform_to_frame": ("DeleteLoadUniformToFrame", "ESF"),
             "temperature": ("DeleteLoadTemperature", "ESF"), "wind_pressure": ("DeleteLoadWindPressure", "ESF"),
             "gravity": ("DeleteLoadGravity", "S"), "strain": ("DeleteLoadStrain", "S"),
             "surface_pressure": ("DeleteLoadSurfacePressure", "S"), "pore_pressure": ("DeleteLoadPorePressure", "S")},
    "cable": {"distributed": ("DeleteLoadDistributed", "S"), "target_force": ("DeleteLoadTargetForce", "S")},
    "link": {"target_force": ("DeleteLoadTargetForce", "S")},
    "tendon": {"force_stress": ("DeleteLoadForceStress", "S")},
}
# coverage plan phase 4 (G11): frame / cable / link target forces, area rotate loads, tendon force-stress loads
LOAD_DELETERS["frame"]["target_force"] = ("DeleteLoadTargetForce", "S")
LOAD_DELETERS["area"]["rotate"] = ("DeleteLoadRotate", "S")
_G11 = ("FrameObj.DeleteLoadTargetForce", "CableObj.DeleteLoadTargetForce", "LinkObj.DeleteLoadTargetForce",
        "AreaObj.DeleteLoadRotate", "TendonObj.DeleteLoadForceStress")
FULL = {tuple(x.split(".")): x for x in _G11}
COLL = {"point": "PointObj", "frame": "FrameObj", "area": "AreaObj", "cable": "CableObj", "link": "LinkObj",
        "tendon": "TendonObj"}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}
FRAME_STRAIN_DOF = {"axial": 1, "shear_2": 2, "shear_3": 3, "torsion": 4, "curvature_2": 5, "curvature_3": 6}


def _objects(sap: Any, coll: str, names: list[str] | None, group: str | None) -> list[tuple[str, int]]:
    if group:
        if group not in bridge.name_list(sap, "GroupDef"):
            raise CSIValidationError(f"Group '{group}' is not defined.")
        return [(group, ITEM_GROUP)]
    if not names:
        raise CSIValidationError("Give the objects' names (or a group).")
    miss = sorted(set(names) - set(_names(sap, coll)))
    if miss:
        raise CSIValidationError(f"Not in the model: {miss[:20]}.")
    return [(n, ITEM_OBJECT) for n in names]


class DeleteLoadsP(_EditNoUnitsP):
    object_type: Literal["point", "frame", "area", "cable", "link", "tendon"] = Field(description=(
        "point | frame | area[[S: | cable | link | tendon]]"))
    load_types: list[str] = Field(min_length=1, max_length=8, description=(
        "point: force / displacement | frame: distributed / point / temperature[[S: / strain / deformation / "
        "gravity / target_force]] | area: uniform / uniform_to_frame / temperature / wind_pressure[[S: / gravity / "
        "strain / surface_pressure / pore_pressure / rotate]][[S: | cable: distributed / target_force | link: "
        "target_force | tendon: force_stress]]"))
    load_pattern: str = Field(description="the load pattern whose loads are removed")
    names: list[str] | None = Field(default=None, max_length=MAX, description="object names")
    group: str | None = Field(default=None, description="or a group")
    strain_components: list[str] | None = Field(default=None, max_length=16, description=(
        "[[S:frame strain: axial / shear_2 / shear_3 / torsion / curvature_2 / curvature_3; area strain: the "
        "component numbers 1-9 as text (default: all)]]"))

    @model_validator(mode="after")
    def _check(self) -> "DeleteLoadsP":
        bad = [t for t in self.load_types if t not in LOAD_DELETERS[self.object_type]]
        if bad:
            raise ValueError(f"{self.object_type} load types: {', '.join(LOAD_DELETERS[self.object_type])}; "
                             f"not {bad}")
        if self.strain_components is not None:
            if not self.strain_components:
                raise ValueError("strain_components: give at least one component, or omit for all")
            if self.object_type == "frame":
                bad_c = [c for c in self.strain_components if c not in FRAME_STRAIN_DOF]
                if bad_c:
                    raise ValueError(f"frame strain_components must be in {', '.join(FRAME_STRAIN_DOF)}; not {bad_c}")
            elif self.object_type == "area":
                bad_c = [c for c in self.strain_components if c not in {str(i) for i in range(1, 10)}]
                if bad_c:
                    raise ValueError(f"area strain_components must be '1'..'9'; not {bad_c}")
        if not self.names and not self.group:
            raise ValueError("give names or group")
        return self


@action("delete_loads", "Remove loads of one load pattern from objects (names or a group): point forces / "
        "displacements, frame distributed / point / temperature loads, area uniform / uniform-to-frame / "
        "temperature / wind-pressure loads[[S: and strain, deformation, gravity, surface and pore pressure, cable "
        "loads]]. Answers with the calls made.", "Objects", "edit", DeleteLoadsP,
        options={"object_type": {"cable": "S", "link": "S", "tendon": "S"}}, fields={"strain_components": "S"})
def delete_loads(p: DeleteLoadsP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    letter = LETTER[p.software]
    refused = [t for t in p.load_types if letter not in LOAD_DELETERS[p.object_type][t][1]]
    if refused:
        raise CSIValidationError(f"{p.object_type} {refused} loads cannot be removed in {p.software} (no such "
                                 "load there).")
    if p.load_pattern not in bridge.name_list(sap, "LoadPatterns"):
        raise CSIValidationError(f"Load pattern '{p.load_pattern}' is not defined.")
    coll = COLL[p.object_type]
    targets = _objects(sap, coll, p.names, p.group)
    plan = {"object_type": p.object_type, "load_types": p.load_types, "load_pattern": p.load_pattern,
            "objects": p.group or (p.names or [])[:50]}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_delete_loads", "remove loads")
    obj = getattr(sap, coll)
    calls = 0
    for t in p.load_types:
        meth = LOAD_DELETERS[p.object_type][t][0]
        f = getattr(obj, meth)
        for n, it in targets:
            if t == "strain" and p.object_type == "frame":
                for comp in p.strain_components or list(FRAME_STRAIN_DOF):
                    api_call(f"{coll}.{meth}", f, n, p.load_pattern, FRAME_STRAIN_DOF[comp], it)
                    calls += 1
            elif t == "strain":
                for comp in p.strain_components or [str(i) for i in range(1, 10)]:
                    api_call(f"{coll}.{meth}", f, n, p.load_pattern, int(comp), it)
                    calls += 1
            else:
                api_call(FULL.get((coll, meth), f"{coll}.{meth}"), f, n, p.load_pattern, it)
                calls += 1
    _refresh_view(sap)
    return {**plan, "calls": calls, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}


class ResetModP(_EditNoUnitsP):
    object_type: Literal["frame", "area"] = Field(description="frame | area")
    names: list[str] | None = Field(default=None, max_length=MAX, description="object names")
    group: str | None = Field(default=None, description="or a group")


@action("reset_modifiers", "Remove the property modifiers assigned to frames or areas (names or a group): they go "
        "back to 1. Answers with the modifiers read back.", "Objects", "edit", ResetModP)
def reset_modifiers(p: ResetModP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    coll = COLL[p.object_type]
    targets = _objects(sap, coll, p.names, p.group)
    plan = {"object_type": p.object_type, "objects": p.group or (p.names or [])[:50]}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_reset_modifiers", "reset modifiers")
    obj = getattr(sap, coll)
    for n, it in targets:
        api_call(f"{coll}.DeleteModifiers", obj.DeleteModifiers, n, it)
    back = {}
    for n in (p.names or [])[:50]:
        g = _try(sap, f"{coll}.GetModifiers", n)
        # SAP2000 27.1: GetModifiers answers non-zero once none are assigned (live_825, 7 Dec)
        back[n] = [_r(v) for v in as_list(g[0])] if g else "none assigned (program default: all 1)"
    wrong = {n: v for n, v in back.items() if isinstance(v, list) and any(abs(x - 1) > 1e-9 for x in v)}
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    if wrong:
        out["not_kept_as_given"] = wrong
    return out


class DampingP(_DefNoUnitsP):
    modal_ratio: float = Field(default=0.0, ge=0, lt=1, description="modal damping ratio of the material")
    viscous_mass: float = Field(default=0.0, ge=0, description="viscous proportional damping, mass coefficient")
    viscous_stiffness: float = Field(default=0.0, ge=0, description="viscous proportional damping, stiffness coeff.")
    hysteretic_mass: float = Field(default=0.0, ge=0, description="hysteretic damping, mass coefficient")
    hysteretic_stiffness: float = Field(default=0.0, ge=0, description="hysteretic damping, stiffness coefficient")
    replace: bool = Field(default=True, description="the material exists already (always true here)")


@action("set_material_damping", "Damping of a material (used by time-history cases that take damping from the "
        "materials): modal ratio and viscous / hysteretic mass and stiffness coefficients, from the designer. "
        "Answers with the damping read back.", "Definitions", "edit", DampingP)
def set_material_damping(p: DampingP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    _need(sap, "PropMaterial", p.name, "Material")
    vals = [p.modal_ratio, p.viscous_mass, p.viscous_stiffness, p.hysteretic_mass, p.hysteretic_stiffness]
    before = _try(sap, "PropMaterial.GetDamping", p.name)
    plan = {"material": p.name, "damping": dict(zip(("modal_ratio", "viscous_mass", "viscous_stiffness",
                                                      "hysteretic_mass", "hysteretic_stiffness"), vals)),
            "before": [_r(v) for v in before[:5]] if before else None}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_material_damping", "change material damping")
    api_call("PropMaterial.SetDamping", sap.PropMaterial.SetDamping, p.name, *vals)
    g = _try(sap, "PropMaterial.GetDamping", p.name)
    back = [_r(v) for v in g[:5]] if g else None
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    if back is None or any(abs(a - b) > 1e-9 + 1e-6 * abs(b) for a, b in zip(back, vals)):
        out["not_kept_as_given"] = {"damping": back}
    return out


class CoupledP(_EditP):
    points: list[str] | None = Field(default=None, max_length=MAX, description="point names")
    group: str | None = Field(default=None, description="or a group")
    matrix: list[list[float]] = Field(min_length=6, max_length=6, description=(
        "the symmetric 6 x 6 spring stiffness matrix [[U1..R3] x 6] (force / length, moment / radian, the coupled "
        "terms), from the designer"))
    local_axes: bool = Field(default=False, description="true: in the point's local axes; false (default): global")
    replace: bool = Field(default=True, description="true (default): replace springs the points have; false: add")

    @model_validator(mode="after")
    def _check(self) -> "CoupledP":
        if any(len(r) != 6 for r in self.matrix):
            raise ValueError("matrix: six rows of six values")
        if any(abs(self.matrix[i][j] - self.matrix[j][i]) > 1e-9 * (1 + abs(self.matrix[i][j]))
               for i in range(6) for j in range(6)):
            raise ValueError("matrix must be symmetric")
        if any(self.matrix[i][i] < 0 for i in range(6)):
            raise ValueError("diagonal stiffnesses must not be negative")
        if not self.points and not self.group:
            raise ValueError("give points or group")
        return self


def _k21(m: list[list[float]]) -> list[float]:
    """CSI's 21 terms: the upper triangle column by column - U1U1, U1U2, U2U2, U1U3, U2U3, U3U3, ... R3R3."""
    return [m[i][j] for j in range(6) for i in range(j + 1)]


@action("assign_coupled_springs", "Assign coupled 6 x 6 point springs (the symmetric stiffness matrix with coupling "
        "terms, e.g. a foundation impedance from the geotechnical engineer) to points, in global or local axes. "
        "Answers with the matrix read back.", "Objects", "edit", CoupledP)
def assign_coupled_springs(p: CoupledP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    targets = _objects(sap, "PointObj", p.points, p.group)
    k = _k21(p.matrix)
    plan = {"points": p.group or (p.points or [])[:50], "terms_21": k, "local_axes": p.local_axes,
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_coupled_springs", "assign coupled springs")
    with bridge.units_scope(sap, p.units):
        for n, it in targets:
            api_call("PointObj.SetSpringCoupled", sap.PointObj.SetSpringCoupled, n, list(k), it, p.local_axes,
                     p.replace)
        back, coupled = {}, {}
        for n in (p.points or [])[:20]:
            g = _try(sap, "PointObj.GetSpringCoupled", n, [0.0] * 21) or _try(sap, "PointObj.GetSpringCoupled", n)
            back[n] = [_r(v) for v in as_list(g[0])] if g else None
            # IsSpringCoupled answers return code 1 with False for an uncoupled spring (measured, SAP2000 27.1)
            c = _try(sap, "PointObj.IsSpringCoupled", n)
            coupled[n] = bool(c[0]) if c else False
    out = {**plan, "read_back_21": back, "coupled": coupled, "model_was_unlocked": was_locked,
           **({"snapshot": snap} if snap else {})}
    wrong = {n: v for n, v in back.items()
             if not v or len(v) != len(k) or any(abs(a - b) > 1e-6 * (1 + abs(b)) for a, b in zip(v, k))}
    if wrong:
        out["not_kept_as_given"] = wrong
    return out


class FireP(Params):
    type: Literal["sprayed_perimeter", "sprayed_box", "concrete_encased"] = Field(description=(
        "sprayed on the perimeter | sprayed as a box | concrete encased"))
    thickness: float = Field(gt=0, description="fireproofing thickness")
    perimeter: float = Field(default=0.0, ge=0, description="perimeter (0 = the program works it out)")
    density: float = Field(gt=0, description="weight per volume")
    include_in_self_weight: bool = Field(default=True, description="the fireproofing weight is included")


class FrameExtrasP(_EditP):
    frames: list[str] | None = Field(default=None, max_length=MAX, description="frame names")
    group: str | None = Field(default=None, description="or a group")
    end_skew: list[float] | None = Field(default=None, min_length=2, max_length=2, description=(
        "[[S:[skew at I, skew at J] in degrees]]"))
    fireproofing: FireP | None = Field(default=None, description="[[S:fireproofing on the frames]]")
    load_transfer: bool | None = Field(default=None, description=(
        "[[S:whether loads on the frame transfer to its end points (true = the program's default)]]"))
    column_splice: Literal["none", "story_default", "height"] | None = Field(default=None, description=(
        "[[EF:column splice overwrite: none | story_default (as the story) | height (splice_height above the "
        "floor)]]"))
    splice_height: float | None = Field(default=None, ge=0, description="[[EF:column_splice height: the height]]")

    @model_validator(mode="after")
    def _check(self) -> "FrameExtrasP":
        if all(v is None for v in (self.end_skew, self.fireproofing, self.load_transfer, self.column_splice)):
            raise ValueError("give end_skew, fireproofing, load_transfer and / or column_splice")
        if self.column_splice == "height" and self.splice_height is None:
            raise ValueError("column_splice height needs splice_height")
        if not self.frames and not self.group:
            raise ValueError("give frames or group")
        return self


FIRE_TYPE = {"sprayed_perimeter": 1, "sprayed_box": 2, "concrete_encased": 3}
SPLICE = {"none": 0, "story_default": 1, "height": 2}


@action("assign_frame_extras", "Frame assignments: [[S:end skew angles, fireproofing (type, thickness, density) and "
        "load transfer]][[EF:column splice overwrite]], from the designer. Answers with what reads back.",
        "Objects", "edit", FrameExtrasP,
        fields={"end_skew": "S", "fireproofing": "S", "load_transfer": "S", "column_splice": "EF",
                "splice_height": "EF"})
def assign_frame_extras(p: FrameExtrasP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    targets = _objects(sap, "FrameObj", p.frames, p.group)
    plan = {"frames": p.group or (p.frames or [])[:50], "end_skew": p.end_skew,
            "fireproofing": p.fireproofing.model_dump() if p.fireproofing else None, "load_transfer": p.load_transfer,
            "column_splice": p.column_splice, "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_frame_extras", "assign frame extras")
    fo = sap.FrameObj
    back: dict[str, Any] = {}
    with bridge.units_scope(sap, p.units):
        for n, it in targets:
            if p.end_skew:
                api_call("FrameObj.SetEndSkew", fo.SetEndSkew, n, p.end_skew[0], p.end_skew[1], it)
            if p.fireproofing:
                f = p.fireproofing
                api_call("FrameObj.SetFireproofing", fo.SetFireproofing, n, FIRE_TYPE[f.type], f.thickness,
                         f.perimeter, f.density, f.include_in_self_weight, it)
            if p.load_transfer is not None:
                api_call("FrameObj.SetLoadTransfer", fo.SetLoadTransfer, n, p.load_transfer, it)
            if p.column_splice:
                api_call("FrameObj.SetColumnSpliceOverwrite", fo.SetColumnSpliceOverwrite, n,
                         SPLICE[p.column_splice], p.splice_height or 0.0, it)
        for n in (p.frames or [])[:20]:
            rec: dict[str, Any] = {}
            if p.end_skew:
                g = _try(sap, "FrameObj.GetEndSkew", n)
                rec["end_skew"] = [_r(g[0]), _r(g[1])] if g else None
            if p.fireproofing:
                g = _try(sap, "FrameObj.GetFireproofing", n)
                rec["fireproofing"] = [v if isinstance(v, (bool, str)) else _r(v) for v in g[:5]] if g else None
            if p.load_transfer is not None:
                g = _try(sap, "FrameObj.GetLoadTransfer", n)
                rec["load_transfer"] = bool(g[0]) if g else None
            if p.column_splice:
                g = _try(sap, "FrameObj.GetColumnSpliceOverwrite", n)
                rec["column_splice"] = {"option": int(g[0]), "height": _r(g[1])} if g else None
            back[n] = rec
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    wrong = {}
    for n, rec in back.items():
        if p.end_skew and (not rec.get("end_skew") or any(abs(a - b) > 1e-6 for a, b in zip(rec["end_skew"],
                                                                                          p.end_skew))):
            wrong[n] = rec
        if p.load_transfer is not None and rec.get("load_transfer") not in (None, p.load_transfer):
            wrong[n] = rec
    if wrong:
        out["not_kept_as_given"] = wrong
    return out


class AreaOverP(_EditP):
    areas: list[str] | None = Field(default=None, max_length=MAX, description="area names")
    group: str | None = Field(default=None, description="or a group")
    thickness: list[float] | None = Field(default=None, min_length=3, max_length=40, description=(
        "user thickness overwrite at each corner of the area, in corner order (same number as its corners)"))
    thickness_pattern: str | None = Field(default=None, description="or a joint pattern for the thickness")
    thickness_pattern_factor: float = Field(default=1.0, description="joint pattern scale factor (thickness)")
    remove_thickness: bool = Field(default=False, description="remove the thickness overwrite")
    offsets: list[float] | None = Field(default=None, min_length=3, max_length=40, description=(
        "user joint offsets at each corner (along the area's local 3 axis), in corner order"))
    offset_pattern: str | None = Field(default=None, description="or a joint pattern for the offsets")
    offset_pattern_factor: float = Field(default=1.0, description="joint pattern scale factor (offsets)")
    remove_offsets: bool = Field(default=False, description="remove the joint offsets")

    @model_validator(mode="after")
    def _check(self) -> "AreaOverP":
        t = [self.thickness is not None, self.thickness_pattern is not None, self.remove_thickness]
        o = [self.offsets is not None, self.offset_pattern is not None, self.remove_offsets]
        if sum(t) > 1 or sum(o) > 1:
            raise ValueError("one thickness option and one offset option at most")
        if not any(t) and not any(o):
            raise ValueError("give thickness / thickness_pattern / remove_thickness and / or the offset options")
        if not self.areas and not self.group:
            raise ValueError("give areas or group")
        return self


@action("assign_area_overwrites", "SAP2000 area overwrites from the designer: thickness at each corner (or by a "
        "joint pattern) and joint offsets at each corner (or by a joint pattern), or remove them. Answers with "
        "the values read back.", "Objects", "edit", AreaOverP, programs="S")
def assign_area_overwrites(p: AreaOverP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    targets = _objects(sap, "AreaObj", p.areas, p.group)
    if p.thickness or p.offsets:
        for n, _ in targets:
            if _ == ITEM_GROUP:
                raise CSIValidationError("Corner values need area names (each area has its own corners), not a group.")
            g = _try(sap, "AreaObj.GetPoints", n)
            k = int(g[0]) if g else 0
            for lst, label in ((p.thickness, "thickness"), (p.offsets, "offsets")):
                if lst is not None and len(lst) != k:
                    raise CSIValidationError(f"Area '{n}' has {k} corners; {label} gives {len(lst)} values.")
    plan = {"areas": p.group or (p.areas or [])[:50], "thickness": p.thickness or p.thickness_pattern or (
        "remove" if p.remove_thickness else None), "offsets": p.offsets or p.offset_pattern or (
        "remove" if p.remove_offsets else None), "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_area_overwrites", "assign area overwrites")
    ao = sap.AreaObj
    with bridge.units_scope(sap, p.units):
        for n, it in targets:
            if p.thickness is not None or p.thickness_pattern or p.remove_thickness:
                kind = 0 if p.remove_thickness else (1 if p.thickness_pattern else 2)   # 1 by pattern, 2 per point
                api_call("AreaObj.SetThickness", ao.SetThickness, n, kind, p.thickness_pattern or "",
                         p.thickness_pattern_factor, list(p.thickness or [0.0]), it)
            if p.offsets is not None or p.offset_pattern or p.remove_offsets:
                kind = 0 if p.remove_offsets else (1 if p.offset_pattern else 2)
                api_call("AreaObj.SetOffsets", ao.SetOffsets, n, kind, p.offset_pattern or "",
                         p.offset_pattern_factor, list(p.offsets or [0.0]), it)
        back = {}
        for n in (p.areas or [])[:20]:
            t = _try(sap, "AreaObj.GetThickness", n)
            o = _try(sap, "AreaObj.GetOffsets", n)
            back[n] = {"thickness": {"type": int(t[0]), "values": [_r(v) for v in as_list(t[3])]} if t else None,
                       "offsets": {"type": int(o[0]), "values": [_r(v) for v in as_list(o[3])]} if o else None}
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    wrong = {}
    for n, rec in back.items():
        if p.thickness and (not rec["thickness"] or len(rec["thickness"]["values"]) != len(p.thickness)
                            or any(abs(a - b) > 1e-9 for a, b in zip(rec["thickness"]["values"], p.thickness))):
            wrong[n] = rec
        if p.offsets and (not rec["offsets"] or len(rec["offsets"]["values"]) != len(p.offsets)
                          or any(abs(a - b) > 1e-9 for a, b in zip(rec["offsets"]["values"], p.offsets))):
            wrong[n] = rec
    if wrong:
        out["not_kept_as_given"] = wrong
    return out


CABLE_DIR = {"local_1": 1, "local_2": 2, "local_3": 3, "x": 4, "y": 5, "z": 6, "gravity": 10}


class CableLoadP(_EditP):
    cables: list[str] | None = Field(default=None, max_length=MAX, description="cable names")
    group: str | None = Field(default=None, description="or a group")
    load_pattern: str = Field(description="an existing load pattern")
    load_type: Literal["distributed", "gravity", "temperature", "strain", "target_force", "deformation"] = Field(
        description="distributed (force per length) | gravity (multipliers) | temperature | strain | target_force "
                    "| deformation")
    direction: Literal["local_1", "local_2", "local_3", "x", "y", "z", "gravity"] = Field(
        default="gravity", description="distributed: direction")
    value: float | None = Field(default=None, description=(
        "distributed: force per length | temperature: change | strain: axial strain"))
    gravity_multipliers: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "gravity: [x, y, z] self-weight multipliers"))
    target_force: float | None = Field(default=None, description="target_force: the axial force")
    target_location: float = Field(default=0.5, ge=0, le=1, description="target_force: relative location (0..1)")
    deformation: float | None = Field(default=None, description="deformation: axial elongation (length)")
    replace: bool = Field(default=True, description="replace loads of this pattern on the cable")

    @model_validator(mode="after")
    def _check(self) -> "CableLoadP":
        need = {"distributed": "value", "temperature": "value", "strain": "value",
                "gravity": "gravity_multipliers", "target_force": "target_force", "deformation": "deformation"}
        if getattr(self, need[self.load_type]) is None:
            raise ValueError(f"{self.load_type} needs {need[self.load_type]}")
        if not self.cables and not self.group:
            raise ValueError("give cables or group")
        return self


@action("assign_cable_loads", "SAP2000 cable loads in a load pattern, from the designer: distributed, gravity "
        "multipliers, temperature, strain, target force or deformation. Answers with the calls made.", "Objects",
        "edit", CableLoadP, programs="S")
def assign_cable_loads(p: CableLoadP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    targets = _objects(sap, "CableObj", p.cables, p.group)
    if p.load_pattern not in bridge.name_list(sap, "LoadPatterns"):
        raise CSIValidationError(f"Load pattern '{p.load_pattern}' is not defined.")
    plan = {"cables": p.group or (p.cables or [])[:50], "load_pattern": p.load_pattern, "load_type": p.load_type,
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_cable_loads", "assign cable loads")
    co = sap.CableObj
    with bridge.units_scope(sap, p.units):
        for n, it in targets:
            if p.load_type == "distributed":
                code = CABLE_DIR[p.direction]
                csys = "Local" if code <= 3 else "Global"
                api_call("CableObj.SetLoadDistributed", co.SetLoadDistributed, n, p.load_pattern, 1,
                         code, p.value, csys, p.replace, it)
            elif p.load_type == "gravity":
                gx, gy, gz = p.gravity_multipliers or (0, 0, 0)
                api_call("CableObj.SetLoadGravity", co.SetLoadGravity, n, p.load_pattern, gx, gy, gz, p.replace,
                         "Global", it)
            elif p.load_type == "temperature":
                api_call("CableObj.SetLoadTemperature", co.SetLoadTemperature, n, p.load_pattern, p.value, "",
                         p.replace, it)
            elif p.load_type == "strain":
                api_call("CableObj.SetLoadStrain", co.SetLoadStrain, n, p.load_pattern, p.value, p.replace, "", it)
            elif p.load_type == "target_force":
                api_call("CableObj.SetLoadTargetForce", co.SetLoadTargetForce, n, p.load_pattern,
                         float(p.target_force), float(p.target_location), it)
            else:
                api_call("CableObj.SetLoadDeformation", co.SetLoadDeformation, n, p.load_pattern, float(p.deformation),
                         it)
    _refresh_view(sap)
    return {**plan, "objects_loaded": len(targets), "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


class ConnectP(_EditNoUnitsP):
    operation: Literal["connect", "disconnect"] = Field(description=(
        "connect: points at the same place become one | disconnect: a point shared by objects becomes one point "
        "per object"))
    points: list[str] = Field(min_length=1, max_length=MAX, description="point names")


@action("connect_points", "SAP2000 point connectivity: connect points at the same location into one, or disconnect "
        "a shared point into one point per connected object (e.g. to model a hinge with links). Answers with the "
        "point count before and after. Replaces the current selection with the given points (cleared afterwards).",
        "Objects", "edit", ConnectP, programs="S")
def connect_points(p: ConnectP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    have = set(_names(sap, "PointObj"))
    miss = sorted(set(p.points) - have)
    if miss:
        raise CSIValidationError(f"Points not in the model: {miss[:20]}.")
    plan = {"operation": p.operation, "points": p.points[:50], "points_in_model_before": len(have)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_connect_points", f"{p.operation} points")
    meth = "Connect" if p.operation == "connect" else "Disconnect"
    # EditPoint.Connect / Disconnect act on the SELECTED points; their arguments are outputs (live_825, 7 Dec:
    # passing the names returns 1). The selection is replaced by the given points and cleared afterwards.
    api_call("SelectObj.ClearSelection", sap.SelectObj.ClearSelection)
    for n in p.points:
        api_call("PointObj.SetSelected", sap.PointObj.SetSelected, n, True)
    if p.operation == "connect":
        # Connect also needs the objects at those points selected (live_825, 7 Dec: points alone return 1)
        coll_of = {2: "FrameObj", 3: "CableObj", 4: "TendonObj", 5: "AreaObj", 6: "SolidObj", 7: "LinkObj"}
        for n in p.points:
            c = _try(sap, "PointObj.GetConnectivity", n)
            if c:
                for t, o in zip(as_list(c[1]), as_list(c[2])):
                    if int(t) in coll_of:
                        _try(sap, f"{coll_of[int(t)]}.SetSelected", str(o), True)
    try:
        out_pts = api_call(f"EditPoint.{meth}", getattr(sap.EditPoint, meth), 0, [])
    finally:
        _try(sap, "SelectObj.ClearSelection")
    _refresh_view(sap)
    after = len(_names(sap, "PointObj"))
    res = {**plan, "points_in_model_after": after, "points_returned": [str(x) for x in as_list(out_pts[-1])][:100]
           if out_pts else [], "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    if (p.operation == "disconnect" and after <= len(have)) or (p.operation == "connect" and after > len(have)):
        res["note"] = "the point count did not change as expected: check the points' connectivity in the program"
    return res
