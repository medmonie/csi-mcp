"""Coverage plan phase 5 (Dec 2026): advanced material models. Measured live on SAP2000 27.1,
ETABS 24 and SAFE 24 (tests/live_cov5.py).

define_material_model:
- temperatures (all three): PropMaterial.SetTemp (the temperatures the material's properties are given at), read
  back by GetTemp.
- anisotropic (all three): PropMaterial.SetMPAnisotropic(E[3], U[15], A[6], G[3], Temp) - the directional symmetry
  becomes anisotropic; read back by GetMPAnisotropic. Measured: with fewer than 15 Poisson terms it answers 1.
- coupled_2d / coupled_3d (SAP2000): SetCoupledModelType / SetCoupledModelType3D, eMatCoupledType 1 none, 2 Von
  Mises plasticity, 3 modified Darwin-Pecknold (concrete), 4 Faria damage plasticity. Measured: in 2D steel takes
  1 / 2 and concrete 1 / 3; in 3D concrete takes 1 / 4 and steel only 1; rebar takes none (uniaxial).
- von_mises (SAP2000): SetVonMisesPlasticityParameters (isotropic linear / saturation hardening, kinematic
  hardening). The yield stress is taken only for 'no design' materials; others use their Fy (CSI help, measured).
- damage_plasticity (SAP2000, concrete): SetFariaConcreteDamagePlasticityParameters, read back.
- tendon_relaxation (SAP2000, tendon materials): PropMaterial.TimeDep.SetTendonCEBFIP90 / SetTendonScaleFactors.

Deck sections are left to define_deck_section (area_material.py), which sets and reads every field with
SetDeck_1 / GetDeck_1. The older split calls (SetDeck, SetDeckFilled / Unfilled / SolidSlab and their getters) add
nothing, and GetDeckSolidSlab reads the stud Fu a million times too large (measured again on ETABS 24 / SAFE 24).
Values are the designer's.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, action, bridge
from csi_bridge import CSIValidationError, api_call, as_list, describe_units
from model_read import _names, _try
from modelling import _start_edit
from objects import _EditP

MAT_TYPE = {1: "steel", 2: "concrete", 3: "no_design", 4: "aluminum", 5: "cold_formed", 6: "rebar", 7: "tendon"}
COUPLED = {"none": 1, "von_mises": 2, "darwin_pecknold": 3, "faria": 4}
# measured on SAP2000 27.1: what each material type takes
COUPLED_2D_OK = {"steel": ("none", "von_mises"), "concrete": ("none", "darwin_pecknold")}
COUPLED_3D_OK = {"steel": ("none",), "concrete": ("none", "faria")}


def _r(v: Any) -> float:
    return float(f"{float(v):.10g}")


def _close(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return a == b


class Anisotropic(Params):
    E: list[float] = Field(min_length=3, max_length=3, description="[E1, E2, E3], force / length2")
    poisson: list[float] = Field(min_length=15, max_length=15, description=(
        "[U12, U13, U23, U14, U24, U34, U15, U25, U35, U45, U16, U26, U36, U46, U56]"))
    alpha: list[float] = Field(min_length=6, max_length=6, description="[A1, A2, A3, A12, A13, A23], 1 / temperature")
    G: list[float] = Field(min_length=3, max_length=3, description="[G12, G13, G23], force / length2")


class VonMises(Params):
    isotropic_linear_modulus: float | None = Field(default=None, ge=0, description=(
        "linear isotropic hardening modulus (omit: off)"))
    isotropic_saturation: list[float] | None = Field(default=None, min_length=2, max_length=2, description=(
        "nonlinear isotropic saturation hardening [ultimate stress / yield stress, hardening rate] (omit: off)"))
    kinematic_modulus: float | None = Field(default=None, ge=0, description="linear kinematic hardening modulus")
    yield_stress: float | None = Field(default=None, gt=0, description="'no design' materials only: yield stress")


class Faria(Params):
    beta: float = Field(ge=0, description="plasticity rate parameter")
    biaxial_ratio: float = Field(gt=0, description="biaxial compressive stress ratio fb0 / fc0")
    compression: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "[fc0, An, Bn] (omit: from the material's stress-strain curve)"))
    tension: list[float] | None = Field(default=None, min_length=2, max_length=2, description=(
        "[ft, Ap] (omit: from the stress-strain curve)"))
    zero_tension: bool = Field(default=False, description="tensile strength zero")
    fracture_energy: float | None = Field(default=None, gt=0, description="adjust the tension curve by Gf")


class TendonRelaxation(Params):
    consider: bool = Field(default=True, description="steel relaxation in time-dependent cases")
    cebfip_class: Literal[1, 2] = Field(default=2, description="CEB-FIP 90 relaxation class")
    integration: Literal["full_integration", "dirichlet_series"] = Field(default="dirichlet_series", description=(
        "relaxation integration"))
    series_terms: int = Field(default=5, ge=1, le=20, description="dirichlet_series: terms")
    scale_factor: float | None = Field(default=None, gt=0, description="relaxation scale factor (default 1)")


class MaterialModelP(_EditP):
    material: str = Field(description="an existing material")
    temperature: float = Field(default=0.0, description=(
        "the temperature the values below apply at (one of the material's temperatures)"))
    temperatures: list[float] | None = Field(default=None, min_length=1, max_length=50, description=(
        "the temperatures the material's properties are given at (replaces the list)"))
    anisotropic: Anisotropic | None = Field(default=None, description="anisotropic mechanical properties")
    coupled_2d: Literal["none", "von_mises", "darwin_pecknold"] | None = Field(default=None, description=(
        "[[S:nonlinear coupled model of layered shells: steel none / von_mises, concrete none / darwin_pecknold]]"))
    coupled_3d: Literal["none", "faria"] | None = Field(default=None, description=(
        "[[S:nonlinear coupled model of solids / 3D: concrete none / faria (damage plasticity), steel none]]"))
    von_mises: VonMises | None = Field(default=None, description="[[S:Von Mises plasticity hardening]]")
    damage_plasticity: Faria | None = Field(default=None, description="[[S:Faria damage plasticity (concrete)]]")
    tendon_relaxation: TendonRelaxation | None = Field(default=None, description=(
        "[[S:CEB-FIP 90 time-dependent relaxation (tendon materials)]]"))

    @model_validator(mode="after")
    def _some(self) -> "MaterialModelP":
        keys = ("temperatures", "anisotropic", "coupled_2d", "coupled_3d", "von_mises", "damage_plasticity",
                "tendon_relaxation")
        if all(getattr(self, k) is None for k in keys):
            raise ValueError(f"give one or more of {', '.join(keys)}")
        if self.temperatures and len(set(self.temperatures)) != len(self.temperatures):
            raise ValueError("temperatures: each once")
        return self


def read_material_model(sap: Any, sw: str, name: str, temp: float = 0.0) -> dict[str, Any]:
    out: dict[str, Any] = {}
    t = _try(sap, "PropMaterial.GetTemp", name)
    if t:
        out["temperatures"] = [_r(v) for v in as_list(t[1])]
    a = _try(sap, "PropMaterial.GetMPAnisotropic", name, [], [], [], [], temp)
    if a and as_list(a[0]):
        out["anisotropic"] = {"E": [_r(v) for v in as_list(a[0])], "poisson": [_r(v) for v in as_list(a[1])],
                              "alpha": [_r(v) for v in as_list(a[2])], "G": [_r(v) for v in as_list(a[3])]}
    if sw != "SAP2000":
        return out
    inv = {v: k for k, v in COUPLED.items()}
    c2 = _try(sap, "PropMaterial.GetCoupledModelType", name)
    c3 = _try(sap, "PropMaterial.GetCoupledModelType3D", name)
    out["coupled_2d"] = inv.get(int(c2[0]), int(c2[0])) if c2 else None
    out["coupled_3d"] = inv.get(int(c3[0]), int(c3[0])) if c3 else None
    v = _try(sap, "PropMaterial.GetVonMisesPlasticityParameters", name)
    if v:
        out["von_mises"] = {"isotropic_linear": [bool(v[0]), _r(v[1])],
                            "isotropic_saturation": [bool(v[2]), _r(v[3]), _r(v[4])],
                            "kinematic": [bool(v[5]), _r(v[6])], "yield_stress": _r(v[7])}
    f = _try(sap, "PropMaterial.GetFariaConcreteDamagePlasticityParameters", name, temp)
    if f:
        out["damage_plasticity"] = {"beta": _r(f[0]), "biaxial_ratio": _r(f[1]), "auto_compression": bool(f[2]),
                                    "compression": [_r(f[3]), _r(f[4]), _r(f[5])], "auto_tension": bool(f[6]),
                                    "tension": [_r(f[7]), _r(f[8])], "zero_tension": bool(f[9]),
                                    "fracture_energy_adjustment": bool(f[10]), "fracture_energy": _r(f[11])}
    td = getattr(sap.PropMaterial, "TimeDep", None)
    if td is not None:
        r = _try(sap, "PropMaterial.TimeDep.GetTendonCEBFIP90", name)
        if r:
            out["tendon_relaxation"] = {"consider": bool(r[0]), "cebfip_class": int(r[1]),
                                        "integration": "dirichlet_series" if int(r[2]) == 1 else "full_integration",
                                        "series_terms": int(r[3])}
            s = _try(sap, "PropMaterial.TimeDep.GetTendonScaleFactors", name)
            if s:
                out["tendon_relaxation"]["scale_factor"] = _r(s[0])
    return out


@action("define_material_model", "Advanced material data: the temperatures properties are given at and "
        "anisotropic properties[[S:; coupled nonlinear models (Von Mises, Darwin-Pecknold, Faria damage "
        "plasticity) with their parameters; tendon relaxation (CEB-FIP 90)]]. Answers with the data read back.",
        "Definitions", "edit", MaterialModelP,
        fields={"coupled_2d": "S", "coupled_3d": "S", "von_mises": "S", "damage_plasticity": "S",
                "tendon_relaxation": "S"})
def define_material_model(p: MaterialModelP) -> dict[str, Any]:
    sw = p.software
    sap = bridge.sap_model(sw)
    if p.material not in _names(sap, "PropMaterial"):
        raise CSIValidationError(f"Material '{p.material}' is not defined.")
    if sw != "SAP2000" and any(getattr(p, k) is not None for k in ("coupled_2d", "coupled_3d", "von_mises",
                                                                    "damage_plasticity", "tendon_relaxation")):
        raise CSIValidationError(f"{sw} takes temperatures and anisotropic here; the nonlinear models are SAP2000's.")
    g = _try(sap, "PropMaterial.GetMaterial", p.material)
    kind = MAT_TYPE.get(int(g[0]), "other") if g else "other"
    bad = []
    if p.coupled_2d and p.coupled_2d not in COUPLED_2D_OK.get(kind, ()):
        bad.append(f"coupled_2d {p.coupled_2d} (a {kind} material takes {COUPLED_2D_OK.get(kind, ())})")
    if p.coupled_3d and p.coupled_3d not in COUPLED_3D_OK.get(kind, ()):
        bad.append(f"coupled_3d {p.coupled_3d} (a {kind} material takes {COUPLED_3D_OK.get(kind, ())})")
    if p.damage_plasticity and kind != "concrete":
        bad.append("damage_plasticity is for concrete")
    if p.tendon_relaxation and kind != "tendon":
        bad.append("tendon_relaxation is for tendon materials")
    if p.von_mises and p.von_mises.yield_stress is not None and kind != "no_design":
        bad.append("von_mises yield_stress applies to 'no design' materials only (others use their Fy)")
    if bad:
        raise CSIValidationError("; ".join(bad) + ".")
    plan = {"material": p.material, "material_type": kind, "temperature": p.temperature,
            **p.model_dump(include={"temperatures", "anisotropic", "coupled_2d", "coupled_3d", "von_mises",
                                    "damage_plasticity", "tendon_relaxation"}, exclude_none=True),
            "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    pm = sap.PropMaterial
    t = p.temperature
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_material_model", "set material model data")
        if p.temperatures:
            api_call("PropMaterial.SetTemp", pm.SetTemp, p.material, len(p.temperatures), list(p.temperatures))
        if p.anisotropic:
            a = p.anisotropic
            api_call("PropMaterial.SetMPAnisotropic", pm.SetMPAnisotropic, p.material, list(a.E), list(a.poisson),
                     list(a.alpha), list(a.G), t)
        if p.coupled_2d:
            api_call("PropMaterial.SetCoupledModelType", pm.SetCoupledModelType, p.material, COUPLED[p.coupled_2d], t)
        if p.coupled_3d:
            api_call("PropMaterial.SetCoupledModelType3D", pm.SetCoupledModelType3D, p.material,
                     COUPLED[p.coupled_3d], t)
        if p.von_mises:
            v = p.von_mises
            sat = v.isotropic_saturation or [0.0, 0.0]
            api_call("PropMaterial.SetVonMisesPlasticityParameters", pm.SetVonMisesPlasticityParameters, p.material,
                     v.isotropic_linear_modulus is not None, v.isotropic_linear_modulus or 0.0,
                     v.isotropic_saturation is not None, sat[0], sat[1], v.kinematic_modulus is not None,
                     v.kinematic_modulus or 0.0, v.yield_stress or 0.0, t)
        if p.damage_plasticity:
            f = p.damage_plasticity
            c, tn = f.compression or [0.0, 0.0, 0.0], f.tension or [0.0, 0.0]
            api_call("PropMaterial.SetFariaConcreteDamagePlasticityParameters",
                     pm.SetFariaConcreteDamagePlasticityParameters, p.material, f.beta, f.biaxial_ratio,
                     f.compression is None, c[0], c[1], c[2], f.tension is None, tn[0], tn[1], f.zero_tension,
                     f.fracture_energy is not None, f.fracture_energy or 0.0, t)
        if p.tendon_relaxation:
            r = p.tendon_relaxation
            td = pm.TimeDep
            api_call("PropMaterial.TimeDep.SetTendonCEBFIP90", td.SetTendonCEBFIP90, p.material, r.consider,
                     r.cebfip_class, 1 if r.integration == "dirichlet_series" else 0, r.series_terms, t)
            if r.scale_factor is not None:
                api_call("PropMaterial.TimeDep.SetTendonScaleFactors", td.SetTendonScaleFactors, p.material,
                         r.scale_factor, t)
        back = read_material_model(sap, sw, p.material, t)
    diff: dict[str, Any] = {}
    if p.temperatures and back.get("temperatures") != sorted(_r(x) for x in p.temperatures):
        diff["temperatures"] = [p.temperatures, back.get("temperatures")]
    if p.anisotropic:
        got = back.get("anisotropic") or {}
        for k in ("E", "poisson", "alpha", "G"):
            want = getattr(p.anisotropic, k)
            if len(got.get(k, [])) != len(want) or not all(_close(a, b) for a, b in zip(got[k], want)):
                diff[f"anisotropic.{k}"] = [want, got.get(k)]
    for k in ("coupled_2d", "coupled_3d"):
        if getattr(p, k) and back.get(k) != getattr(p, k):
            diff[k] = [getattr(p, k), back.get(k)]
    if p.damage_plasticity:
        got = back.get("damage_plasticity") or {}
        if not (_close(got.get("beta"), p.damage_plasticity.beta)
                and _close(got.get("biaxial_ratio"), p.damage_plasticity.biaxial_ratio)):
            diff["damage_plasticity"] = got
    if p.tendon_relaxation:
        got = back.get("tendon_relaxation") or {}
        r = p.tendon_relaxation
        if got.get("consider") != r.consider or (r.consider and got.get("cebfip_class") != r.cebfip_class):
            diff["tendon_relaxation"] = got
    out = {**plan, "read_back": back, "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
    if diff:
        out["not_kept_as_given"] = diff
    return out
