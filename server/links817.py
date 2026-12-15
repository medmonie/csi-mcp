"""Roadmap 8.17 (0.30.0): the link property types define_link_property does not cover, link property options and
SAP2000 link loads.

- define_nonlinear_link_property: damper (exponential), bilinear damper, friction-spring damper, linear-exponential
  damper (S), plastic (Wen), multi-linear plastic (kinematic / Takeda / pivot), rubber isolator, friction isolator,
  tension / compression friction isolator (ETABS and SAP2000). Triple pendulum isolators are refused: SAP2000 27.1's
  SetTriplePendulumIsolator returns an error for every input (diag_817).
- set_link_property_options: weight, mass and rotational inertia, P-delta parameters, "defined for" length / area of
  line / area springs. ETABS and SAP2000.
- assign_link_load: deformation load and target force on links (SAP2000).
Every value comes from the designer (D1). Every action: dry_run, snapshot, read-back, not_kept_as_given.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from actions import Params, _dry, action, bridge
from csi_bridge import CSIApiError, CSIValidationError, api_call, as_list, describe_units
from model_read import _try
from modelling import _start_edit, _targets
from objects import GROUP, MAX, _EditP

TOL = 1e-6
DOF = ["U1", "U2", "U3", "R1", "R2", "R3"]

# type -> (Set / Get method suffix, per-direction parameters in API order, scalar parameters in API order, programs)
TYPES: dict[str, tuple[str, list[str], list[str], str]] = {
    "damper": ("Damper", ["k", "c", "c_exp"], [], "ESF"),
    "damper_bilinear": ("DamperBilinear", ["k", "c", "c_yield", "force_limit"], [], "ESF"),
    "damper_friction_spring": ("DamperFrictionSpring", ["k", "k1", "k2", "u0", "us", "direction"], [], "ESF"),
    "damper_linear_exponential": ("DamperLinearExponential", ["k", "c", "c_exp", "force_limit"], [], "S"),
    "plastic_wen": ("PlasticWen", ["k", "yield_force", "ratio", "exp"], [], "ESF"),
    "rubber_isolator": ("RubberIsolator", ["k", "yield_force", "ratio"], [], "ESF"),
    "friction_isolator": ("FrictionIsolator", ["k", "slow", "fast", "rate", "radius"], ["damping"], "ESF"),
    "tc_friction_isolator": ("TCFrictionIsolator", ["k", "slow", "fast", "rate", "radius", "slow_t", "fast_t",
                                                     "rate_t"], ["kt", "dis", "dist", "damping"], "ESF"),
    "multilinear_plastic": ("MultiLinearPlastic", [], [], "ESF"),
    "triple_pendulum": ("TriplePendulumIsolator", [], [], "S"),
}
PARAM_DOC = {
    "k": "nonlinear stiffness (force / length)", "c": "damping coefficient", "c_exp": "damping exponent",
    "c_yield": "bilinear damper: damping coefficient after yield", "force_limit": "force limit",
    "k1": "friction spring: loading stiffness", "k2": "friction spring: unloading stiffness",
    "u0": "friction spring: precompression displacement", "us": "friction spring: stop displacement",
    "direction": "friction spring: CSI direction code (integer)", "yield_force": "yield force",
    "ratio": "post-yield stiffness ratio", "exp": "yielding exponent (Wen)", "slow": "friction coefficient, slow",
    "fast": "friction coefficient, fast", "rate": "rate parameter (time / length)", "radius": "net pendulum radius",
    "slow_t": "tension friction coefficient, slow", "fast_t": "tension friction coefficient, fast",
    "rate_t": "tension rate parameter"}
HYST = {"kinematic": 1, "takeda": 2, "pivot": 3}
HYST_READ = {v: k for k, v in HYST.items()}


def _close(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) <= TOL * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return a == b


class NLDir(Params):
    k: float | None = Field(default=None, description=PARAM_DOC["k"])
    c: float | None = Field(default=None, description=PARAM_DOC["c"])
    c_exp: float | None = Field(default=None, description=PARAM_DOC["c_exp"])
    c_yield: float | None = Field(default=None, description=PARAM_DOC["c_yield"])
    force_limit: float | None = Field(default=None, description=PARAM_DOC["force_limit"])
    k1: float | None = Field(default=None, description=PARAM_DOC["k1"])
    k2: float | None = Field(default=None, description=PARAM_DOC["k2"])
    u0: float | None = Field(default=None, description=PARAM_DOC["u0"])
    us: float | None = Field(default=None, description=PARAM_DOC["us"])
    direction: int | None = Field(default=None, description=PARAM_DOC["direction"])
    yield_force: float | None = Field(default=None, description=PARAM_DOC["yield_force"])
    ratio: float | None = Field(default=None, description=PARAM_DOC["ratio"])
    exp: float | None = Field(default=None, description=PARAM_DOC["exp"])
    slow: float | None = Field(default=None, description=PARAM_DOC["slow"])
    fast: float | None = Field(default=None, description=PARAM_DOC["fast"])
    rate: float | None = Field(default=None, description=PARAM_DOC["rate"])
    radius: float | None = Field(default=None, description=PARAM_DOC["radius"])
    slow_t: float | None = Field(default=None, description=PARAM_DOC["slow_t"])
    fast_t: float | None = Field(default=None, description=PARAM_DOC["fast_t"])
    rate_t: float | None = Field(default=None, description=PARAM_DOC["rate_t"])
    points: list[list[float]] | None = Field(default=None, min_length=2, max_length=500, description=(
        "multilinear_plastic: [[deformation, force], ...] in increasing deformation, through [0, 0]"))
    hysteresis: Literal["kinematic", "takeda", "pivot"] = Field(default="kinematic", description=(
        "multilinear_plastic: hysteresis model"))
    pivot: list[float] | None = Field(default=None, min_length=5, max_length=5, description=(
        "multilinear_plastic pivot model: [alpha1, alpha2, beta1, beta2, eta]"))


class Pendulum(Params):
    k1: float = Field(description="triple pendulum: stiffness of the inner slider (force / length)")
    damping: float = Field(default=0.0, ge=0, description="triple pendulum: damping ratio")
    k: list[float] = Field(min_length=3, max_length=3, description="per surface (outer top, outer bottom, inner): k")
    slow: list[float] = Field(min_length=3, max_length=3, description="per surface: friction coefficient, slow")
    fast: list[float] = Field(min_length=3, max_length=3, description="per surface: friction coefficient, fast")
    rate: list[float] = Field(min_length=3, max_length=3, description="per surface: rate parameter")
    radius: list[float] = Field(min_length=3, max_length=3, description="per surface: radius")
    stop_distance: list[float] = Field(min_length=3, max_length=3, description="per surface: stop distance")
    height_out: float = Field(description="outer height")
    height_in: float = Field(description="inner height")


class NLLinkP(_EditP):
    name: str = Field(min_length=1, description="link property name")
    type: Literal[tuple(TYPES)] = Field(description=(  # type: ignore[valid-type]
        "damper (exponential Maxwell damper) | damper_bilinear | damper_friction_spring | damper_linear_exponential "
        "(SAP2000) | plastic_wen | multilinear_plastic | rubber_isolator | friction_isolator | tc_friction_isolator | "
        "triple_pendulum (refused: SAP2000 27.1's API cannot create it)"))
    stiffness: dict[Literal[tuple(DOF)], float] = Field(default={}, description=(  # type: ignore[valid-type]
        "effective (linear) stiffness per direction used by linear cases, e.g. {'U1': 1000}"))
    damping: dict[Literal[tuple(DOF)], float] = Field(default={}, description=(  # type: ignore[valid-type]
        "effective damping per direction (optional)"))
    fixed: list[Literal[tuple(DOF)]] = Field(default=[], description="rigid directions")  # type: ignore[valid-type]
    nonlinear: dict[Literal[tuple(DOF)], NLDir] = Field(default={}, description=(  # type: ignore[valid-type]
        "the nonlinear directions and their parameters, e.g. {'U1': {'k': 1000, 'yield_force': 10, 'ratio': 0.1, "
        "'exp': 2}}; which parameters a type takes is listed in the help"))
    pendulum: Pendulum | None = Field(default=None, description="triple_pendulum: its parameters")
    tension: dict[str, float] | None = Field(default=None, description=(
        "tc_friction_isolator: {'kt': tension stiffness, 'dis': gap opening, 'dist': tension gap, 'damping': ratio}"))
    friction_damping: float = Field(default=0.0, ge=0, description="friction_isolator: damping ratio")
    shear_distance: list[float] = Field(default=[0.0, 0.0], min_length=2, max_length=2, description=(
        "[dj2, dj3]: distance from end J where the shear deformation is located (U2, U3)"))
    replace: bool = Field(default=False, description="change an existing link property")

    @model_validator(mode="after")
    def _check(self) -> "NLLinkP":
        if self.type == "triple_pendulum":
            # live 29 Nov (diag_817): SAP2000 27.1 PropLink.SetTriplePendulumIsolator returns 1 for every input tried
            # (seven combinations of directions, nonlinear flags, radii and stiffnesses)
            raise ValueError("triple_pendulum is refused: SAP2000 27.1's API refuses to create a triple pendulum "
                             "isolator (SetTriplePendulumIsolator returns an error for every input tried). Define "
                             "it in SAP2000 (Define > Section Properties > Link/Support Properties); the other "
                             "link tools work with it.")
        both = (set(self.stiffness) | set(self.nonlinear)) & set(self.fixed)
        if both:
            raise ValueError(f"a direction is a spring or fixed, not both: {sorted(both)}")
        _, per, _, _ = TYPES[self.type]
        if self.type == "triple_pendulum":
            if self.pendulum is None:
                raise ValueError("triple_pendulum needs pendulum")
        elif not self.nonlinear:
            raise ValueError(f"{self.type} needs at least one nonlinear direction")
        for d, nl in self.nonlinear.items():
            given = {k for k, v in nl.model_dump().items() if v is not None and k not in ("hysteresis", "points",
                                                                                           "pivot")}
            extra = given - set(per)
            if extra:
                raise ValueError(f"{d}: {self.type} does not take {sorted(extra)}; it takes {per}")
            if self.type == "multilinear_plastic":
                pts = nl.points or []
                if not pts or any(len(q) != 2 for q in pts):
                    raise ValueError(f"{d}: multilinear_plastic needs points [[deformation, force], ...]")
                if any(b[0] <= a[0] for a, b in zip(pts, pts[1:])):
                    raise ValueError(f"{d}: deformations must increase")
                if [0.0, 0.0] not in [[float(x), float(y)] for x, y in pts]:
                    raise ValueError(f"{d}: the points must pass through [0, 0]")
                if nl.hysteresis == "pivot" and nl.pivot is None:
                    raise ValueError(f"{d}: the pivot model needs pivot [a1, a2, b1, b2, eta]")
        if self.type == "tc_friction_isolator" and not self.tension:
            raise ValueError("tc_friction_isolator needs tension {'kt', 'dis', 'dist', 'damping'}")
        return self


def _arrays(p: NLLinkP) -> tuple[list[bool], list[bool], list[bool], list[float], list[float]]:
    dof = [d in p.stiffness or d in p.fixed or d in p.nonlinear for d in DOF]
    fixed = [d in p.fixed for d in DOF]
    nl = [d in p.nonlinear for d in DOF]
    ke = [float(p.stiffness.get(d, 0.0)) for d in DOF]
    ce = [float(p.damping.get(d, 0.0)) for d in DOF]
    return dof, fixed, nl, ke, ce


def read_nl_link(sap: Any, name: str, kind: str) -> dict[str, Any] | None:
    meth, per, scal, _ = TYPES[kind]
    out: dict[str, Any] = {"name": name, "type": kind}
    t = _try(sap, "PropLink.GetTypeOAPI", name)
    out["type_code"] = int(t[0]) if t else None
    b6, d6 = [False] * 6, [0.0] * 6
    if kind == "triple_pendulum":
        o = _try(sap, f"PropLink.Get{meth}", name, b6, b6, b6, d6, d6, 0.0, 0.0, [0.0] * 3, [0.0] * 3, [0.0] * 3,
                 [0.0] * 3, [0.0] * 3, [0.0] * 3, 0.0, 0.0, 0.0, 0.0, "", "")
        if not o:
            return None
        dof, fixed, nl, ke, ce = (list(as_list(o[i])) for i in range(5))
        out["pendulum"] = {"k1": float(o[5]), "damping": float(o[6]),
                           **{f: [float(x) for x in as_list(o[7 + i])] for i, f in
                              enumerate(("k", "slow", "fast", "rate", "radius", "stop_distance"))},
                           "height_out": float(o[13]), "height_in": float(o[14])}
        nxt = 15
    else:
        args = [name, b6, b6, b6, d6, d6] + [([0] * 6 if f == "direction" else d6) for f in per] + [0.0] * len(scal)
        o = _try(sap, f"PropLink.Get{meth}", *args, 0.0, 0.0, "", "")
        if not o:
            return None
        dof, fixed, nl, ke, ce = (list(as_list(o[i])) for i in range(5))
        vals = {f: list(as_list(o[5 + i])) for i, f in enumerate(per)}
        out["nonlinear"] = {d: {f: (int(vals[f][j]) if f == "direction" else float(vals[f][j])) for f in per}
                            for j, d in enumerate(DOF) if dof[j] and nl[j]}
        out.update({f: float(o[5 + len(per) + i]) for i, f in enumerate(scal)})
        nxt = 5 + len(per) + len(scal)
        if kind == "multilinear_plastic":
            for j, d in enumerate(DOF):
                if dof[j] and nl[j]:
                    q = _try(sap, "PropLink.GetMultiLinearPoints", name, j + 1, 0, [], [], 0, 0.0, 0.0, 0.0, 0.0,
                             0.0)
                    if q:
                        out["nonlinear"][d] = {
                            "points": [[float(dd), float(f)] for f, dd in zip(as_list(q[1]), as_list(q[2]))],
                            "hysteresis": HYST_READ.get(int(q[3]), int(q[3])),
                            "pivot": [float(x) for x in q[4:9]]}
    out["shear_distance"] = [float(o[nxt]), float(o[nxt + 1])]
    out.update(stiffness={d: float(k) for d, on, fx, k in zip(DOF, dof, fixed, ke) if on and not fx},
               fixed=[d for d, on, fx in zip(DOF, dof, fixed) if on and fx],
               nonlinear_directions=[d for d, on, n in zip(DOF, dof, nl) if on and n],
               damping={d: float(c) for d, on, fx, c in zip(DOF, dof, fixed, ce) if on and not fx and c})
    return out


@action("define_nonlinear_link_property", "Link properties define_link_property does not cover: dampers (exponential, "
        "bilinear, friction spring[[S: , linear exponential]]), plastic (Wen), multi-linear plastic (kinematic / "
        "Takeda / pivot), rubber / friction / tension-compression friction isolators. Effective stiffness for linear "
        "cases, nonlinear parameters per direction (from the designer); read back.", "Definitions",
        "edit", NLLinkP, programs="ESF")
def define_nonlinear_link_property(p: NLLinkP) -> dict[str, Any]:
    meth, per, scal, progs = TYPES[p.type]
    if p.software[0] not in progs:
        raise CSIValidationError(f"{p.type} is a SAP2000 link type; {p.software}'s API does not have it.")
    sap = bridge.sap_model(p.software)
    have = bridge.name_list(sap, "PropLink")
    if p.name.casefold() in {name.casefold() for name in have} and not p.replace:
        raise CSIValidationError(f"Link property '{p.name}' exists.", hint="replace: true changes it.")
    plan = {k: v for k, v in p.model_dump(exclude_defaults=True).items()
            if k not in ("software", "dry_run", "snapshot", "allow_unlock")}
    plan.update(type=p.type, units=describe_units(p.units))
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    dof, fixed, nl, ke, ce = _arrays(p)
    dj2, dj3 = (float(x) for x in p.shear_distance)
    pl = sap.PropLink
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_link_property", "define a nonlinear link property")
        if p.type == "triple_pendulum":
            t = p.pendulum
            assert t is not None
            api_call(f"PropLink.Set{meth}", getattr(pl, f"Set{meth}"), p.name, dof, fixed, nl, ke, ce, t.k1,
                     t.damping, t.k, t.slow, t.fast, t.rate, t.radius, t.stop_distance, t.height_out, t.height_in,
                     dj2, dj3)
        else:
            arrays = []
            for f in per:
                vals = [getattr(p.nonlinear[d], f) if d in p.nonlinear else None for d in DOF]
                arrays.append([int(v or 0) for v in vals] if f == "direction" else [float(v or 0.0) for v in vals])
            scalars = []
            for f in scal:
                if p.type == "friction_isolator":
                    scalars.append(float(p.friction_damping))
                else:
                    scalars.append(float((p.tension or {}).get(f, 0.0)))
            api_call(f"PropLink.Set{meth}", getattr(pl, f"Set{meth}"), p.name, dof, fixed, nl, ke, ce, *arrays,
                     *scalars, dj2, dj3)
            if p.type == "multilinear_plastic":
                for j, d in enumerate(DOF):
                    if d in p.nonlinear:
                        q = p.nonlinear[d]
                        pts = q.points or []
                        pv = q.pivot or [0.0] * 5
                        api_call(f"PropLink.SetMultiLinearPoints({d})", pl.SetMultiLinearPoints, p.name, j + 1,
                                 len(pts), [float(x[1]) for x in pts], [float(x[0]) for x in pts],
                                 HYST[q.hysteresis], *[float(x) for x in pv])
        back = read_nl_link(sap, p.name, p.type)
    differ: list[Any] = []
    if not back:
        differ.append("the property could not be read back")
    else:
        if sorted(back["fixed"]) != sorted(p.fixed):
            differ.append({"fixed": back["fixed"]})
        if sorted(back["nonlinear_directions"]) != sorted(p.nonlinear):
            differ.append({"nonlinear_directions": back["nonlinear_directions"]})
        for d, v in p.stiffness.items():
            if not _close(back["stiffness"].get(d, 0.0), v):
                differ.append({"direction": d, "stiffness": v, "read": back["stiffness"].get(d)})
        for d, nlv in p.nonlinear.items():
            got = back.get("nonlinear", {}).get(d, {})
            for f, v in nlv.model_dump().items():
                if v is None or f in ("hysteresis", "pivot"):
                    continue
                if f == "points":
                    if len(got.get("points", [])) != len(v) or any(
                            not (_close(a[0], b[0]) and _close(a[1], b[1])) for a, b in zip(got.get("points", []), v)):
                        differ.append({"direction": d, "points": v, "read": got.get("points")})
                elif not _close(got.get(f), v):
                    differ.append({"direction": d, f: v, "read": got.get(f)})
            if p.type == "multilinear_plastic" and got.get("hysteresis") != nlv.hysteresis:
                differ.append({"direction": d, "hysteresis": nlv.hysteresis, "read": got.get("hysteresis")})
        if p.type == "triple_pendulum" and p.pendulum:
            gp = back.get("pendulum", {})
            for f, v in p.pendulum.model_dump().items():
                g = gp.get(f)
                if isinstance(v, list):
                    if not g or any(not _close(a, b) for a, b in zip(g, v)):
                        differ.append({f: v, "read": g})
                elif not _close(g, v):
                    differ.append({f: v, "read": g})
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- link property options

class LinkOptP(_EditP):
    name: str = Field(min_length=1, description="an existing link property")
    weight: float | None = Field(default=None, ge=0, description="weight of one link (force)")
    mass: float | None = Field(default=None, ge=0, description="translational mass of one link")
    rotational_inertia: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "rotational mass moments of inertia about local 1, 2, 3"))
    pdelta: list[float] | None = Field(default=None, min_length=4, max_length=4, description=(
        "the four P-delta moment parameters as the program lists them: [M2 at I, M2 at J, M3 at I, M3 at J] "
        "(fractions of P x delta)"))
    defined_for_length: float | None = Field(default=None, ge=0, description=(
        "line springs: the length the property is defined for (0 = per unit length is not used)"))
    defined_for_area: float | None = Field(default=None, ge=0, description=(
        "area springs: the area the property is defined for"))
    acceptance: dict[str, Any] | None = Field(default=None, description=(
        "[[EF:acceptance criteria (performance-based design): {type: force | deformation, symmetric: bool, criteria: "
        "{U1 ... R3: [IO, LS, CP] or [IO, LS, CP, IO-, LS-, CP-]}} - directions left out are inactive]]"))

    @model_validator(mode="after")
    def _check(self) -> "LinkOptP":
        if all(v is None for v in (self.weight, self.mass, self.rotational_inertia, self.pdelta,
                                   self.defined_for_length, self.defined_for_area, self.acceptance)):
            raise ValueError("give weight / mass / rotational_inertia, pdelta and / or defined_for_length / area")
        return self


def read_link_options(sap: Any, name: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    o = _try(sap, "PropLink.GetWeightAndMass", name, 0.0, 0.0, 0.0, 0.0, 0.0)
    if o:
        out.update(weight=float(o[0]), mass=float(o[1]), rotational_inertia=[float(x) for x in o[2:5]])
    o = _try(sap, "PropLink.GetPDelta", name, [0.0] * 4)
    if o:
        out["pdelta"] = [float(x) for x in as_list(o[0])]
    o = _try(sap, "PropLink.GetSpringData", name, 0.0, 0.0)
    if o:
        out.update(defined_for_length=float(o[0]), defined_for_area=float(o[1]))
    o = _try(sap, "PropLink.GetAcceptanceCriteria", name)
    if o and len(o) >= 9:
        act = [bool(x) for x in as_list(o[2])]
        cols = [[float(x) for x in as_list(o[i])] for i in range(3, 9)]
        out["acceptance"] = {"type": {1: "force", 2: "deformation"}.get(int(o[0]), int(o[0])),
                             "symmetric": bool(o[1]),
                             "criteria": {d: [c[i] for c in cols] for i, d in enumerate(DOF) if i < len(act) and act[i]}}
    return out


@action("set_link_property_options", "A link property's weight, mass and rotational inertia, P-delta moment "
        "parameters, and the length / area a line / area spring property is defined for[[EF:, acceptance criteria]] "
        "(values from the designer); read back.", "Definitions",
        "edit", LinkOptP, programs="ESF", fields={"acceptance": "EF"})
def set_link_property_options(p: LinkOptP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    have = bridge.name_list(sap, "PropLink")
    if p.name not in have:
        raise CSIValidationError(f"Link property '{p.name}' is not defined.", hint=f"Defined: {have[:30]}")
    plan = {k: v for k, v in p.model_dump(exclude_none=True).items()
            if k not in ("software", "dry_run", "snapshot", "allow_unlock")}
    plan["units"] = describe_units(p.units)
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    pl = sap.PropLink
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_link_options", "set link property options")
        before = read_link_options(sap, p.name)
        if p.weight is not None or p.mass is not None or p.rotational_inertia is not None:
            ri = p.rotational_inertia or before.get("rotational_inertia", [0.0] * 3)
            api_call("PropLink.SetWeightAndMass", pl.SetWeightAndMass, p.name,
                     float(p.weight if p.weight is not None else before.get("weight", 0.0)),
                     float(p.mass if p.mass is not None else before.get("mass", 0.0)), *[float(x) for x in ri])
        if p.pdelta is not None:
            api_call("PropLink.SetPDelta", pl.SetPDelta, p.name, [float(x) for x in p.pdelta])
        if p.defined_for_length is not None or p.defined_for_area is not None:
            api_call("PropLink.SetSpringData", pl.SetSpringData, p.name,
                     float(p.defined_for_length if p.defined_for_length is not None
                           else before.get("defined_for_length", 0.0)),
                     float(p.defined_for_area if p.defined_for_area is not None
                           else before.get("defined_for_area", 0.0)))
        if p.acceptance is not None:
            a = p.acceptance
            crit = a.get("criteria") or {}
            bad = sorted(set(crit) - set(DOF))
            if bad or a.get("type") not in ("force", "deformation"):
                raise CSIValidationError("acceptance: type force | deformation and criteria by U1 ... R3.")
            vals = [[0.0] * 6 for _ in range(6)]
            for i, d in enumerate(DOF):
                v = [float(x) for x in crit.get(d, [])]
                if v and len(v) not in (3, 6):
                    raise CSIValidationError(f"acceptance {d}: [IO, LS, CP] or six values.")
                if v:
                    v = v if len(v) == 6 else v + v
                    for k in range(6):
                        vals[k][i] = v[k]
            try:
                api_call("PropLink.SetAcceptanceCriteria", pl.SetAcceptanceCriteria, p.name,
                         1 if a["type"] == "force" else 2, bool(a.get("symmetric", True)), [d in crit for d in DOF],
                         *vals)
            except CSIApiError as exc:
                # ETABS 24 / SAFE 24 apply the criteria, then fail to hand the Active array back ("Unable to cast
                # System.Boolean to System.Boolean[]", probe_cov2): the read-back below confirms what was kept
                if "Boolean[]" not in str(exc):
                    raise
        back = read_link_options(sap, p.name)
    differ = []
    for f in ("weight", "mass", "defined_for_length", "defined_for_area"):
        v = getattr(p, f)
        if v is not None and not _close(back.get(f), v):
            differ.append({f: v, "read": back.get(f)})
    for f in ("rotational_inertia", "pdelta"):
        v = getattr(p, f)
        if v is not None and (not back.get(f) or any(not _close(a, b) for a, b in zip(back[f], v))):
            differ.append({f: v, "read": back.get(f)})
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}


# --------------------------------------------------------------------------- link loads (SAP2000)

class LinkLoadP(_EditP):
    link_names: list[str] | None = Field(default=None, max_length=MAX, description="link names")
    group: str | None = GROUP
    load_pattern: str = Field(description="an existing load pattern")
    deformation: dict[Literal[tuple(DOF)], float] | None = Field(default=None, description=(  # type: ignore
        "imposed deformation per direction (link local axes), e.g. {'U1': 0.01}"))
    target_force: dict[Literal[tuple(DOF)], list[float]] | None = Field(default=None, description=(  # type: ignore
        "target force per direction: {'U1': [force, relative distance 0-1 along the link]}; acts in nonlinear "
        "static cases with target-force iteration"))

    @model_validator(mode="after")
    def _check(self) -> "LinkLoadP":
        if (self.deformation is None) == (self.target_force is None):
            raise ValueError("give deformation or target_force (one per call)")
        for d, v in (self.target_force or {}).items():
            if len(v) != 2 or not 0 <= v[1] <= 1:
                raise ValueError(f"{d}: target force is [force, relative distance 0-1]")
        return self


def _read_link_loads(sap: Any, name: str, kind: str) -> list[dict[str, Any]]:
    if kind == "deformation":
        o = _try(sap, "LinkObj.GetLoadDeformation", name, 0, [], [], [], [], [], [], [], [], [], [], [], [], [], [])
        if not o or not int(o[0] or 0):
            return []
        out = []
        for i in range(int(o[0])):
            on = [bool(as_list(o[3 + k])[i]) for k in range(6)]
            vals = [float(as_list(o[9 + k])[i]) for k in range(6)]
            out.append({"pattern": str(as_list(o[2])[i]),
                        "deformation": {d: v for d, f, v in zip(DOF, on, vals) if f}})
        return out
    o = _try(sap, "LinkObj.GetLoadTargetForce", name, 0, [], [], [], [], [], [], [], [], [], [], [], [], [], [], [],
             [], [], [], [], [])
    if not o or not int(o[0] or 0):
        return []
    out = []
    for i in range(int(o[0])):
        on = [bool(as_list(o[3 + k])[i]) for k in range(6)]
        f = [float(as_list(o[9 + k])[i]) for k in range(6)]
        rd = [float(as_list(o[15 + k])[i]) for k in range(6)]
        out.append({"pattern": str(as_list(o[2])[i]),
                    "target_force": {d: [a, b] for d, x, a, b in zip(DOF, on, f, rd) if x}})
    return out


@action("assign_link_load", "[[S: Deformation load or target force on links (link local directions U1-R3), in a "
        "load pattern; read back. SAP2000 27.1 stored a deformation load on a linear link but did not apply it in a "
        "linear static case - check the results.]]", "Loads", "edit",
        LinkLoadP, programs="S")
def assign_link_load(p: LinkLoadP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    pats = bridge.name_list(sap, "LoadPatterns")
    if p.load_pattern not in pats:
        raise CSIValidationError(f"Load pattern '{p.load_pattern}' is not defined.", hint=f"Defined: {pats[:30]}")
    links = _targets(sap, "LinkObj", p.link_names, p.group, "links")
    kind = "deformation" if p.deformation is not None else "target_force"
    plan = {"links": len(links), "first_links": links[:20], "load_pattern": p.load_pattern,
            kind: p.deformation if kind == "deformation" else p.target_force, "units": describe_units(p.units)}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    lo = sap.LinkObj
    with bridge.units_scope(sap, p.units):
        snap, was_locked = _start_edit(p, sap, "before_link_load", "assign link loads")
        for n in links:
            if kind == "deformation":
                d = p.deformation or {}
                api_call("LinkObj.SetLoadDeformation", lo.SetLoadDeformation, n, p.load_pattern,
                         [x in d for x in DOF], [float(d.get(x, 0.0)) for x in DOF])
            else:
                t = p.target_force or {}
                api_call("LinkObj.SetLoadTargetForce", lo.SetLoadTargetForce, n, p.load_pattern,
                         [x in t for x in DOF], [float(t[x][0]) if x in t else 0.0 for x in DOF],
                         [float(t[x][1]) if x in t else 0.0 for x in DOF])
        back = {n: _read_link_loads(sap, n, kind) for n in links[:20]}
    differ = []
    want = p.deformation if kind == "deformation" else p.target_force
    for n, rows in back.items():
        row = next((r for r in rows if r["pattern"] == p.load_pattern), None)
        got = (row or {}).get(kind, {})
        for d, v in (want or {}).items():
            g = got.get(d)
            ok = g is not None and (_close(g, v) if kind == "deformation" else
                                    _close(g[0], v[0]) and _close(g[1], v[1]))
            if not ok:
                differ.append({"link": n, "direction": d, "given": v, "read": g})
    return {**plan, "read_back": back, "not_kept_as_given": differ, "model_was_unlocked": was_locked,
            **({"snapshot": snap} if snap else {})}
