r"""check_model / fix_model (0.36.0): the programs' Check Model is not in the API of ETABS, SAP2000 or SAFE (no
method in the 24 / 27 type libraries), so the MCP checks the geometry itself, from the object coordinates:

- duplicate joints (closer than the tolerance), free joints (nothing connected), zero-length frames,
  duplicate / overlapping frames, duplicate and degenerate areas, warped and badly shaped areas;
- junctions: a joint on the span of a frame or on the edge of an area that is not one of its own joints, and frames
  that cross without a joint. Whether the analysis connects them anyway is reported per object: ETABS / SAFE mesh
  frames and floors at intersections themselves; SAP2000 only where the frame's / area's automatic mesh says so
  (FrameObj.GetAutoMesh at points / lines, AreaObj.GetAutoMesh points on edges or an edge constraint).

fix_model applies only the fixes named, after a dry run shows them, and checks again.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Literal

from pydantic import Field

from actions import Params, SOFTWARE, UNITS, _dry, _refresh_view, action, bridge
from csi_bridge import CSIApiError, Software, UnitPreset, api_call, as_list, describe_units
from model_read import _names, _try, read_areas, read_frames, read_points
from modelling import _start_edit
from objects import _EditP

Pt = tuple[float, float, float]
CAP = 200                       # findings listed per kind (the counts are complete)


# --------------------------------------------------------------------------- vector helpers

def _sub(a: Pt, b: Pt) -> Pt:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _dot(a: Pt, b: Pt) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Pt, b: Pt) -> Pt:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _norm(a: Pt) -> float:
    return math.sqrt(_dot(a, a))


def _on_segment(p: Pt, a: Pt, b: Pt, tol: float) -> float | None:
    """Distance from a along a-b of p when p lies on the segment's interior (farther than tol from both ends)."""
    ab = _sub(b, a)
    L = _norm(ab)
    if L <= 2 * tol:
        return None
    t = _dot(_sub(p, a), ab) / L
    if t <= tol or t >= L - tol:
        return None
    foot = (a[0] + ab[0] * t / L, a[1] + ab[1] * t / L, a[2] + ab[2] * t / L)
    return t if _norm(_sub(p, foot)) <= tol else None


def _seg_cross(a: Pt, b: Pt, c: Pt, d: Pt, tol: float) -> tuple[float, float, Pt] | None:
    """Interior crossing of segments a-b and c-d (closest points within tol, inside both): (s on ab, t on cd, point)."""
    u, v, w = _sub(b, a), _sub(d, c), _sub(a, c)
    A, B, C, D, E = _dot(u, u), _dot(u, v), _dot(v, v), _dot(u, w), _dot(v, w)
    den = A * C - B * B
    if den <= 1e-12 * A * C or A == 0 or C == 0:
        return None                         # parallel: overlap is checked separately
    s, t = (B * E - C * D) / den, (A * E - B * D) / den
    La, Lc = math.sqrt(A), math.sqrt(C)
    if not (tol < s * La < La - tol and tol < t * Lc < Lc - tol):
        return None
    p = (a[0] + u[0] * s, a[1] + u[1] * s, a[2] + u[2] * s)
    q = (c[0] + v[0] * t, c[1] + v[1] * t, c[2] + v[2] * t)
    return (s * La, t * Lc, p) if _norm(_sub(p, q)) <= tol else None


def _r(v: float) -> float:
    return round(float(v), 6)


class _Hash:
    """Spatial hash of boxes, for neighbour searches in large models."""

    def __init__(self, cell: float) -> None:
        self.cell, self.cells = max(cell, 1e-9), defaultdict(list)

    def _keys(self, lo: Pt, hi: Pt):
        c = self.cell
        r = [range(math.floor(lo[k] / c), math.floor(hi[k] / c) + 1) for k in range(3)]
        if len(r[0]) * len(r[1]) * len(r[2]) > 4000:       # a very long object: index it coarsely
            return [("big",)]
        return [(i, j, k) for i in r[0] for j in r[1] for k in r[2]]

    def add(self, item: Any, lo: Pt, hi: Pt) -> None:
        for k in self._keys(lo, hi):
            self.cells[k].append(item)

    def near(self, lo: Pt, hi: Pt) -> set:
        out = set(self.cells.get(("big",), []))
        for k in self._keys(lo, hi):
            out.update(self.cells.get(k, []))
        return out


