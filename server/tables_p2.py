"""Coverage plan phase 2, gap G12 (Dec 2026): database-table read options.

- read_table_csv: DatabaseTables.GetTableForDisplayCSVString (one string instead of one array item per cell; faster
  on big tables), parsed with the csv module into the same (fields, rows, version) as bridge.read_table.
- display_options: a context manager for query_database_table that sets, for one read, the named sets selected for
  display (load patterns E S F; SAP2000 section cuts, generalized displacements, pushover / joint response-spectrum /
  element virtual-work / plot-function named sets) and the table output options (base reaction point, mode ranges,
  how multistep / nonlinear / history / combination results are shown) and puts the program's own selection back.
- edit CSV route: get_editing_csv / set_editing_csv for edit_database_table (GetTableForEditingCSVString /
  SetTableForEditingCSVString).
"""
from __future__ import annotations

import contextlib
import csv
import io
from typing import Any, Iterator

from csi_bridge import CSIApiError, CSIValidationError, api_call, as_list, split_result

# named set -> (Get / Set method stem, programs)
NAMED_SETS = {
    "load_patterns": ("LoadPatternsSelectedForDisplay", "ESF"),
    "section_cuts": ("SectionCutsSelectedForDisplay", "S"),
    "generalized_displacements": ("GeneralizedDisplacementsSelectedForDisplay", "S"),
    "pushover_sets": ("PushoverNamedSetsSelectedForDisplay", "S"),
    "joint_response_spectra_sets": ("JointResponseSpectraNamedSetsSelectedForDisplay", "S"),
    "virtual_work_sets": ("ElementVirtualWorkNamedSetsSelectedForDisplay", "S"),
    "plot_function_sets": ("PlotFunctionTracesNamedSetsSelectedForDisplay", "S"),
}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}
SHOW = {"envelopes": 1, "step_by_step": 2, "last_step": 3}
COMBO_SHOW = {"envelopes": 1, "multiple_values": 2, "correspondence": 3}
OUTPUT_KEYS = {"base_reaction_point", "modes", "buckling_modes", "multistep_static", "nonlinear_static",
               "modal_history", "direct_history", "combinations", "steady_state", "steady_state_phase", "psd"}


def _program_control(table_key: str, header: list[str]) -> bool:
    """SAP2000 27.1 answers the CSV string of an empty table with the Program Control table (probe_cov2)."""
    return table_key != "Program Control" and header[:2] == ["ProgramName", "Version"]


def read_table_csv(sap: Any, table_key: str, group: str = "") -> tuple[list[str], list[list[str]], int | None]:
    func = sap.DatabaseTables.GetTableForDisplayCSVString
    last = None
    for grp in dict.fromkeys([group, "All", "ALL", ""]):
        try:
            ret, outs = split_result(func(table_key, [], grp, 0, "", ","))
        except Exception as exc:  # noqa: BLE001 - COM errors differ between builds
            last = str(exc)
            continue
        text = next((o for o in reversed(outs) if isinstance(o, str)), "")
        if ret == 0 and text:
            rows = list(csv.reader(io.StringIO(text)))
            rows = [r for r in rows if r]
            if not rows:
                return [], [], None
            ver = next((o for o in outs if isinstance(o, int)), None)
            if _program_control(table_key, rows[0]):
                return [], [], ver
            return [str(f) for f in rows[0]], rows[1:], ver
        last = f"return code {ret}"
    raise CSIApiError("DatabaseTables.GetTableForDisplayCSVString", detail=f"table '{table_key}': {last}")


def _get_list(sap: Any, stem: str) -> list[str] | None:
    try:
        ret, outs = split_result(getattr(sap.DatabaseTables, f"Get{stem}")())
    except Exception:  # noqa: BLE001
        return None
    if ret not in (0, 1) or not outs:
        return None
    return [str(x) for x in as_list(outs[-1]) if x not in (None, "")]


def _set_list(sap: Any, stem: str, names: list[str]) -> None:
    api_call(f"DatabaseTables.Set{stem}", getattr(sap.DatabaseTables, f"Set{stem}"), list(names))


def _get_output(sap: Any, software: str) -> list[Any] | None:
    meth = "GetTableOutputOptionsForDisplay" if software == "SAP2000" else "GetOutputOptionsForDisplay"
    try:
        ret, outs = split_result(getattr(sap.DatabaseTables, meth)())
    except Exception:  # noqa: BLE001
        return None
    return list(outs) if ret == 0 else None


def _set_output(sap: Any, software: str, vals: list[Any]) -> None:
    meth = "SetTableOutputOptionsForDisplay" if software == "SAP2000" else "SetOutputOptionsForDisplay"
    api_call(f"DatabaseTables.{meth}", getattr(sap.DatabaseTables, meth), *vals)


