"""plot_results (0.36.0): result pictures as PNG files, drawn by the MCP from the program's own results.

The CSI APIs (ETABS / SAFE 23 and 24, SAP2000 27) have no call that produces a picture of a display: cView has only
RefreshView / RefreshWindow, cNamedDisplay is empty and File.ExportFile writes text / database files only (checked on
the ETABS 24.0.0 and SAFE 24.0.0 type libraries, 15 Dec 2026). So the pictures are drawn here, with the programs'
15 contour colours and band steps (diagrams.py), from:
- slab_contours / wall_contours: Results.AreaForceShell (F11 ... V23 per length at the element joints);
- strip_forces (SAFE / ETABS design strips): the 'Strip Forces' table (P, V2, M3 ... along each strip);
- frame_forces: Results.FrameForce at the output stations (P, V2, V3, T, M2, M3), per elevation plane.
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
DEFAULTS = {"slab_contours": ["M11", "M22"], "wall_contours": ["F22"], "strip_forces": ["M3"],
            "frame_forces": ["bending"]}
W, H = 520.0, 400.0
STRIP_TABLE = "Strip Forces"


class PlotP(Params):
    software: Software = SOFTWARE
    plot: Literal["slab_contours", "wall_contours", "strip_forces", "frame_forces"] = Field(description=(
        "slab_contours: horizontal shells (floors / slabs) per level | wall_contours: vertical shells per wall plane "
        "| strip_forces: design-strip force diagrams per level and layer[[S: (ETABS / SAFE only)]] | frame_forces: "
        "frame P / V / M diagrams per elevation (grid line)"))
    load_case_or_combo: str = Field(min_length=1, description="the load case or combination to plot (one)")
    components: list[str] | None = Field(default=None, max_length=8, description=(
        "what to plot, one picture each. Shells: F11 F22 F12 FMax FMin FVM M11 M22 M12 MMax MMin V13 V23 VMax "
        "(forces and moments per length; default M11, M22 for slabs, F22 for walls). Strips: M3 V2 P T M2 V3 "
        "(default M3). Frames: bending (the in-plane moment, default) P V2 V3 T M2 M3"))
    levels: list[str] | None = Field(default=None, max_length=50, description=(
        "slab_contours / strip_forces: story names or elevations to plot (default: every level, up to max_plots)"))
    envelope_value: Literal["absmax", "max", "min"] = Field(default="absmax", description=(
        "combinations / cases with several values per point (envelopes, steps): the larger magnitude (default), "
        "the maximum or the minimum"))
    contour_averaging: Literal["program_default", "joints", "none"] = Field(default="program_default", description=(
        "contours: program_default (ETABS / SAFE: not averaged; SAP2000: averaged at all joints) | joints | none"))
    max_plots: int = Field(default=12, ge=1, le=60, description="pictures at most (levels / planes x components)")
    units: UnitPreset = UNITS

    @model_validator(mode="after")
    def _check(self) -> "PlotP":
        allowed = {"slab_contours": SHELL_COMPS, "wall_contours": SHELL_COMPS, "strip_forces": STRIP_COMPS,
                   "frame_forces": FRAME_COMPS}[self.plot]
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


def _save(d: Any, stem: str) -> str:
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


def _contours(p: PlotP, sap: Any, sw: str, cases, combos, u, out: dict[str, Any]) -> None:
    comps = p.components
    elems = _shell_elements(sap, sw, cases, combos, comps, p.envelope_value, out["skipped"])
    stories = _stories(sap)
    groups: dict[Any, list[dict]] = defaultdict(list)
    for e in elems:
        xs, ys, zs = zip(*e["xyz"])
        if p.plot == "slab_contours":
            if max(zs) - min(zs) < 1e-3:
                z = round(sum(zs) / len(zs), 3)
                if _wanted(p.levels, stories, z):
                    groups[("Z", z)].append({**e, "poly": [(x, y) for x, y, _ in e["xyz"]]})
        elif max(xs) - min(xs) < 1e-3 and max(zs) - min(zs) > 1e-3:
            groups[("X", round(xs[0], 3))].append({**e, "poly": [(y, z) for _, y, z in e["xyz"]]})
        elif max(ys) - min(ys) < 1e-3 and max(zs) - min(zs) > 1e-3:
            groups[("Y", round(ys[0], 3))].append({**e, "poly": [(x, z) for x, _, z in e["xyz"]]})
    if not groups:
        out["skipped"].append((p.plot, "no " + ("horizontal shells at the levels asked" if p.plot == "slab_contours"
                                                else "vertical shells in an X or Y plane")))
        return
    if p.plot == "slab_contours":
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
            d, (lo, hi) = dg.shell_contour(els, comp, W, H, averaged=avg, style=style)
            title = f"{comp} ({_unit(comp, u, True)}) - {where} - {p.load_case_or_combo}"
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


def strip_diagram(series: dict[str, list[tuple[float, float, float, float]]], comp: str, w: float, h: float):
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
    v = dg._View(allxy + [(min(xs) - pad, min(ys) - pad), (max(xs) + pad, max(ys) + pad)], w, h - 14, margin=14,
                 y0=12)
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


def _strips(p: PlotP, sap: Any, sw: str, cases, combos, u, out: dict[str, Any]) -> None:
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
            d, vmax = strip_diagram(series, comp, W, H)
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


# --------------------------------------------------------------------------- action

@action("plot_results", "Pictures (PNG files) of the results for one load case or combination, drawn from the "
        "program's own results with its contour colours: slab contours per level and wall contours per plane "
        "(shell F11 ... V23, e.g. M11 / M22 moments, V13 / V23 shears, F11 / F22 axial), [[EF:design strip force "
        "diagrams (M3, V2, P) per level, ]]frame axial / shear / moment diagrams per elevation. The CSI API cannot "
        "export the program's own displays, so these are drawn by the MCP. Answers with the file paths, the value "
        "range of each picture and what was skipped.", "Results", "read", PlotP, long_running=True,
        options={"plot": {"strip_forces": "EF"}})
def plot_results(p: PlotP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    cases, combos = _selection(sap, [p.load_case_or_combo])
    out: dict[str, Any] = {"software": p.software, "plot": p.plot, "load_case_or_combo": p.load_case_or_combo,
                           "components": p.components, "envelope_value": p.envelope_value,
                           "units": describe_units(p.units), "files": [], "skipped": []}
    u = describe_units(p.units)
    with bridge.units_scope(sap, p.units):
        if p.plot in ("slab_contours", "wall_contours"):
            _contours(p, sap, p.software, cases, combos, u, out)
        elif p.plot == "frame_forces":
            _frames(p, sap, p.software, u, out)
        else:
            _strips(p, sap, p.software, cases, combos, u, out)
    out["folder"] = str(safety.output_root() / "plots")
    out["note"] = ("Drawn by the MCP from the program's results (the API cannot export the program's own display). "
                   "Values per unit length for shells.")
    return out

