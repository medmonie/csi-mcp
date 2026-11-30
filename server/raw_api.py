"""Roadmap 8.15: read-only raw CSI API calls - any Get* / Count* method the MCP has no action for.

One action, call_api_read:
  - list mode (no method): the readable methods of an interface (with their parameters, from the program's own
    type library at run time) and its sub-interfaces, e.g. path "LoadCases" -> StaticLinear, ModalEigen ...;
  - call mode: one method called with the given inputs; answers the return code and every output, arrays cut to
    max_items (the full length is reported).

Only methods whose name starts with Get or Count are called, never one that writes a file (…File, …CSV…). The
interface path is walked by property names only (no leading underscore, each step must give a COM interface), so no
Set / Add / Delete / Run / Apply method can be reached. Nothing in the model changes; units are the call's preset.
Results (SapModel.Results.*) are not Get* methods and need an output selection: use get_results or
query_database_table for them.
"""
from __future__ import annotations

import math
import re
from typing import Any

from pydantic import Field

from actions import UNITS, Params, SOFTWARE, action, bridge
from csi_bridge import CSIValidationError, Software, UnitPreset, split_result

PATH_PART = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*$")
READ_NAME = re.compile(r"^(Get|Count)[A-Za-z0-9_]*$")
WRITES_FILE = re.compile(r"(File|CSV|XML|Export|Save|Print)", re.I)
FILE_OK = {"GetModelFilename", "GetModelFilepath"}
PARAM_IN, PARAM_OUT = 1, 2


class ApiReadP(Params):
    software: Software = SOFTWARE
    path: str = Field(default="", max_length=160, description=(
        "interface below SapModel, dotted: '' = SapModel itself, 'FrameObj', 'LoadCases.StaticLinear', "
        "'PropMaterial', 'DesignSteel' ..."))
    method: str | None = Field(default=None, max_length=80, description=(
        "a Get* / Count* method of that interface; omitted = list the interface's readable methods and "
        "sub-interfaces"))
    args: list[str | int | float | bool] = Field(default_factory=list, max_length=20, description=(
        "the method's inputs in order (names, item type ...); outputs are not given"))
    units: UnitPreset = UNITS
    max_items: int = Field(default=200, ge=1, le=5000, description="items shown per output array (default 200)")


def _interface(sap: Any, path: str) -> tuple[Any, str]:
    obj, walked = sap, "SapModel"
    for part in path.split(".") if path else []:
        if not PATH_PART.fullmatch(part):
            raise CSIValidationError(f"'{part}' is not an interface name.", hint="Letters, digits, underscores.")
        try:
            child = getattr(obj, part)
        except Exception as exc:  # noqa: BLE001 - COM raises several kinds for an unknown name
            raise CSIValidationError(f"{walked} has no '{part}'.", hint="Omit `method` to list what an interface "
                                     "offers.") from exc
        if callable(child) or child is None or isinstance(child, (str, int, float, bool, tuple, list)):
            raise CSIValidationError(f"{walked}.{part} is not an interface.", hint="Give the method in `method`.")
        obj, walked = child, f"{walked}.{part}"
    return obj, walked


def _specs(obj: Any) -> dict[str, list[dict[str, str]]]:
    """Method -> parameters from the comtypes interface class (the program's type library); {} if not typed."""
    out: dict[str, list[dict[str, str]]] = {}
    for spec in getattr(type(obj), "_methods_", None) or []:
        name, flags = spec[1], spec[3] or ()
        if name.startswith("_"):
            continue
        out[name] = [{"name": f[1] if len(f) > 1 else f"p{i}",
                      "dir": "inout" if f[0] & PARAM_IN and f[0] & PARAM_OUT else "out" if f[0] & PARAM_OUT else "in"}
                     for i, f in enumerate(flags)]
    return out


def _readable(name: str) -> bool:
    return (bool(READ_NAME.fullmatch(name)) and (name in FILE_OK or not WRITES_FILE.search(name))
            and not name.casefold().startswith(("gettablefordisplay", "gettableforediting")))


