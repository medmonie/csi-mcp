"""Report track R2: model diagrams for export_report, drawn with reportlab.graphics (no extra dependency).

Pure drawing code: it takes the geometry gathered by model_read (points, frames, areas, grids, stories, loads) and
returns reportlab Drawings. Views: 3-D overview (isometric), plan per story / level, elevation per grid line
(or per frame plane in SAP2000), and one load view per load pattern with the assigned values.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Iterable

TOL = 1e-3
LABEL_CAP = 80          # section / load labels per drawing; more would be unreadable
GREY, DARK, BLUE = "#9a9a9a", "#222222", "#1f5fa8"
SLAB, LOADED_AREA, LOAD, SUPPORT = "#dfe8f3", "#f6d7a7", "#d9480f", "#2b8a3e"

Pt = tuple[float, float, float]


def _c(hexcode: str):
    from reportlab.lib import colors
    return colors.HexColor(hexcode)


def _fmt(v: float) -> str:
    return f"{v:.4g}"


class _View:
    """Fit 2-D points into a box (w x h, with margins), y up; equal scale on both axes."""

    def __init__(self, pts2: Iterable[tuple[float, float]], w: float, h: float, margin: float = 22,
                 y0: float = 0.0) -> None:
        pts2 = list(pts2) or [(0.0, 0.0)]
        xs, ys = [p[0] for p in pts2], [p[1] for p in pts2]
        self.x0, self.y0 = min(xs), min(ys)
        dx, dy = max(xs) - self.x0 or 1.0, max(ys) - self.y0 or 1.0
        self.s = min((w - 2 * margin) / dx, (h - 2 * margin) / dy)
        self.ox = margin + ((w - 2 * margin) - dx * self.s) / 2
        self.oy = y0 + margin + ((h - 2 * margin) - dy * self.s) / 2

    def __call__(self, x: float, y: float) -> tuple[float, float]:
        return self.ox + (x - self.x0) * self.s, self.oy + (y - self.y0) * self.s


def _iso(p: Pt) -> tuple[float, float]:
    """Isometric-like projection: x to the right-down, y to the right-up, z up."""
    x, y, z = p
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    return (x - y) * c, (x + y) * s + z


def _plan(p: Pt) -> tuple[float, float]:
    return p[0], p[1]


def _drawing(w: float, h: float):
    from reportlab.graphics.shapes import Drawing, Rect
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, strokeColor=_c("#cccccc"), strokeWidth=0.4, fillColor=None))
    return d


def _text(d, x: float, y: float, s: str, size: float = 5.5, color: str = DARK, anchor: str = "middle") -> None:
    from reportlab.graphics.shapes import String
    d.add(String(x, y, s, fontName="Helvetica", fontSize=size, fillColor=_c(color), textAnchor=anchor))


def _support(d, x: float, y: float, kind: str) -> None:
    """Triangle for a support; filled for fixed, open for pinned / partial."""
    from reportlab.graphics.shapes import Polygon
    r = 3.2
    d.add(Polygon([x, y, x - r, y - r * 1.5, x + r, y - r * 1.5], strokeColor=_c(SUPPORT), strokeWidth=0.6,
                  fillColor=_c(SUPPORT) if kind == "fixed" else None))


def _legend(d, w: float, items: list[tuple[str, str]]) -> None:
    from reportlab.graphics.shapes import Rect
    x = 6
    for color, label in items:
        d.add(Rect(x, 5, 7, 4, fillColor=_c(color), strokeColor=None))
        _text(d, x + 9, 5, label, 5.5, anchor="start")
        x += 14 + len(label) * 2.9


def _frame_label(f: dict[str, Any]) -> str:
    return f.get("section", "")


# --------------------------------------------------------------------------- views

def overview(geo: dict[str, Any], w: float, h: float):
    from reportlab.graphics.shapes import Line, Polygon
    pts = [_iso(p) for p in _all_xyz(geo)]
    v = _View(pts, w, h)
    d = _drawing(w, h)
    for a in sorted(geo["areas"], key=lambda a: a["z_max"]):
        flat = [c for p in a["coords"] for c in v(*_iso(tuple(p)))]
        d.add(Polygon(flat, fillColor=_c(SLAB), strokeColor=_c(GREY), strokeWidth=0.3))
    for f in geo["frames"]:
        (x1, y1), (x2, y2) = v(*_iso(_p1(f))), v(*_iso(_p2(f)))
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(BLUE), strokeWidth=0.7))
    for p in geo["points"]:
        if p["restraint"]:
            _support(d, *v(*_iso((p["x"], p["y"], p["z"]))), p["restraint"])
    _legend(d, w, [(BLUE, "frames"), (SLAB, "areas"), (SUPPORT, "supports")])
    return d


def plan(geo: dict[str, Any], z: float, w: float, h: float, labels: bool = True):
    """Plan at level z: areas and horizontal frames at z, columns arriving at z (squares), supports at z, grids."""
    from reportlab.graphics.shapes import Line, Polygon, Rect
    areas = [a for a in geo["areas"] if abs(a["z_min"] - z) < TOL and abs(a["z_max"] - z) < TOL]
    beams = [f for f in geo["frames"] if abs(f["z1"] - z) < TOL and abs(f["z2"] - z) < TOL]
    cols = [f for f in geo["frames"] if f["orientation"] != "horizontal" and abs(max(f["z1"], f["z2"]) - z) < TOL]
    sup = [p for p in geo["points"] if p["restraint"] and abs(p["z"] - z) < TOL]
    xy = [(p[0], p[1]) for a in areas for p in a["coords"]] + [(f["x1"], f["y1"]) for f in beams + cols] + \
         [(f["x2"], f["y2"]) for f in beams + cols] + [(p["x"], p["y"]) for p in sup]
    grids = geo.get("grids") or {}
    xy += [(g, y) for g in grids.get("x", {}).values() for y in _span(xy, 1)] + \
          [(x, g) for g in grids.get("y", {}).values() for x in _span(xy, 0)]
    v = _View(xy, w, h, margin=26)
    d = _drawing(w, h)
    _grids(d, v, grids, xy)
    for a in areas:
        flat = [c for p in a["coords"] for c in v(p[0], p[1])]
        d.add(Polygon(flat, fillColor=_c(SLAB), strokeColor=_c(GREY), strokeWidth=0.3))
    n_lab = 0
    for f in beams:
        (x1, y1), (x2, y2) = v(f["x1"], f["y1"]), v(f["x2"], f["y2"])
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(BLUE), strokeWidth=0.8))
        if labels and n_lab < LABEL_CAP and len(beams) <= LABEL_CAP:
            _text(d, (x1 + x2) / 2, (y1 + y2) / 2 + 1.5, _frame_label(f), 4.5, BLUE)
            n_lab += 1
    seen = set()
    for f in cols:
        top = (f["x1"], f["y1"]) if f["z1"] >= f["z2"] else (f["x2"], f["y2"])
        key = (round(top[0], 3), round(top[1], 3))
        if key in seen:
            continue
        seen.add(key)
        x, y = v(*top)
        d.add(Rect(x - 2.2, y - 2.2, 4.4, 4.4, fillColor=_c(DARK), strokeColor=None))
    for p in sup:
        _support(d, *v(p["x"], p["y"]), p["restraint"])
    _legend(d, w, [(BLUE, "beams / horizontal frames"), (DARK, "columns / vertical members"), (SLAB, "areas"),
                   (SUPPORT, "supports")])
    return d


def elevation(geo: dict[str, Any], axis: str, c: float, w: float, h: float, labels: bool = True):
    """Elevation on the plane axis = c ('x' or 'y'): frames and areas lying in the plane, supports, story lines."""
    from reportlab.graphics.shapes import Line, Polygon
    k = 0 if axis == "x" else 1
    hor = 1 - k            # horizontal drawing axis: y for an x-plane, x for a y-plane
    frames = [f for f in geo["frames"] if abs(_p1(f)[k] - c) < TOL and abs(_p2(f)[k] - c) < TOL]
    areas = [a for a in geo["areas"] if all(abs(p[k] - c) < TOL for p in a["coords"])]
    sup = [p for p in geo["points"] if p["restraint"] and abs((p["x"], p["y"])[k] - c) < TOL]
    uv = [(_p1(f)[hor], _p1(f)[2]) for f in frames] + [(_p2(f)[hor], _p2(f)[2]) for f in frames] + \
         [(p[hor], p[2]) for a in areas for p in a["coords"]] + [((p["x"], p["y"])[hor], p["z"]) for p in sup]
    v = _View(uv, w, h, margin=26)
    d = _drawing(w, h)
    lo, hi = _span(uv, 0)
    levels = list(geo.get("stories") or [])
    if geo.get("base_elevation") is not None:
        levels.append({"name": "Base", "elevation": geo["base_elevation"]})
    for s in levels:
        if uv and min(u[1] for u in uv) - TOL <= s["elevation"] <= max(u[1] for u in uv) + TOL:
            (x1, y), (x2, _) = v(lo, s["elevation"]), v(hi, s["elevation"])
            d.add(Line(x1 - 8, y, x2 + 8, y, strokeColor=_c("#c8c8c8"), strokeWidth=0.3, strokeDashArray=[2, 2]))
            _text(d, x2 + 10, y + 1, s["name"], 5, GREY, "start")
    for a in areas:
        flat = [c2 for p in a["coords"] for c2 in v(p[hor], p[2])]
        d.add(Polygon(flat, fillColor=_c(SLAB), strokeColor=_c(GREY), strokeWidth=0.3))
    for f in frames:
        (x1, y1), (x2, y2) = v(_p1(f)[hor], _p1(f)[2]), v(_p2(f)[hor], _p2(f)[2])
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(BLUE), strokeWidth=0.8))
        if labels and len(frames) <= LABEL_CAP:
            _text(d, (x1 + x2) / 2 + 2, (y1 + y2) / 2 + 1.5, _frame_label(f), 4.5, BLUE, "start")
    for p in sup:
        _support(d, *v((p["x"], p["y"])[hor], p["z"]), p["restraint"])
    _legend(d, w, [(BLUE, "frames"), (SLAB, "areas"), (SUPPORT, "supports")])
    return d


def load_view(geo: dict[str, Any], pattern: str, w: float, h: float):
    """One load pattern: loaded areas shaded with their value, loaded frames in orange with w, point loads with
    their force. Plan view when the model is one level (SAFE, a single floor), else isometric."""
    from reportlab.graphics.shapes import Circle, Line, Polygon
    loads = geo["loads"]
    one_level = len({round(z, 3) for z in (p["z"] for p in geo["points"])}) <= 1
    proj = _plan if one_level else _iso
    v = _View([proj(p) for p in _all_xyz(geo)], w, h)
    d = _drawing(w, h)
    area_val = {a: x for a, pat, x in loads["areas"] if pat == pattern}
    frame_val = defaultdict(list)
    for fr, pat, txt in loads["frames"]:
        if pat == pattern:
            frame_val[fr].append(txt)
    point_val = {pt: txt for pt, pat, txt in loads["points"] if pat == pattern}
    labels: list[tuple[float, float, str, str]] = []      # drawn last, so no polygon hides them
    # areas lowest first, so upper floors are drawn over lower ones
    for a in sorted(geo["areas"], key=lambda a: a["z_max"]):
        flat = [c for p in a["coords"] for c in v(*proj(tuple(p)))]
        loaded = a["name"] in area_val
        d.add(Polygon(flat, fillColor=_c(LOADED_AREA if loaded else "#f4f4f4"), strokeColor=_c(GREY), strokeWidth=0.3))
        if loaded:
            labels.append((sum(flat[0::2]) / (len(flat) / 2), sum(flat[1::2]) / (len(flat) / 2), area_val[a["name"]],
                           "middle"))
    for f in geo["frames"]:
        (x1, y1), (x2, y2) = v(*proj(_p1(f))), v(*proj(_p2(f)))
        loaded = f["name"] in frame_val
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(LOAD if loaded else "#b5b5b5"), strokeWidth=1.4 if loaded else 0.4))
        if loaded:
            labels.append(((x1 + x2) / 2, (y1 + y2) / 2 + 2, "; ".join(frame_val[f["name"]])[:40], "middle"))
    for p in geo["points"]:
        x, y = v(*proj((p["x"], p["y"], p["z"])))
        if p["name"] in point_val:
            d.add(Circle(x, y, 1.8, fillColor=_c(LOAD), strokeColor=None))
            d.add(Line(x, y + 2, x, y + 9, strokeColor=_c(LOAD), strokeWidth=0.6))
            labels.append((x + 2, y + 9, point_val[p["name"]], "start"))
        elif p["restraint"]:
            _support(d, x, y, p["restraint"])
    for x, y, txt, anchor in labels[:LABEL_CAP]:
        _text(d, x, y, txt, 5.2, LOAD, anchor)
    _legend(d, w, [(LOADED_AREA, "loaded areas"), (LOAD, "loaded frames / point loads"), (SUPPORT, "supports")])
    return d, (len(area_val), len(frame_val), len(point_val))


# --------------------------------------------------------------------------- selection of views

def plan_levels(geo: dict[str, Any], limit: int = 12) -> list[tuple[str, float, int]]:
    """(name, z, objects) for the plans to draw: stories when known (ETABS / SAFE), else the Z levels that carry
    horizontal frames or areas (SAP2000); the busiest `limit` levels, listed top-down."""
    count: Counter = Counter()
    for f in geo["frames"]:
        if abs(f["z1"] - f["z2"]) < TOL:
            count[round(f["z1"], 3)] += 1
        else:
            count[round(max(f["z1"], f["z2"]), 3)] += 1
    for a in geo["areas"]:
        if abs(a["z_max"] - a["z_min"]) < TOL:
            count[round(a["z_min"], 3)] += 1
    for p in geo["points"]:
        if p["restraint"]:
            count[round(p["z"], 3)] += 1
    names = {round(s["elevation"], 3): s["name"] for s in geo.get("stories") or []}
    if geo.get("base_elevation") is not None:
        names.setdefault(round(geo["base_elevation"], 3), "Base")
    levels = [(names.get(z, f"Z = {_fmt(z)}"), z, n) for z, n in count.items() if n]
    levels = sorted(sorted(levels, key=lambda t: -t[2])[:limit], key=lambda t: -t[1])
    return levels


def elevation_planes(geo: dict[str, Any], limit: int = 12) -> list[tuple[str, str, float, int]]:
    """(title, axis, ordinate, frames) for elevations: grid lines when known, else the X / Y planes that hold at
    least two non-horizontal frames; the busiest `limit`. Single-level models get none."""
    if len({round(p["z"], 3) for p in geo["points"]}) <= 1:
        return []
    grids = geo.get("grids") or {}
    cands: list[tuple[str, str, float]] = []
    if grids.get("x") or grids.get("y"):
        cands = [(f"Grid {gid} (X = {_fmt(c)})", "x", c) for gid, c in grids.get("x", {}).items()] + \
                [(f"Grid {gid} (Y = {_fmt(c)})", "y", c) for gid, c in grids.get("y", {}).items()]
    else:
        for k, axis in ((0, "x"), (1, "y")):
            vals = Counter()
            for f in geo["frames"]:
                if abs(_p1(f)[k] - _p2(f)[k]) < TOL:
                    vals[round(_p1(f)[k], 3)] += 1
            cands += [(f"{axis.upper()} = {_fmt(c)}", axis, c) for c, n in vals.items() if n >= 2]
    out = []
    for title, axis, c in cands:
        k = 0 if axis == "x" else 1
        inplane = [f for f in geo["frames"] if abs(_p1(f)[k] - c) < TOL and abs(_p2(f)[k] - c) < TOL]
        n = sum(1 for f in inplane if f["orientation"] != "horizontal")
        across = {round(q[1 - k], 3) for f in inplane for q in (_p1(f), _p2(f))}
        if n and len(across) > 1:          # a lone column line is not worth a page
            out.append((title, axis, c, n))
    return sorted(out, key=lambda t: -t[3])[:limit]


# --------------------------------------------------------------------------- helpers

def _p1(f: dict[str, Any]) -> Pt:
    return f["x1"], f["y1"], f["z1"]


def _p2(f: dict[str, Any]) -> Pt:
    return f["x2"], f["y2"], f["z2"]


def _all_xyz(geo: dict[str, Any]) -> list[Pt]:
    pts = [(p["x"], p["y"], p["z"]) for p in geo["points"]]
    return pts or [(0.0, 0.0, 0.0)]


def _span(pts: list[tuple[float, float]], k: int) -> tuple[float, float]:
    vals = [p[k] for p in pts]
    return (min(vals), max(vals)) if vals else (0.0, 1.0)


def _grids(d, v: _View, grids: dict[str, dict[str, float]], xy: list[tuple[float, float]]) -> None:
    from reportlab.graphics.shapes import Circle, Line
    if not grids:
        return
    (xlo, xhi), (ylo, yhi) = _span(xy, 0), _span(xy, 1)

    def rows_for(items: list[tuple[str, float]]) -> list[tuple[str, float, int]]:
        # close lines (e.g. column faces next to grid lines): bubbles stagger over up to 3 rows, then are left out
        out, last = [], [-1e9, -1e9, -1e9]
        for gid, pos in sorted(items, key=lambda t: t[1]):
            for r_ in range(3):
                if pos - last[r_] >= 11:
                    last[r_] = pos
                    out.append((gid, pos, r_))
                    break
            else:
                out.append((gid, pos, -1))
        return out

    xs = [(g, v(x, ylo)[0]) for g, x in grids.get("x", {}).items()]
    for gid, a, r_ in rows_for(xs):
        x = grids["x"][gid]
        (_, b), (_, c) = v(x, ylo), v(x, yhi)
        d.add(Line(a, b - 8, a, c + 8, strokeColor=_c("#c8c8c8"), strokeWidth=0.3, strokeDashArray=[3, 2]))
        if r_ >= 0:
            d.add(Circle(a, c + 13 + 11 * r_, 5, strokeColor=_c(GREY), strokeWidth=0.4, fillColor=None))
            _text(d, a, c + 11 + 11 * r_, gid, 5.5, DARK)
    ys = [(g, v(xlo, y)[1]) for g, y in grids.get("y", {}).items()]
    for gid, b, r_ in rows_for(ys):
        y = grids["y"][gid]
        (a, _), (c, _) = v(xlo, y), v(xhi, y)
        d.add(Line(a - 8, b, c + 8, b, strokeColor=_c("#c8c8c8"), strokeWidth=0.3, strokeDashArray=[3, 2]))
        if r_ >= 0:
            d.add(Circle(a - 13 - 11 * r_, b, 5, strokeColor=_c(GREY), strokeWidth=0.4, fillColor=None))
            _text(d, a - 13 - 11 * r_, b - 2, gid, 5.5, DARK)


# =========================================================================== R3: result diagrams

DEF, UNDEF, NEG, POS = "#1f5fa8", "#c4c4c4", "#c92a2a", "#1971c2"


def _scale_note(d, w: float, text: str) -> None:
    _text(d, w - 6, 5, text, 5.5, GREY, "end")


def deformed(geo: dict[str, Any], disp: dict[str, tuple[float, float, float]], w: float, h: float,
             one_level: bool = False):
    """Undeformed (grey) and deformed (blue) shape. Displacements scaled so the largest is 8 % of the model size."""
    from reportlab.graphics.shapes import Line, Polygon
    pts = {p["name"]: (p["x"], p["y"], p["z"]) for p in geo["points"]}
    proj = _iso                     # slabs too: the 3-D view shows the deflected surface
    size = max((max(c) - min(c) for c in zip(*pts.values())), default=1.0) if pts else 1.0
    umax = max((math.sqrt(sum(u * u for u in v)) for v in disp.values()), default=0.0)
    k = 0.08 * size / umax if umax > 0 else 0.0

    def moved(name: str) -> Pt:
        x, y, z = pts[name]
        ux, uy, uz = disp.get(name, (0.0, 0.0, 0.0))
        return x + k * ux, y + k * uy, z + k * uz

    v = _View([proj(p) for p in pts.values()] + [proj(moved(n)) for n in pts], w, h)
    d = _drawing(w, h)
    for a in geo["areas"]:
        names = a["points"].split()
        if all(n in pts for n in names):
            d.add(Polygon([c for n in names for c in v(*proj(pts[n]))], fillColor=None, strokeColor=_c(UNDEF),
                          strokeWidth=0.3))
            d.add(Polygon([c for n in names for c in v(*proj(moved(n)))], fillColor=_c("#e7eef7"),
                          strokeColor=_c(DEF), strokeWidth=0.4))
    for f in geo["frames"]:
        a, b = f["point1"], f["point2"]
        if a in pts and b in pts:
            (x1, y1), (x2, y2) = v(*proj(pts[a])), v(*proj(pts[b]))
            d.add(Line(x1, y1, x2, y2, strokeColor=_c(UNDEF), strokeWidth=0.4))
            (x1, y1), (x2, y2) = v(*proj(moved(a))), v(*proj(moved(b)))
            d.add(Line(x1, y1, x2, y2, strokeColor=_c(DEF), strokeWidth=0.9))
    if disp:
        worst = max(disp, key=lambda n: math.sqrt(sum(u * u for u in disp[n])))
        if worst in pts:
            x, y = v(*proj(moved(worst)))
            u = disp[worst]
            _text(d, x + 3, y + 3, f"joint {worst}: |u| {_fmt(math.sqrt(sum(c * c for c in u)))}", 5.5, NEG, "start")
    for p in geo["points"]:
        if p["restraint"]:
            _support(d, *v(*proj((p["x"], p["y"], p["z"]))), p["restraint"])
    _legend(d, w, [(UNDEF, "undeformed"), (DEF, "deformed"), (SUPPORT, "supports")])
    _scale_note(d, w, f"displacement scale x{_fmt(k)}" if k else "no displacement")
    return d, umax


def reactions(geo: dict[str, Any], react: dict[str, tuple[float, ...]], w: float, h: float):
    """Support reactions: vertical reaction F3 written at each support (plan view)."""
    from reportlab.graphics.shapes import Line, Polygon
    sup = [p for p in geo["points"] if p["name"] in react]
    xy = [(p["x"], p["y"]) for p in geo["points"]]
    v = _View(xy, w, h, margin=30)
    d = _drawing(w, h)
    _grids(d, v, geo.get("grids") or {}, xy)
    for a in geo["areas"]:
        d.add(Polygon([c for p in a["coords"] for c in v(p[0], p[1])], fillColor=_c("#f2f2f2"),
                      strokeColor=_c(UNDEF), strokeWidth=0.3))
    for f in geo["frames"]:
        (x1, y1), (x2, y2) = v(f["x1"], f["y1"]), v(f["x2"], f["y2"])
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(UNDEF), strokeWidth=0.4))
    for p in sup[:LABEL_CAP * 3]:
        x, y = v(p["x"], p["y"])
        f3 = react[p["name"]][2]
        d.add(Polygon([x, y, x - 2.5, y - 4, x + 2.5, y - 4], fillColor=_c(SUPPORT), strokeColor=None))
        if len(sup) <= LABEL_CAP * 3:
            _text(d, x, y + 3, _fmt(f3), 5, NEG if f3 < 0 else DARK)
    _legend(d, w, [(SUPPORT, "supports, F3 (vertical reaction) written above")])
    return d


def default_axes(p1: Pt, p2: Pt) -> tuple[Pt, Pt, Pt]:
    """CSI default frame local axes (angle 0): 1 along the member; 2 vertical-up in the plane of 1 and Z (vertical
    members: 2 = +X); 3 = 1 x 2."""
    d = [b - a for a, b in zip(p1, p2)]
    L = math.sqrt(sum(c * c for c in d)) or 1.0
    e1 = tuple(c / L for c in d)
    if math.hypot(e1[0], e1[1]) < 1e-6:
        e2 = (1.0, 0.0, 0.0)
    else:
        up = (0.0, 0.0, 1.0)
        dot = sum(a * b for a, b in zip(up, e1))
        v = tuple(u - dot * e for u, e in zip(up, e1))
        n = math.sqrt(sum(c * c for c in v)) or 1.0
        e2 = tuple(c / n for c in v)
    e3 = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
    return e1, e2, e3


FILL_POS, FILL_NEG = "#c5d8f6", "#f6c9c9"      # the programs: positive blue, negative red


def _dense(series: list[tuple[float, float]], slopes: list[float] | None, k: int = 8) -> list[tuple[float, float]]:
    """Points along a member: straight between stations, or - for a moment with the matching shear - a cubic
    Hermite curve with dM/dx from the shear (exact for the parabola of a uniform load). A segment whose chord does
    not agree with its end slopes (a point load at a station) stays straight."""
    out = [series[0]]
    for i in range(len(series) - 1):
        (s0, m0), (s1, m1) = series[i], series[i + 1]
        L = s1 - s0
        if slopes is None or L <= 0:
            out.append(series[i + 1])
            continue
        d0, d1 = slopes[i] * L, slopes[i + 1] * L
        chord = m1 - m0
        if abs(chord - (d0 + d1) / 2) > 0.02 * max(abs(m0), abs(m1), abs(d0), abs(d1), 1e-9):
            out.append(series[i + 1])
            continue
        for j in range(1, k + 1):
            t = j / k
            h00, h10, h01, h11 = 2*t**3 - 3*t**2 + 1, t**3 - 2*t**2 + t, -2*t**3 + 3*t**2, t**3 - t**2
            out.append((s0 + t * L, h00 * m0 + h10 * d0 + h01 * m1 + h11 * d1))
    return out


def _slope_sign(series: list[tuple[float, float]], shear: list[float]) -> float | None:
    """dM/dx = sign x V (CSI's sign convention differs between M3/V2 and M2/V3): the sign that fits the chords."""
    num = sum((m1 - m0) * (v0 + v1) / 2 for (_, m0), (_, m1), v0, v1 in zip(series, series[1:], shear, shear[1:]))
    if abs(num) < 1e-12:
        return None
    return 1.0 if num > 0 else -1.0


def _sign_runs(pts: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """Split a diagram at its zero crossings (also at exact zeros): runs of one sign, each closed on the member."""
    sgn = lambda v: (v > 0) - (v < 0)  # noqa: E731
    runs: list[list[tuple[float, float]]] = []
    cur, cur_s = [(pts[0][0], 0.0)], 0
    prev = pts[0]
    for s1, v1 in pts:
        s_new = sgn(v1)
        if cur_s and s_new and s_new != cur_s:
            s0, v0 = prev
            sz = s0 + (s1 - s0) * v0 / (v0 - v1) if v0 != v1 and v0 else s0
            cur.append((sz, 0.0))
            runs.append(cur)
            cur = [(sz, 0.0)]
        if s_new:
            cur_s = s_new
        cur.append((s1, v1))
        prev = (s1, v1)
    cur.append((pts[-1][0], 0.0))
    runs.append(cur)
    return [r for r in runs if max(abs(v) for _, v in r) > 0]


ETABS_LINE, ETABS_TEXT = "#c8a200", "#6b5600"   # ETABS / SAFE draw frame diagrams in yellow lines, unfilled


def _interp(run: list[tuple[float, float]], s: float) -> float:
    for (s0, v0), (s1, v1) in zip(run, run[1:]):
        if s0 - 1e-12 <= s <= s1 + 1e-12:
            return v0 if s1 - s0 < 1e-12 else v0 + (v1 - v0) * (s - s0) / (s1 - s0)
    return run[-1][1] if s > run[-1][0] else run[0][1]


def frame_diagram(geo: dict[str, Any], forces: dict[str, list[tuple[float, dict[str, float]]]], axis: str, c: float,
                  w: float, h: float, comp: str = "bending", axes: dict[str, tuple[Pt, Pt, Pt]] | None = None,
                  style: str = "sap"):
    """Force diagram of the frames in the plane axis = c, drawn as the programs draw it: perpendicular to each
    member, split at the zero crossings, positive parts blue and negative parts red, the moment curved between the
    stations from the shear. comp 'bending' = the moment that bends each member in this plane (M3 when local 3 is
    normal to the plane, M2 when local 2 is), drawn on the member's local -2 (M3) or -3 (M2) side: the tension side
    (a positive, sagging M3 of a beam with local 2 up plots below it). Scaled so the largest value is 10 % of the
    plane size; values at the member ends and at the peak of each part. style 'sap' = SAP2000's look (filled,
    positive blue / negative red); 'etabs' = ETABS / SAFE's default look (one colour, not filled, hatched with
    lines across the diagram)."""
    from reportlab.graphics.shapes import Line, Polygon, PolyLine
    k = 0 if axis == "x" else 1
    hor = 1 - k
    normal = (1.0, 0.0, 0.0) if axis == "x" else (0.0, 1.0, 0.0)
    frames = [f for f in geo["frames"] if abs(_p1(f)[k] - c) < TOL and abs(_p2(f)[k] - c) < TOL]
    uv = [(_p1(f)[hor], _p1(f)[2]) for f in frames] + [(_p2(f)[hor], _p2(f)[2]) for f in frames]
    plan_w = max(_span(uv, 0)[1] - _span(uv, 0)[0], _span(uv, 1)[1] - _span(uv, 1)[0], 1e-9)

    def pick(f: dict[str, Any]) -> tuple[str, tuple[float, float]] | None:
        e1, e2, e3 = (axes or {}).get(f["name"]) or default_axes(_p1(f), _p2(f))
        dot = lambda a: abs(sum(x * y for x, y in zip(a, normal)))  # noqa: E731
        if comp == "bending":
            if dot(e3) > 0.7:
                name, side = "M3", e2
            elif dot(e2) > 0.7:
                name, side = "M2", e3
            else:
                return None
        else:
            name, side = comp, (e3 if comp in ("V3", "M2") else e2)
            if dot(side) > 0.7:           # that axis points out of the plane
                side = e3 if side is e2 else e2
        return name, (-side[hor], -side[2])

    chosen = {f["name"]: pick(f) for f in frames}
    vals = [st[1].get(chosen[f["name"]][0], 0.0) for f in frames if chosen[f["name"]]
            for st in forces.get(f["name"], [])]
    vmax = max((abs(x) for x in vals), default=0.0)
    kscale = 0.10 * plan_w / vmax if vmax > 0 else 0.0
    pad = 0.10 * plan_w
    box = uv + [(u + du, z + dz) for u, z in uv for du, dz in ((pad, pad), (-pad, -pad))]
    v = _View(box, w, h, margin=26)
    d = _drawing(w, h)
    labels, used = 0, set()
    tiny = 1e-6 * max(vmax, 1.0)
    for f in frames:
        a, b = (_p1(f)[hor], _p1(f)[2]), (_p2(f)[hor], _p2(f)[2])
        pk = chosen[f["name"]]
        st = sorted(forces.get(f["name"], []), key=lambda q: q[0])
        if pk and st and kscale:
            name, (nx, ny) = pk
            used.add(name)
            L = math.dist(a, b) or 1.0
            series = [(s_, vals_.get(name, 0.0)) for s_, vals_ in st]
            slopes = None
            if name in ("M3", "M2") and len(series) > 1:
                shear = [vals_.get("V2" if name == "M3" else "V3", 0.0) for _, vals_ in st]
                sgn = _slope_sign(series, shear)
                slopes = [sgn * x for x in shear] if sgn else None
            pts = _dense(series, slopes)
            at = lambda s_, val: (a[0] + (b[0] - a[0]) * min(max(s_ / L, 0.0), 1.0) + nx * val * kscale,  # noqa: E731
                                  a[1] + (b[1] - a[1]) * min(max(s_ / L, 0.0), 1.0) + ny * val * kscale)
            etabs = style == "etabs"
            lab = lambda val: ETABS_TEXT if etabs else (POS if val > 0 else NEG)  # noqa: E731
            for run in _sign_runs(pts):
                pos = max(run, key=lambda q: abs(q[1]))[1] > 0
                if etabs:
                    n_h = max(int(12 * (run[-1][0] - run[0][0]) / L), 2)
                    for i in range(n_h + 1):
                        s_ = run[0][0] + (run[-1][0] - run[0][0]) * i / n_h
                        val = _interp(run, s_)
                        if abs(val) > tiny:
                            d.add(Line(*v(*at(s_, 0.0)), *v(*at(s_, val)), strokeColor=_c(ETABS_LINE),
                                       strokeWidth=0.35))
                else:
                    d.add(Polygon([c_ for s_, val in run for c_ in v(*at(s_, val))],
                                  fillColor=_c(FILL_POS if pos else FILL_NEG), strokeColor=None))
                d.add(PolyLine([c_ for s_, val in (run if etabs else run[1:-1]) for c_ in v(*at(s_, val))],
                               strokeColor=_c(ETABS_LINE if etabs else POS if pos else NEG), strokeWidth=0.6))
                if labels < LABEL_CAP:
                    peak = max(run, key=lambda q: abs(q[1]))
                    x, y = v(*at(*peak))
                    _text(d, x, y + 1.5, _fmt(peak[1]), 4.6, lab(peak[1]))
                    labels += 1
            for s_, val in (series[0], series[-1]):
                if labels < LABEL_CAP and abs(val) > tiny and abs(val) < 0.98 * max(abs(q[1]) for q in pts):
                    x, y = v(*at(s_, val))
                    _text(d, x, y + 1.5, _fmt(val), 4.6, lab(val))
                    labels += 1
        (x1, y1), (x2, y2) = v(*a), v(*b)
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(DARK), strokeWidth=0.6))
    what = "/".join(sorted(used)) or comp
    if style == "etabs":
        _legend(d, w, [(ETABS_LINE, f"{what} (on the tension side for moments)")])
    else:
        _legend(d, w, [(POS, f"{what} positive"), (NEG, f"{what} negative")])
    _scale_note(d, w, f"largest |{what}| {_fmt(vmax)}")
    return d, vmax, what


