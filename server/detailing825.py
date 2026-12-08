"""Roadmap 8.25 (Dec 2026): ETABS / SAFE detailing (SapModel.Detailing; SAP2000 has none).

- run_detailing: Detailing.StartDetailing(overwrite) after concrete design, or ClearDetailing. The program's own
  detailing preferences decide the bars - nothing is chosen here.
- get_detailing_results: the bars the program detailed, per frame (GetBeamLongRebarData / GetBeamTieRebarData,
  GetColumnLongRebarData / GetColumnTieRebarData) and per detailed slab (GetDetailedSlabTopBarData /
  GetDetailedSlabBotBarData), with a summary by bar size (number of bars and, for beams and slabs, total length);
  wall stacks are counted (their bar data is several levels deep: Detailing.GetDetailedWall_*).
Output layouts are the type libraries' parameter orders (docs/api, 26 Nov); tests/live_825.py runs them on a
designed model.
"""
from __future__ import annotations

import math
import time
from typing import Any, Literal

from pydantic import Field

from actions import DRY_RUN, SNAPSHOT, SOFTWARE, UNITS, Params, _dry, _take_snapshot, action, bridge
from csi_bridge import CSIValidationError, Software, UnitPreset, api_call, as_list, describe_units
from model_read import _names, _r, _try

BEAM_LONG = ("bar_size", "bar_area", "number_of_bars", "location", "clear_cover", "start", "bar_length",
             "bend_angle_start", "bend_angle_end", "guid")
BEAM_TIE = ("bar_size", "bar_area", "number_of_legs", "location", "clear_cover", "start", "spacing", "length",
            "guid")
COL_LONG = ("bar_size", "bar_area", "corner_bars", "bars_r3", "bars_r2", "location", "clear_cover", "guid")
COL_TIE = ("bar_size", "bar_area", "pattern", "confinement", "legs_2", "legs_3", "location", "clear_cover", "start",
           "spacing", "height", "guid")
SLAB_BAR = ("name", "number_of_bars", "bar_diameter", "bar_size", "material", "start_x", "start_y", "start_z",
            "end_x", "end_y", "end_z", "width_left", "width_right", "offset_from_top", "offset_from_bottom",
            "start_bend", "end_bend", "guid")