def _plain(value: Any, n: int) -> Any:
    if isinstance(value, (list, tuple)):
        items = [_plain(v, n) for v in value[:n]]
        return items if len(value) <= n else {"total": len(value), "first": items}
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, (bool, int, str)):
        return value
    return repr(value)[:200]


@action("call_api_read", "Read-only raw CSI API call: any Get* / Count* method of any SapModel interface that no other "
        "action covers, or (without `method`) the list of an interface's readable methods with their parameters and "
        "sub-interfaces. Set / Add / Delete / Run and file-writing methods cannot be reached; nothing in the model "
        "changes. Answers the return code (0 = success) and the outputs by name; arrays longer than max_items are cut "
        "and their length given. Use the typed table actions for table data.", "Model", "read", ApiReadP)
def call_api_read(p: ApiReadP) -> dict[str, Any]:
    sap = bridge.sap_model(p.software)
    obj, walked = _interface(sap, p.path)
    specs = _specs(obj)
    if p.method is None:
        subs = sorted(s[1][5:] for s in getattr(type(obj), "_methods_", None) or [] if s[1].startswith("_get_"))
        names = sorted(specs)
        if not specs:                       # not a typed interface: sort its attributes by trying them
            for n in sorted(x for x in dir(obj) if PATH_PART.match(x) and x[0].isupper()):
                try:
                    child = getattr(obj, n)
                except Exception:  # noqa: BLE001
                    continue
                if callable(child):
                    names.append(n)
                elif child is not None and not isinstance(child, (str, int, float, bool, tuple, list, dict)):
                    subs.append(n)
        readable = [n for n in names if _readable(n)]
        return {"interface": walked, "typed": bool(specs),
                "readable_methods": [{"method": n, "parameters": specs.get(n, [])} for n in readable],
                "other_methods_not_callable_here": len(names) - len(readable), "sub_interfaces": subs,
                "how": "call again with `method` (and `args` = the 'in' / 'inout' inputs in order, usually the "
                       "name first); 'out' parameters come back in the answer"}
    if not _readable(p.method):
        if p.method.casefold().startswith(("gettablefordisplay", "gettableforediting")):
            raise CSIValidationError("Use query_database_table for display tables or edit_database_table for editable tables.")
        raise CSIValidationError(f"'{p.method}' is not a read method.",
                                 hint="Only Get* / Count* methods that write no file; use the typed actions to edit.")
    func = getattr(obj, p.method, None)
    if func is None or not callable(func):
        raise CSIValidationError(f"{walked} has no method '{p.method}' in {p.software}.",
                                 hint="Omit `method` to list the interface's readable methods.")
    params = specs.get(p.method, [])
    with bridge.units_scope(sap, p.units):
        try:
            raw = func(*p.args)
        except Exception as exc:  # noqa: BLE001 - report the COM / argument error as given
            sig = ", ".join(f"{x['dir']} {x['name']}" for x in params)
            raise CSIValidationError(f"{walked}.{p.method}({sig}) refused the call: {type(exc).__name__}: {exc}"[:600],
                                     hint="args = the inputs only, in order; outputs are not passed.") from exc
    answer: dict[str, Any] = {"call": f"{walked}.{p.method}", "args": p.args, "units": p.units}
    if not isinstance(raw, (list, tuple)):
        # a method that returns its value directly (Count, GetModelFilename, GetPresentUnits ...), no status code
        answer["value"] = _plain(raw, p.max_items)
        if params:
            answer["signature"] = [f"{x['dir']} {x['name']}" for x in params]
        return answer
    ret, outs = split_result(raw)
    out_names = [x["name"] for x in params if x["dir"] != "in"]
    if len(out_names) == len(outs) + 1:          # the last out parameter is the return value
        out_names = out_names[:-1]
    named = len(out_names) == len(outs)
    answer["return_code"] = _plain(ret, p.max_items)
    answer["outputs"] = ({k: _plain(v, p.max_items) for k, v in zip(out_names, outs)} if named
                         else [_plain(v, p.max_items) for v in outs])
    if ret not in (0, None):
        answer["note"] = "a non-zero return code means CSI could not answer (wrong name, not supported, no data)"
    if params:
        answer["signature"] = [f"{x['dir']} {x['name']}" for x in params]
    return answer