# The programs' 15 contour colours, most negative first: sampled from SAP2000 27's and ETABS 23's colour bars, which
# use the same palette (SAP2000 shows it vertically, most positive at the top; ETABS / SAFE horizontally).
CSI15 = ["#90008f", "#c0001f", "#f80000", "#f02010", "#f04000", "#f86808", "#f8a808", "#f8f810", "#38f808", "#00f800",
         "#00f040", "#00f8f8", "#0068f0", "#0020f0", "#0000f0"]
SAP_STEPS = (1, 1.2, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8)
ETABS_STEPS = (1, 1.2, 2, 2.5, 4, 5)


def csi_bounds(lo: float, hi: float, style: str = "sap", n: int = 15) -> list[float]:
    """Band boundaries as the programs make them: n equal bands of a round step starting at the multiple of the
    step just below the minimum, the smallest step that reaches the maximum. Ascending, n + 1 values. Measured:
    SAP2000 M11 -33.70 / 16.44 -> -35 ... 17.5 by 3.5; ETABS M11 -31.57 / 16.58 -> -32 ... 28 by 4, ETABS F22
    -> -220 ... 80 by 20; ETABS / SAFE 24 and SAP2000 27.1 M11 -127.20 / 36.09 -> -132 ... 48 by 12 (15 Dec 2026)."""
    if hi - lo < 1e-12:
        d = max(abs(hi) * 0.01, 1e-6)
        lo, hi = lo - d, hi + d
    raw = (hi - lo) / n
    steps = SAP_STEPS if style == "sap" else ETABS_STEPS
    e0 = math.floor(math.log10(raw))
    for s in sorted(m * 10 ** e for e in (e0 - 1, e0, e0 + 1) for m in steps):
        start = math.floor(lo / s + 1e-9) * s
        if start + n * s >= hi - 1e-9 * abs(s):
            return [round(start + i * s, 10) for i in range(n + 1)]
    s = 10 ** (e0 + 2)
    start = math.floor(lo / s) * s
    return [start + i * s for i in range(n + 1)]


