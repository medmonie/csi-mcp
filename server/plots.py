"""plot_results (0.36.0): result pictures as PNG files, drawn by the MCP from the program's own results.

The CSI APIs (ETABS / SAFE 23 and 24, SAP2000 27) have no call that produces a picture of a display: cView has only
RefreshView / RefreshWindow, cNamedDisplay is empty and File.ExportFile writes text / database files only (checked on
the ETABS 24.0.0 and SAFE 24.0.0 type libraries, 15 Dec 2026). So the pictures are drawn here, with the programs'
15 contour colours and band steps (diagrams.py), from:
- slab_contours / wall_contours: Results.AreaForceShell (F11 ... V23 per length at the element joints);
- strip_forces (SAFE / ETABS design strips): the 'Strip Forces' table (P, V2, M3 ... along each strip);
- frame_forces: Results.FrameForce at the output stations (P, V2, V3, T, M2, M3), per elevation plane;
- slab_deflection: Results.JointDispl (Uz, Ux, Uy) at the slab element joints, per level;
- punching (ETABS / SAFE): the 'Concrete Slab Design - Punching Shear Data' table (after run_design).
Plans carry the grid lines with their bubbles, the supports and the columns, as the programs' plan views do.
The values are the program's; the drawing is the MCP's, not a copy of the program window.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Literal

from pydantic import Field, model_validator

import diagrams as dg
import safety
from actions import Params, SOFTWARE, UNITS, _read_selected, _selection, action, bridge
from csi_bridge import CSIValidationError, Software, UnitPreset, api_call, as_list, describe_units
from table_tools import rows_to_dataframe

SHELL_COMPS = ("F11", "F22", "F12", "FMax", "FMin", "FVM", "M11", "M22", "M12", "MMax", "MMin", "V13", "V23", "VMax")
FRAME_COMPS = ("bending", "P", "V2", "V3", "T", "M2", "M3")
STRIP_COMPS = ("M3", "V2", "P", "T", "M2", "V3")
DISP_COMPS = ("Uz", "Ux", "Uy")
SOIL_TABLE = "Soil Pressures"
DEFAULTS = {"slab_contours": ["M11", "M22"], "wall_contours": ["F22"], "strip_forces": ["M3"],
            "frame_forces": ["bending"], "slab_deflection": ["Uz"], "punching": ["ratio"],
            "soil_pressure": ["pressure"], "loads": ["all"]}
ALLOWED = {"slab_contours": SHELL_COMPS, "wall_contours": SHELL_COMPS, "strip_forces": STRIP_COMPS,
           "frame_forces": FRAME_COMPS, "slab_deflection": DISP_COMPS, "punching": ("ratio",),
           "soil_pressure": ("pressure",), "loads": ("all",)}
PUNCH_TABLE = "Concrete Slab Design - Punching Shear Data"
W, H = 520.0, 400.0
STRIP_TABLE = "Strip Forces"


class PlotP(Params):
    software: Software = SOFTWARE
    plot: Literal["slab_contours", "wall_contours", "strip_forces", "frame_forces", "slab_deflection",
                  "punching", "soil_pressure", "loads"] = Field(description=(
        "slab_contours: horizontal shells (floors / slabs) per level | wall_contours: vertical shells per wall plane "
        "| strip_forces: design-strip force diagrams per level and layer[[S: (ETABS / SAFE only)]] | frame_forces: "
        "frame P / V / M diagrams per elevation (grid line) | slab_deflection: contour of the slab joints' "
        "displacement (Uz, the deformed shape in plan) per level[[EF: | punching: punching shear critical perimeters "
        "and D/C ratios per level, from the program's slab design (run_design concrete_slab first)]] | soil_pressure: "
        "contour of the soil pressure under mats / footings on area springs per level (compression negative, as "
        "the programs; uplift / tension outlined in red)[[EF:, from the program's 'Soil Pressures' table]][[S:, "
        "derived as area spring stiffness x vertical displacement (SAP2000 has no soil pressure output)]] | loads: the "
        "input loads of each load pattern per level in plan (area uniform loads by value, frame distributed / point "
        "loads, joint loads), as the programs' load assign display"))
    load_patterns: list[str] | None = Field(default=None, max_length=40, description=(
        "loads: the load patterns to draw (default every pattern that has loads)"))
    load_view: Literal["both", "3d", "plan"] = Field(default="both", description=(
        "loads: both (default) = 3d and plan | 3d = the whole model per pattern as the programs' 3-D load assign display (load diagrams and arrows "
        "in the load direction, values; SAP2000 area loads as the global vector) | plan = per level in plan, areas "
        "coloured by value and frame loads laid flat"))
    load_case_or_combo: str | None = Field(default=None, min_length=1, description=(
        "the load case or combination to plot (one); not used by punching (the design combinations govern)"))
    components: list[str] | None = Field(default=None, max_length=8, description=(
        "what to plot, one picture each. Shells: F11 F22 F12 FMax FMin FVM M11 M22 M12 MMax MMin V13 V23 VMax "
        "(forces and moments per length; default M11, M22 for slabs, F22 for walls). Strips: M3 V2 P T M2 V3 "
        "(default M3). Frames: bending (the in-plane moment, default) P V2 V3 T M2 M3. Deflection: Uz (default) Ux "
        "Uy. Punching: ratio. Soil pressure: pressure"))
    levels: list[str] | None = Field(default=None, max_length=50, description=(
        "plans (slab_contours, slab_deflection, strip_forces, punching): story names or elevations to plot (default: every level, up to max_plots)"))
    envelope_value: Literal["absmax", "max", "min"] = Field(default="absmax", description=(
        "combinations / cases with several values per point (envelopes, steps): the larger magnitude (default), "
        "the maximum or the minimum"))
    contour_averaging: Literal["program_default", "joints", "none"] = Field(default="program_default", description=(
        "contours: program_default (ETABS / SAFE: not averaged; SAP2000: averaged at all joints) | joints | none"))
    max_plots: int = Field(default=12, ge=1, le=60, description="pictures at most (levels / planes x components)")
    grids: bool = Field(default=True, description=(
        "plans (slab contours, deflection, strips, punching): draw the grid lines with bubbles, the supports and the "
        "columns, as the programs' plan views (default true)"))
    units: UnitPreset = UNITS

    @model_validator(mode="after")
    def _check(self) -> "PlotP":
        if self.plot not in ("punching", "loads") and not self.load_case_or_combo:
            raise ValueError(f"{self.plot} needs load_case_or_combo")
        allowed = ALLOWED[self.plot]
        comps = self.components or DEFAULTS[self.plot]
        bad = [c for c in comps if c not in allowed]
        if bad:
            raise ValueError(f"components {bad} do not apply to {self.plot}; use {', '.join(allowed)}")
        self.components = list(dict.fromkeys(comps))
        return self


# --------------------------------------------------------------------------- helpers

def _pick(values, how: str) -> float:
    vals = [float(v) for v in values if v == v]
    if not vals:
        return float("nan")
    if how == "max":
        return max(vals)
    if how == "min":
        return min(vals)
    return max(vals, key=abs)


def _stories(sap: Any) -> list[dict[str, Any]]:
    try:
        o = api_call("Story.GetStories_2", sap.Story.GetStories_2)
        return [{"name": str(n), "elevation": float(e)} for n, e in zip(as_list(o[2]), as_list(o[3]))]
    except Exception:  # noqa: BLE001 - SAP2000 has no stories; the levels are then named by Z
        return []


def _level_name(stories: list[dict[str, Any]], z: float) -> str:
    return next((s["name"] for s in stories if abs(s["elevation"] - z) < 1e-3), f"Z = {dg._fmt(z)}")


def _wanted(levels: list[str] | None, stories: list[dict[str, Any]], z: float) -> bool:
    if not levels:
        return True
    name = _level_name(stories, z)
    for lv in levels:
        if lv.strip().lower() == name.lower():
            return True
        try:
            if abs(float(lv) - z) < 1e-3:
                return True
        except ValueError:
            pass
    return False


_COLLECT: list | None = None      # export_report: the drawings of a plot_results call, in file order


def drawings_for(p: "PlotP") -> tuple[dict[str, Any], list[Any]]:
    """Run plot_results and also hand back its drawings (reportlab), one per file, for the Word / PDF report."""
    global _COLLECT
    _COLLECT = []
    try:
        out = plot_results(p)
        return out, list(_COLLECT)
    finally:
        _COLLECT = None


def _save(d: Any, stem: str) -> str:
    if _COLLECT is not None:
        _COLLECT.append(d)
    from doc_export import drawing_png
    png, _, _ = drawing_png(d)
    folder = safety.output_root() / "plots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safety.safe_stem(stem)}_{safety.stamp()}.png"
    with safety.staged_file(path) as tmp:
        tmp.write_bytes(png)
    return str(path)


def _title(d: Any, text: str) -> None:
    dg._text(d, float(d.width) / 2, float(d.height) - 9, text[:120], 6.5, dg.DARK)


def _unit(comp: str, u: dict[str, str], per_length: bool) -> str:
    base = u["force"] + ("" if comp.startswith(("F", "V", "P")) else f"-{u['length']}")
    return f"{base}/{u['length']}" if per_length else base


class _Plan:
    """Model geometry for the plan overlays (grid lines, supports, columns, slab outlines), read once per call."""

    def __init__(self, sap: Any, sw: str, on: bool) -> None:
        self.sap, self.sw, self.on, self._geo = sap, sw, on, None

    def geo(self) -> dict[str, Any]:
        if self._geo is None:
            from grids810 import plan_grids
            from model_read import read_areas, read_frames, read_points
            pts = read_points(self.sap, self.sw)
            coord = {q["name"]: (q["x"], q["y"], q["z"]) for q in pts}
            self._geo = {"points": pts, "frames": read_frames(self.sap, self.sw, coord),
                         "areas": read_areas(self.sap, self.sw, coord), "grids": plan_grids(self.sap, self.sw)}
        return self._geo

    def overlay(self, z: float) -> dict[str, Any] | None:
        return dg.plan_overlay(self.geo(), z) if self.on else None


# --------------------------------------------------------------------------- shells

def _shell_elements(sap: Any, sw: str, cases: list[str], combos: list[str], comps: list[str], how: str,
                    skipped: list) -> list[dict[str, Any]]:
    import results as rs
    df = rs.read_results(sap, sw, "area_forces", cases, combos, "envelope", None, None)
    if df.empty:
        raise CSIValidationError("No shell results for this case / combination.",
                                 hint="Check that the case ran (get_model_status) and that the model has shells.")
    pts = df["PointElm"].unique()
    if len(pts) > 40000:
        raise CSIValidationError(f"{len(pts)} element joints: too many to draw (40000 at most).")
    xyz = {}
    for p_ in pts:
        c = rs._quiet("PointElm.GetCoordCartesian", sap.PointElm.GetCoordCartesian, str(p_), 0.0, 0.0, 0.0)
        if c:
            xyz[str(p_)] = (float(c[0]), float(c[1]), float(c[2]))
    elems = []
    for el, g in df.groupby("Element", sort=False):
        first = g.drop_duplicates("PointElm")
        nodes = [str(n) for n in first["PointElm"]]
        if len(nodes) < 3 or any(n not in xyz for n in nodes):
            continue
        by_pt = {c: g.groupby("PointElm", sort=False)[c].apply(lambda s_: _pick(s_, how)) for c in comps}
        elems.append({"element": str(el), "nodes": nodes, "xyz": [xyz[n] for n in nodes],
                      "values": {c: [float(by_pt[c][n]) for n in first["PointElm"]] for c in comps}})
    if not elems:
        skipped.append(("shells", "no element with joint coordinates"))
    return elems


def _contours(p: PlotP, sap: Any, sw: str, cases, combos, u, out: dict[str, Any], plan: "_Plan",
              disp: dict[str, dict[str, float]] | None = None) -> None:
    comps = p.components
    elems = _shell_elements(sap, sw, cases, combos, ["M11"] if disp is not None else comps, p.envelope_value,
                            out["skipped"])
    if disp is not None:                       # deflection: the joints' displacements at the element corners
        for e in elems:
            e["values"] = {c: [disp.get(n, {}).get(c, float("nan")) for n in e["nodes"]] for c in comps}
        elems = [e for e in elems if all(x == x for c in comps for x in e["values"][c])]
    stories = _stories(sap)
    groups: dict[Any, list[dict]] = defaultdict(list)
    for e in elems:
        xs, ys, zs = zip(*e["xyz"])
        if p.plot in ("slab_contours", "slab_deflection"):
            if max(zs) - min(zs) < 1e-3:
                z = round(sum(zs) / len(zs), 3)
                if _wanted(p.levels, stories, z):
                    groups[("Z", z)].append({**e, "poly": [(x, y) for x, y, _ in e["xyz"]]})
        elif max(xs) - min(xs) < 1e-3 and max(zs) - min(zs) > 1e-3:
            groups[("X", round(xs[0], 3))].append({**e, "poly": [(y, z) for _, y, z in e["xyz"]]})
        elif max(ys) - min(ys) < 1e-3 and max(zs) - min(zs) > 1e-3:
            groups[("Y", round(ys[0], 3))].append({**e, "poly": [(x, z) for x, _, z in e["xyz"]]})
    if not groups:
        out["skipped"].append((p.plot, "no " + ("horizontal shells at the levels asked" if p.plot != "wall_contours"
                                                else "vertical shells in an X or Y plane")))
        return
    if p.plot != "wall_contours":
        keys = sorted(groups, key=lambda k: -k[1])
    else:
        keys = sorted(groups, key=lambda k: -len(groups[k]))
    style = "sap" if sw == "SAP2000" else "etabs"
    avg = {"program_default": None, "joints": True, "none": False}[p.contour_averaging]
    for key in keys:
        where = _level_name(stories, key[1]) if key[0] == "Z" else f"wall plane {key[0]} = {dg._fmt(key[1])}"
        for comp in comps:
            if len(out["files"]) >= p.max_plots:
                out["skipped"].append((f"{comp} - {where}", f"max_plots {p.max_plots} reached"))
                continue
            els = [{"poly": e["poly"], "nodes": e["nodes"], "vals": e["values"][comp]} for e in groups[key]]
            raw = [x for e in els for x in e["vals"]]
            if max((abs(x) for x in raw), default=0.0) < 1e-9:
                out["skipped"].append((f"{comp} - {where}", f"{comp} is zero there"))
                continue
            ov = plan.overlay(key[1]) if key[0] == "Z" else None
            d, (lo, hi) = dg.shell_contour(els, comp, W, H, averaged=True if disp is not None else avg, style=style,
                                           overlay=ov)
            unit = u["length"] if disp is not None else _unit(comp, u, True)
            title = f"{comp} ({unit}) - {where} - {p.load_case_or_combo}"
            _title(d, title)
            out["files"].append({"path": _save(d, f"{sw}_{comp}_{where}_{p.load_case_or_combo}"), "title": title,
                                 "component": comp, "where": where, "elements": len(els),
                                 "min": round(min(raw), 6), "max": round(max(raw), 6),
                                 "drawn_range": [round(lo, 6), round(hi, 6)]})


# --------------------------------------------------------------------------- frames

def _frames(p: PlotP, sap: Any, sw: str, u, out: dict[str, Any]) -> None:
    import results as rs
    from model_read import report_geometry
    geo = report_geometry(sap, sw)
    data = rs.diagram_data(sap, sw, p.load_case_or_combo, ["frame_forces"], "bending", "M11")
    out["skipped"] += data["skipped"]
    if not data.get("forces"):
        out["skipped"].append(("frame_forces", "no frame results for this case / combination"))
        return
    style = "sap" if sw == "SAP2000" else "etabs"
    for title_, axis, c, _ in dg.elevation_planes(geo, 60):
        for comp in p.components:
            if len(out["files"]) >= p.max_plots:
                out["skipped"].append((f"{comp} - {title_}", f"max_plots {p.max_plots} reached"))
                continue
            d, vmax, what = dg.frame_diagram(geo, data["forces"], axis, c, W, H, comp, data.get("axes"), style=style)
            if not vmax:
                continue
            uu = _unit("M" if comp in ("bending", "T", "M2", "M3") else "P", u, False)
            title = f"{what} ({uu}) - {title_} - {p.load_case_or_combo}"
            _title(d, title)
            out["files"].append({"path": _save(d, f"{sw}_{comp}_{title_}_{p.load_case_or_combo}"), "title": title,
                                 "component": comp, "where": title_, "largest_abs": round(float(vmax), 6)})
    if not out["files"]:
        out["skipped"].append(("frame_forces", "no frames in an X or Y elevation plane"))


# --------------------------------------------------------------------------- strips (filled in below)

def _num(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def strip_series(df: Any, comp: str, how: str) -> dict[str, list[tuple[float, float, float, float]]]:
    """'Strip Forces' rows -> {strip: [(station, x, y, value) ...]} along the strip; a station with Before / After rows
    keeps both (a jump), envelope Max / Min rows are reduced by how."""
    out: dict[str, list[tuple[float, float, float, float]]] = {}
    loc_order = {"before": 0, "after": 1}
    for strip, g in df.groupby("StripObject", sort=False):
        pts = []
        keys = ["Station"] + (["Location"] if "Location" in g.columns else [])
        for key, h in g.groupby(keys, sort=False):
            st = _num(key[0] if isinstance(key, tuple) else key)
            loc = str(key[1]).lower() if isinstance(key, tuple) and len(key) > 1 else ""
            pts.append((st, loc_order.get(loc, 0), _num(h["GlobalX"].iloc[0]), _num(h["GlobalY"].iloc[0]),
                        _pick(h[comp].map(_num), how)))
        pts.sort(key=lambda t: (t[0], t[1]))
        out[str(strip)] = [(s, x, y, v) for s, _, x, y, v in pts if v == v and x == x and y == y]
    return out


def strip_diagram(series: dict[str, list[tuple[float, float, float, float]]], comp: str, w: float, h: float,
                  overlay: dict[str, Any] | None = None):
    """Plan of the strips (grey centre lines) with each strip's diagram drawn across it: positive to the strip's
    left (blue), negative to its right (red), scaled so the largest value is 6 % of the plan size; the largest and
    smallest value of each strip written at their stations."""
    from reportlab.graphics.shapes import Line, Polygon, PolyLine
    allxy = [(x, y) for s in series.values() for _, x, y, _ in s]
    vmax = max((abs(v) for s in series.values() for *_, v in s), default=0.0)
    d = dg._drawing(w, h)
    if not allxy or vmax < 1e-12:
        return d, 0.0
    xs, ys = [p[0] for p in allxy], [p[1] for p in allxy]
    size = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    k = 0.06 * size / vmax
    pad = 0.07 * size
    box = [(min(xs) - pad, min(ys) - pad), (max(xs) + pad, max(ys) + pad)]
    grid_pts = dg.overlay_points(overlay, allxy)
    v = dg._View(allxy + box + grid_pts, w, h - 14, margin=14 + dg.overlay_margin(overlay, allxy, w), y0=12)
    dg.draw_overlay(d, v, overlay, allxy)
    for name, s in series.items():
        if len(s) < 2:
            continue
        (x0, y0), (x1, y1) = (s[0][1], s[0][2]), (s[-1][1], s[-1][2])
        L = math.hypot(x1 - x0, y1 - y0) or 1.0
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L          # left normal of the strip direction
        d.add(Line(*v(x0, y0), *v(x1, y1), strokeColor=dg._c(dg.GREY), strokeWidth=0.6))
        top = [(x + nx * val * k, y + ny * val * k) for _, x, y, val in s]
        for i in range(len(s) - 1):
            a, b = s[i], s[i + 1]
            if a[0] == b[0] and a[1] == b[1] and a[2] == b[2]:
                continue
            for lo_hi in ((a, b),):
                pa, pb = lo_hi
                same = (pa[3] >= 0) == (pb[3] >= 0)
                quads = [(pa, pb)] if same else []
                if not same:                 # split at the zero crossing
                    t = pa[3] / (pa[3] - pb[3])
                    z = (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]), pa[2] + t * (pb[2] - pa[2]), 0.0)
                    quads = [(pa, z), (z, pb)]
                for qa, qb in quads:
                    pos = (qa[3] + qb[3]) >= 0
                    poly = [(qa[1], qa[2]), (qb[1], qb[2]), (qb[1] + nx * qb[3] * k, qb[2] + ny * qb[3] * k),
                            (qa[1] + nx * qa[3] * k, qa[2] + ny * qa[3] * k)]
                    col = dg.FILL_POS if pos else dg.FILL_NEG
                    d.add(Polygon([c for p_ in poly for c in v(*p_)], fillColor=dg._c(col), strokeColor=None))
        d.add(PolyLine([c for p_ in top for c in v(*p_)], strokeColor=dg._c(dg.DARK), strokeWidth=0.5))
        i_max = max(range(len(s)), key=lambda i: s[i][3])
        i_min = min(range(len(s)), key=lambda i: s[i][3])
        for i in dict.fromkeys((i_max, i_min)):
            _, x, y, val = s[i]
            if abs(val) < 1e-9 * vmax:
                continue
            px, py_ = v(x + nx * val * k, y + ny * val * k)
            dg._text(d, px, py_ + (2 if val >= 0 else -6), dg._fmt(val), 4.8, dg.POS if val >= 0 else dg.NEG)
        mx, my = v((x0 + x1) / 2, (y0 + y1) / 2)
        dg._text(d, mx, my - 6, name, 4.2, dg.GREY)
    dg._legend(d, w, [(dg.FILL_POS, f"{comp} positive (left of the strip)"),
                      (dg.FILL_NEG, f"{comp} negative (right of the strip)")])
    return d, vmax


def _strips(p: PlotP, sap: Any, sw: str, cases, combos, u, out: dict[str, Any], plan: "_Plan") -> None:
    import db_edit
    keys = [t["key"] for t in bridge.available_tables(sap)]
    if STRIP_TABLE not in keys:
        raise CSIValidationError(f"The table '{STRIP_TABLE}' is not available now.",
                                 hint="It needs design strips and analysis results (create_strips, run_analysis).")
    fields, rows, _, warnings = _read_selected(sw, sap, STRIP_TABLE, cases, combos)
    out["skipped"] += [("display selection", w_) for w_ in warnings]
    df = rows_to_dataframe(fields, rows)
    need = {"StripObject", "Station", "GlobalX", "GlobalY", "GlobalZ"}
    if df.empty or need - set(df.columns):
        raise CSIValidationError(f"No strip forces for '{p.load_case_or_combo}'"
                                 + (f" (table fields {list(df.columns)})" if not df.empty else "") + ".")
    if "OutputCase" in df.columns:
        df = df[df["OutputCase"].astype(str).str.lower() == p.load_case_or_combo.strip().lower()]
    layer: dict[str, str] = {}
    try:
        for r in db_edit.read_table(sap, "Strip Object Connectivity")[2]:
            layer[str(r.get("Name"))] = str(r.get("Layer") or "")
    except Exception:  # noqa: BLE001 - the layer only splits the pictures
        pass
    stories = _stories(sap)
    zs = df.groupby("StripObject")["GlobalZ"].apply(lambda s_: round(float(s_.map(_num).mean()), 3))
    groups: dict[tuple[float, str], list[str]] = defaultdict(list)
    for strip, z in zs.items():
        if _wanted(p.levels, stories, z):
            groups[(z, layer.get(str(strip), ""))].append(str(strip))
    if not groups:
        out["skipped"].append(("strip_forces", "no strips at the levels asked"))
        return
    for (z, lay) in sorted(groups, key=lambda k_: (-k_[0], k_[1])):
        where = _level_name(stories, z) + (f", layer {lay}" if lay else "")
        sub = df[df["StripObject"].astype(str).isin(groups[(z, lay)])]
        for comp in p.components:
            if comp not in sub.columns:
                out["skipped"].append((f"{comp} - {where}", f"the table has no {comp} column"))
                continue
            if len(out["files"]) >= p.max_plots:
                out["skipped"].append((f"{comp} - {where}", f"max_plots {p.max_plots} reached"))
                continue
            series = strip_series(sub, comp, p.envelope_value)
            d, vmax = strip_diagram(series, comp, W, H, plan.overlay(z))
            if not vmax:
                out["skipped"].append((f"{comp} - {where}", f"{comp} is zero there"))
                continue
            uu = _unit("M" if comp in ("M3", "M2", "T") else "P", u, False)
            title = f"Strip {comp} ({uu}) - {where} - {p.load_case_or_combo}"
            _title(d, title)
            vals = [val for s in series.values() for *_, val in s]
            out["files"].append({"path": _save(d, f"{sw}_strip_{comp}_{where}_{p.load_case_or_combo}"),
                                 "title": title, "component": comp, "where": where, "strips": len(series),
                                 "min": round(min(vals), 6), "max": round(max(vals), 6)})


# --------------------------------------------------------------------------- deflection and punching

def _displacements(sap: Any, sw: str, cases, combos, comps: list[str], how: str) -> dict[str, dict[str, float]]:
    """{point element: {Uz: .., Ux: .., Uy: ..}} from Results.JointDispl (envelopes reduced by how)."""
    import results as rs
    df = rs.read_results(sap, sw, "joint_displacements", cases, combos, "envelope", None, None)
    if df.empty:
        raise CSIValidationError("No joint displacements for this case / combination.",
                                 hint="Check that the case ran (get_model_status).")
    col = {"Ux": "U1", "Uy": "U2", "Uz": "U3"}
    key = "Element" if "Element" in df.columns else "Joint"
    out: dict[str, dict[str, float]] = {}
    for n, g in df.groupby(key, sort=False):
        out[str(n)] = {c: _pick(g[col[c]].map(_num), how) for c in comps}
    return out


def _punching(p: PlotP, sap: Any, sw: str, out: dict[str, Any], plan: "_Plan") -> None:
    from design import punching_results
    rows = [r for r in punching_results(sap, sw) if str(r.get("table", "")).endswith("Punching Shear Data")]
    if not rows:
        raise CSIValidationError(f"No punching shear results: the table '{PUNCH_TABLE}' is not available now.",
                                 hint="Run the slab design first (run_design kind concrete_slab), with columns or "
                                      "point supports / loads that the program checks for punching.")
    stories = _stories(sap)
    geo = plan.geo()
    zof = {q["name"]: q["z"] for q in geo["points"]}
    levels: dict[float, list[dict[str, Any]]] = defaultdict(list)
    # the table is in the model's database units whatever the present units (measured: CSI's kip-in example read
    # in kN_m gave inches): place each check at its point's API coordinates and scale the perimeter the same way
    xyz = {q["name"]: (q["x"], q["y"], q["z"]) for q in geo["points"]}
    scales: list[float] = []
    for r in rows:
        pt = str(r.get("Point", "")).split(".")[0]
        c = xyz.get(pt)
        if c is None:
            try:
                o = api_call("PointObj.GetCoordCartesian", sap.PointObj.GetCoordCartesian, pt, 0.0, 0.0, 0.0)
                c = xyz[pt] = (float(o[0]), float(o[1]), float(o[2]))
            except Exception:  # noqa: BLE001
                c = None
        tx, ty = _num(r.get("GlobalX")), _num(r.get("GlobalY"))
        if c is not None and math.hypot(tx, ty) > 1e-9:
            scales.append(math.hypot(c[0], c[1]) / math.hypot(tx, ty))
    k = sorted(scales)[len(scales) // 2] if scales else 1.0
    for r in rows:
        pt = str(r.get("Point", "")).split(".")[0]
        c = xyz.get(pt) or (_num(r.get("GlobalX")) * k, _num(r.get("GlobalY")) * k, 0.0)
        z = round(float(c[2]), 3)
        per = r.get("Perimeter")
        if _wanted(p.levels, stories, z):
            levels[z].append({"x": c[0], "y": c[1], "ratio": r.get("Ratio"),
                              "perimeter": per * k if isinstance(per, float) else per, "location": r.get("Location"),
                              "status": r.get("Status"), "point": pt, "combo": r.get("Combo")})
    if not levels:
        out["skipped"].append(("punching", "no punching checks at the levels asked"))
        return
    for z in sorted(levels, reverse=True):
        if len(out["files"]) >= p.max_plots:
            out["skipped"].append((f"punching - {_level_name(stories, z)}", f"max_plots {p.max_plots} reached"))
            continue
        where = _level_name(stories, z)
        slabs = [[(c[0], c[1]) for c in a["coords"]] for a in geo["areas"]
                 if abs(a["z_max"] - a["z_min"]) < 1e-3 and abs(a["z_min"] - z) < 1e-3]
        pts = levels[z]
        d, worst = dg.punching_plan(pts, slabs, W, H, plan.overlay(z))
        title = f"Punching shear D/C ratios - {where}"
        _title(d, title)
        ratios = [float(q["ratio"]) for q in pts if isinstance(q["ratio"], float)]
        out["files"].append({"path": _save(d, f"{sw}_punching_{where}"), "title": title, "component": "ratio",
                             "where": where, "points": len(pts), "max": round(max(ratios), 4) if ratios else None,
                             "over_1": sorted(q["point"] for q in pts if isinstance(q["ratio"], float)
                                              and q["ratio"] > 1.0),
                             "checks": [{k: q[k] for k in ("point", "x", "y", "ratio", "location", "status", "combo")}
                                        for q in pts][:200]})


# --------------------------------------------------------------------------- soil pressure

def _soil_from_table(p: PlotP, sap: Any, sw: str, cases, combos) -> list[dict[str, Any]] | None:
    keys = [t["key"] for t in bridge.available_tables(sap)]
    if SOIL_TABLE not in keys:
        return None
    fields, rows, _, _ = _read_selected(sw, sap, SOIL_TABLE, cases, combos)
    df = rows_to_dataframe(fields, rows)
    if df.empty or {"ShellElm", "Joint", "SoilPressure", "GlobalX", "GlobalY"} - set(df.columns):
        return None
    if "OutputCase" in df.columns:
        df = df[df["OutputCase"].astype(str).str.lower() == p.load_case_or_combo.strip().lower()]
    zc: dict[str, float] = {}
    elems = []
    for el, g in df.groupby("ShellElm", sort=False):
        first = g.drop_duplicates("Joint")
        nodes = [str(n) for n in first["Joint"]]
        if len(nodes) < 3:
            continue
        if "GlobalZ" in g.columns:
            z = _num(first["GlobalZ"].iloc[0])
        else:
            if nodes[0] not in zc:
                c = None
                try:
                    c = api_call("PointElm.GetCoordCartesian", sap.PointElm.GetCoordCartesian, nodes[0], 0.0, 0.0, 0.0)
                except Exception:  # noqa: BLE001
                    pass
                zc[nodes[0]] = float(c[2]) if c else 0.0
            z = zc[nodes[0]]
        by = g.groupby("Joint", sort=False)["SoilPressure"].apply(lambda s_: _pick(s_.map(_num), p.envelope_value))
        elems.append({"element": str(el), "nodes": nodes,
                      "xyz": [(_num(x), _num(y), z) for x, y in zip(first["GlobalX"], first["GlobalY"])],
                      "values": {"pressure": [float(by[n]) for n in first["Joint"]]}, "separated": set()})
    return elems


def _soil_derived(p: PlotP, sap: Any, sw: str, cases, combos, skipped: list) -> list[dict[str, Any]]:
    """Area spring stiffness x vertical displacement at the element joints (compression negative, as the programs'
    table). Compression-only springs give 0 where the joint lifts (marked separated), tension-only the reverse."""
    import results as rs
    df = rs.read_results(sap, sw, "area_forces", cases, combos, "envelope", None, None)
    if df.empty:
        raise CSIValidationError("No shell results for this case / combination.")
    disp = _displacements(sap, sw, cases, combos, ["Uz"], p.envelope_value)
    springs: dict[str, tuple[float, int]] = {}
    for area in df["Area"].unique():
        o = None
        try:
            o = api_call("AreaObj.GetSpring", sap.AreaObj.GetSpring, str(area))
        except Exception:  # noqa: BLE001
            pass
        if not o or int(o[0] or 0) == 0:
            continue
        kinds, ks, simple = as_list(o[1]), as_list(o[2]), as_list(o[3])
        k = sum(float(x) for t, x in zip(kinds, ks) if int(t) == 1)   # simple springs, per unit area
        if k > 0:
            springs[str(area)] = (k, int(simple[0]) if simple else 1)
    if not springs:
        raise CSIValidationError("No area springs in the model: no soil pressure to plot.",
                                 hint="Assign area springs (assign_area_properties) to the mat / footing areas.")
    xyz: dict[str, tuple[float, float, float]] = {}
    elems = []
    for el, g in df.groupby("Element", sort=False):
        area = str(g["Area"].iloc[0])
        if area not in springs:
            continue
        k, kind = springs[area]
        nodes = [str(n) for n in g.drop_duplicates("PointElm")["PointElm"]]
        for n in nodes:
            if n not in xyz:
                c = api_call("PointElm.GetCoordCartesian", sap.PointElm.GetCoordCartesian, n, 0.0, 0.0, 0.0)
                xyz[n] = (float(c[0]), float(c[1]), float(c[2]))
        vals, sep = [], set()
        for n in nodes:
            q = k * disp.get(n, {}).get("Uz", 0.0)
            if kind == 2 and q > 0:
                q, _ = 0.0, sep.add(n)
            elif kind == 3 and q < 0:
                q, _ = 0.0, sep.add(n)
            vals.append(q)
        elems.append({"element": str(el), "nodes": nodes, "xyz": [xyz[n] for n in nodes],
                      "values": {"pressure": vals}, "separated": sep})
    skipped.append(("soil pressure", "derived: area spring stiffness x Uz at the element joints"))
    return elems


def _soil(p: PlotP, sap: Any, sw: str, cases, combos, u, out: dict[str, Any], plan: "_Plan") -> None:
    elems = None if sw == "SAP2000" else _soil_from_table(p, sap, sw, cases, combos)
    out["source"] = f"table '{SOIL_TABLE}'" if elems is not None else "area spring stiffness x Uz"
    if elems is None:
        elems = _soil_derived(p, sap, sw, cases, combos, out["skipped"])
    if not elems:
        raise CSIValidationError(f"No soil pressures for '{p.load_case_or_combo}'.",
                                 hint="Mats / footings need area springs and analysis results.")
    stories = _stories(sap)
    groups: dict[float, list[dict]] = defaultdict(list)
    for e in elems:
        zs = [c[2] for c in e["xyz"]]
        z = round(sum(zs) / len(zs), 3)
        if max(zs) - min(zs) < 1e-3 and _wanted(p.levels, stories, z):
            groups[z].append(e)
    style = "sap" if sw == "SAP2000" else "etabs"
    avg = {"program_default": None, "joints": True, "none": False}[p.contour_averaging]
    pu = f"{u['force']}/{u['length']}2"
    for z in sorted(groups, reverse=True):
        where = _level_name(stories, z)
        if len(out["files"]) >= p.max_plots:
            out["skipped"].append((f"soil pressure - {where}", f"max_plots {p.max_plots} reached"))
            continue
        els = [{"poly": [(x, y) for x, y, _ in e["xyz"]], "nodes": e["nodes"], "vals": e["values"]["pressure"]}
               for e in groups[z]]
        uplift = [e for e in groups[z] if e["separated"] or any(x > 1e-9 for x in e["values"]["pressure"])]
        ov = plan.overlay(z) or {}
        ov = {**ov, "flag_polys": [[(x, y) for x, y, _ in e["xyz"]] for e in uplift]}
        d, (lo, hi) = dg.shell_contour(els, "Soil", W, H, averaged=avg, style=style, overlay=ov)
        title = f"Soil pressure ({pu}) - {where} - {p.load_case_or_combo}"
        _title(d, title)
        raw = [x for e in els for x in e["vals"]]
        out["files"].append({"path": _save(d, f"{sw}_soil_{where}_{p.load_case_or_combo}"), "title": title,
                             "component": "pressure", "where": where, "elements": len(els),
                             "min": round(min(raw), 6), "max": round(max(raw), 6),
                             "max_compression": round(-min(min(raw), 0.0), 6),
                             "uplift_elements": len(uplift),
                             "uplift_note": ("tension (positive) or separated joints in the red-outlined elements"
                                             if uplift else "none: the whole footprint is in compression")})


# --------------------------------------------------------------------------- input loads

def read_loads_raw(sap: Any, sw: str | None = None) -> dict[str, list]:
    """Assigned loads with their numbers (present units): {'areas': [(name, pattern, value, dir)], 'frames': [(name,
    pattern, rd1, rd2, v1, v2, dir)], 'frame_points': [(name, pattern, rd, value, dir)], 'points': [(name, pattern,
    [F1..M3])]}."""
    from model_read import LOAD_DIRS, _group_call, _names, _try

    def rows(coll: str, method: str) -> list[list[Any]]:
        g = _group_call(sap, f"{coll}.{method}")
        if g is not None:
            return [g]
        return [o for o in (_try(sap, f"{coll}.{method}", n) for n in _names(sap, coll)[:20000]) if o and o[0]]

    def dname(code: Any) -> str:
        return str(LOAD_DIRS.get(int(code), code))
    out: dict[str, list] = {"areas": [], "frames": [], "frame_points": [], "points": []}
    for o in rows("AreaObj", "GetLoadUniform"):
        for n, pat, di, val in zip(*(as_list(o[i]) for i in (1, 2, 4, 5))):
            out["areas"].append((str(n), str(pat), float(val), dname(di)))
    for o in rows("FrameObj", "GetLoadDistributed"):
        for n, pat, di, r1, r2, v1, v2 in zip(*(as_list(o[i]) for i in (1, 2, 5, 6, 7, 10, 11))):
            out["frames"].append((str(n), str(pat), float(r1), float(r2), float(v1), float(v2), dname(di)))
    for o in rows("FrameObj", "GetLoadPoint"):
        for n, pat, di, rd, val in zip(*(as_list(o[i]) for i in (1, 2, 5, 6, 8))):
            out["frame_points"].append((str(n), str(pat), float(rd), float(val), dname(di)))
    for o in rows("PointObj", "GetLoadForce"):
        for n, pat, *f in zip(*(as_list(o[i]) for i in (1, 2, 5, 6, 7, 8, 9, 10))):
            out["points"].append((str(n), str(pat), [float(x) for x in f]))
    out["nonuniform"] = []
    if sw:
        from nonuniform import read_nonuniform
        out["nonuniform"] = [(x["area"], x["pattern"], x["dir"], x.get("outline") or x["corners"])
                             for x in read_nonuniform(sap, sw)]
    return out


def _loads(p: PlotP, sap: Any, sw: str, u: dict, out: dict[str, Any], plan: "_Plan") -> None:
    raw = read_loads_raw(sap, sw)
    pats_with = sorted({x[1] for k in raw for x in raw[k]})
    pats = p.load_patterns or pats_with
    allp = bridge.try_name_list(sap, ["LoadPatterns"])[0] or []
    miss = [x for x in pats if x not in allp]
    if miss:
        raise CSIValidationError(f"Load patterns not defined: {miss}.", hint=f"Patterns: {allp[:40]}")
    if not pats:
        raise CSIValidationError("No loads are assigned in the model.")
    geo = plan.geo()
    if p.load_view in ("3d", "both"):
        _loads_3d(p, raw, pats, geo, sw, u, out)
        if p.load_view == "3d":
            return
    stories = _stories(sap)
    zof = {q["name"]: q["z"] for q in geo["points"]}
    fz = {f["name"]: (f["z1"], f["z2"]) for f in geo["frames"]}
    az = {a["name"]: (a["z_min"], a["z_max"]) for a in geo["areas"]}
    plan_on = p.grids
    for pat in pats:
        per: dict[float, dict[str, list]] = defaultdict(lambda: defaultdict(list))
        off = 0
        for n, pt, val, di in raw["areas"]:
            if pt == pat and n in az:
                if abs(az[n][1] - az[n][0]) < 1e-6:
                    per[round(az[n][0], 3)]["areas"].append((n, val, di))
                else:
                    off += 1
        for n, pt, r1, r2, v1, v2, di in raw["frames"]:
            if pt == pat and n in fz:
                if abs(fz[n][1] - fz[n][0]) < 1e-6:
                    per[round(fz[n][0], 3)]["frames"].append((n, r1, r2, v1, v2, di))
                else:
                    off += 1
        for n, pt, rd, val, di in raw["frame_points"]:
            if pt == pat and n in fz:
                if abs(fz[n][1] - fz[n][0]) < 1e-6:
                    per[round(fz[n][0], 3)]["frame_points"].append((n, rd, val, di))
                else:
                    off += 1
        for n, pt, f in raw["points"]:
            if pt == pat and n in zof:
                per[round(zof[n], 3)]["points"].append((n, f))
        nu = sum(1 for x in raw["nonuniform"] if x[1] == pat)
        if nu:
            out["skipped"].append((f"loads {pat}", f"{nu} non-uniform area loads are drawn in the 3-D view"))
        if off:
            out["skipped"].append((f"loads {pat}", f"{off} loads on walls / columns (not horizontal) are not drawn "
                                                   "in plan"))
        if not per:
            out["skipped"].append((f"loads {pat}", "no loads in this pattern"))
        for z in sorted(per, reverse=True):
            if not _wanted(p.levels, stories, z):
                continue
            where = _level_name(stories, z)
            if len(out["files"]) >= p.max_plots:
                out["skipped"].append((f"loads {pat} - {where}", f"max_plots {p.max_plots} reached"))
                continue
            d, (na, nf, npt) = dg.load_plan(geo, z, per[z], W, H, plan.overlay(z) if plan_on else None, sw)
            dirs = sorted({x[-1] for k in ("areas", "frames", "frame_points") for x in per[z].get(k, [])})
            f_, l_ = u["force"], u["length"]
            lv = where if where.startswith("Z =") else f"{where} - Z = {dg._fmt(z)}"
            title = (f"Plan View - {lv} ({l_})  Load Assigns ({pat})  "
                     f"[{f_}/{l_}\u00b2, {f_}/{l_}, {f_}]  {', '.join(dirs) or 'Global'}")
            _title(d, title)
            out["files"].append({"path": _save(d, f"{sw}_loads_{pat}_{where}"), "title": title,
                                 "component": pat, "where": where, "loaded_areas": na, "loaded_frames": nf,
                                 "loaded_points": npt})


def _loads_3d(p: PlotP, raw: dict[str, list], pats: list[str], geo: dict[str, Any], sw: str, u: dict,
              out: dict[str, Any]) -> None:
    names = {k: {x["name"] for x in geo[k]} for k in ("areas", "frames", "points")}
    for pat in pats:
        loads = {"areas": [(n, val, di) for n, pt, val, di in raw["areas"] if pt == pat and n in names["areas"]],
                 "frames": [(n, r1, r2, v1, v2, di) for n, pt, r1, r2, v1, v2, di in raw["frames"]
                            if pt == pat and n in names["frames"]],
                 "frame_points": [(n, rd, val, di) for n, pt, rd, val, di in raw["frame_points"]
                                  if pt == pat and n in names["frames"]],
                 "points": [(n, f) for n, pt, f in raw["points"] if pt == pat and n in names["points"]],
                 "nonuniform": [(n, di, cs) for n, pt, di, cs in raw["nonuniform"] if pt == pat]}
        if not any(loads.values()):
            out["skipped"].append((f"loads {pat}", "no loads in this pattern"))
            continue
        if len(out["files"]) >= p.max_plots:
            out["skipped"].append((f"loads {pat}", f"max_plots {p.max_plots} reached"))
            continue
        d, (na, nf, npt) = dg.load_3d(geo, loads, W, H, sw)
        dirs = sorted({x[-1] for k in ("areas", "frames", "frame_points") for x in loads[k]}
                      | {x[1] for x in loads["nonuniform"]})
        f_, l_ = u["force"], u["length"]
        title = (f"3-D View  Load Assigns ({pat})  [{f_}/{l_}\u00b2, {f_}/{l_}, {f_}]  "
                 f"{', '.join(dirs) or 'Global'}")
        _title(d, title)
        out["files"].append({"path": _save(d, f"{sw}_loads_{pat}_3D"), "title": title, "component": pat,
                             "where": "3-D", "loaded_areas": na, "loaded_frames": nf, "loaded_points": npt,
                             "directions": dirs})


# --------------------------------------------------------------------------- action

@action("plot_results", "Pictures (PNG files) of the results for one load case or combination, drawn from the "
        "program's own results with its contour colours: slab contours per level and wall contours per plane "
        "(shell F11 ... V23, e.g. M11 / M22 moments, V13 / V23 shears, F11 / F22 axial), [[EF:design strip force "
        "diagrams (M3, V2, P) per level, punching shear D/C ratios per level, ]]frame axial / shear / moment diagrams per "
        "elevation, slab deflection contours and soil pressure (mats / footings on area springs, uplift flagged) per level; plans with grid lines, supports and columns. The CSI API cannot "
        "export the program's own displays, so these are drawn by the MCP. Answers with the file paths, the value "
        "range of each picture and what was skipped.", "Results", "read", PlotP, long_running=True,
        options={"plot": {"strip_forces": "EF", "punching": "EF"}})
def plot_results(p: PlotP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    cases, combos = _selection(sap, [p.load_case_or_combo]) if p.plot not in ("punching", "loads") else ([], [])
    out: dict[str, Any] = {"software": p.software, "plot": p.plot, "load_case_or_combo": p.load_case_or_combo,
                           "components": p.components, "envelope_value": p.envelope_value,
                           "units": describe_units(p.units), "files": [], "skipped": []}
    u = describe_units(p.units)
    with bridge.units_scope(sap, p.units):
        plan = _Plan(sap, p.software, p.grids)
        if p.plot in ("slab_contours", "wall_contours"):
            _contours(p, sap, p.software, cases, combos, u, out, plan)
        elif p.plot == "slab_deflection":
            disp = _displacements(sap, p.software, cases, combos, p.components, p.envelope_value)
            _contours(p, sap, p.software, cases, combos, u, out, plan, disp)
        elif p.plot == "frame_forces":
            _frames(p, sap, p.software, u, out)
        elif p.plot == "punching":
            _punching(p, sap, p.software, out, plan)
        elif p.plot == "soil_pressure":
            _soil(p, sap, p.software, cases, combos, u, out, plan)
        elif p.plot == "loads":
            _loads(p, sap, p.software, u, out, plan)
        else:
            _strips(p, sap, p.software, cases, combos, u, out, plan)
    out["folder"] = str(safety.output_root() / "plots")
    out["note"] = ("Drawn by the MCP from the program's results (the API cannot export the program's own display). "
                   "Values per unit length for shells.")
    return out