def _merge_output(software: str, cur: list[Any], o: dict[str, Any]) -> list[Any]:
    v = list(cur)
    if software == "SAP2000":
        # BaseX, BaseY, BaseZ, IsAllModes, Start, End, IsAllBuck, StartB, EndB, ModalHist, DirectHist, NLStatic,
        # Multistep, SteadyState, SteadyStateOption, PSD, Combo, BridgeDesign
        idx = {"modes": 3, "buckling_modes": 6, "modal_history": 9, "direct_history": 10, "nonlinear_static": 11,
               "multistep_static": 12, "steady_state": 13, "steady_state_phase": 14, "psd": 15, "combinations": 16}
        if "base_reaction_point" in o:
            v[0:3] = [float(x) for x in o["base_reaction_point"]]
    else:
        # IsUserBase, X, Y, Z, IsAllModes, Start, End, IsAllBuck, StartB, EndB, Multistep, NLStatic, ModalHist,
        # DirectHist, Combo
        idx = {"modes": 4, "buckling_modes": 7, "multistep_static": 10, "nonlinear_static": 11, "modal_history": 12,
               "direct_history": 13, "combinations": 14}
        bad = [k for k in ("steady_state", "steady_state_phase", "psd") if k in o]
        if bad:
            raise CSIValidationError(f"output_options {bad} apply in SAP2000 only.")
        if "base_reaction_point" in o:
            pt = o["base_reaction_point"]
            v[0:4] = [pt is not None] + ([float(x) for x in pt] if pt is not None else [0.0, 0.0, 0.0])
    for k in ("modes", "buckling_modes"):
        if k in o:
            i = idx[k]
            rng = o[k]
            v[i:i + 3] = [True, 1, 1] if rng is None else [False, int(rng[0]), int(rng[1])]
    for k in ("multistep_static", "nonlinear_static", "modal_history", "direct_history"):
        if k in o:
            v[idx[k]] = SHOW[o[k]]
    if "combinations" in o:
        v[idx["combinations"]] = COMBO_SHOW[o["combinations"]]
    if "steady_state" in o:
        v[idx["steady_state"]] = {"envelopes": 1, "at_frequencies": 2}[o["steady_state"]]
    if "steady_state_phase" in o:
        v[idx["steady_state_phase"]] = {"in_and_out_of_phase": 1, "magnitude": 2, "all": 3}[o["steady_state_phase"]]
    if "psd" in o:
        v[idx["psd"]] = {"rms": 1, "sqrt_psd": 2}[o["psd"]]
    return v


def check_options(software: str, named_sets: dict[str, list[str]] | None, output: dict[str, Any] | None) -> None:
    for k in named_sets or {}:
        if k not in NAMED_SETS:
            raise CSIValidationError(f"named_sets: {', '.join(NAMED_SETS)}; not '{k}'.")
        if LETTER[software] not in NAMED_SETS[k][1]:
            raise CSIValidationError(f"named_sets '{k}' applies in SAP2000 only.")
    bad = [k for k in output or {} if k not in OUTPUT_KEYS]
    if bad:
        raise CSIValidationError(f"output_options keys: {', '.join(sorted(OUTPUT_KEYS))}; not {bad}.")


@contextlib.contextmanager
def display_options(sap: Any, software: str, named_sets: dict[str, list[str]] | None,
                    output: dict[str, Any] | None) -> Iterator[list[str]]:
    """Set named-set selections and output options for one read; put the program's own back afterwards."""
    check_options(software, named_sets, output)
    warnings: list[str] = []
    saved: list[tuple[str, list[str]]] = []
    saved_out = None
    try:
        for k, names in (named_sets or {}).items():
            stem = NAMED_SETS[k][0]
            old = _get_list(sap, stem)
            if old is None:
                raise CSIApiError(f"DatabaseTables.Get{stem}", detail="cannot read the present selection")
            _set_list(sap, stem, names)
            saved.append((stem, old))
        if output:
            cur = _get_output(sap, software)
            if cur is None:
                raise CSIApiError("table output options", detail="cannot read the present options")
            _set_output(sap, software, _merge_output(software, cur, output))
            saved_out = cur
        yield warnings
    finally:
        for stem, old in saved:
            try:
                _set_list(sap, stem, old)
            except Exception as exc:  # noqa: BLE001 - report, never hide the read
                warnings.append(f"Set{stem}: the earlier selection was not put back ({exc}).")
        if saved_out is not None:
            try:
                _set_output(sap, software, saved_out)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"table output options were not put back ({exc}).")


def get_editing_csv(sap: Any, table_key: str) -> tuple[list[str], list[list[str]], int | None]:
    outs = list(api_call("DatabaseTables.GetTableForEditingCSVString",
                         sap.DatabaseTables.GetTableForEditingCSVString, table_key, "", 0, "", ","))
    text = next((o for o in reversed(outs) if isinstance(o, str)), "")
    rows = [r for r in csv.reader(io.StringIO(text)) if r]
    ver = next((o for o in outs if isinstance(o, int)), None)
    if rows and _program_control(table_key, rows[0]):
        return [], [], ver
    return ([str(f) for f in rows[0]] if rows else []), rows[1:], ver


def set_editing_csv(sap: Any, table_key: str, version: int | None, fields: list[str],
                    rows: list[list[Any]]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")    # SAP2000 imports '\n'-only rows with errors (probe_cov2)
    w.writerow(fields)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    api_call("DatabaseTables.SetTableForEditingCSVString", sap.DatabaseTables.SetTableForEditingCSVString,
             table_key, version or 0, buf.getvalue(), ",")