def joint_average(elements: list[dict[str, Any]]) -> dict[str, float]:
    """Average of the element-corner values at each joint (the programs' default 'averaging at all joints')."""
    acc: dict[str, list[float]] = defaultdict(list)
    for e in elements:
        for n, val in zip(e["nodes"], e["vals"]):
            acc[n].append(val)
    return {n: sum(v) / len(v) for n, v in acc.items()}


def _triangles(poly: list[tuple[float, float]], vals: list[float], k: int):
    """Triangles (x, y, value) covering an element: a quad as a k x k grid of bilinear values, each cell in two
    triangles; a triangle as is; other polygons fanned from their centroid."""
    if len(poly) == 4:
        def at(u, v):
            w_ = ((1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v)
            return (sum(wi * p[0] for wi, p in zip(w_, poly)), sum(wi * p[1] for wi, p in zip(w_, poly)),
                    sum(wi * x for wi, x in zip(w_, vals)))
        g = [[at(i / k, j / k) for j in range(k + 1)] for i in range(k + 1)]
        for i in range(k):
            for j in range(k):
                a, b, c, d = g[i][j], g[i + 1][j], g[i + 1][j + 1], g[i][j + 1]
                yield (a, b, c)
                yield (a, c, d)
    elif len(poly) == 3:
        yield tuple((p[0], p[1], x) for p, x in zip(poly, vals))
    elif len(poly) > 4:
        cx, cy = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
        cv = sum(vals) / len(vals)
        for i in range(len(poly)):
            j = (i + 1) % len(poly)
            yield ((poly[i][0], poly[i][1], vals[i]), (poly[j][0], poly[j][1], vals[j]), (cx, cy, cv))


def _clip(pts: list[tuple[float, float, float]], level: float, keep_above: bool):
    """Clip a polygon with linearly varying value to value >= level (or <= level)."""
    out = []
    n = len(pts)
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        pin = p[2] >= level if keep_above else p[2] <= level
        qin = q[2] >= level if keep_above else q[2] <= level
        if pin:
            out.append(p)
        if pin != qin and abs(q[2] - p[2]) > 1e-300:
            t = (level - p[2]) / (q[2] - p[2])
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), level))
    return out


