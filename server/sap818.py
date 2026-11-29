"""Roadmap 8.18 (0.29.0): object assignments and loads the CSI verification examples use that the MCP could not set.

- assign_frame_advanced: partial fixity (release springs; E S F), line springs, P-delta force and automatic
  subdivision (SAP2000).
- assign_added_mass: mass per length on frames, mass per area on areas (E S F).
- set_material_orthotropic: directional elastic properties E1-E3, nu12/nu13/nu23, a1-a3, G12/G13/G23 (E S F).
- define_plane_section: plane stress / plane strain and axisymmetric solid (asolid) sections (SAP2000).
- assign_solid_properties: solid local axes, automatic mesh, surface springs (SAP2000).
- assign_special_load: pore pressure (areas / solids), rotate load (asolids), solid surface pressure (temperature refused),
  link / solid gravity load multipliers (SAP2000).
- assign_link_local_axes: link local axis angle (E S F).
Every value comes from the designer (D1). Every action: dry_run, snapshot, read-back, not_kept_as_given.
Codes as the CSI OAPI documents them; confirmed in live_818 (see the CHANGELOG).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from programs import sap2000 as sap_api
from actions import Params, _dry, _refresh_view, action, bridge
from csi_bridge import CSIValidationError, api_call, as_list, describe_units
from model_read import _try
from modelling import _start_edit, _targets
from objects import GROUP, MAX, _EditP

TOL = 1e-6
DOF = ["U1", "U2", "U3", "R1", "R2", "R3"]
SIMPLE = {"both": 1, "compression_only": 2, "tension_only": 3}
SIMPLE_READ = {v: k for k, v in SIMPLE.items()}


def _close(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) <= TOL * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return a == b


def _patterns(sap: Any, name: str) -> None:
    pats = bridge.name_list(sap, "LoadPatterns")
    if name not in pats:
        raise CSIValidationError(f"Load pattern '{name}' is not defined.", hint=f"Defined: {pats[:30]}")


# --------------------------------------------------------------------------- frames

class Spring(Params):
    direction: Literal["U1", "U2", "U3"] = Field(description="local axis the line spring acts along")
    stiffness: float = Field(gt=0, description="stiffness per unit length (force / length / length)")
    behaviour: Literal["both", "compression_only", "tension_only"] = Field(default="both", description=(
        "both (tension and compression) | compression_only | tension_only"))


class PDelta(Params):
    force: float = Field(description="axial force for P-delta / tension stiffening (tension positive)")
    direction: Literal["local_1", "X", "Y", "Z"] = Field(default="local_1", description=(
        "local_1 (along the frame) | X | Y | Z (projected, csys)"))
    csys: str = Field(default="Global", description="coordinate system for X / Y / Z")


class AutoMesh(Params):
    at_points: bool = Field(default=True, description="subdivide at intermediate joints")
    at_lines: bool = Field(default=True, description="subdivide where frames / areas cross")
    segments: int = Field(default=0, ge=0, le=1000, description="at least this many segments (0 = no minimum)")
    max_length: float = Field(default=0.0, ge=0, description="segments at most this long (0 = no limit)")


class FrameAdvP(_EditP):
    frame_names: list[str] | None = Field(default=None, max_length=MAX, description="frames")
    group: str | None = GROUP
    partial_fixity: dict[str, dict[str, float]] | None = Field(default=None, description=(
        "release springs: {'i': {'R3': k}, 'j': {'U2': k}} - each named DOF is released with this spring "
        "(force / length or moment / rad); other releases of the frame are kept"))
    line_spring: Spring | None = Field(default=None, description="[[S: line spring along the frame (local axes)]]")
    pdelta_force: PDelta | None = Field(default=None, description="[[S: P-delta force (tension stiffening)]]")
    auto_mesh: AutoMesh | bool | None = Field(default=None, description=(
        "[[S: automatic subdivision of the analysis model: settings, or false to turn it off]]"))
    replace: bool = Field(default=True, description="line spring / P-delta force replace existing ones")

    @model_validator(mode="after")
    def _check(self) -> "FrameAdvP":
        if not any(v is not None for v in (self.partial_fixity, self.line_spring, self.pdelta_force, self.auto_mesh)):
            raise ValueError("give partial_fixity, line_spring, pdelta_force or auto_mesh")
        for end, d in (self.partial_fixity or {}).items():
            if end not in ("i", "j"):
                raise ValueError("partial_fixity keys: i, j")
            for k, v in d.items():
                if k not in DOF or v < 0:
                    raise ValueError(f"partial_fixity: {k} = {v} (DOF U1..R3, stiffness >= 0)")
        return self


def _frame_adv_read(sap: Any, n: str, sw: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    o = _try(sap, "FrameObj.GetReleases", n, [], [], [], [])
    if o:
        ii, jj, si, sj = (as_list(x) for x in o[:4])
        out["release_springs"] = {
            "i": {DOF[k]: float(si[k]) for k in range(6) if k < len(ii) and ii[k] and float(si[k]) > 0},
            "j": {DOF[k]: float(sj[k]) for k in range(6) if k < len(jj) and jj[k] and float(sj[k]) > 0}}
        out["releases"] = {"i": [DOF[k] for k in range(6) if k < len(ii) and ii[k]],
                           "j": [DOF[k] for k in range(6) if k < len(jj) and jj[k]]}
    if sw == "SAP2000":
        o = _try(sap, "FrameObj.GetSpring", n, 0, [], [], [], [], [], [], [], [], [], [], [], [])
        if o and int(o[0] or 0):
            out["line_springs"] = [{"type": int(as_list(o[1])[i]), "stiffness": float(as_list(o[2])[i]),
                                    "behaviour": SIMPLE_READ.get(int(as_list(o[3])[i]), as_list(o[3])[i]),
                                    "direction": int(as_list(o[6])[i])} for i in range(int(o[0]))]
        # SAP2000 27.1 answers [n, forces, () empty dirs, (None,) csys, 1]: return code 1 although the forces are
        # there (live 29 Nov), so the raw answer is read and the forces are used when the count matches them
        try:
            raw = list(sap.FrameObj.GetPDeltaForce(n, 0, [], [], []))
            o = raw[:-1] if raw and len(as_list(raw[1]) if len(raw) > 1 else []) >= int(raw[0] or 0) else None
        except Exception:  # noqa: BLE001 - optional read
            o = None
        if o and int(o[0] or 0):
            # SAP2000 27.1 returns the forces but an empty direction array and None for the csys
            fs, ds, cs = (list(as_list(o[k]) or []) for k in (1, 2, 3))
            out["pdelta_forces"] = [{"force": float(fs[i]),
                                     "dir": int(ds[i]) if i < len(ds) and ds[i] is not None else None,
                                     "csys": str(cs[i]) if i < len(cs) and cs[i] is not None else None}
                                    for i in range(min(int(o[0]), len(fs)))]
        o = _try(sap, "FrameObj.GetAutoMesh", n, False, False, False, 0, 0.0)
        if o:
            out["auto_mesh"] = {"on": bool(o[0]), "at_points": bool(o[1]), "at_lines": bool(o[2]),
                                "segments": int(o[3]), "max_length": float(o[4])}
    return out


@action("assign_frame_advanced", "Frame assignments for analysis detail: partial fixity (end release springs)[[S:, "
        "line springs along the frame, P-delta force (tension stiffening) and automatic subdivision of the analysis "
        "model]]. Values from the designer. Answers with the assignments read back.", "Objects", "edit", FrameAdvP,
        fields={"line_spring": "S", "pdelta_force": "S", "auto_mesh": "S"})
def assign_frame_advanced(p: FrameAdvP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    frames = _targets(sap, "FrameObj", p.frame_names, p.group, "frames")
    plan = {"frames": len(frames), "first_frames": frames[:20], "partial_fixity": p.partial_fixity,
            "line_spring": p.line_spring.model_dump() if p.line_spring else None,
            "pdelta_force": p.pdelta_force.model_dump() if p.pdelta_force else None,
            "auto_mesh": (p.auto_mesh.model_dump() if isinstance(p.auto_mesh, AutoMesh) else p.auto_mesh),
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    fo = sap.FrameObj
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_frame_advanced", "assign frame advanced")
        for n in frames:
            if p.partial_fixity:
                ii, jj, si, sj = (as_list(x) for x in api_call("FrameObj.GetReleases", fo.GetReleases, n, [], [], [],
                                                                [])[:4])
                ii, jj = [bool(x) for x in ii] or [False] * 6, [bool(x) for x in jj] or [False] * 6
                si, sj = [float(x) for x in si] or [0.0] * 6, [float(x) for x in sj] or [0.0] * 6
                for end, arr, val in (("i", ii, si), ("j", jj, sj)):
                    for k, v in p.partial_fixity.get(end, {}).items():
                        arr[DOF.index(k)] = True
                        val[DOF.index(k)] = float(v)
                api_call("FrameObj.SetReleases", fo.SetReleases, n, ii, jj, si, sj)
            if p.line_spring:
                s = p.line_spring
                # MyType 1 simple spring; SpringLocalOneType 1 = parallel to a local axis; Dir 1..3 = local axis
                api_call("FrameObj.SetSpring", fo.SetSpring, n, 1, s.stiffness, SIMPLE[s.behaviour], "", 1,
                         int(s.direction[1]), 0.0, [0.0, 0.0, 0.0], 0.0, p.replace, "Local")
            if p.pdelta_force:
                f = p.pdelta_force
                d = {"local_1": 0, "X": 1, "Y": 2, "Z": 3}[f.direction]
                api_call("FrameObj.SetPDeltaForce", fo.SetPDeltaForce, n, f.force, d, p.replace, f.csys)
            if p.auto_mesh is not None:
                m = p.auto_mesh if isinstance(p.auto_mesh, AutoMesh) else AutoMesh()
                api_call("FrameObj.SetAutoMesh", fo.SetAutoMesh, n, bool(p.auto_mesh), m.at_points, m.at_lines,
                         m.segments, m.max_length)
        _refresh_view(sap)
        back = {n: _frame_adv_read(sap, n, p.software) for n in frames[:20]}
    differ = []
    for n, b in back.items():
        for end, d in (p.partial_fixity or {}).items():
            for k, v in d.items():
                got = b.get("release_springs", {}).get(end, {}).get(k, 0.0)
                if not _close(got, v):
                    differ.append({"frame": n, "end": end, "dof": k, "given": v, "read": got})
        if p.pdelta_force and not any(_close(x["force"], p.pdelta_force.force) for x in b.get("pdelta_forces", [])):
            differ.append({"frame": n, "pdelta_force": p.pdelta_force.force, "read": b.get("pdelta_forces")})
        if p.line_spring and not any(_close(x["stiffness"], p.line_spring.stiffness) for x in b.get("line_springs", [])):
            differ.append({"frame": n, "line_spring": p.line_spring.stiffness, "read": b.get("line_springs")})
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- added mass

class MassP(_EditP):
    frame_names: list[str] | None = Field(default=None, max_length=MAX, description="frames: mass per length")
    area_names: list[str] | None = Field(default=None, max_length=MAX, description="areas: mass per area")
    group: str | None = Field(default=None, description="a group: its frames and / or areas")
    mass_per_length: float | None = Field(default=None, ge=0, description="frames: mass / length (units' mass)")
    mass_per_area: float | None = Field(default=None, ge=0, description="areas: mass / area (units' mass)")
    replace: bool = Field(default=True, description="replace the existing added mass (false: add to it)")

    @model_validator(mode="after")
    def _check(self) -> "MassP":
        if self.mass_per_length is None and self.mass_per_area is None:
            raise ValueError("give mass_per_length (frames) and / or mass_per_area (areas)")
        return self


@action("assign_added_mass", "Added mass on frames (mass per length) and areas (mass per area), e.g. finishes or "
        "contents for modal / dynamic analysis; it counts when the mass source includes element / added masses. "
        "Values from the designer. Answers with the mass read back. [[E: ETABS 23.2 reads a frame's added mass back "
        "but left it out of the assembled joint masses in a live test (area added mass was included); check the "
        "Mass Summary table.]]", "Objects", "edit", MassP)
def assign_added_mass(p: MassP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    frames = areas = []
    if p.mass_per_length is not None:
        frames = _targets(sap, "FrameObj", p.frame_names, p.group, "frames")
    if p.mass_per_area is not None:
        areas = _targets(sap, "AreaObj", p.area_names, p.group, "areas")
    plan = {"frames": len(frames), "areas": len(areas), "mass_per_length": p.mass_per_length,
            "mass_per_area": p.mass_per_area, "replace": p.replace, "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_added_mass", "assign added mass")
        for n in frames:
            api_call("FrameObj.SetMass", sap.FrameObj.SetMass, n, p.mass_per_length, p.replace)
        for n in areas:
            api_call("AreaObj.SetMass", sap.AreaObj.SetMass, n, p.mass_per_area, p.replace)
        back = {"frames": {n: (_try(sap, "FrameObj.GetMass", n, 0.0) or [None])[0] for n in frames[:20]},
                "areas": {n: (_try(sap, "AreaObj.GetMass", n, 0.0) or [None])[0] for n in areas[:20]}}
    differ = []
    if p.replace:
        differ = [{"object": n, "given": p.mass_per_length, "read": v} for n, v in back["frames"].items()
                  if not _close(v, p.mass_per_length)]
        differ += [{"object": n, "given": p.mass_per_area, "read": v} for n, v in back["areas"].items()
                   if not _close(v, p.mass_per_area)]
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- orthotropic material

class OrthoP(_EditP):
    material: str = Field(description="an existing material")
    E: list[float] = Field(min_length=3, max_length=3, description="E1, E2, E3 (force / area)")
    poisson: list[float] = Field(min_length=3, max_length=3, description="nu12, nu13, nu23")
    thermal: list[float] = Field(default=[0.0, 0.0, 0.0], min_length=3, max_length=3, description="a1, a2, a3")
    G: list[float] = Field(min_length=3, max_length=3, description="G12, G13, G23 (force / area)")
    temperature: float = Field(default=0.0, description="temperature of the property set (0 = the only set)")


@action("set_material_orthotropic", "Make a material orthotropic: E1-E3, Poisson's ratios nu12 / nu13 / nu23, "
        "thermal coefficients and shear moduli G12 / G13 / G23 in the material axes. Values from the designer. "
        "Answers with the properties read back.", "Definitions", "edit", OrthoP)
def set_material_orthotropic(p: OrthoP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    mats = bridge.name_list(sap, "PropMaterial")
    if p.material not in mats:
        raise CSIValidationError(f"Material '{p.material}' is not defined.", hint=f"Defined: {mats[:30]}")
    if any(x <= 0 for x in p.E + p.G):
        raise CSIValidationError("E and G must be positive.")
    plan = {"material": p.material, "E": p.E, "poisson": p.poisson, "thermal": p.thermal, "G": p.G,
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_orthotropic", "set orthotropic material")
        api_call("PropMaterial.SetMPOrthotropic", sap.PropMaterial.SetMPOrthotropic, p.material, list(p.E),
                 list(p.poisson), list(p.thermal), list(p.G), p.temperature)
        o = api_call("PropMaterial.GetMPOrthotropic", sap.PropMaterial.GetMPOrthotropic, p.material, [], [], [], [],
                     p.temperature)
    back = {"E": [float(x) for x in as_list(o[0])], "poisson": [float(x) for x in as_list(o[1])],
            "thermal": [float(x) for x in as_list(o[2])], "G": [float(x) for x in as_list(o[3])]}
    differ = [k for k in ("E", "poisson", "thermal", "G")
              if len(back[k]) != 3 or not all(_close(a, b) for a, b in zip(back[k], getattr(p, k)))]
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- plane / asolid sections

class PlaneSecP(_EditP):
    name: str = Field(description="section name (new, or replace: true)")
    kind: Literal["plane_stress", "plane_strain", "asolid"] = Field(description=(
        "plane_stress | plane_strain (membrane in its plane) | asolid (axisymmetric solid about the csys Z axis)"))
    material: str = Field(description="an existing material")
    thickness: float | None = Field(default=None, gt=0, description="plane: thickness (length)")
    arc: float = Field(default=0.0, ge=0, le=360, description="asolid: arc in degrees (0 = one radian)")
    material_angle: float = Field(default=0.0, description="material angle (degrees)")
    incompatible_modes: bool = Field(default=True, description="incompatible bending modes")
    csys: str = Field(default="Global", description="asolid: coordinate system whose Z axis is the symmetry axis")
    replace: bool = Field(default=False, description="replace an existing section of this name")


@action("define_plane_section", "[[S: Plane stress / plane strain and axisymmetric solid (asolid) area sections: "
        "material, thickness or arc, material angle, incompatible modes. Answers with the section read back.]]",
        "Definitions", "edit", PlaneSecP, programs="S")
def define_plane_section(p: PlaneSecP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    if p.material not in bridge.name_list(sap, "PropMaterial"):
        raise CSIValidationError(f"Material '{p.material}' is not defined.")
    if p.name in bridge.name_list(sap, "PropArea") and not p.replace:
        raise CSIValidationError(f"Area section '{p.name}' exists.", hint="replace: true changes it.")
    if p.kind != "asolid" and p.thickness is None:
        raise CSIValidationError("plane_stress / plane_strain need thickness.")
    plan = {"name": p.name, "kind": p.kind, "material": p.material, "thickness": p.thickness, "arc": p.arc,
            "material_angle": p.material_angle, "incompatible_modes": p.incompatible_modes,
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    pa = sap.PropArea
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_plane_section", "define plane section")
        if p.kind == "asolid":
            api_call("PropArea.SetAsolid", pa.SetAsolid, p.name, p.material, p.material_angle, p.arc,
                     p.incompatible_modes, p.csys)
            o = api_call("PropArea.GetAsolid", pa.GetAsolid, p.name, "", 0.0, 0.0, False, "", 0, "", "")
            back = {"kind": "asolid", "material": o[0], "material_angle": float(o[1]), "arc": float(o[2]),
                    "incompatible_modes": bool(o[3]), "csys": o[4]}
        else:
            api_call("PropArea.SetPlane", pa.SetPlane, p.name, 1 if p.kind == "plane_stress" else 2, p.material,
                     p.material_angle, p.thickness, p.incompatible_modes)
            o = api_call("PropArea.GetPlane", pa.GetPlane, p.name, 0, "", 0.0, 0.0, False, 0, "", "")
            back = {"kind": {1: "plane_stress", 2: "plane_strain"}.get(int(o[0]), o[0]), "material": o[1],
                    "material_angle": float(o[2]), "thickness": float(o[3]), "incompatible_modes": bool(o[4])}
    # SAP2000 27.1 GetAsolid answers arc 0.25 whatever was set (0 and 30 tried live), so the arc is not checked
    differ = [k for k in ("kind", "material", "thickness", "material_angle", "incompatible_modes")
              if k in back and not _close(back[k], plan[k])]
    note = {}
    if p.kind == "asolid":
        note = {"arc_not_confirmed": "SAP2000 27.1 GetAsolid does not return the arc that was set; check it in the "
                                     "program (Define > Section Properties > Area Sections)."}
    return {**plan, "read_back": back, "not_kept_as_given": differ, **note, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- solids

class SolidSpring(Params):
    face: int = Field(ge=1, le=6, description="solid face 1-6")
    stiffness: float = Field(gt=0, description="stiffness per unit area (force / length^3)")
    behaviour: Literal["both", "compression_only", "tension_only"] = "both"
    outward: bool = Field(default=True, description="spring direction: outward normal (true) or inward")


class SolidMesh(Params):
    divisions: list[int] | None = Field(default=None, min_length=3, max_length=3, description="n1, n2, n3")
    max_size: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "largest element size along 1, 2, 3 (length)"))
    restraints_on_edge: bool = False
    restraints_on_face: bool = False

    @model_validator(mode="after")
    def _one(self) -> "SolidMesh":
        if (self.divisions is None) == (self.max_size is None):
            raise ValueError("give divisions or max_size")
        return self


class SolidAssignP(_EditP):
    solid_names: list[str] | None = Field(default=None, max_length=MAX, description="solids")
    group: str | None = GROUP
    local_axes: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "rotations a, b, c (degrees) of the solid's local axes"))
    auto_mesh: SolidMesh | bool | None = Field(default=None, description="automatic mesh, or false to turn it off")
    surface_spring: SolidSpring | None = Field(default=None, description="surface spring on one face")
    replace: bool = Field(default=True, description="surface spring replaces existing ones")

    @model_validator(mode="after")
    def _check(self) -> "SolidAssignP":
        if self.local_axes is None and self.auto_mesh is None and self.surface_spring is None:
            raise ValueError("give local_axes, auto_mesh or surface_spring")
        return self


def _solid_read(sap: Any, n: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    o = _try(sap, "SolidObj.GetLocalAxes", n, 0.0, 0.0, 0.0, False)
    if o:
        out["local_axes"] = [float(o[0]), float(o[1]), float(o[2])]
    o = _try(sap, "SolidObj.GetAutoMesh", n, 0, 0, 0, 0, 0.0, 0.0, 0.0, False, False)
    if o:
        out["auto_mesh"] = {"type": int(o[0]), "divisions": [int(o[1]), int(o[2]), int(o[3])],
                            "max_size": [float(o[4]), float(o[5]), float(o[6])]}
    o = _try(sap, "SolidObj.GetSpring", n, 0, [], [], [], [], [], [], [], [], [], [], [], [], [])
    if o and int(o[0] or 0):
        out["surface_springs"] = [{"stiffness": float(as_list(o[2])[i]), "face": int(as_list(o[5])[i]),
                                   "behaviour": SIMPLE_READ.get(int(as_list(o[3])[i]), as_list(o[3])[i]),
                                   "outward": bool(as_list(o[8])[i])} for i in range(int(o[0]))]
    return out


@action("assign_solid_properties", "[[S: Solid assignments: local axes, automatic mesh (divisions or maximum size) "
        "and surface springs on a face. Values from the designer. Answers with the assignments read back.]]",
        "Objects", "edit", SolidAssignP, programs="S")
def assign_solid_properties(p: SolidAssignP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    solids = _targets(sap, "SolidObj", p.solid_names, p.group, "solids")
    plan = {"solids": len(solids), "first_solids": solids[:20], "local_axes": p.local_axes,
            "auto_mesh": p.auto_mesh.model_dump() if isinstance(p.auto_mesh, SolidMesh) else p.auto_mesh,
            "surface_spring": p.surface_spring.model_dump() if p.surface_spring else None,
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    so = sap.SolidObj
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_solid_assign", "assign solid properties")
        for n in solids:
            if p.local_axes is not None:
                api_call("SolidObj.SetLocalAxes", so.SetLocalAxes, n, *p.local_axes)
            if p.auto_mesh is not None:
                if p.auto_mesh is False:
                    api_call("SolidObj.SetAutoMesh", so.SetAutoMesh, n, 0)
                else:
                    m = p.auto_mesh if isinstance(p.auto_mesh, SolidMesh) else SolidMesh(divisions=[2, 2, 2])
                    if m.divisions:
                        api_call("SolidObj.SetAutoMesh", so.SetAutoMesh, n, 1, *m.divisions, 0.0, 0.0, 0.0,
                                 m.restraints_on_edge, m.restraints_on_face)
                    else:
                        api_call("SolidObj.SetAutoMesh", so.SetAutoMesh, n, 2, 2, 2, 2, *m.max_size,
                                 m.restraints_on_edge, m.restraints_on_face)
            if p.surface_spring:
                s = p.surface_spring
                # MyType 1 simple; SpringLocalOneType 2 = normal to the face (1 would be parallel to a local axis,
                # which left the cube free vertically in the live test); Dir unused for type 2
                api_call("SolidObj.SetSpring", so.SetSpring, n, 1, s.stiffness, SIMPLE[s.behaviour], "", s.face, 2,
                         0, s.outward, [0.0, 0.0, 0.0], 0.0, p.replace, "Local")
        _refresh_view(sap)
        back = {n: _solid_read(sap, n) for n in solids[:20]}
    differ = []
    for n, b in back.items():
        if p.local_axes is not None and not all(_close(a, c) for a, c in zip(b.get("local_axes", []), p.local_axes)):
            differ.append({"solid": n, "local_axes": p.local_axes, "read": b.get("local_axes")})
        if p.surface_spring and not any(_close(x["stiffness"], p.surface_spring.stiffness) and
                                        x["face"] == p.surface_spring.face for x in b.get("surface_springs", [])):
            differ.append({"solid": n, "surface_spring": p.surface_spring.model_dump(), "read": b.get("surface_springs")})
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- special loads

class SpecialLoadP(_EditP):
    load_type: Literal["pore_pressure", "rotate", "solid_surface_pressure", "solid_temperature", "gravity"] = Field(
        description=("pore_pressure (areas: plane / asolid, or solids; value x joint pattern) | rotate (asolid areas: "
                     "angular velocity, rad / time) | solid_surface_pressure (face, value x joint pattern) | "
                     "solid_temperature (refused: SAP2000 27.1 cannot analyse it, see below) | gravity (links / solids: "
                     "acceleration multipliers x, y, z of their own weight)"))
    object_type: Literal["area", "solid", "link"] = Field(description="the objects loaded")
    names: list[str] | None = Field(default=None, max_length=MAX, description="object names")
    group: str | None = GROUP
    load_pattern: str = Field(description="an existing load pattern")
    value: float | None = Field(default=None, description="the value (not gravity)")
    joint_pattern: str | None = Field(default=None, description=(
        "pore pressure / surface pressure / temperature: joint pattern multiplying the value (omit = uniform)"))
    face: int | None = Field(default=None, ge=1, le=6, description="solid_surface_pressure: face 1-6")
    multipliers: list[float] | None = Field(default=None, min_length=3, max_length=3, description="gravity: x, y, z")
    replace: bool = True

    @model_validator(mode="after")
    def _check(self) -> "SpecialLoadP":
        if self.load_type == "solid_temperature":
            # live 29 Nov (diag_818, five variants): SolidObj.SetLoadTemperature returns 0 and the load is stored,
            # but every analysis then stops on "Error in creating Analysis Model - Solid Load Assigns" (with or
            # without auto mesh, a joint pattern or a thermal coefficient) while the API still reports success
            raise ValueError("solid_temperature is refused: SAP2000 27.1 stores a solid temperature load set "
                             "through the API, but then cannot create the analysis model ('Error in creating "
                             "Analysis Model - Solid Load Assigns', a message that stops the run) although the API "
                             "reports success. Assign it in SAP2000 itself (Assign > Solid Loads > Temperature) "
                             "and check that the model still runs.")
        need = {"pore_pressure": ("area", "solid"), "rotate": ("area",), "solid_surface_pressure": ("solid",),
                "solid_temperature": ("solid",), "gravity": ("link", "solid")}[self.load_type]
        if self.object_type not in need:
            raise ValueError(f"{self.load_type} applies to {need}")
        if self.load_type == "gravity":
            if self.multipliers is None:
                raise ValueError("gravity needs multipliers")
        elif self.value is None:
            raise ValueError("give value")
        if self.load_type == "solid_surface_pressure" and self.face is None:
            raise ValueError("solid_surface_pressure needs face")
        if self.joint_pattern and self.load_type in ("rotate", "gravity"):
            raise ValueError("joint_pattern applies to pore pressure, surface pressure and temperature")
        return self


COLL = {"area": "AreaObj", "solid": "SolidObj", "link": "LinkObj"}


def _special_read(sap: Any, coll: str, method: str, n: str, value_at: int) -> list[dict[str, Any]]:
    args = {"GetLoadPorePressure": (0, [], [], [], []), "GetLoadRotate": (0, [], [], []),
            "GetLoadSurfacePressure": (0, [], [], [], [], []), "GetLoadTemperature": (0, [], [], [], [])}[method]
    o = _try(sap, f"{coll}.{method}", n, *args)
    if not o or not int(o[0] or 0):
        return []
    cols = [as_list(x) for x in o[1:]]
    return [{"pattern": str(cols[1][i]), "value": float(cols[value_at][i]),
             **({"face": int(cols[2][i])} if method == "GetLoadSurfacePressure" else {}),
             **({"joint_pattern": str(cols[-1][i])} if method != "GetLoadRotate" else {})}
            for i in range(int(o[0]))]


@action("assign_special_load", "[[S: Loads of planes, asolids, solids and links: pore pressure, rotate (asolid "
        "angular velocity), solid surface pressure (optionally x a joint pattern; solid temperature is refused - SAP2000 "
        "27.1 cannot analyse it when set through the API), gravity "
        "multipliers on links / solids. Values from the designer. Answers with the loads read back.]]", "Loads",
        "edit", SpecialLoadP, programs="S")
def assign_special_load(p: SpecialLoadP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    _patterns(sap, p.load_pattern)
    if p.joint_pattern and p.joint_pattern not in sap_api.pattern_names(sap):
        raise CSIValidationError(f"Joint pattern '{p.joint_pattern}' is not defined.",
                                 hint="Create it with define_joint_pattern.")
    coll = COLL[p.object_type]
    objs = _targets(sap, coll, p.names, p.group, p.object_type + "s")
    plan = {"load_type": p.load_type, "objects": len(objs), "first_objects": objs[:20], "load_pattern": p.load_pattern,
            "value": p.value, "joint_pattern": p.joint_pattern, "face": p.face, "multipliers": p.multipliers,
            "replace": p.replace, "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    obj = getattr(sap, coll)
    jp = p.joint_pattern or ""
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_special_load", "assign special load")
        for n in objs:
            if p.load_type == "pore_pressure":
                api_call(f"{coll}.SetLoadPorePressure", obj.SetLoadPorePressure, n, p.load_pattern, p.value, jp,
                         p.replace)
            elif p.load_type == "rotate":
                api_call("AreaObj.SetLoadRotate", obj.SetLoadRotate, n, p.load_pattern, p.value, p.replace)
            elif p.load_type == "solid_surface_pressure":
                api_call("SolidObj.SetLoadSurfacePressure", obj.SetLoadSurfacePressure, n, p.load_pattern, p.face,
                         p.value, jp, p.replace)
            elif p.load_type == "solid_temperature":
                api_call("SolidObj.SetLoadTemperature", obj.SetLoadTemperature, n, p.load_pattern, p.value, jp,
                         p.replace)
            else:
                api_call(f"{coll}.SetLoadGravity", obj.SetLoadGravity, n, p.load_pattern, *p.multipliers, p.replace)
        method, at = {"pore_pressure": ("GetLoadPorePressure", 2), "rotate": ("GetLoadRotate", 2),
                      "solid_surface_pressure": ("GetLoadSurfacePressure", 3),
                      "solid_temperature": ("GetLoadTemperature", 2)}.get(p.load_type, (None, 0))
        back = {n: _special_read(sap, coll, method, n, at) for n in objs[:20]} if method else None
    differ = []
    if back is not None:
        for n, rows in back.items():
            if not any(r["pattern"] == p.load_pattern and _close(r["value"], p.value) for r in rows):
                differ.append({"object": n, "given": p.value, "read": rows})
    return {**plan, "read_back": back if back is not None else "gravity multipliers: no getter used",
            "not_kept_as_given": differ, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- link local axes

class LinkAxesP(_EditP):
    link_names: list[str] | None = Field(default=None, max_length=MAX, description="links")
    group: str | None = GROUP
    angle: float = Field(description="rotation of local axes 2-3 about axis 1 (degrees)")


@action("assign_link_local_axes", "Rotate link local axes 2-3 about axis 1 by an angle (degrees). Answers with the "
        "angle read back.", "Objects", "edit", LinkAxesP)
def assign_link_local_axes(p: LinkAxesP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    links = _targets(sap, "LinkObj", p.link_names, p.group, "links")
    plan = {"links": len(links), "first_links": links[:20], "angle": p.angle}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_link_axes", "assign link local axes")
        for n in links:
            api_call("LinkObj.SetLocalAxes", sap.LinkObj.SetLocalAxes, n, p.angle)
        back = {n: (_try(sap, "LinkObj.GetLocalAxes", n, 0.0, False) or [None])[0] for n in links[:20]}
    differ = [{"link": n, "read": v} for n, v in back.items() if not _close(v, p.angle)]
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}