def _box(pts: list[Pt], pad: float) -> tuple[Pt, Pt]:
    return (tuple(min(p[k] for p in pts) - pad for k in range(3)),
            tuple(max(p[k] for p in pts) + pad for k in range(3)))


# --------------------------------------------------------------------------- the check

def merge_tolerance(sap: Any) -> float | None:
    o = _try(sap, "GetMergeTol")
    try:
        v = float(o[0]) if isinstance(o, (list, tuple)) else float(o)
        return v if v > 0 else None
    except (TypeError, ValueError, IndexError):
        return None


def run_checks(sap: Any, sw: str, tol: float, slender: float = 10.0) -> dict[str, Any]:
    pts = read_points(sap, sw)
    xyz: dict[str, Pt] = {q["name"]: (q["x"], q["y"], q["z"]) for q in pts}
    frames = read_frames(sap, sw, xyz)
    areas = read_areas(sap, sw, xyz)
    frames = [f for f in frames if f["section"] != "None"] if sw != "SAP2000" else frames
    for f in frames:                              # read_frames rounds; use the point coordinates
        f["a"] = xyz.get(f["point1"], (f["x1"], f["y1"], f["z1"]))
        f["b"] = xyz.get(f["point2"], (f["x2"], f["y2"], f["z2"]))
    for a in areas:
        a["pts"] = a["points"].split()
        a["xyz"] = [xyz[n] for n in a["pts"] if n in xyz]
    links: list[tuple[str, str, str]] = []
    for n in _names(sap, "LinkObj"):
        o = _try(sap, "LinkObj.GetPoints", n, "", "")
        if o:
            links.append((n, str(o[0]), str(o[1])))
    out: dict[str, Any] = {"tolerance": tol, "counts": {"points": len(pts), "frames": len(frames),
                                                       "areas": len(areas), "links": len(links)}}

    # duplicate joints
    h = _Hash(max(tol * 4, 1e-6))
    for n, p in xyz.items():
        h.add(n, p, p)
    rep: dict[str, str] = {}
    clusters: list[list[str]] = []
    for n in sorted(xyz, key=lambda s: (len(s), s)):
        if n in rep:
            continue
        p = xyz[n]
        group = [m for m in h.near(*_box([p], tol)) if m not in rep and _norm(_sub(xyz[m], p)) <= tol]
        group = sorted(set(group) | {n}, key=lambda s: (len(s), s))
        for m in group:
            rep[m] = group[0]
        if len(group) > 1:
            clusters.append(group)
    out["duplicate_joints"] = [{"keep": g[0], "duplicates": g[1:], "xyz": [_r(c) for c in xyz[g[0]]],
                                "spread": _r(max(_norm(_sub(xyz[m], xyz[g[0]])) for m in g))} for g in clusters]

    # free joints
    used = {f["point1"] for f in frames} | {f["point2"] for f in frames} | {n for a in areas for n in a["pts"]} | \
        {p for _, i, j in links for p in (i, j)}
    rest = {q["name"]: q["restraint"] for q in pts}
    free = []
    for n in xyz:
        if n in used:
            continue
        c = _try(sap, "PointObj.GetConnectivity", n)           # cables, tendons, solids (SAP2000)
        if c and int(c[0] or 0) > 0:
            continue
        spring = _try(sap, "PointObj.GetSpring", n, [0.0] * 6)
        has_spring = bool(spring) and any(abs(float(k)) > 0 for k in as_list(spring[0] if len(spring) else []))
        load = _try(sap, "PointObj.GetLoadForce", n)
        has_load = bool(load) and int(load[0] or 0) > 0
        free.append({"point": n, "xyz": [_r(c_) for c_ in xyz[n]], "restraint": rest.get(n, ""),
                     "spring": has_spring, "loaded": has_load,
                     "deletable": not (rest.get(n) or has_spring or has_load)})
    out["free_joints"] = free

    # frames
    out["zero_length_frames"] = [{"frame": f["name"], "length": _r(_norm(_sub(f["b"], f["a"])))}
                                 for f in frames if _norm(_sub(f["b"], f["a"])) <= tol]
    good = [f for f in frames if _norm(_sub(f["b"], f["a"])) > tol]
    seen: dict[tuple[str, str], str] = {}
    dups = []
    for f in good:
        k = tuple(sorted((rep.get(f["point1"], f["point1"]), rep.get(f["point2"], f["point2"]))))
        if k in seen:
            first = next(g for g in good if g["name"] == seen[k])
            dups.append({"frame": f["name"], "same_as": seen[k], "same_section": first["section"] == f["section"]})
        else:
            seen[k] = f["name"]
    out["duplicate_frames"] = dups
    dupset = {d["frame"] for d in dups}
    lens = sorted(_norm(_sub(f["b"], f["a"])) for f in good) or [1.0]
    fh = _Hash(max(lens[len(lens) // 2], tol * 10))
    for i, f in enumerate(good):
        fh.add(i, *_box([f["a"], f["b"]], tol))
    overlap, cross = [], []
    for i, f in enumerate(good):
        if f["name"] in dupset:
            continue
        a, b = f["a"], f["b"]
        L = _norm(_sub(b, a))
        for j in fh.near(*_box([a, b], tol)):
            if j <= i or good[j]["name"] in dupset:
                continue
            g = good[j]
            c, d = g["a"], g["b"]
            # collinear overlap: both ends of g on the line of f, overlapping length > tol
            ab = _sub(b, a)
            dist_line = lambda p: _norm(_cross(_sub(p, a), ab)) / L  # noqa: E731
            if dist_line(c) <= tol and dist_line(d) <= tol:
                t1, t2 = sorted((_dot(_sub(c, a), ab) / L, _dot(_sub(d, a), ab) / L))
                ov = min(L, t2) - max(0.0, t1)
                if ov > tol:
                    overlap.append({"frame": f["name"], "other": g["name"], "overlap": _r(ov)})
                continue
            x = _seg_cross(a, b, c, d, tol)
            if x:
                cross.append({"frame": f["name"], "other": g["name"], "at": [_r(v) for v in x[2]],
                              "station": _r(x[0]), "other_station": _r(x[1])})
    out["overlapping_frames"] = overlap

    # joints on a frame's span that are not its ends
    on_span = []
    for n, p in xyz.items():
        if n not in used or rep.get(n, n) != n:
            continue
        for i in fh.near(*_box([p], tol)):
            f = good[i]
            if n in (f["point1"], f["point2"]):
                continue
            t = _on_segment(p, f["a"], f["b"], tol)
            if t is not None:
                on_span.append({"frame": f["name"], "point": n, "station": _r(t)})
    mesh = _frame_mesh(sap, sw, {x["frame"] for x in on_span} | {x["frame"] for x in cross}
                       | {x["other"] for x in cross})
    for x in on_span:
        x["connected_by_analysis_mesh"] = mesh.get(x["frame"], {}).get("points", sw != "SAP2000")
    for x in cross:
        m1, m2 = mesh.get(x["frame"], {}), mesh.get(x["other"], {})
        x["connected_by_analysis_mesh"] = (m1.get("lines", sw != "SAP2000") and m2.get("lines", sw != "SAP2000"))
    out["joints_on_frame_spans"] = on_span
    out["crossing_frames"] = cross

    # areas
    dup_a, degenerate, warped, shape, on_edge = [], [], [], [], []
    seen_a: dict[tuple, dict] = {}
    for a in areas:
        P = a["xyz"]
        distinct = {rep.get(n, n) for n in a["pts"]}
        if len(distinct) < 3 or a["area"] <= tol * tol:
            degenerate.append({"area": a["name"], "distinct_points": len(distinct), "area_value": a["area"]})
            continue
        k = tuple(sorted(distinct))
        if k in seen_a:
            dup_a.append({"area": a["name"], "same_as": seen_a[k]["name"],
                          "same_property": seen_a[k]["property"] == a["property"]})
            continue
        seen_a[k] = a
        nrm = (0.0, 0.0, 0.0)
        for i in range(len(P)):                                         # Newell normal
            p, q = P[i], P[(i + 1) % len(P)]
            nrm = (nrm[0] + (p[1] - q[1]) * (p[2] + q[2]), nrm[1] + (p[2] - q[2]) * (p[0] + q[0]),
                   nrm[2] + (p[0] - q[0]) * (p[1] + q[1]))
        nn = _norm(nrm) or 1.0
        nrm = (nrm[0] / nn, nrm[1] / nn, nrm[2] / nn)
        cen = tuple(sum(p[k] for p in P) / len(P) for k in range(3))
        dev = max(abs(_dot(_sub(p, cen), nrm)) for p in P)
        edges = [_norm(_sub(P[(i + 1) % len(P)], P[i])) for i in range(len(P))]
        if len(P) > 3 and dev > max(tol, 0.001 * max(edges)):
            warped.append({"area": a["name"], "out_of_plane": _r(dev)})
        angles = []
        for i in range(len(P)):
            u, v = _sub(P[i - 1], P[i]), _sub(P[(i + 1) % len(P)], P[i])
            nu, nv = _norm(u), _norm(v)
            if nu > 0 and nv > 0:
                angles.append(math.degrees(math.acos(max(-1.0, min(1.0, _dot(u, v) / (nu * nv))))))
        aspect = max(edges) / max(min(edges), 1e-12)
        if aspect > slender or (angles and (min(angles) < 15 or max(angles) > 165)):
            shape.append({"area": a["name"], "aspect": _r(aspect), "min_angle": _r(min(angles)) if angles else None,
                          "max_angle": _r(max(angles)) if angles else None})
    ah = _Hash(max(lens[len(lens) // 2], tol * 10))
    alive = [a for a in areas if a["name"] not in {d["area"] for d in dup_a + degenerate}]
    for i, a in enumerate(alive):
        ah.add(i, *_box(a["xyz"], tol))
    for n, p in xyz.items():
        if n not in used or rep.get(n, n) != n:
            continue
        for i in ah.near(*_box([p], tol)):
            a = alive[i]
            if n in a["pts"] or rep.get(n, n) in {rep.get(m, m) for m in a["pts"]}:
                continue
            P = a["xyz"]
            for e in range(len(P)):
                if _on_segment(p, P[e], P[(e + 1) % len(P)], tol) is not None:
                    on_edge.append({"area": a["name"], "point": n, "edge": e + 1})
                    break
    amesh = _area_mesh(sap, sw, {x["area"] for x in on_edge})
    for x in on_edge:
        x["connected_by_analysis_mesh"] = amesh.get(x["area"], sw != "SAP2000")
    out.update(duplicate_areas=dup_a, degenerate_areas=degenerate, warped_areas=warped, badly_shaped_areas=shape,
               joints_on_area_edges=on_edge)
    return out


def _frame_mesh(sap: Any, sw: str, names: set[str]) -> dict[str, dict[str, bool]]:
    if sw != "SAP2000":
        return {}
    out = {}
    for n in list(names)[:2000]:
        o = _try(sap, "FrameObj.GetAutoMesh", n)
        if o:
            out[n] = {"points": bool(o[0]) and bool(o[1]), "lines": bool(o[0]) and bool(o[2])}
    return out


def _area_mesh(sap: Any, sw: str, names: set[str]) -> dict[str, bool]:
    out = {}
    for n in list(names)[:2000]:
        e = _try(sap, "AreaObj.GetEdgeConstraint", n)
        edge = bool(e[0]) if e else False
        if sw == "SAP2000":
            m = _try(sap, "AreaObj.GetAutoMesh", n)
            out[n] = edge or bool(m and int(m[0] or 0) > 0 and (bool(m[6]) or bool(m[7])))
        else:
            out[n] = True                     # ETABS / SAFE mesh floors and walls at joints on their edges
    return out


SEVERITY = {"duplicate_joints": "error", "free_joints": "warning", "zero_length_frames": "error",
            "duplicate_frames": "error", "overlapping_frames": "error", "crossing_frames": "warning",
            "joints_on_frame_spans": "warning", "duplicate_areas": "error", "degenerate_areas": "error",
            "warped_areas": "warning", "badly_shaped_areas": "info", "joints_on_area_edges": "warning"}
KINDS = tuple(SEVERITY)


def summarize(found: dict[str, Any]) -> dict[str, Any]:
    s = {}
    for k in KINDS:
        items = found.get(k, [])
        unresolved = [x for x in items if not x.get("connected_by_analysis_mesh", False)]
        s[k] = {"count": len(items), "severity": SEVERITY[k]}
        if k in ("crossing_frames", "joints_on_frame_spans", "joints_on_area_edges"):
            s[k]["not_connected_in_analysis"] = len(unresolved)
    return s


def _listed(found: dict[str, Any]) -> dict[str, Any]:
    return {k: (found[k][:CAP] if isinstance(found.get(k), list) else found.get(k)) for k in found}


class CheckP(Params):
    software: Software = SOFTWARE
    units: UnitPreset = UNITS
    tolerance: float | None = Field(default=None, gt=0, description=(
        "joints closer than this are duplicates, and a joint this close to a frame / area edge lies on it (length "
        "units); default the model's merge tolerance"))
    slender_aspect: float = Field(default=10.0, gt=1, description="areas with a longer / shorter edge ratio above "
                                                                  "this are listed as badly shaped (default 10)")


@action("check_model", "Check the model geometry (the programs' Check Model is not in their API): duplicate joints, "
        "free joints, zero-length / duplicate / overlapping frames, crossing frames and joints on frame spans or area "
        "edges without a joint (junctions; says whether the analysis mesh connects them), duplicate / degenerate / "
        "warped / badly shaped areas. Changes nothing; fix_model applies the fixes.", "Analysis", "read", CheckP)
def check_model(p: CheckP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    with bridge.units_scope(sap, p.units):
        tol = p.tolerance or merge_tolerance(sap) or 0.001
        found = run_checks(sap, p.software, tol, p.slender_aspect)
    return {"units": describe_units(p.units), "summary": summarize(found), **_listed(found),
            "note": f"Lists show the first {CAP} of each kind. ETABS / SAFE connect frames and floors at "
                    "intersections in their own analysis mesh; SAP2000 only where the object's automatic mesh or "
                    "edge constraint says so (connected_by_analysis_mesh)."}


# --------------------------------------------------------------------------- fixes

def _sap_split(sap: Any, f: str, stations: list[float]) -> list[str]:
    """SAP2000: cut frame f at the given distances from its I end with EditFrame.DivideAtDistance, one cut at a time
    on the piece that is left (DivideAtIntersections cuts only at selected objects and was not reliable here)."""
    i_pt = str(api_call("FrameObj.GetPoints", sap.FrameObj.GetPoints, f, "", "")[0])
    done, cur, last = [], f, 0.0
    for d in sorted(stations):
        o = api_call(f"EditFrame.DivideAtDistance('{cur}')", sap.EditFrame.DivideAtDistance, cur, d - last, True, [])
        new = [str(x) for x in as_list(o[-1])]
        if len(new) != 2:
            raise CSIApiError(f"EditFrame.DivideAtDistance('{cur}') gave {new}")
        first = next(n for n in new if str(api_call("FrameObj.GetPoints", sap.FrameObj.GetPoints, n, "", "")[0])
                     == i_pt) if any(str(api_call("FrameObj.GetPoints", sap.FrameObj.GetPoints, n, "", "")[0]) == i_pt
                                     for n in new) else new[0]
        done.append(first)
        cur = next(n for n in new if n != first)
        i_pt = str(api_call("FrameObj.GetPoints", sap.FrameObj.GetPoints, cur, "", "")[0])
        last = d
    return done + [cur]


FIXES = ("merge_duplicate_joints", "delete_free_joints", "delete_zero_length_frames", "delete_duplicate_frames",
         "delete_duplicate_areas", "delete_degenerate_areas", "split_frames_at_junctions", "edge_constraints")


class FixP(_EditP):
    fixes: list[Literal[FIXES]] = Field(min_length=1, description=(  # type: ignore[valid-type]
        "merge_duplicate_joints (SAP2000: the program's merge; ETABS / SAFE: frames reconnected to the joint kept) | "
        "delete_free_joints (only joints with no restraint, spring or load) | delete_zero_length_frames | "
        "delete_duplicate_frames / delete_duplicate_areas (the later copy, only when it has the same section / "
        "property) | delete_degenerate_areas | split_frames_at_junctions (frames divided where joints lie on them "
        "or other frames cross them, so they connect) | edge_constraints (areas with joints on their edges get an "
        "edge constraint)"))
    tolerance: float | None = Field(default=None, gt=0, description="as check_model (length units)")


@action("fix_model", "Apply chosen fixes for check_model's findings: merge duplicate joints, delete free joints, "
        "zero-length frames, duplicate frames / areas and degenerate areas, split frames at junctions, edge "
        "constraints. Deletions are opt-in, fix by fix; run with dry_run first and show the user. Checks again after "
        "and answers with the counts before and after.", "Analysis", "edit", FixP)
def fix_model(p: FixP) -> dict[str, Any]:
    from geometry89 import divide_frame_emulated, frame_state
    sap = bridge.sap_model(p.software)
    sw = p.software
    with bridge.units_scope(sap, p.units):
        tol = p.tolerance or merge_tolerance(sap) or 0.001
        found = run_checks(sap, sw, tol)
        plan: dict[str, Any] = {"tolerance": tol, "units": describe_units(p.units), "fixes": {}}
        todo: dict[str, Any] = {}
        if "merge_duplicate_joints" in p.fixes:
            todo["merge_duplicate_joints"] = found["duplicate_joints"]
        if "delete_free_joints" in p.fixes:
            todo["delete_free_joints"] = [x["point"] for x in found["free_joints"] if x["deletable"]]
            plan["kept_free_joints"] = [x["point"] for x in found["free_joints"] if not x["deletable"]][:CAP]
        if "delete_zero_length_frames" in p.fixes:
            todo["delete_zero_length_frames"] = [x["frame"] for x in found["zero_length_frames"]]
        if "delete_duplicate_frames" in p.fixes:
            todo["delete_duplicate_frames"] = [x["frame"] for x in found["duplicate_frames"] if x["same_section"]]
            plan["kept_duplicate_frames"] = [x for x in found["duplicate_frames"] if not x["same_section"]][:CAP]
        if "delete_duplicate_areas" in p.fixes:
            todo["delete_duplicate_areas"] = [x["area"] for x in found["duplicate_areas"] if x["same_property"]]
            plan["kept_duplicate_areas"] = [x for x in found["duplicate_areas"] if not x["same_property"]][:CAP]
        if "delete_degenerate_areas" in p.fixes:
            todo["delete_degenerate_areas"] = [x["area"] for x in found["degenerate_areas"]]
        if "split_frames_at_junctions" in p.fixes:
            st: dict[str, set[float]] = defaultdict(set)
            for x in found["joints_on_frame_spans"]:
                st[x["frame"]].add(x["station"])
            for x in found["crossing_frames"]:
                st[x["frame"]].add(x["station"])
                st[x["other"]].add(x["other_station"])
            todo["split_frames_at_junctions"] = {f: sorted(v) for f, v in st.items()}
        if "edge_constraints" in p.fixes:
            todo["edge_constraints"] = sorted({x["area"] for x in found["joints_on_area_edges"]})
        plan["fixes"] = {k: (len(v), (v[:50] if isinstance(v, list) else dict(list(v.items())[:50])))
                         for k, v in todo.items()}
        plan["fixes"] = {k: {"count": n, "items": items} for k, (n, items) in plan["fixes"].items()}
        if p.dry_run:
            return _dry(plan, model_locked=bridge.is_locked(sap), found=summarize(found))
        if not any(todo.values()):
            return {**plan, "applied": False, "message": "Nothing to fix for the fixes given.",
                    "found": summarize(found)}
        snap, was_locked = _start_edit(p, sap, "before_fix_model", "fix the model")
        done: dict[str, Any] = {}
        errors: list[str] = []

        def attempt(what: str, fn, *args) -> bool:
            try:
                fn(*args)
                return True
            except CSIApiError as exc:
                errors.append(f"{what}: {exc}"[:200])
                return False

        if todo.get("merge_duplicate_joints"):
            n_ok = 0
            if sw == "SAP2000":
                api_call("SelectObj.ClearSelection", sap.SelectObj.ClearSelection)
                for g in todo["merge_duplicate_joints"]:
                    for n in [g["keep"]] + g["duplicates"]:
                        api_call("PointObj.SetSelected", sap.PointObj.SetSelected, n, True)
                o = api_call("EditPoint.Merge", sap.EditPoint.Merge, tol, 0, [])
                n_ok = sum(len(g["duplicates"]) for g in todo["merge_duplicate_joints"])
                api_call("SelectObj.ClearSelection", sap.SelectObj.ClearSelection)
                done["merge_duplicate_joints"] = {"merged": n_ok, "points_left": int(o[0]) if o else None}
            else:
                frames = read_frames(sap, sw)
                keep = {d: g["keep"] for g in todo["merge_duplicate_joints"] for d in g["duplicates"]}
                for f in frames:
                    i, j = keep.get(f["point1"], f["point1"]), keep.get(f["point2"], f["point2"])
                    if (i, j) != (f["point1"], f["point2"]) and i != j:
                        n_ok += attempt(f"reconnect {f['name']}", api_call, "EditFrame.ChangeConnectivity",
                                        sap.EditFrame.ChangeConnectivity, f["name"], i, j)
                left = set(_names(sap, "PointObj"))
                done["merge_duplicate_joints"] = {"frames_reconnected": n_ok,
                                                  "duplicates_left": sorted(d for d in keep if d in left)[:CAP],
                                                  "note": "ETABS / SAFE have no point merge in the API: frames are "
                                                          "reconnected; areas keep their joints (the program merges "
                                                          "joints within its merge tolerance when it meshes)"}
        for key, coll in (("delete_zero_length_frames", "FrameObj"), ("delete_duplicate_frames", "FrameObj"),
                          ("delete_duplicate_areas", "AreaObj"), ("delete_degenerate_areas", "AreaObj")):
            names = todo.get(key) or []
            ok = sum(attempt(f"{coll}.Delete {n}", api_call, f"{coll}.Delete('{n}')", getattr(sap, coll).Delete, n)
                     for n in names)
            if names:
                done[key] = {"deleted": ok}
        if todo.get("delete_free_joints"):
            names = todo["delete_free_joints"]
            for n in names:
                attempt(f"PointObj.DeleteSpecialPoint {n}", api_call, "PointObj.DeleteSpecialPoint",
                        sap.PointObj.DeleteSpecialPoint, n)
            left = set(_names(sap, "PointObj"))
            done["delete_free_joints"] = {"deleted": sum(1 for n in names if n not in left),
                                          "still_there": [n for n in names if n in left][:CAP]}
        if todo.get("split_frames_at_junctions"):
            pieces = {}
            for f, stations in todo["split_frames_at_junctions"].items():
                try:
                    if sw == "SAP2000":
                        pieces[f] = _sap_split(sap, f, stations)
                    else:
                        pieces[f] = divide_frame_emulated(sap, sw, f, stations, frame_state(sap, sw, f))
                except CSIApiError as exc:
                    errors.append(f"divide {f}: {exc}"[:200])
            done["split_frames_at_junctions"] = {"frames": len(pieces),
                                                 "pieces": dict(list(pieces.items())[:50])}
        if todo.get("edge_constraints"):
            ok = sum(attempt(f"edge constraint {a}", api_call, "AreaObj.SetEdgeConstraint",
                             sap.AreaObj.SetEdgeConstraint, a, True) for a in todo["edge_constraints"])
            done["edge_constraints"] = {"areas": ok}
        _refresh_view(sap)
        after = run_checks(sap, sw, tol)
    return {**plan, "applied": True, "done": done, "errors": errors[:50], "before": summarize(found),
            "after": summarize(after), "model_was_unlocked": was_locked, **({"snapshot": snap} if snap else {})}