def _iso_bands(tri, bounds: list[float]):
    """Split a linear triangle into iso-bands: yields (band index, polygon) for bounds ascending (band i between
    bounds[i] and bounds[i + 1]; below the first / above the last go to the end bands)."""
    vs = [p[2] for p in tri]
    lo_b = max(0, next((i for i in range(len(bounds) - 1) if min(vs) < bounds[i + 1]), len(bounds) - 2))
    for i in range(lo_b, len(bounds) - 1):
        lo = bounds[i] if i > 0 else -math.inf
        hi = bounds[i + 1] if i < len(bounds) - 2 else math.inf
        if max(vs) < lo:
            break
        poly = list(tri)
        if lo != -math.inf:
            poly = _clip(poly, lo, True)
        if len(poly) >= 3 and hi != math.inf:
            poly = _clip(poly, hi, False)
        if len(poly) >= 3:
            yield i, poly


# --------------------------------------------------------------------------- plan overlay (grids, supports, columns)

def plan_overlay(geo: dict[str, Any], z: float, grids: dict[str, dict[str, float]] | None = None) -> dict[str, Any]:
    """What the programs draw over a plan at level z: grid lines (grids, or geo['grids']: {'x': {id: X}, 'y': {id: Y}}
    in global coordinates), restrained joints at z (supports) and vertical frames that end at z (columns)."""
    sup = [(p["x"], p["y"], p["restraint"]) for p in geo.get("points") or []
           if p.get("restraint") and abs(p["z"] - z) < TOL]
    cols = []
    for f in geo.get("frames") or []:
        if f.get("orientation") == "vertical" and (abs(f["z1"] - z) < TOL or abs(f["z2"] - z) < TOL):
            cols.append((f["x1"], f["y1"]))
    return {"grids": grids if grids is not None else (geo.get("grids") or {}), "supports": sup,
            "columns": list(dict.fromkeys(cols))}


