"""Coverage plan phase 2, gap G09 (Dec 2026): object assignments that no action reached.

assign_object_extras, one assignment per call on objects (names or a group):
- advanced_local_axes (S points / frames / areas / solids / links; E F links): <Obj>.SetLocalAxesAdvanced with a
  coordinate direction or a user vector for the axis and the plane reference.
- group (E S F points / frames / areas / links / tendons; S cables / solids): <Obj>.SetGroupAssign (add / remove).
- material_temperature (S frames / areas / cables / solids / tendons): <Obj>.SetMatTemp (uniform or by joint pattern).
- special_point (E S F), mass_by_volume / mass_by_weight (E S F), merge_number (S), pressure_pattern /
  delete_pattern_value (S): PointObj.
- curved / straight, delete_fireproofing, delete_pdelta_force (S frames): FrameObj.
- frequency_dependent_property (S links): LinkObj.SetPropertyFD.
Every value comes from the designer; each answer carries what the program reads back.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, action, bridge
from csi_bridge import CSIValidationError, api_call, as_list, describe_units
from model_read import _names, _r, _try
from modelling import _start_edit
from objects import MAX, _EditP

ITEM_OBJECT, ITEM_GROUP = 0, 1
G_BY_LENGTH = {"m": 9.80665, "mm": 9806.65, "cm": 980.665, "ft": 32.174049, "in": 386.088583}
COLL = {"point": "PointObj", "frame": "FrameObj", "area": "AreaObj", "link": "LinkObj", "tendon": "TendonObj",
        "cable": "CableObj", "solid": "SolidObj"}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}

# what -> object type -> program letters
WHAT: dict[str, dict[str, str]] = {
    "advanced_local_axes": {"point": "S", "frame": "S", "area": "S", "solid": "S", "link": "ESF"},
    "group": {"point": "ESF", "frame": "ESF", "area": "ESF", "link": "ESF", "tendon": "ESF", "cable": "S",
              "solid": "S"},
    "material_temperature": {"frame": "S", "area": "S", "cable": "S", "solid": "S", "tendon": "S"},
    "special_point": {"point": "ESF"},
    "mass_by_volume": {"point": "ESF"},
    "mass_by_weight": {"point": "ESF"},
    "merge_number": {"point": "S"},
    "pressure_pattern": {"point": "S"},
    "delete_pattern_value": {"point": "S"},
    "curved": {"frame": "S"},
    "straight": {"frame": "S"},
    "delete_fireproofing": {"frame": "S"},
    "delete_pdelta_force": {"frame": "S"},
    "frequency_dependent_property": {"link": "S"},
    "loaded_group": {"tendon": "S"},       # coverage plan phase 4 (G11): TendonObj.SetLoadedGroup
}
DIRS = {"+X": 1, "-X": -1, "+Y": 2, "-Y": -2, "+Z": 3, "-Z": -3, "+CR": 4, "-CR": -4, "+CA": 5, "-CA": -5,
        "+CZ": 6, "-CZ": -6, "+SR": 7, "-SR": -7, "+SA": 8, "-SA": -8, "+SB": 9, "-SB": -9}
CURVE = {"arc_third_point_name": 1, "arc_third_point": 2, "arc_planar_point_radius": 3,
         "parabola_third_point_name": 4, "parabola_third_point": 5}
RESTRICT = {"all": 0, "zero_negative": 1, "zero_positive": 2}


class AxesRef(Params):
    direction: list[str] | None = Field(default=None, min_length=2, max_length=2, description=(
        "primary and secondary coordinate directions, e.g. ['+Z', '+X'] (+X -X +Y -Y +Z -Z +CR +CA +CZ +SR +SA +SB "
        "and their negatives)"))
    vector: list[float] | None = Field(default=None, min_length=3, max_length=3, description="or a user vector")

    @model_validator(mode="after")
    def _check(self) -> "AxesRef":
        if (self.direction is None) == (self.vector is None):
            raise ValueError("give direction or vector")
        bad = [d for d in self.direction or [] if d not in DIRS]
        if bad:
            raise ValueError(f"directions must be in {', '.join(DIRS)}; not {bad}")
        return self


class ObjectExtrasP(_EditP):
    object_type: Literal["point", "frame", "area", "link", "tendon", "cable", "solid"] = Field(description=(
        "point | frame | area | link | tendon[[S: | cable | solid]]"))
    what: Literal[tuple(WHAT)] = Field(description=(  # type: ignore[valid-type]
        "[[S:advanced_local_axes (points / frames / areas / solids / links) | ]][[EF:advanced_local_axes (links) | ]]"
        "group (add to or remove from a group) | [[S:material_temperature (frames / areas / cables / solids / "
        "tendons) | ]]special_point | mass_by_volume | mass_by_weight (points)[[S: | merge_number | "
        "pressure_pattern | delete_pattern_value (points) | curved | straight | delete_fireproofing | "
        "delete_pdelta_force (frames) | frequency_dependent_property (links) | loaded_group (tendons: the group "
        "of objects the tendon loads)]]"))
    names: list[str] | None = Field(default=None, max_length=MAX, description="object names")
    group: str | None = Field(default=None, description="or a group of objects to assign to")
    active: bool = Field(default=True, description="advanced_local_axes: false removes them")
    axis_reference: AxesRef | None = Field(default=None, description="advanced_local_axes: the axis reference")
    plane_reference: AxesRef | None = Field(default=None, description="advanced_local_axes: the plane reference")
    plane: Literal[12, 13, 21, 23, 31, 32] = Field(default=12, description=(
        "advanced_local_axes: the local plane the plane reference sets (12, 13, 21, 23, 31, 32)"))
    local_axis: Literal[1, 2, 3] = Field(default=1, description="advanced_local_axes: the local axis the axis "
                                         "reference sets (1 for frames, links; 3 for areas, solids, points)")
    coordinate_system: str = Field(default="Global", description="coordinate system of directions and vectors")
    group_name: str | None = Field(default=None, description="group / loaded_group: the group")
    remove: bool = Field(default=False, description="group: remove from the group instead of adding")
    temperature: float | None = Field(default=None, description="material_temperature: the temperature")
    joint_pattern: str | None = Field(default=None, description=(
        "material_temperature: a joint pattern the temperature is multiplied by | pressure_pattern / "
        "delete_pattern_value: the joint pattern"))
    special: bool = Field(default=True, description="special_point: true keeps a point with nothing connected")
    material: str | None = Field(default=None, description="mass_by_volume: the material whose mass per volume is used")
    mass: list[float] | None = Field(default=None, min_length=6, max_length=6, description=(
        "mass_by_volume: volumes U1 U2 U3 R1 R2 R3 (L3, L5) | mass_by_weight: weights (F, F L2)"))
    local: bool = Field(default=True, description="mass: in the point local axes (false = global)")
    replace: bool = Field(default=False, description="mass / pressure_pattern: replace what is there (else add)")
    merge_number: int | None = Field(default=None, ge=0, description="merge_number: points with different numbers "
                                     "are not merged")
    zero_pressure_z: float | None = Field(default=None, description="pressure_pattern: Z where the value is zero")
    unit_weight: float | None = Field(default=None, description="pressure_pattern: weight per volume")
    uniform: float = Field(default=0.0, description="pressure_pattern: added uniform value per area")
    restriction: Literal["all", "zero_negative", "zero_positive"] = Field(default="all", description=(
        "pressure_pattern: values kept"))
    curve: Literal[tuple(CURVE)] = Field(default="arc_third_point", description=(  # type: ignore[valid-type]
        "curved: arc_third_point | arc_third_point_name | arc_planar_point_radius | parabola_third_point | "
        "parabola_third_point_name"))
    point: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "curved: the third point (or the planar point) [x, y, z]"))
    point_name: str | None = Field(default=None, description="curved: an existing point as the third point")
    radius: float = Field(default=0.0, ge=0, description="curved: arc_planar_point_radius radius")
    segments: int = Field(default=8, ge=1, le=1000, description="curved: internal segments")
    fd_property: str | None = Field(default=None, description="frequency_dependent_property: the property or 'None'")

    @model_validator(mode="after")
    def _check(self) -> "ObjectExtrasP":
        if self.object_type not in WHAT[self.what]:
            raise ValueError(f"{self.what} applies to {', '.join(WHAT[self.what])}")
        if not self.names and not self.group:
            raise ValueError("give names or group")
        need = {"group": ["group_name"], "loaded_group": ["group_name"], "material_temperature": ["temperature"], "mass_by_volume": ["material", "mass"],
                "mass_by_weight": ["mass"], "merge_number": ["merge_number"],
                "pressure_pattern": ["joint_pattern", "zero_pressure_z", "unit_weight"],
                "delete_pattern_value": ["joint_pattern"], "frequency_dependent_property": ["fd_property"]}
        miss = [f for f in need.get(self.what, []) if getattr(self, f) is None]
        if miss:
            raise ValueError(f"{self.what} needs {', '.join(miss)}")
        if self.what == "advanced_local_axes" and self.active:
            if not self.plane_reference:
                raise ValueError("advanced_local_axes needs plane_reference (or active false)")
            if self.object_type in ("frame", "area"):
                if self.axis_reference is not None:
                    raise ValueError("frames and areas take only plane_reference (local 1 follows the object)")
            elif not self.axis_reference:
                raise ValueError("advanced_local_axes needs axis_reference (points, solids, links)")
        if self.what == "curved":
            if self.curve.endswith("_name") and not self.point_name:
                raise ValueError(f"{self.curve} needs point_name")
            if not self.curve.endswith("_name") and self.point is None:
                raise ValueError(f"{self.curve} needs point")
            if self.curve == "arc_planar_point_radius" and not self.radius:
                raise ValueError("arc_planar_point_radius needs radius")
        return self


def _targets(sap: Any, coll: str, names: list[str] | None, group: str | None) -> list[tuple[str, int]]:
    if group:
        if group not in bridge.name_list(sap, "GroupDef"):
            raise CSIValidationError(f"Group '{group}' is not defined.")
        return [(group, ITEM_GROUP)]
    miss = sorted(set(names or []) - set(_names(sap, coll)))
    if miss:
        raise CSIValidationError(f"Not in the model: {miss[:20]}.")
    return [(n, ITEM_OBJECT) for n in names or []]


def _ref(r: AxesRef | None) -> tuple[int, list[int], list[float]]:
    if r is None:
        return 1, [3, 1], [0.0, 0.0, 0.0]
    if r.direction:
        return 1, [DIRS[d] for d in r.direction], [0.0, 0.0, 0.0]
    return 3, [3, 1], [float(v) for v in r.vector or []]


def _clean(g: list[Any] | None) -> Any:
    if g is None:
        return None
    out = []
    for v in g:
        if isinstance(v, (list, tuple)):
            out.append([_r(x) for x in as_list(v)])
        else:
            out.append(_r(v))
    return out[0] if len(out) == 1 else out


def _read(sap: Any, p: ObjectExtrasP, coll: str, n: str) -> Any:
    w = p.what
    if w == "advanced_local_axes":
        return _clean(_try(sap, f"{coll}.GetLocalAxesAdvanced", n))
    if w == "group":
        g = _try(sap, f"{coll}.GetGroupAssign", n)
        return [str(x) for x in as_list(g[1])] if g and len(g) > 1 else None
    if w == "material_temperature":
        return _clean(_try(sap, f"{coll}.GetMatTemp", n))
    if w == "special_point":
        return _clean(_try(sap, "PointObj.GetSpecialPoint", n))
    if w in ("mass_by_volume", "mass_by_weight"):
        g = _try(sap, "PointObj.GetMass", n)
        return [_r(x) for x in as_list(g[0])] if g else None
    if w == "merge_number":
        return _clean(_try(sap, "PointObj.GetMergeNumber", n))
    if w in ("pressure_pattern", "delete_pattern_value"):
        return _clean(_try(sap, "PointObj.GetPatternValue", n, p.joint_pattern))
    if w in ("curved", "straight"):
        # FrameObj.GetCurved / GetCurved_1 cannot be called in SAP2000 27.1 (the type library lacks the Name
        # argument, probe_cov2): read the 'Frame Curve Data' table instead
        import tables_p2
        try:
            fields, rows, _ = tables_p2.read_table_csv(sap, "Frame Curve Data")
        except Exception:  # noqa: BLE001
            return None
        mine = [dict(zip(fields, r)) for r in rows if r and r[0] == n]
        return mine[0] if mine else "straight"
    if w == "delete_fireproofing":
        return _clean(_try(sap, "FrameObj.GetFireproofing_1", n))
    if w == "delete_pdelta_force":
        g = _try(sap, "FrameObj.GetPDeltaForce", n)
        return {"count": int(g[0])} if g else None
    if w == "frequency_dependent_property":
        return _clean(_try(sap, "LinkObj.GetPropertyFD", n))
    if w == "loaded_group":
        return _clean(_try(sap, "TendonObj.GetLoadedGroup", n))
    return None


@action("assign_object_extras", "Object assignments beyond the main actions: group membership of any object, "
        "special points and point mass by volume / weight[[S:, advanced local axes, material temperature, point "
        "merge numbers and pressure patterns, curved frames, removal of fireproofing / P-delta force, "
        "frequency-dependent link properties]][[EF:, advanced local axes of links]]. One assignment per call on "
        "names or a group; answers with what reads back.", "Objects", "edit", ObjectExtrasP,
        options={"object_type": {"cable": "S", "solid": "S"},
                 "what": {"material_temperature": "S", "merge_number": "S", "pressure_pattern": "S",
                          "delete_pattern_value": "S", "curved": "S", "straight": "S", "delete_fireproofing": "S",
                          "delete_pdelta_force": "S", "frequency_dependent_property": "S", "loaded_group": "S"}})
def assign_object_extras(p: ObjectExtrasP) -> dict[str, Any]:
    letter = LETTER[p.software]
    progs = WHAT[p.what][p.object_type]
    if letter not in progs:
        raise CSIValidationError(f"{p.what} of {p.object_type} objects is not available in {p.software}.",
                                 hint=f"Available in {', '.join(s for s, c in LETTER.items() if c in progs)}.")
    sap = bridge.sap_model(p.software)
    coll = COLL[p.object_type]
    targets = _targets(sap, coll, p.names, p.group)
    if (p.what == "loaded_group" or p.what == "group" and not p.remove) and \
            p.group_name not in bridge.name_list(sap, "GroupDef"):
        raise CSIValidationError(f"Group '{p.group_name}' is not defined.", hint="Define it with set_group first.")
    plan = {"object_type": p.object_type, "what": p.what, "objects": p.group or (p.names or [])[:50],
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_object_extras", f"assign {p.what}")
    obj = getattr(sap, coll)
    with bridge.units_scope(sap, p.units):
        for n, it in targets:
            w = p.what
            if w == "advanced_local_axes":
                ao, ad, av = _ref(p.axis_reference)
                po, pd, pv = _ref(p.plane_reference)
                if p.object_type in ("frame", "area"):
                    # frames and areas take only the plane reference (local 1 is fixed by the object): type library
                    api_call(f"{coll}.SetLocalAxesAdvanced", obj.SetLocalAxesAdvanced, n, p.active, p.plane, po,
                             p.coordinate_system, pd, ["", ""], pv, it)
                else:
                    api_call(f"{coll}.SetLocalAxesAdvanced", obj.SetLocalAxesAdvanced, n, p.active, ao,
                             p.coordinate_system, ad, ["", ""], av, p.plane, po, p.coordinate_system, pd, ["", ""],
                             pv, it)
            elif w == "group":
                api_call(f"{coll}.SetGroupAssign", obj.SetGroupAssign, n, p.group_name, p.remove, it)
            elif w == "material_temperature":
                api_call(f"{coll}.SetMatTemp", obj.SetMatTemp, n, p.temperature, p.joint_pattern or "", it)
            elif w == "special_point":
                api_call("PointObj.SetSpecialPoint", obj.SetSpecialPoint, n, p.special, it)
            elif w == "mass_by_volume":
                api_call("PointObj.SetMassByVolume", obj.SetMassByVolume, n, p.material, list(p.mass or []), it,
                         p.local, p.replace)
            elif w == "mass_by_weight" and p.software != "SAP2000":
                # ETABS 24 / SAFE 24 store SetMassByWeight values x 1000 in kN-m units (9.81 kN gave a mass of
                # 9810, live_cov2): the mass is the weight / g in the present length units, set with SetMass
                g = G_BY_LENGTH.get(str(describe_units(p.units).get("length", "")).strip())
                if g is None:
                    raise CSIValidationError("mass_by_weight in ETABS / SAFE needs units with a known length unit.",
                                             hint="Give units, e.g. kN_m_C.")
                api_call("PointObj.SetMass", obj.SetMass, n, [float(v) / g for v in p.mass or []], it, p.local,
                         p.replace)
            elif w == "mass_by_weight":
                api_call("PointObj.SetMassByWeight", obj.SetMassByWeight, n, list(p.mass or []), it, p.local,
                         p.replace)
            elif w == "merge_number":
                api_call("PointObj.SetMergeNumber", obj.SetMergeNumber, n, p.merge_number, it)
            elif w == "pressure_pattern":
                api_call("PointObj.SetPatternByPressure", obj.SetPatternByPressure, n, p.joint_pattern,
                         p.zero_pressure_z, p.unit_weight, p.uniform, RESTRICT[p.restriction], it, 0, p.replace)
            elif w == "delete_pattern_value":
                api_call("PointObj.DeletePatternValue", obj.DeletePatternValue, n, p.joint_pattern, it)
            elif w in ("curved", "straight", "delete_fireproofing", "delete_pdelta_force"):
                frames = [n] if it == ITEM_OBJECT else _group_members(sap, n, 2)
                for f in frames:
                    if w == "curved":
                        x, y, z = p.point or [0.0, 0.0, 0.0]
                        api_call("FrameObj.SetCurved", obj.SetCurved, f, CURVE[p.curve], x, y, z,
                                 p.point_name or "", p.radius, p.segments, p.coordinate_system)
                    elif w == "straight":
                        api_call("FrameObj.SetStraight", obj.SetStraight, f)
                    elif w == "delete_fireproofing":
                        api_call("FrameObj.DeleteFireproofing", obj.DeleteFireproofing, f, ITEM_OBJECT)
                    else:
                        api_call("FrameObj.DeletePDeltaForce", obj.DeletePDeltaForce, f, ITEM_OBJECT)
            elif w == "frequency_dependent_property":
                api_call("LinkObj.SetPropertyFD", obj.SetPropertyFD, n, p.fd_property, it)
            elif w == "loaded_group":
                api_call("TendonObj.SetLoadedGroup", obj.SetLoadedGroup, n, p.group_name, it)
        shown = (p.names or [])[:20] if not p.group else _group_members(sap, p.group, _TYPE_CODE[p.object_type])[:20]
        back = {n: _read(sap, p, coll, n) for n in shown}
    return {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}


# GroupDef.GetAssignments object type codes
_TYPE_CODE = {"point": 1, "frame": 2, "cable": 3, "tendon": 4, "area": 5, "solid": 6, "link": 7}


def _group_members(sap: Any, group: str, code: int) -> list[str]:
    g = _try(sap, "GroupDef.GetAssignments", group)
    if not g:
        return []
    return [str(n) for t, n in zip(as_list(g[1]), as_list(g[2])) if int(t) == code]


# --------------------------------------------------------------------------- named definitions (G17)
# Named cable modifier sets are left out: SAP2000 27.1 accepts NamedAssign.ModifierCable.SetModifiers, then on save
# opens a blocking box ("future items that are not supported in this version") and deletes them (live_cov2).

NAMED_KIND = {"frame_modifiers": ("NamedAssign.ModifierFrame", 8, "S"),
              "area_modifiers": ("NamedAssign.ModifierArea", 10, "S"),
              "frame_releases": ("NamedAssign.ReleaseFrame", 0, "S"),
              "rebar_size": ("PropRebar", 0, "S"),
              "point_spring_links": ("PropPointSpring", 0, "EF")}


class SpringLink(Params):
    link: str = Field(description="an existing link property")
    axial_direction: Literal[1, 2, 3, 4, 5, 6] = Field(default=3, description=(
        "the link's axial (local 1) direction: 1-3 = +X / +Y / +Z, 4-6 = -X / -Y / -Z"))
    angle: float = Field(default=0.0, description="the link's local 2 angle (degrees)")


class NamedDefP(_EditP):
    kind: Literal[tuple(NAMED_KIND)] = Field(description=(  # type: ignore[valid-type]
        "[[S:frame_modifiers (8 values: area, as2, as3, torsion, i22, i33, mass, weight) | area_modifiers (10: f11, "
        "f22, f12, m11, m22, m12, v13, v23, mass, weight) | frame_releases "
        "| rebar_size (area, diameter)]][[EF:point_spring_links (links making up a point spring property)]]"))
    name: str = Field(min_length=1, max_length=80, description="the named set / rebar size / point spring property")
    values: list[float] | None = Field(default=None, min_length=2, max_length=10, description=(
        "modifiers in the kind's order; rebar_size: [area, diameter] (current units)"))
    releases_i: list[bool] | None = Field(default=None, min_length=6, max_length=6, description=(
        "frame_releases: released at I [P, V2, V3, T, M2, M3]"))
    releases_j: list[bool] | None = Field(default=None, min_length=6, max_length=6, description="released at J")
    spring_i: list[float] | None = Field(default=None, min_length=6, max_length=6, description=(
        "frame_releases: partial fixity springs at I (0 = none)"))
    spring_j: list[float] | None = Field(default=None, min_length=6, max_length=6, description="springs at J")
    links: list[SpringLink] | None = Field(default=None, min_length=1, max_length=50, description=(
        "point_spring_links: the link properties"))

    @model_validator(mode="after")
    def _check(self) -> "NamedDefP":
        k = self.kind
        if k.endswith("_modifiers") and (not self.values or len(self.values) != NAMED_KIND[k][1]):
            raise ValueError(f"{k} needs values with {NAMED_KIND[k][1]} numbers")
        if k == "rebar_size" and (not self.values or len(self.values) != 2 or min(self.values) <= 0):
            raise ValueError("rebar_size needs values [area, diameter] > 0")
        if k == "frame_releases" and (self.releases_i is None or self.releases_j is None):
            raise ValueError("frame_releases needs releases_i and releases_j")
        if k == "point_spring_links" and not self.links:
            raise ValueError("point_spring_links needs links")
        return self


def _read_named(sap: Any, kind: str, name: str) -> dict[str, Any] | None:
    coll = NAMED_KIND[kind][0]
    if kind.endswith("_modifiers"):
        g = _try(sap, f"{coll}.GetModifiers", name)
        return {"values": [_r(x) for x in as_list(g[0])]} if g else None
    if kind == "frame_releases":
        g = _try(sap, f"{coll}.GetReleases", name)
        return {"releases_i": [bool(x) for x in as_list(g[0])], "releases_j": [bool(x) for x in as_list(g[1])],
                "spring_i": [_r(x) for x in as_list(g[2])], "spring_j": [_r(x) for x in as_list(g[3])]} if g else None
    if kind == "rebar_size":
        g = _try(sap, "PropRebar.GetProp", name)
        return {"values": [_r(g[0]), _r(g[1])]} if g else None
    g = _try(sap, "PropPointSpring.GetLinks", name)
    if not g:
        return None
    return {"links": [{"link": str(a), "axial_direction": int(b), "angle": _r(c)}
                      for a, b, c in zip(as_list(g[1]), as_list(g[2]), as_list(g[3]))]}


@action("define_named_set", "Create or change a named definition objects refer to: [[S:a named frame / area / "
        "cable modifier set, a named frame release set, a rebar size]][[EF:the links of a point spring property]]. "
        "Values from the designer; answers with it read back.", "Definitions", "edit", NamedDefP, programs="ESF",
        options={"kind": {k: v[2] for k, v in NAMED_KIND.items()}})
def define_named_set(p: NamedDefP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        return _named_set(p, sap)


def _named_set(p: NamedDefP, sap: Any) -> dict[str, Any]:
    coll = NAMED_KIND[p.kind][0]
    if p.kind == "point_spring_links":
        have = bridge.name_list(sap, coll)
        if p.name not in have:
            raise CSIValidationError(f"Point spring property '{p.name}' is not defined.", hint=f"Defined: {have[:30]}")
        links = bridge.name_list(sap, "PropLink")
        miss = [x.link for x in p.links or [] if x.link not in links]
        if miss:
            raise CSIValidationError(f"Link properties not defined: {miss}.")
    plan = {"kind": p.kind, "name": p.name, "before": _read_named(sap, p.kind, p.name)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap, was_locked = _start_edit(p, sap, "before_named_set", "define a named set")
    obj = sap
    for part in coll.split("."):
        obj = getattr(obj, part)
    if p.kind.endswith("_modifiers"):
        api_call(f"{coll}.SetModifiers", obj.SetModifiers, p.name, [float(x) for x in p.values or []])
    elif p.kind == "frame_releases":
        api_call(f"{coll}.SetReleases", obj.SetReleases, p.name, list(p.releases_i or []), list(p.releases_j or []),
                 [float(x) for x in p.spring_i or [0.0] * 6], [float(x) for x in p.spring_j or [0.0] * 6])
    elif p.kind == "rebar_size":
        a, d = p.values or [0.0, 0.0]
        api_call("PropRebar.SetProp", obj.SetProp, p.name, float(a), float(d))
    else:
        ls = p.links or []
        api_call("PropPointSpring.SetLinks", obj.SetLinks, p.name, len(ls), [x.link for x in ls],
                 [x.axial_direction for x in ls], [float(x.angle) for x in ls])
    back = _read_named(sap, p.kind, p.name)
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    given = p.model_dump(include={"values", "releases_i", "releases_j"}, exclude_none=True)
    wrong = {k: (back or {}).get(k) for k, v in given.items()
             if not back or k not in back or (k == "values" and any(abs(a - b) > 1e-6 * max(1, abs(b)) for a, b in
                                                                     zip(back[k], v))) or
             (k != "values" and back[k] != v)}
    if p.links and back and [x["link"] for x in back.get("links", [])] != [x.link for x in p.links]:
        wrong["links"] = back.get("links")
    if wrong:
        out["not_kept_as_given"] = wrong
    return out
