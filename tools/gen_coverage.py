r"""Roadmap 8.14: which CSI API methods each MCP action uses - the coverage columns of docs/API_MATRIX.md.

    python tools/gen_coverage.py          (no CSI program and no COM needed; run after adding or changing actions)

Reads the type-library dump in docs/api/ (made by tools/gen_api_matrix.py on the PC with the CSI programs) and the
server source. Static analysis, so it is an estimate:
  - a CSI call is an attribute chain or a "Collection.Method" string (as given to api_call / _try) that resolves
    from SapModel through the type library, e.g. sap.LoadCases.StaticLinear.SetCase or "FrameObj.GetSection";
    name_list / try_name_list / _names / count with literal collection names count as <collection>.GetNameList /
    Count;
  - an action uses what its handler and every server function it refers to use (over-approximates: shared helpers
    count for every action that calls them, whichever program branch runs);
  - names built at run time (getattr with a variable, f"Get{what}") are not seen.

Writes docs/api/coverage.csv (one row per API method: libraries, used or not, actions), docs/API_COVERAGE.md (one
row per action: its CSI methods) and the "used" column of docs/API_MATRIX.md.
"""
from __future__ import annotations

import ast
import csv
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
API = ROOT / "docs" / "api"
PROGRAMS = ("ETABS", "SAP2000", "SAFE")
LIB_FILE = {"ETABS": "ETABSv1.json", "SAP2000": "SAP2000v1.json", "SAFE": "SAFEv1.json"}
LETTER = {"E": "ETABS", "S": "SAP2000", "F": "SAFE"}
NAME_HELPERS = {"name_list": "GetNameList", "try_name_list": "GetNameList", "_names": "GetNameList",
                "count": "Count"}
_DOTTED = re.compile(r"^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)")


def load_libraries() -> dict[str, dict]:
    return {p: json.loads((API / LIB_FILE[p]).read_text(encoding="utf-8")) for p in PROGRAMS
            if (API / LIB_FILE[p]).exists()}


class Resolver:
    """Walks SapModel properties of the three libraries (union) to the interface that owns a method."""

    def __init__(self, libs: dict[str, dict]) -> None:
        self.props: dict[str, dict[str, str]] = defaultdict(dict)
        self.methods: dict[str, set[str]] = defaultdict(set)
        for lib in libs.values():
            for iface, d in lib.items():
                self.props[iface].update(d.get("properties", {}))
                self.methods[iface].update(d.get("methods", {}))

    def interface(self, parts: list[str]) -> str | None:
        """['sap', 'Results', 'Setup'] -> 'cAnalysisResultsSetup' (a property path from SapModel)."""
        for start in range(len(parts)):
            iface = "cSapModel"
            if parts[start] not in self.props[iface]:
                continue
            for part in parts[start:]:
                if part not in self.props[iface]:
                    return None
                iface = self.props[iface][part]
            return iface
        return None

    def resolve(self, parts: list[str], root: str = "cSapModel") -> tuple[str, str] | None:
        """['sap', 'LoadCases', 'StaticLinear', 'SetCase'] -> ('cCaseStaticLinear', 'SetCase')."""
        for start in range(len(parts)):
            first = parts[start]
            if first not in self.props[root] and first not in self.methods[root]:
                continue
            iface = root
            for i, part in enumerate(parts[start:]):
                last = start + i == len(parts) - 1
                if last and part in self.methods[iface]:
                    return iface, part
                if part in self.props[iface]:
                    iface = self.props[iface][part]
                    continue
                break
            return None
        return None


def _chain(node: ast.AST) -> list[str]:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return parts[::-1]