def overlay_points(overlay: dict[str, Any] | None, xy: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Points the view must take in so that the grid lines (and their bubbles) fit."""
    g = (overlay or {}).get("grids") or {}
    if not (g.get("x") or g.get("y")) or not xy:
        return []
    (xlo, xhi), (ylo, yhi) = _span(xy, 0), _span(xy, 1)
    xs = list(g.get("x", {}).values()) + [xlo, xhi]
    ys = list(g.get("y", {}).values()) + [ylo, yhi]
    return [(min(xs), min(ys)), (max(xs), max(ys))]


def overlay_margin(overlay: dict[str, Any] | None, xy: list[tuple[float, float]], w: float) -> float:
    """Extra margin (points) for the grid bubbles: one row, more where close lines stagger them (as _grids)."""
    pts = overlay_points(overlay, xy)
    if not pts:
        return 0.0
    g = overlay["grids"]
    span = max(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) or 1.0
    k = (w - 60) / span
    rows = 1
    for axis in ("x", "y"):
        vals = sorted(g.get(axis, {}).values())
        last = [-1e9, -1e9, -1e9]
        for x in vals:
            pos = x * k
            for r_ in range(3):
                if pos - last[r_] >= 11:
                    last[r_] = pos
                    rows = max(rows, r_ + 1)
                    break
    return 14.0 + 11.0 * (rows - 1)


def draw_overlay(d, v: "_View", overlay: dict[str, Any] | None, xy: list[tuple[float, float]]) -> None:
    from reportlab.graphics.shapes import Polygon, Rect
    if not overlay:
        return
    g = overlay.get("grids") or {}
    if g.get("x") or g.get("y"):
        xs = list(g.get("x", {}).values()) + [p[0] for p in xy]
        ys = list(g.get("y", {}).values()) + [p[1] for p in xy]
        _grids(d, v, g, [(min(xs), min(ys)), (max(xs), max(ys))])
    for x, y in overlay.get("columns") or []:
        a, b = v(x, y)
        d.add(Rect(a - 2.2, b - 2.2, 4.4, 4.4, fillColor=_c("#5a5a5a"), strokeColor=_c(DARK), strokeWidth=0.4))
    for x, y, kind in overlay.get("supports") or []:
        _support(d, *v(x, y), kind)
    for poly in overlay.get("flag_polys") or []:    # e.g. uplift: elements outlined in red
        d.add(Polygon([c for p_ in poly for c in v(*p_)], fillColor=None, strokeColor=_c(NEG), strokeWidth=0.9))



def shell_contour(elements: list[dict[str, Any]], comp: str, w: float, h: float, averaged: bool | None = None,
                  style: str = "sap", overlay: dict[str, Any] | None = None):
    """Contour of a shell component over one plane: elements = [{'poly': [(u, v)...], 'nodes': [...],
    'vals': [corner values]}], interpolated over each element and coloured in bands as the program shows it.
    style 'sap' = SAP2000 (values averaged at the joints, bands between round values from max to min, blue = most
    positive ... purple = most negative, vertical bar at the right); 'etabs' = ETABS / SAFE (no averaging, a scale
    horizontal bar at the bottom). Both: 15 bands of a round step from just below the minimum, CSI's colours.
    averaged None = the program's default. overlay (plan_overlay): grid lines with bubbles, supports and columns
    drawn over the contour, as in the programs' plan views."""
    from reportlab.graphics.shapes import Polygon, Rect
    if not elements:
        return _drawing(w, h), (0.0, 0.0)
    etabs = style == "etabs"
    if averaged is None:
        averaged = not etabs
    avg = joint_average(elements) if averaged else None
    for e in elements:
        e["use"] = [avg[n] for n in e["nodes"]] if avg else e["vals"]
    vals = [x for e in elements for x in e["use"]]
    lo, hi = min(vals), max(vals)
    at = {}                                 # where the extremes are, as the programs' status line gives them
    for e in elements:
        for p_, x in zip(e["poly"], e["use"]):
            if x == hi and "max" not in at:
                at["max"] = p_
            if x == lo and "min" not in at:
                at["min"] = p_
    edges = csi_bounds(lo, hi, style)
    cols = [_c(x) for x in CSI15]
    fit = [p for e in elements for p in e["poly"]]
    grid_pts = overlay_points(overlay, fit)
    extra = overlay_margin(overlay, fit, w)     # room for the bubbles
    if etabs:
        v = _View(fit + grid_pts, w - 4, h - 34, margin=16 + extra, y0=30)
    else:
        v = _View(fit + grid_pts, w - 46, h - 4, margin=18 + extra)
    d = _drawing(w, h)
    # exact iso-bands: each element in linear triangles, each triangle clipped at the band boundaries, so the band
    # edges run straight and continuous across the elements as in the programs' displays
    k = 4 if len(elements) < 400 else 3 if len(elements) < 3000 else 2
    for e in elements:
        for tri in _triangles(e["poly"], e["use"], k):
            for i, poly in _iso_bands(tri, edges):
                col = cols[i]
                d.add(Polygon([c for p in poly for c in v(p[0], p[1])], fillColor=col, strokeColor=col,
                              strokeWidth=0.4))
        if len(elements) <= 800:            # mesh lines; left out on very fine meshes, where they would hide the colours
            d.add(Polygon([c for p in e["poly"] for c in v(*p)], fillColor=None, strokeColor=_c("#3a3a3a"),
                          strokeWidth=0.15))
    draw_overlay(d, v, overlay, fit)
    n = len(cols)
    labels = edges[1:-1]                    # the programs label the inner boundaries

    def _pt(q):
        return ", ".join(f"{c:.4g}" for c in q) if q else "?"
    status = f"Max = {hi:.3f} at [{_pt(at.get('max'))}];  Min = {lo:.3f} at [{_pt(at.get('min'))}]"
    _text(d, 4, 20 if etabs else 4, status, 5, DARK, "start")
    if etabs:
        bw = min(w - 60, 26 * n)
        bx, by = (w - bw) / 2, 10
        for i, col in enumerate(cols):
            d.add(Rect(bx + i * bw / n, by, bw / n, 8, fillColor=col, strokeColor=None))
        for i, lev in enumerate(labels, start=1):
            _text(d, bx + i * bw / n, by - 6, _fmt(lev), 4.6, DARK)
        _text(d, bx - 14, by + 2, comp, 5.5, DARK)
    else:
        bx, bh = w - 40, min(h - 30, 13 * n)
        by = (h - bh) / 2
        for i, col in enumerate(cols):                   # most positive at the top
            d.add(Rect(bx, by + i * bh / n, 8, bh / n, fillColor=col, strokeColor=None))
        for i, lev in enumerate(labels, start=1):
            _text(d, bx + 10, by + i * bh / n - 2, _fmt(lev), 4.6, DARK, "start")
        _text(d, bx + 4, by + bh + 5, comp, 5.5, DARK)
    return d, (lo, hi)


def story_chart(rows: list[dict[str, Any]], value: str, title: str, w: float, h: float, limit: float | None = None):
    """Profile by story: value per story for each direction / case (rows: Story, Elevation, Series, value)."""
    from reportlab.graphics.shapes import Line, PolyLine
    d = _drawing(w, h)
    if not rows:
        return d
    stories = sorted({(r["Elevation"], r["Story"]) for r in rows})
    elev = {s: e for e, s in stories}
    series: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for r in rows:
        series[r["Series"]].append((r[value], elev[r["Story"]]))
    xmax = max([abs(x) for pts in series.values() for x, _ in pts] + ([limit] if limit else [])) or 1.0
    x0, y0, x1, y1 = 70, 26, w - 20, h - 22
    e_lo, e_hi = stories[0][0], stories[-1][0]
    ys = lambda e: y0 + (e - e_lo) / ((e_hi - e_lo) or 1.0) * (y1 - y0)  # noqa: E731
    xs = lambda x: x0 + x / xmax * (x1 - x0)  # noqa: E731
    d.add(Line(x0, y0, x0, y1, strokeColor=_c(DARK), strokeWidth=0.5))
    d.add(Line(x0, y0, x1, y0, strokeColor=_c(DARK), strokeWidth=0.5))
    for e, s in stories:
        d.add(Line(x0, ys(e), x1, ys(e), strokeColor=_c("#eeeeee"), strokeWidth=0.3))
        _text(d, x0 - 4, ys(e) - 2, s, 5.5, DARK, "end")
    for i in range(5):
        _text(d, xs(xmax * i / 4), y0 - 9, _fmt(xmax * i / 4), 5, GREY)
    palette = [BLUE, NEG, "#2b8a3e", "#e67700", "#7048e8", "#0c8599"]
    for i, (name, pts) in enumerate(sorted(series.items())):
        pts = sorted(pts, key=lambda q: q[1])
        d.add(PolyLine([c for x, e in pts for c in (xs(abs(x)), ys(e))], strokeColor=_c(palette[i % 6]),
                       strokeWidth=1.0))
        _text(d, x1 - 2, y1 + 6 - 8 * i, name, 5.5, palette[i % 6], "end")
    if limit:
        d.add(Line(xs(limit), y0, xs(limit), y1, strokeColor=_c(NEG), strokeWidth=0.6, strokeDashArray=[3, 2]))
        _text(d, xs(limit), y1 + 3, f"limit {_fmt(limit)}", 5.5, NEG)
    _text(d, (x0 + x1) / 2, 6, title, 6, DARK)
    return d


# --------------------------------------------------------------------------- design (Phase 6, report stage R5)

RATIO_BANDS = ((0.5, "#1f5fa8", "< 0.50"), (0.7, "#2b8a3e", "0.50 - 0.70"), (0.9, "#e6b800", "0.70 - 0.90"),
               (1.0, "#e67700", "0.90 - 1.00"), (float("inf"), "#d9480f", "> 1.00"))


def ratio_color(r: float) -> str:
    return next(c for lim, c, _ in RATIO_BANDS if r < lim or lim == float("inf"))


def _ratio_legend(d, w: float) -> None:
    _legend(d, w, [(c, lab) for _, c, lab in RATIO_BANDS] + [(GREY, "not designed")])


def ratio_overview(geo: dict[str, Any], ratios: dict[str, float], w: float, h: float):
    """3-D view, every frame coloured by its governing D/C ratio (grey: no ratio)."""
    from reportlab.graphics.shapes import Line, Polygon
    pts = [_iso(p) for p in _all_xyz(geo)]
    v = _View(pts, w, h)
    d = _drawing(w, h)
    for a in sorted(geo["areas"], key=lambda a: a["z_max"]):
        flat = [c for p in a["coords"] for c in v(*_iso(tuple(p)))]
        d.add(Polygon(flat, fillColor=_c("#f2f2f2"), strokeColor=_c("#dddddd"), strokeWidth=0.2))
    for f in sorted(geo["frames"], key=lambda f: ratios.get(f["name"], -1)):
        r = ratios.get(f["name"])
        (x1, y1), (x2, y2) = v(*_iso(_p1(f))), v(*_iso(_p2(f)))
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(GREY if r is None else ratio_color(r)),
                   strokeWidth=0.5 if r is None else (1.8 if r > 1.0 else 1.2)))
    _ratio_legend(d, w)
    return d