def _rows(o: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    """(n, array, array, ...) -> one dict per item."""
    if not o:
        return []
    n = int(o[0] or 0)
    cols = [as_list(o[i]) for i in range(1, 1 + len(keys))]
    out = []
    for i in range(n):
        rec = {}
        for k, c in zip(keys, cols):
            v = c[i] if i < len(c) else None
            rec[k] = v if isinstance(v, str) or k in ("guid", "bar_size", "name", "material") else _r(v)
        rec.pop("guid", None)
        out.append(rec)
    return out


def detailing_counts(sap: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    b = _try(sap, "Detailing.GetDetailedBeamLines_1") or _try(sap, "Detailing.GetDetailedBeamLines")
    out["beam_lines"] = int(b[0]) if b else None
    c = _try(sap, "Detailing.GetDetailedColumnStacks")
    out["column_stacks"] = int(c[0]) if c else None
    s = _try(sap, "Detailing.GetDetailedSlabs")
    out["slabs"] = int(s[0]) if s else None
    w = _try(sap, "Detailing.GetNumberDetailedWallStacks")
    out["wall_stacks"] = int(w[0]) if w else None
    return out


def _available(sap: Any) -> bool:
    try:
        # ETABS 23.3.2 answers a plain bool (live_825, 7 Dec), not a return code
        r = sap.Detailing.GetDetailingAvailable()
        r = r[0] if isinstance(r, (list, tuple)) else r
        return bool(r) if isinstance(r, bool) else r == 0
    except Exception:  # noqa: BLE001
        return False


class DetailRunP(Params):
    software: Software = SOFTWARE
    operation: Literal["start", "clear"] = Field(default="start", description=(
        "start (default): the program details the designed concrete members with its own detailing preferences | "
        "clear: removes the detailing"))
    overwrite_existing: bool = Field(default=True, description="start: replace detailing that exists")
    dry_run: bool = DRY_RUN
    snapshot: bool = SNAPSHOT


@action("run_detailing", "Run (or clear) the program's rebar detailing of the designed concrete members (after "
        "run_design for concrete frames / slabs / walls), with the program's own detailing preferences. Answers "
        "with the numbers of detailed beam lines, column stacks, slabs and wall stacks.", "Design", "edit",
        DetailRunP, long_running=True, programs="EF")
def run_detailing(p: DetailRunP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    plan = {"operation": p.operation, "overwrite_existing": p.overwrite_existing,
            "detailing_before": detailing_counts(sap) if _available(sap) else None}
    if p.dry_run:
        return _dry(plan, model_locked=bridge.is_locked(sap))
    snap = _take_snapshot(p.software, sap, "before_detailing") if p.snapshot else None   # results stay: no unlock
    if p.operation == "clear":
        api_call("Detailing.ClearDetailing", sap.Detailing.ClearDetailing)
    else:
        api_call("Detailing.StartDetailing", sap.Detailing.StartDetailing, p.overwrite_existing,
                 hint="Detailing needs concrete design results: run_design concrete_frame / concrete_slab / "
                      "shear_wall first.")
    avail = _available(sap)
    if p.operation == "start":
        for _ in range(30):              # detailing may finish after StartDetailing returns
            if avail:
                break
            time.sleep(1)
            avail = _available(sap)
    out = {**plan, "detailing_available": avail, **({"snapshot": snap} if snap else {})}
    if p.operation == "start" and not avail:
        out["note"] = ("The program returned from StartDetailing without detailing (GetDetailingAvailable fails). "
                       "Detailing covers members designed by concrete frame / slab / wall design with the "
                       "program's detailing preferences; check Detailing > Start Detailing in the program.")
    out["detailing_after"] = detailing_counts(sap) if out["detailing_available"] else None
    return out


class DetailReadP(Params):
    software: Software = SOFTWARE
    kind: Literal["frames", "slabs", "summary"] = Field(default="summary", description=(
        "summary (default): counts | frames: beam and column bars per frame | slabs: top and bottom bars of the "
        "detailed slabs"))
    names: list[str] | None = Field(default=None, max_length=2000, description=(
        "frames: frame names (default every frame, at most 2000) | slabs: detailed slab names (default all)"))
    max_rows: int = Field(default=100, ge=1, le=5000, description="rows returned per list")
    units: UnitPreset = UNITS


def _bar_summary(rows: list[dict[str, Any]], count_key: str, length_key: str | None) -> list[dict[str, Any]]:
    by: dict[str, dict[str, Any]] = {}
    for r in rows:
        size = str(r.get("bar_size") or "?")
        s = by.setdefault(size, {"bar_size": size, "bars": 0, "total_length": 0.0 if length_key else None})
        n = r.get(count_key) or 0
        try:
            s["bars"] += int(n)
            if length_key and r.get(length_key) is not None:
                s["total_length"] += float(n) * float(r[length_key])
        except (TypeError, ValueError):
            continue
    for s in by.values():
        if s["total_length"] is not None:
            s["total_length"] = round(s["total_length"], 6)
    return sorted(by.values(), key=lambda s: s["bar_size"])


@action("get_detailing_results", "Bars from the program's detailing (run_detailing first): per frame the beam "
        "longitudinal bars and ties or column bars and ties, per detailed slab the top and bottom bars, with a "
        "summary by bar size (number of bars, total length where the program gives lengths).", "Design", "read",
        DetailReadP, programs="EF")
def get_detailing_results(p: DetailReadP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    if not _available(sap):
        raise CSIValidationError("No detailing results.", hint="run_detailing first (after concrete design).")
    out: dict[str, Any] = {"kind": p.kind, "units": describe_units(p.units), "counts": detailing_counts(sap)}
    if p.kind == "summary":
        return out
    with bridge.units_scope(sap, p.units):
        if p.kind == "frames":
            frames = list(dict.fromkeys(p.names)) if p.names else _names(sap, "FrameObj")[:2000]
            if p.names:
                miss = sorted(set(frames) - set(_names(sap, "FrameObj")))
                if miss:
                    raise CSIValidationError(f"Not frames in the model: {miss[:20]}.")
            beams_l, beams_t, cols_l, cols_t = [], [], [], []
            for n in frames:
                for label, keys, bucket in (("GetBeamLongRebarData", BEAM_LONG, beams_l),
                                            ("GetBeamTieRebarData", BEAM_TIE, beams_t),
                                            ("GetColumnLongRebarData", COL_LONG, cols_l),
                                            ("GetColumnTieRebarData", COL_TIE, cols_t)):
                    for r in _rows(_try(sap, f"Detailing.{label}", n), keys):
                        bucket.append({"frame": n, **r})
            for key, rows in (("beam_long_bars", beams_l), ("beam_ties", beams_t), ("column_long_bars", cols_l),
                              ("column_ties", cols_t)):
                out[key] = rows[:p.max_rows]
                out[f"{key}_count"] = len(rows)
            for r in cols_l:
                try:
                    r["total_bars"] = int(r["corner_bars"] or 0) + 2 * int(r["bars_r3"] or 0) + 2 * int(
                        r["bars_r2"] or 0)
                except (TypeError, ValueError):
                    r["total_bars"] = None
            out["bar_summary"] = {"beam_long_bars": _bar_summary(beams_l, "number_of_bars", "bar_length"),
                                  "column_long_bars": _bar_summary(cols_l, "total_bars", None)}
            out["note"] = ("column total_bars = corner bars + 2 x bars along each side (r3, r2), as the program's "
                           "column bar pattern counts them; check one column against its detailing drawing")
        else:
            s = _try(sap, "Detailing.GetDetailedSlabs")
            slabs = [str(x) for x in as_list(s[1])] if s else []
            pick = list(dict.fromkeys(p.names)) if p.names else slabs
            miss = sorted(set(pick) - set(slabs))
            if miss:
                raise CSIValidationError(f"Not detailed slabs: {miss[:20]}.", hint=f"Detailed: {slabs[:30]}")
            top, bot = [], []
            for n in pick:
                for label, bucket in (("GetDetailedSlabTopBarData", top), ("GetDetailedSlabBotBarData", bot)):
                    for r in _rows(_try(sap, f"Detailing.{label}", n), SLAB_BAR):
                        try:
                            r["bar_length"] = round(math.dist((r["start_x"], r["start_y"], r["start_z"]),
                                                              (r["end_x"], r["end_y"], r["end_z"])), 6)
                        except (TypeError, ValueError):
                            r["bar_length"] = None
                        bucket.append({"slab": n, **r})
            out["top_bars"], out["top_bars_count"] = top[:p.max_rows], len(top)
            out["bottom_bars"], out["bottom_bars_count"] = bot[:p.max_rows], len(bot)
            out["bar_summary"] = {"top": _bar_summary(top, "number_of_bars", "bar_length"),
                                  "bottom": _bar_summary(bot, "number_of_bars", "bar_length")}
            out["note"] = "bar_length = the distance from the bar's start to its end point (bends not included)"
    return out