def _literal_strings(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


class Module:
    def __init__(self, path: Path) -> None:
        rel = path.relative_to(SERVER).with_suffix("")
        self.name = ".".join(rel.parts)
        self.tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        self.funcs: dict[str, ast.AST] = {}          # "f" or "Class.method"
        self.classes: set[str] = set()
        self.globals: set[str] = set()                # module-level names (tables such as result layouts)
        self.aliases: dict[tuple[str, ...], set[str]] = defaultdict(set)   # x = sap.Results.Setup -> interface
        self.imports: dict[str, tuple[str, str | None]] = {}   # local name -> (module, attribute or None)
        for node in self.tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    if isinstance(t, ast.Name):
                        self.globals.add(t.id)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.funcs[node.name] = node
            elif isinstance(node, ast.ClassDef):
                self.classes.add(node.name)
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.funcs[f"{node.name}.{sub.name}"] = sub
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for a in node.names:
                    self.imports[a.asname or a.name] = (node.module, a.name)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    self.imports[a.asname or a.name.split(".")[0]] = (a.name, None)


class Analyzer:
    def __init__(self, resolver: Resolver) -> None:
        self.r = resolver
        files = sorted(SERVER.glob("*.py")) + sorted((SERVER / "programs").glob("*.py"))
        self.mods = {m.name: m for m in (Module(f) for f in files)}
        self.methods_by_name: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for mn, m in self.mods.items():
            for fn in m.funcs:
                if "." in fn:
                    self.methods_by_name[fn.split(".", 1)[1]].append((mn, fn))
        for m in self.mods.values():
            for node in ast.walk(m.tree):
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.value, ast.Attribute):
                    target = _chain(node.targets[0])
                    iface = self.r.interface(_chain(node.value))
                    if target and iface and len(target) <= 2:
                        m.aliases[tuple(target)].add(iface)
        self.direct: dict[tuple[str, str], set[tuple[str, str]]] = {}
        self.edges: dict[tuple[str, str], set[tuple[str, str]]] = {}
        for mn, m in self.mods.items():
            for fn, node in m.funcs.items():
                self.direct[(mn, fn)], self.edges[(mn, fn)] = self._scan(m, fn, node)
            top = ast.Module(body=[n for n in m.tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))],
                             type_ignores=[])
            self.direct[(mn, "<module>")], self.edges[(mn, "<module>")] = self._scan(m, "<module>", top)

    def _target(self, m: Module, name: str, attr: str | None, cls: str | None) -> list[tuple[str, str]]:
        if attr is None:                                    # a bare name
            if name in m.funcs:
                return [(m.name, name)]
            if name in m.classes:                           # a class: all its methods
                return [(m.name, f) for f in m.funcs if f.startswith(name + ".")]
            if name in m.globals:                           # a module-level table
                return [(m.name, "<module>")]
            if name in m.imports:
                mod, sub = m.imports[name]
                if sub and mod in self.mods and sub in self.mods[mod].funcs:
                    return [(mod, sub)]
                if sub and mod in self.mods and sub in self.mods[mod].globals:
                    return [(mod, "<module>")]
                if sub and mod in self.mods and sub in self.mods[mod].classes:
                    return [(mod, f) for f in self.mods[mod].funcs if f.startswith(sub + ".")]
            return []
        if name in m.imports:                               # module.function / alias.function
            mod, sub = m.imports[name]
            full = f"{mod}.{sub}" if sub else mod
            if full in self.mods and attr in self.mods[full].funcs:
                return [(full, attr)]
            if mod in self.mods and sub is None and attr in self.mods[mod].funcs:
                return [(mod, attr)]
        if name == "self" and cls and f"{cls}.{attr}" in m.funcs:
            return [(m.name, f"{cls}.{attr}")]
        if name in ("self", "bridge", "executor", "BRIDGE"):
            return self.methods_by_name.get(attr, [])
        return []

    def _scan(self, m: Module, fn: str, node: ast.AST):
        cls = fn.split(".")[0] if "." in fn else None
        calls: set[tuple[str, str]] = set()
        refs: set[tuple[str, str]] = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Attribute):
                parts = _chain(sub)
                hit = self.r.resolve(parts) if len(parts) >= 2 else None
                if hit:
                    calls.add(hit)
                for n in (1, 2):
                    for iface in m.aliases.get(tuple(parts[:n]), ()) if len(parts) > n else ():
                        hit = self.r.resolve([parts[n]], iface) if len(parts) == n + 1 else None
                        if hit:
                            calls.add(hit)
                if len(parts) == 2:
                    refs.update(self._target(m, parts[0], parts[1], cls))
            elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                refs.update(self._target(m, sub.id, None, cls))
            elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                if sub.value in self.r.methods["cAnalysisResults"]:    # results.py passes result names as strings
                    calls.add(("cAnalysisResults", sub.value))
                found = _DOTTED.match(sub.value)
                if found:
                    hit = self.r.resolve(found.group(1).split("."))
                    if hit:
                        calls.add(hit)
            elif isinstance(sub, ast.JoinedStr) and sub.values and isinstance(sub.values[0], ast.Constant):
                found = _DOTTED.match(str(sub.values[0].value))
                if found:
                    hit = self.r.resolve(found.group(1).split("."))
                    if hit:
                        calls.add(hit)
            if isinstance(sub, ast.Call):
                fname = sub.func.attr if isinstance(sub.func, ast.Attribute) else getattr(sub.func, "id", None)
                if fname in NAME_HELPERS:
                    for arg in sub.args[1:2]:
                        for coll in _literal_strings(arg):
                            hit = self.r.resolve(coll.split(".") + [NAME_HELPERS[fname]])
                            if hit:
                                calls.add(hit)
        refs.discard((m.name, fn))
        return calls, refs

    def closure(self, key: tuple[str, str]) -> set[tuple[str, str]]:
        seen, todo, out = {key}, [key], set()
        while todo:
            k = todo.pop()
            out |= self.direct.get(k, set())
            for nxt in self.edges.get(k, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return out


def build(libs: dict[str, dict] | None = None) -> dict:
    """{'actions': {name: {'programs': 'ESF', 'methods': [(iface, method), ...]}}, 'used': {(iface, m): [actions]}}"""
    libs = libs if libs is not None else load_libraries()
    sys.path.insert(0, str(SERVER))
    import actions  # noqa: F401 - registers every action (actions.py imports the action modules at its end)
    analyzer = Analyzer(Resolver(libs))
    result: dict = {"actions": {}, "used": defaultdict(list)}
    for name, act in sorted(actions.ACTIONS.items()):
        key = (act.run.__module__, act.run.__qualname__)
        used = sorted(analyzer.closure(key))
        result["actions"][name] = {"programs": act.programs, "methods": used}
        for hit in used:
            result["used"][hit].append(name)
    return result


def in_lib(libs: dict[str, dict], prog: str, iface: str, method: str) -> bool:
    return method in libs.get(prog, {}).get(iface, {}).get("methods", {})


def write(libs: dict[str, dict], cov: dict) -> None:
    rows = []
    for iface in sorted({i for lib in libs.values() for i in lib}):
        for method in sorted({m for lib in libs.values() for m in lib.get(iface, {}).get("methods", {})}):
            acts = cov["used"].get((iface, method), [])
            rows.append([iface, method, *("x" if in_lib(libs, p, iface, method) else "" for p in PROGRAMS),
                         "x" if acts else "", ";".join(acts)])
    with (API / "coverage.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["interface", "member", "ETABS", "SAP2000", "SAFE", "used", "actions"])
        w.writerows(rows)

    lines = ["# CSI API coverage by MCP action", "",
             f"Generated {time.strftime('%Y-%m-%d %H:%M')} by tools/gen_coverage.py from the server source and the "
             "type-library dump in docs/api/. Static analysis: an action lists the CSI methods its handler and the "
             "server functions it refers to use, in any program branch; names built at run time are not seen. "
             "Per method: [api/coverage.csv](api/coverage.csv).", "",
             "| action | programs | CSI methods | methods |", "|---|---|---|---|"]
    for name, a in cov["actions"].items():
        ms = ", ".join(f"{i[1:]}.{m}" for i, m in a["methods"])
        lines.append(f"| {name} | {a['programs']} | {len(a['methods'])} | {ms} |")
    (ROOT / "docs" / "API_COVERAGE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def counts(libs: dict[str, dict], cov: dict) -> dict[str, dict[str, int]]:
    """{iface: {program: number of that library's methods used by an action offered in that program}}."""
    out: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    offered = defaultdict(set)
    for name, a in cov["actions"].items():
        for letter in a["programs"]:
            for hit in a["methods"]:
                offered[LETTER[letter]].add(hit)
    for prog, hits in offered.items():
        for iface, method in hits:
            if in_lib(libs, prog, iface, method):
                out[iface][prog] += 1
    return out


def main() -> int:
    sys.path.insert(0, str(ROOT / "tools"))
    import gen_api_matrix
    libs = load_libraries()
    if not libs:
        print("docs/api/<lib>.json missing: run tools\\run_api_matrix.bat on the PC with the CSI programs first")
        return 1
    cov = build(libs)
    write(libs, cov)
    probe_file = API / "runtime_probe.json"
    probe = json.loads(probe_file.read_text(encoding="utf-8")) if probe_file.exists() else {}
    gen_api_matrix.summary(libs, probe, counts(libs, cov))
    used = len(cov["used"])
    total = len({(i, m) for lib in libs.values() for i, d in lib.items() for m in d.get("methods", {})})
    print(f"{len(cov['actions'])} actions use {used} of {total} API methods; docs/API_COVERAGE.md, "
          "docs/api/coverage.csv and docs/API_MATRIX.md written")
    print("RESULT=OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