def ratio_elevation(geo: dict[str, Any], ratios: dict[str, float], axis: str, c: float, w: float, h: float):
    """Elevation on the plane axis = c with frames coloured by D/C and labelled with the ratio."""
    from reportlab.graphics.shapes import Line
    k = 0 if axis == "x" else 1
    hor = 1 - k
    frames = [f for f in geo["frames"] if abs(_p1(f)[k] - c) < TOL and abs(_p2(f)[k] - c) < TOL]
    uv = [(_p1(f)[hor], _p1(f)[2]) for f in frames] + [(_p2(f)[hor], _p2(f)[2]) for f in frames]
    v = _View(uv, w, h, margin=26)
    d = _drawing(w, h)
    labels = len(frames) <= LABEL_CAP * 2
    for f in frames:
        r = ratios.get(f["name"])
        (x1, y1), (x2, y2) = v(_p1(f)[hor], _p1(f)[2]), v(_p2(f)[hor], _p2(f)[2])
        d.add(Line(x1, y1, x2, y2, strokeColor=_c(GREY if r is None else ratio_color(r)),
                   strokeWidth=0.6 if r is None else 1.6))
        if labels and r is not None:
            _text(d, (x1 + x2) / 2 + 2, (y1 + y2) / 2 + 2, f"{r:.2f}", 4.8, DARK, "start")
    _ratio_legend(d, w)
    return d


def ratio_bars(ratios: dict[str, float], w: float, h: float, top: int = 25, title: str = "governing D/C ratio"):
    """Horizontal bars of the highest ratios, with the 1.0 line."""
    from reportlab.graphics.shapes import Line, Rect
    d = _drawing(w, h)
    items = sorted(ratios.items(), key=lambda kv: -kv[1])[:top]
    if not items:
        return d
    x0, x1, y0, y1 = 60, w - 30, 24, h - 18
    rmax = max(1.1, max(r for _, r in items) * 1.05)
    xs = lambda r: x0 + r / rmax * (x1 - x0)  # noqa: E731
    bh = (y1 - y0) / len(items)
    for i, (name, r) in enumerate(items):
        y = y1 - (i + 1) * bh
        d.add(Rect(x0, y + bh * 0.15, xs(r) - x0, bh * 0.7, fillColor=_c(ratio_color(r)), strokeColor=None))
        _text(d, x0 - 3, y + bh * 0.3, str(name), 5, DARK, "end")
        _text(d, xs(r) + 2, y + bh * 0.3, f"{r:.3f}", 5, DARK, "start")
    d.add(Line(xs(1.0), y0, xs(1.0), y1, strokeColor=_c("#d9480f"), strokeWidth=0.7, strokeDashArray=[3, 2]))
    _text(d, xs(1.0), y0 - 9, "1.0", 5.5, "#d9480f")
    _text(d, (x0 + x1) / 2, 6, title, 6, DARK)
    return d


def ratio_histogram(ratios: dict[str, float], w: float, h: float):
    """Members per D/C band."""
    from reportlab.graphics.shapes import Rect
    d = _drawing(w, h)
    counts = Counter(next(lab for lim, _, lab in RATIO_BANDS if r < lim or lim == float("inf"))
                     for r in ratios.values())
    bands = [(lab, c) for _, c, lab in RATIO_BANDS]
    nmax = max(counts.values(), default=1)
    x0, x1, y0, y1 = 30, w - 20, 28, h - 18
    bw = (x1 - x0) / len(bands)
    for i, (lab, col) in enumerate(bands):
        n = counts.get(lab, 0)
        hh = (y1 - y0) * n / nmax if nmax else 0
        d.add(Rect(x0 + i * bw + bw * 0.15, y0, bw * 0.7, hh, fillColor=_c(col), strokeColor=None))
        _text(d, x0 + i * bw + bw / 2, y0 + hh + 3, str(n), 6, DARK)
        _text(d, x0 + i * bw + bw / 2, y0 - 10, lab, 5.5, DARK)
    _text(d, (x0 + x1) / 2, 6, "members per D/C band", 6, DARK)
    return d


PUNCH_SIDES = {"interior": 4, "edge": 3, "corner": 2}


def punching_plan(points: list[dict[str, Any]], slabs: list[list[tuple[float, float]]], w: float, h: float,
                  overlay: dict[str, Any] | None = None):
    """Punching shear checks in plan, as the programs' punching display: the slab (grey), and at each checked point
    its critical perimeter and D/C ratio (red above 1.0). points = [{'x', 'y', 'ratio', 'perimeter', 'location',
    'status'}]. The perimeter is drawn as a square of the program's perimeter length (4 sides inside the slab,
    3 at an edge, 2 at a corner), cut at the slab's outline; the API gives its length, not its shape."""
    from reportlab.graphics.shapes import Polygon, Rect
    d = _drawing(w, h)
    xy = [p for poly in slabs for p in poly] + [(q["x"], q["y"]) for q in points]
    if not xy:
        return d, 0.0
    grid_pts = overlay_points(overlay, xy)
    v = _View(xy + grid_pts, w - 4, h - 24, margin=16 + overlay_margin(overlay, xy, w), y0=18)
    for poly in slabs:
        d.add(Polygon([c for p_ in poly for c in v(*p_)], fillColor=_c("#ececec"), strokeColor=_c(GREY),
                      strokeWidth=0.3))
    draw_overlay(d, v, overlay, xy)
    (xlo, xhi), (ylo, yhi) = _span([p for poly in slabs for p in poly] or xy, 0), \
        _span([p for poly in slabs for p in poly] or xy, 1)
    worst = 0.0
    for q in points:
        r = q.get("ratio")
        r = float(r) if isinstance(r, (int, float)) and r == r else None
        bad = (r is not None and r > 1.0) or str(q.get("status", "")).lower().startswith(("fail", "n/c"))
        col = _c(NEG if bad else SUPPORT)
        per = q.get("perimeter")
        if isinstance(per, (int, float)) and per > 0:
            half = per / PUNCH_SIDES.get(str(q.get("location", "")).lower(), 4) / 2
            x0, x1 = max(q["x"] - half, xlo), min(q["x"] + half, xhi)
            y0, y1 = max(q["y"] - half, ylo), min(q["y"] + half, yhi)
            (a, b), (c_, e) = v(x0, y0), v(x1, y1)
            d.add(Rect(a, b, c_ - a, e - b, fillColor=None, strokeColor=col, strokeWidth=0.8))
            top = e
        else:
            top = v(q["x"], q["y"])[1] + 3
        a = v(q["x"], q["y"])[0]
        txt = f"{r:.3f}" if r is not None else str(q.get("status") or "?")
        d.add(Rect(a - 9, top + 1.2, 18, 6.6, fillColor=_c("#ffffff"), strokeColor=None))
        _text(d, a, top + 2.5, txt, 5.5, NEG if bad else DARK)
        worst = max(worst, r or 0.0)
    _legend(d, w, [(SUPPORT, "critical perimeter, D/C <= 1.0"), (NEG, "D/C > 1.0 or failed")])
    return d, worst


# =========================================================================== input loads in plan (0.36.0)

LOAD_FILLS = ("#f6d7a7", "#c5e3f6", "#d3f0c2", "#f3c4d6", "#e2d4f5", "#fbe7a1", "#c9ece6", "#f7cfb6")


def load_plan(geo: dict[str, Any], z: float, loads: dict[str, list], w: float, h: float,
              overlay: dict[str, Any] | None = None, style: str = "ETABS"):
    """One load pattern at one level, as the programs' load assign display in plan: areas coloured by their uniform
    load (legend of the values), frame distributed loads as trapezoids across the frame (height to scale, values
    at the ends), frame point loads and joint loads as arrows with their values. loads = {'areas': [(name, value,
    dir)], 'frames': [(name, rd1, rd2, v1, v2, dir)], 'frame_points': [(name, rd, value, dir)], 'points': [(name,
    [F1..M3]) or (name, text)]} for this pattern. Labels as the programs' plan view: the value alone for gravity
    loads (the direction is in the title), area loads at the centre (SAP2000: the global vector), joint forces in
    the plan as arrows with the value, Fz as a marked joint with its value; black ink (SAP2000 blue). Returns
    (drawing, counts)."""
    from reportlab.graphics.shapes import Circle, Line, Polygon, Rect
    ink = LOAD_INK.get(style, "#111111")
    lab = lambda val, di: _fmt(val) if di == "Gravity" else f"{_fmt(val)} {di}"  # noqa: E731
    d = _drawing(w, h)
    at = lambda zz: abs(zz - z) < TOL  # noqa: E731
    areas = [a for a in geo["areas"] if at(a["z_min"]) and at(a["z_max"])]
    frames = [f for f in geo["frames"] if at(f["z1"]) and at(f["z2"])]
    pts = {p["name"]: p for p in geo["points"] if at(p["z"])}
    xy = [(c[0], c[1]) for a in areas for c in a["coords"]] + [(f["x1"], f["y1"]) for f in frames] + \
        [(f["x2"], f["y2"]) for f in frames] + [(p["x"], p["y"]) for p in pts.values()]
    if not xy:
        return d, (0, 0, 0)
    size = max(_span(xy, 0)[1] - _span(xy, 0)[0], _span(xy, 1)[1] - _span(xy, 1)[0]) or 1.0
    grid_pts = overlay_points(overlay, xy)
    v = _View(xy + grid_pts + [(_span(xy, 0)[0] - 0.08 * size, _span(xy, 1)[0] - 0.08 * size),
                               (_span(xy, 0)[1] + 0.08 * size, _span(xy, 1)[1] + 0.08 * size)],
              w - 4, h - 24, margin=16 + overlay_margin(overlay, xy, w), y0=18)
    aval = {n: (val, di) for n, val, di in loads.get("areas", [])}
    vals = sorted({(round(val, 6), di) for n, (val, di) in aval.items() if n in {a["name"] for a in areas}})
    fill = {k: LOAD_FILLS[i % len(LOAD_FILLS)] for i, k in enumerate(vals)}
    area_labels = []
    for a in areas:
        flat = [c for p_ in a["coords"] for c in v(p_[0], p_[1])]
        k = aval.get(a["name"])
        col = fill.get((round(k[0], 6), k[1])) if k else None
        d.add(Polygon(flat, fillColor=_c(col or "#f4f4f4"), strokeColor=_c(GREY), strokeWidth=0.3))
        if k:
            if style == "SAP2000":
                vec = load_dir_vector(k[1], (None, None, _area_normal(a["coords"])))  # type: ignore[arg-type]
                txt = ", ".join(_fmt(round(k[0] * c, 10) + 0.0) for c in vec)
            else:
                txt = lab(k[0], k[1])
            area_labels.append((sum(flat[0::2]) / (len(flat) / 2), sum(flat[1::2]) / (len(flat) / 2) - 2, txt))
    draw_overlay(d, v, overlay, xy)
    for f in frames:
        (x1, y1), (x2, y2) = v(f["x1"], f["y1"]), v(f["x2"], f["y2"])
        d.add(Line(x1, y1, x2, y2, strokeColor=_c("#8a8a8a"), strokeWidth=0.6))
    byname = {f["name"]: f for f in frames}
    fl = [x for x in loads.get("frames", []) if x[0] in byname]
    wmax = max((max(abs(x[3]), abs(x[4])) for x in fl), default=0.0)
    k_ = 0.04 * size / wmax if wmax > 0 else 0.0
    cx, cy = sum(_span(xy, 0)) / 2, sum(_span(xy, 1)) / 2
    labels: list[tuple[float, float, str, str]] = []
    for n, r1, r2, v1, v2, di in fl:
        f = byname[n]
        ax, ay, bx, by = f["x1"], f["y1"], f["x2"], f["y2"]
        L = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / L, (bx - ax) / L
        if (cx - (ax + bx) / 2) * nx + (cy - (ay + by) / 2) * ny < 0:     # towards the middle of the plan
            nx, ny = -nx, -ny
        p1 = (ax + (bx - ax) * r1, ay + (by - ay) * r1)
        p2 = (ax + (bx - ax) * r2, ay + (by - ay) * r2)
        q1 = (p1[0] + nx * k_ * abs(v1), p1[1] + ny * k_ * abs(v1))
        q2 = (p2[0] + nx * k_ * abs(v2), p2[1] + ny * k_ * abs(v2))
        poly = [c for q in (p1, p2, q2, q1) for c in v(*q)]
        d.add(Polygon(poly, fillColor=_c("#f1f1f1"), strokeColor=_c(ink), strokeWidth=0.5))
        for i in range(1, 8):                       # arrows onto the frame, as the programs' diagrams
            r = i / 8
            b0 = (p1[0] + (p2[0] - p1[0]) * r, p1[1] + (p2[1] - p1[1]) * r)
            t0 = (q1[0] + (q2[0] - q1[0]) * r, q1[1] + (q2[1] - q1[1]) * r)
            if math.dist(b0, t0) > 1e-9:
                _arrow(d, v(*t0), v(*b0), ink, head=1.8, width=0.35)
        if abs(v1 - v2) < 1e-9:
            mx, my = v((q1[0] + q2[0]) / 2, (q1[1] + q2[1]) / 2)
            labels.append((mx, my + 1.5, lab(v1, di), "middle"))
        else:
            for q, val in ((q1, v1), (q2, v2)):
                mx, my = v(*q)
                labels.append((mx, my + 1.5, lab(val, di), "middle"))
    for n, rd, val, di in loads.get("frame_points", []):
        f = byname.get(n)
        if not f:
            continue
        x, y = v(f["x1"] + (f["x2"] - f["x1"]) * rd, f["y1"] + (f["y2"] - f["y1"]) * rd)
        d.add(Polygon([x, y, x - 2.2, y + 5, x + 2.2, y + 5], fillColor=_c("#111111"), strokeColor=None))
        labels.append((x, y + 6.5, lab(val, di), "middle"))
    npt = 0
    for n, f6 in loads.get("points", []):
        p = pts.get(n)
        if not p:
            continue
        npt += 1
        x, y = v(p["x"], p["y"])
        if isinstance(f6, str):
            d.add(Circle(x, y, 2.0, fillColor=_c(NEG), strokeColor=None))
            labels.append((x + 7, y + 8.5, f6, "start"))
            continue
        for k, (ux, uy) in enumerate(((1, 0), (0, 1))):          # in-plane forces: arrows onto the joint
            if abs(f6[k]) > 1e-12:
                sg = 1 if f6[k] > 0 else -1
                t = (x - ux * 18 * sg, y - uy * 18 * sg)
                _arrow(d, t, (x, y), "#111111", head=2.8, width=0.7)
                labels.append((t[0] - 2 * ux * sg, t[1] + 2 - (6 if uy and sg > 0 else 0), _fmt(abs(f6[k])),
                               "middle"))
        if abs(f6[2]) > 1e-12:                               # out of the plan: marked joint with Fz
            d.add(Circle(x, y, 2.6, fillColor=None, strokeColor=_c("#111111"), strokeWidth=0.7))
            d.add(Circle(x, y, 0.9, fillColor=_c("#111111"), strokeColor=None))
            labels.append((x + 4, y - 8, f"Fz {_fmt(f6[2])}", "start"))
        mom = ", ".join(f"M{k - 2} {_fmt(f6[k])}" for k in range(3, 6) if abs(f6[k]) > 1e-12)
        if mom:
            labels.append((x + 4, y - 15, mom, "start"))
    for x, y, txt in area_labels[:LABEL_CAP]:
        _text(d, x, y, txt, 5.5, DARK)
    for x, y, txt, anchor in labels[:LABEL_CAP]:
        d.add(Rect(x - (len(txt) * 1.45 if anchor == "middle" else 0), y - 1.2, len(txt) * 2.9, 6.6,
                   fillColor=_c("#ffffff"), strokeColor=None))
        _text(d, x, y, txt, 5.2, ink if anchor == "middle" else "#111111", anchor)
    leg = [(fill[k], lab(k[0], k[1])) for k in vals[:8]]
    _legend(d, w, leg)
    return d, (sum(1 for a in areas if a["name"] in aval), len(fl), npt)


# --------------------------------------------------------------------------- load assigns, 3-D (as the programs)

LOAD_INK = {"ETABS": "#111111", "SAFE": "#111111", "SAP2000": "#1f3fd0"}   # measured: black diagrams, SAP2000 blue
AXES = (("X", "#d62828"), ("Y", "#2b9348"), ("Z", "#1d4ed8"))


def load_dir_vector(di: str, axes: tuple[Pt, Pt, Pt] | None = None) -> Pt:
    """Unit vector of a CSI load direction name (Gravity = -Z; Local1..3 from the object's local axes)."""
    g = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0), "Gravity": (0.0, 0.0, -1.0)}
    key = di.replace("Projected", "")
    if key in g:
        return g[key]
    if key.startswith("Local") and axes:
        return axes[int(key[-1]) - 1]
    return (0.0, 0.0, -1.0)


def _arrow(d, a: tuple[float, float], b: tuple[float, float], ink: str, head: float = 2.6, width: float = 0.6):
    """Arrow from a to b (head at b)."""
    from reportlab.graphics.shapes import Line, Polygon
    d.add(Line(a[0], a[1], b[0], b[1], strokeColor=_c(ink), strokeWidth=width))
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L < 1e-6:
        return
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    h = min(head, L * 0.6)
    d.add(Polygon([b[0], b[1], b[0] - ux * h - uy * h * 0.45, b[1] - uy * h + ux * h * 0.45,
                   b[0] - ux * h + uy * h * 0.45, b[1] - uy * h - ux * h * 0.45], fillColor=_c(ink),
                  strokeColor=None))


def _area_normal(coords: list) -> Pt:
    nx = ny = nz = 0.0
    for i, p in enumerate(coords):
        q = coords[(i + 1) % len(coords)]
        nx += (p[1] - q[1]) * (p[2] + q[2])
        ny += (p[2] - q[2]) * (p[0] + q[0])
        nz += (p[0] - q[0]) * (p[1] + q[1])
    n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return (nx / n, ny / n, nz / n)


def load_3d(geo: dict[str, Any], loads: dict[str, list], w: float, h: float, style: str = "ETABS"):
    """One load pattern on the whole model in the programs' 3-D view (Display > Load Assigns): members grey, frame
    distributed loads as load diagrams standing on the frame in the load direction with arrows onto it (values at
    the ends of a varying load, at the middle of a uniform one), frame point loads and joint loads as single arrows
    with their value at the tail, area uniform loads as their value at the area's centre (SAP2000: the global
    vector "Fx, Fy, Fz"), global axes at the origin. loads = {'areas': [(name, value, dir)], 'frames': [(name, rd1,
    rd2, v1, v2, dir)], 'frame_points': [(name, rd, value, dir)], 'points': [(name, [F1, F2, F3, M1, M2, M3])]}.
    Returns (drawing, counts)."""
    from reportlab.graphics.shapes import Line, Polygon, Rect
    ink = LOAD_INK.get(style, "#111111")
    d = _drawing(w, h)
    xyz = _all_xyz(geo) or [(0.0, 0.0, 0.0)]
    size = max(max(p[i] for p in xyz) - min(p[i] for p in xyz) for i in range(3)) or 1.0
    byname = {f["name"]: f for f in geo["frames"]}
    pts = {p["name"]: p for p in geo["points"]}
    fl = [x for x in loads.get("frames", []) if x[0] in byname]
    fp = [x for x in loads.get("frame_points", []) if x[0] in byname]
    jl = [x for x in loads.get("points", []) if x[0] in pts]
    nu = loads.get("nonuniform", [])
    nuv = []                                                # (area, [(xyz, value, unit vector)])
    for n, di, cs in nu:
        nrm = _area_normal([list(c[0]) for c in cs])
        if di.startswith("face"):
            u = nrm if "bottom" in di else tuple(-c for c in nrm)
        elif di.startswith("Local"):
            u = nrm
        else:
            key = {"Global-X": "X", "Global-Y": "Y"}.get(di.replace(" Proj", ""), "Gravity")
            u = load_dir_vector(key)
        nuv.append((n, [(tuple(c[0]), float(c[1]), u) for c in cs]))
    pmax = max((abs(v) for _, cs in nuv for _, v, _ in cs), default=0.0)
    kp = 0.12 * size / pmax if pmax > 0 else 0.0
    wmax = max((max(abs(x[3]), abs(x[4])) for x in fl), default=0.0)
    kd = 0.09 * size / wmax if wmax > 0 else 0.0           # distributed load: largest = 9 % of the model size
    la = 0.12 * size                                       # point / joint arrows
    # frame the drawing on the model plus the load tails
    extra: list[Pt] = []
    for n, r1, r2, v1, v2, di in fl:
        f = byname[n]
        u = load_dir_vector(di, default_axes(_p1(f), _p2(f)))
        for r, val in ((r1, v1), (r2, v2)):
            p = tuple(a + (b - a) * r for a, b in zip(_p1(f), _p2(f)))
            extra.append(tuple(c - uu * kd * val for c, uu in zip(p, u)))
    for n, rd, val, di in fp:
        f = byname[n]
        u = load_dir_vector(di, default_axes(_p1(f), _p2(f)))
        p = tuple(a + (b - a) * rd for a, b in zip(_p1(f), _p2(f)))
        extra.append(tuple(c - uu * la * (1 if val >= 0 else -1) for c, uu in zip(p, u)))
    for n, f6 in jl:
        p = pts[n]
        for k in range(3):
            if abs(f6[k]) > 1e-12:
                extra.append(tuple(c - (la if j == k else 0) * (1 if f6[k] >= 0 else -1)
                                   for j, c in enumerate((p["x"], p["y"], p["z"]))))
    for _, cs in nuv:
        for q, val, u in cs:
            extra.append(tuple(c - uu * kp * val for c, uu in zip(q, u)))
    v = _View([_iso(p) for p in xyz + extra], w - 4, h - 26, margin=22, y0=16)
    P = lambda p: v(*_iso(p))  # noqa: E731
    labels: list[tuple[float, float, str]] = []
    aval = {n: (val, di) for n, val, di in loads.get("areas", [])}
    for a in sorted(geo["areas"], key=lambda a: a["z_max"]):
        flat = [c for p in a["coords"] for c in P(tuple(p))]
        d.add(Polygon(flat, fillColor=_c("#e4e4e4"), strokeColor=_c(GREY), strokeWidth=0.35))
        if a["name"] in aval:
            val, di = aval[a["name"]]
            if style == "SAP2000":
                vec = load_dir_vector(di, (None, None, _area_normal(a["coords"])))   # type: ignore[arg-type]
                txt = ", ".join(_fmt(round(val * c, 10) + 0.0) for c in vec)
            else:
                txt = _fmt(val)
            labels.append((sum(flat[0::2]) / (len(flat) / 2), sum(flat[1::2]) / (len(flat) / 2), txt))
    for f in geo["frames"]:
        (x1, y1), (x2, y2) = P(_p1(f)), P(_p2(f))
        d.add(Line(x1, y1, x2, y2, strokeColor=_c("#5a6f9a"), strokeWidth=0.7))
    for p in geo["points"]:
        if p["restraint"]:
            x, y = P((p["x"], p["y"], p["z"]))
            _support(d, x, y, p["restraint"])
    for n, r1, r2, v1, v2, di in fl:
        f = byname[n]
        a, b = _p1(f), _p2(f)
        u = load_dir_vector(di, default_axes(a, b))
        at = lambda r: tuple(s + (e - s) * r for s, e in zip(a, b))  # noqa: E731
        tail = lambda p, val: tuple(c - uu * kd * val for c, uu in zip(p, u))  # noqa: E731
        p1, p2 = at(r1), at(r2)
        t1, t2 = tail(p1, v1), tail(p2, v2)
        sp1, sp2, st1, st2 = P(p1), P(p2), P(t1), P(t2)
        d.add(Line(*sp1, *st1, strokeColor=_c(ink), strokeWidth=0.6))
        d.add(Line(*st1, *st2, strokeColor=_c(ink), strokeWidth=0.6))
        d.add(Line(*sp2, *st2, strokeColor=_c(ink), strokeWidth=0.6))
        L = math.dist(p1, p2)
        n_arr = max(2, min(9, int(L / (0.08 * size)) + 1))
        for i in range(1, n_arr):
            r = i / n_arr
            q = tuple(s + (e - s) * r for s, e in zip(p1, p2))
            val = v1 + (v2 - v1) * r
            if abs(val) * kd > 1e-9:
                _arrow(d, P(tail(q, val)), P(q), ink, head=2.2, width=0.45)
        if abs(v1 - v2) < 1e-9:
            m = P(tail(at((r1 + r2) / 2), v1))
            labels.append((m[0], m[1] + 2, _fmt(v1)))
        else:
            labels.append((st1[0], st1[1] + 2, _fmt(v1)))
            labels.append((st2[0], st2[1] + 2, _fmt(v2)))
    if nuv:                                 # non-uniform area loads: arrows at the points, outline on the
        rk = lambda q: tuple(round(c, 4) for c in q)  # noqa: E731   outer edges, each value labelled once
        edges: dict[tuple, list] = {}
        pts_nu: dict[tuple, tuple] = {}
        for _, cs in nuv:
            m = len(cs)
            for i in range(m):
                q1, v1, u1 = cs[i]
                q2, v2, _ = cs[(i + 1) % m]
                edges.setdefault(tuple(sorted((rk(q1), rk(q2)))), []).append((q1, v1, q2, v2, u1))
                pts_nu.setdefault(rk(q1), (q1, v1, u1))
        tail = lambda q, val, u: tuple(c - uu * kp * val for c, uu in zip(q, u))  # noqa: E731
        for lst in edges.values():
            if len(lst) == 1:
                q1, v1, q2, v2, u1 = lst[0]
                d.add(Line(*P(tail(q1, v1, u1)), *P(tail(q2, v2, u1)), strokeColor=_c(ink), strokeWidth=0.6))
        allp = list(pts_nu.values())
        step = max(1, len(allp) // 300)
        for q, val, u in allp[::step]:
            if abs(val) * kp > 1e-9:
                _arrow(d, P(tail(q, val, u)), P(q), ink, head=2.0, width=0.4)
        byval: dict[float, tuple] = {}
        for q, val, u in allp:
            if abs(val) > 1e-9:
                k = float(f"{val:.3g}")
                if k not in byval or (q[0] + q[1], q[2]) < (byval[k][0][0] + byval[k][0][1], byval[k][0][2]):
                    byval[k] = (q, val, u)
        keys = sorted(byval)
        if len(keys) > 8:
            keys = [keys[round(i * (len(keys) - 1) / 7)] for i in range(8)]
        for k in keys:
            q, val, u = byval[k]
            st = P(tail(q, val, u))
            labels.append((st[0] - 6, st[1], _fmt(val)))
    for n, rd, val, di in fp:
        f = byname[n]
        a, b = _p1(f), _p2(f)
        u = load_dir_vector(di, default_axes(a, b))
        q = tuple(s + (e - s) * rd for s, e in zip(a, b))
        sgn = 1 if val >= 0 else -1
        t = tuple(c - uu * la * sgn for c, uu in zip(q, u))
        _arrow(d, P(t), P(q), "#111111", head=3.0, width=0.8)
        st = P(t)
        labels.append((st[0], st[1] + 2, _fmt(abs(val))))
    for n, f6 in jl:
        p = pts[n]
        q = (p["x"], p["y"], p["z"])
        for k in range(3):
            if abs(f6[k]) > 1e-12:
                sgn = 1 if f6[k] >= 0 else -1
                t = tuple(c - (la if j == k else 0) * sgn for j, c in enumerate(q))
                _arrow(d, P(t), P(q), "#111111", head=3.0, width=0.8)
                st = P(t)
                labels.append((st[0], st[1] + 2, _fmt(abs(f6[k]))))
        mom = ", ".join(f"M{k - 2} {_fmt(f6[k])}" for k in range(3, 6) if abs(f6[k]) > 1e-12)
        if mom:
            x, y = P(q)
            labels.append((x + 10, y - 6, mom))
    # global axes at the origin (as the programs)
    o = (min(p[0] for p in xyz), min(p[1] for p in xyz), min(p[2] for p in xyz))
    al = 0.08 * size
    for k, (name, col) in enumerate(AXES):
        e = tuple(c + (al if j == k else 0) for j, c in enumerate(o))
        _arrow(d, P(o), P(e), col, head=2.4, width=0.7)
        x, y = P(e)
        _text(d, x + 2, y + 1, name, 5.5, col, "start")
    for x, y, txt in labels[:LABEL_CAP]:
        d.add(Rect(x - len(txt) * 1.45, y - 1.2, len(txt) * 2.9, 6.6, fillColor=_c("#ffffff"), strokeColor=None))
        _text(d, x, y, txt, 5.4, DARK)
    return d, (len([a for a in geo["areas"] if a["name"] in aval]) + len(nuv), len(fl) + len(fp), len(jl))
