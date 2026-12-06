"""Regressions from the 5 December 2026 audit (third Claude audit, of the tree after 0.32.0)."""
import ast
import asyncio
import dataclasses
import json
import re
import sys
import threading
from types import SimpleNamespace

import pytest

from test_offline import ROOT, call, fresh
import server
from actions import ACTIONS, Action, NoParams
from csi_bridge import CSIApiError, CSIReadBackError


# --------------------------------------------------------------------------- wrong / missing CSI calls

def test_literal_csi_calls_exist_in_a_type_library():
    """Every "Interface.Method" label given to api_call / _try must be a method of that interface in at least one of
    the three type-library dumps (docs/api). Found: LoadPatterns.AutoWind.GetAutoCode, which no program has - the
    answer silently carried pattern_auto_wind_code: null."""
    libs = [json.loads((ROOT / "docs" / "api" / f).read_text(encoding="utf-8"))
            for f in ("ETABSv1.json", "SAP2000v1.json", "SAFEv1.json")]
    dotted = re.compile(r"^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)")

    def label(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found = dotted.match(node.value)
            return found.group(1) if found else None
        if isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant):
            head = node.values[0].value
            found = dotted.match(head)
            if found and (len(node.values) == 1 or (found.end() < len(head) and head[found.end()] != ".")):
                return found.group(1)          # the name is complete before the first {...}
        return None                            # a name built at run time (f"FrameObj.Get{what}") is not checked

    def owner(lib, parts):
        iface = "cSapModel"
        for prop in parts[:-1]:
            iface = lib.get(iface, {}).get("properties", {}).get(prop)
            if iface is None:
                return None, False
        return iface, parts[-1] in lib.get(iface, {}).get("methods", {})

    unknown, checked = [], 0
    for path in sorted((ROOT / "server").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            if name == "api_call" and len(node.args) >= 2:
                lab, callee = label(node.args[0]), node.args[1]
            elif name == "_try" and len(node.args) >= 2:
                lab, callee = label(node.args[1]), None
            else:
                continue
            if not lab:
                continue
            parts = lab.split(".")
            if isinstance(callee, ast.Attribute):
                parts[-1] = callee.attr            # the method really called decides, not its label
            results = [owner(lib, parts) for lib in libs]
            if not any(iface for iface, _ in results):
                continue                           # not a path from SapModel (e.g. "Restore SetPresentUnits")
            checked += 1
            if not any(has for _, has in results):
                unknown.append(f"{path.name}:{node.lineno} {'.'.join(parts)}")
    assert checked > 400 and not unknown, unknown


def test_wind_pressure_states_the_patterns_auto_wind_code(monkeypatch):
    sap = fresh("ETABS")
    sap.LoadPatterns.Add("WX", 6)
    monkeypatch.setattr(sap.LoadPatterns, "GetAutoWindCode", lambda name: ["ASCE 7-16", 0], raising=False)
    r = call("assign_area_wind_pressure", {"software": "ETABS", "areas": ["A1"], "load_pattern": "WX",
                                           "face": "windward", "cp": 0.8, "dry_run": True})
    assert r["would"]["pattern_auto_wind_code"] == "ASCE 7-16", r


def test_design_setting_without_an_api_call_is_refused_before_anything_changes():
    sap = fresh("ETABS")
    code = sap.DesignConcrete.code
    # concrete frame design has no SetGroup in any of the three programs (type-library dumps)
    r = call("set_design_settings", {"software": "ETABS", "kind": "concrete_frame", "design_groups": {"All": True}})
    assert r["_error"] and r["error_type"] == "CSIValidationError" and "SetGroup" in r["message"], r
    assert "applied_before_failure" not in r and sap.DesignConcrete.code == code


# --------------------------------------------------------------------------- error contract of edits

def _swap(monkeypatch, name, run):
    monkeypatch.setitem(ACTIONS, name, dataclasses.replace(ACTIONS[name], run=run))


def test_read_back_mismatch_after_an_edit_says_the_edit_ran(monkeypatch):
    fresh("SAP2000")

    def run(_):
        raise CSIReadBackError("Read back differs: {'area': 2.0}")

    _swap(monkeypatch, "define_load_pattern", run)
    r = call("define_load_pattern", {"software": "SAP2000", "name": "X", "type": "live"})
    assert r["_error"] and r["error_type"] == "NotKeptAsGiven" and r["applied"] is True and "repeat" in r["hint"], r
    import catalog  # noqa: F401 - the class is still a validation error for the callers that catch one
    from csi_bridge import CSIValidationError
    assert issubclass(CSIReadBackError, CSIValidationError)


def test_failed_csi_call_inside_an_edit_warns_of_a_partial_change(monkeypatch):
    fresh("SAP2000")

    def run(_):
        raise CSIApiError("FrameObj.AddByPoint", ret=1)

    _swap(monkeypatch, "define_load_pattern", run)
    params = {"software": "SAP2000", "name": "X", "type": "live"}
    r = call("define_load_pattern", params)
    assert r["_error"] and r["error_type"] == "CSIApiError" and r["edit_may_be_partly_applied"] is True, r
    assert "edit_may_be_partly_applied" not in call("define_load_pattern", {**params, "dry_run": True})
    _swap(monkeypatch, "get_model_status", run)             # a read changes nothing: no such warning
    assert "edit_may_be_partly_applied" not in call("get_model_status", {"software": "SAP2000"})


def test_delete_objects_reports_what_is_gone_when_a_delete_fails(monkeypatch):
    sap = fresh("SAP2000")
    names = list(sap.FrameObj.names)[:2]
    real = sap.FrameObj.Delete
    monkeypatch.setattr(sap.FrameObj, "Delete", lambda n, *a: real(n, *a) if n == names[0] else 1)
    r = call("delete_objects", {"software": "SAP2000", "kind": "frames", "names": names})
    assert r["_error"] and r["applied"] is True and r["deleted_names"] == [names[0]], r
    assert r["not_deleted"] == [names[1]] and names[1] in sap.FrameObj.names


def test_delete_objects_frame_still_there_is_an_error(monkeypatch):
    sap = fresh("SAP2000")
    name = list(sap.FrameObj.names)[0]
    monkeypatch.setattr(sap.FrameObj, "Delete", lambda *a: 0)       # answers 0, deletes nothing
    r = call("delete_objects", {"software": "SAP2000", "kind": "frames", "names": [name]})
    assert r["_error"] and r["error_type"] == "NotKeptAsGiven" and r["not_deleted"] == [name], r


# --------------------------------------------------------------------------- analysis options

def test_set_analysis_options_checks(monkeypatch):
    sap = fresh("ETABS")
    sap.locked = True
    dry = call("set_analysis_options", {"software": "ETABS", "floor_mesh": {"type": "general", "max_size": 1.0},
                                        "dry_run": True})
    assert dry["needs_allow_unlock"] is True, dry              # the real call asks for it: so does the dry run
    sap.locked = False
    bad = call("set_analysis_options", {"software": "ETABS", "active_dof": []})
    assert bad["_error"] and bad["error_type"] == "InvalidParameters", bad
    ok = call("set_analysis_options", {"software": "ETABS", "active_dof": "plane_xz",
                                       "run_cases": {"*": False, "Dead": True}})
    assert "_error" not in ok and ok["after"]["active_dof"] == ["UX", "UZ", "RY"], ok
    assert ok["after"]["run_cases"] == {"Dead": True, "Live": False, "Modal": False}
    monkeypatch.setattr(sap.Analyze, "SetActiveDOF", lambda dof: 0)       # answers 0, keeps the old setting
    r = call("set_analysis_options", {"software": "ETABS", "active_dof": "space"})
    assert r["_error"] and r["error_type"] == "NotKeptAsGiven" and r["applied"] is True, r
    assert r["not_kept_as_given"]["active_dof"] == ["UX", "UZ", "RY"]


# --------------------------------------------------------------------------- paths

def test_path_parameters_all_follow_the_same_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    fresh("SAP2000")
    # new_model: ~ expanded and the path made absolute before the file checks (it was used as typed)
    plan = call("new_model", {"software": "SAP2000", "file_path": "~/frame.sdb", "discard_open_model": True,
                              "dry_run": True})
    assert plan["would"]["file_path"] == str(tmp_path / "frame.sdb"), plan
    monkeypatch.chdir(tmp_path)
    plan = call("new_model", {"software": "SAP2000", "file_path": "relative.sdb", "discard_open_model": True,
                              "dry_run": True})
    assert plan["would"]["file_path"] == str(tmp_path / "relative.sdb"), plan
    # spec_file and rows_file: found through ~ as well
    (tmp_path / "spec.json").write_text(json.dumps({"load_patterns": [{"name": "WX", "type": "wind"}]}),
                                        encoding="utf-8")
    r = call("build_model_from_spec", {"software": "SAP2000", "spec_file": "~/spec.json", "dry_run": True})
    assert "_error" not in r and r["would"]["calls_planned"] == 1, r
    import tables_edit
    from csi_bridge import CSIValidationError
    with pytest.raises(CSIValidationError, match=re.escape(str(tmp_path / "missing.csv"))):
        tables_edit._file_rows("~/missing.csv", None)
    r = call("get_analysis_log", {"software": "SAP2000", "model_path": "~/none.sdb"})
    assert r["_error"] and "model_path" in r["message"], r


def test_export_refused_as_a_hidden_file_of_the_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    fresh("SAP2000")
    r = call("export_model_snapshot", {"software": "SAP2000", "output_path": str(tmp_path / ".claude.json")})
    assert r["_error"] and "hidden file" in r["message"] and not (tmp_path / ".claude.json").exists(), r


# --------------------------------------------------------------------------- server and transport

def test_call_cancelled_while_csi_works_on_it_is_remembered():
    """A running call that is cancelled by anything other than notifications/cancelled (which may_cancel refuses)
    cannot be stopped either: the next call must say so instead of queueing behind it without a word."""
    started, release = threading.Event(), threading.Event()

    def slow(_):
        started.set()
        release.wait(10)
        return {"done": True}

    ACTIONS["_slow1205"] = Action("_slow1205", "", "Session", "edit", NoParams, slow)
    ACTIONS["_quick1205"] = Action("_quick1205", "", "Session", "read", NoParams, lambda _: {"quick": True})
    ctx = lambda rid: SimpleNamespace(request_context=SimpleNamespace(request_id=rid, meta=None))  # noqa: E731

    async def scenario():
        first = asyncio.ensure_future(server.run_action(ctx(51), "_slow1205", {}, True, True))
        await asyncio.to_thread(started.wait, 10)
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        busy = await server.run_action(ctx(52), "_quick1205", {}, True, True)
        assert busy.isError and busy.structuredContent["error_type"] == "Busy", busy
        release.set()
        for _ in range(100):                       # the COM thread finishes the call
            if server.ABANDONED and server.ABANDONED[0].future.done():
                break
            await asyncio.sleep(0.02)
        after = await server.run_action(ctx(53), "_quick1205", {}, True, True)
        assert after["quick"] and after["earlier_cancelled_call"]["action"] == "_slow1205", after

    try:
        asyncio.run(scenario())
    finally:
        release.set()
        server.ABANDONED.clear()
        del ACTIONS["_slow1205"], ACTIONS["_quick1205"]


def test_blank_lines_between_frames_are_not_answered():
    async def session():
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(ROOT / "server/server.py"), "--program", "SAFE", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            proc.stdin.write(b'\n\r\n  \n{"jsonrpc":"2.0","id":7,"method":"ping"}\n')
            await proc.stdin.drain()
            reply = json.loads(await proc.stdout.readline())
            assert reply == {"jsonrpc": "2.0", "id": 7, "result": {}}, reply
            proc.stdin.close()
            assert await proc.stdout.read() == b"" and await proc.wait() == 0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(asyncio.wait_for(session(), timeout=60))


# --------------------------------------------------------------------------- open items closed the same day (0.33.0)

def test_help_describes_the_fields_of_object_parameters(monkeypatch):
    import catalog
    p = catalog.help_data("create_points")["create_points"]["params"]["points"]
    assert p["fields"]["xyz"]["required"] is True and p["fields"]["name"]["default"] == ""
    rel = catalog.help_data("assign_frame_properties")["assign_frame_properties"]["params"]["releases"]["fields"]
    assert rel["i"]["one_of"] == ["P", "V2", "V3", "T", "M2", "M3"]
    for a in ACTIONS:                                   # every topic of every edition still serialises
        for prog in ("ETABS", "SAP2000", "SAFE"):
            monkeypatch.setenv("CSI_MCP_PROGRAM", prog)
            if catalog.available(ACTIONS[a]):
                json.dumps(catalog.help_data(a))
    for prog, limit in (("ETABS", 20_000), ("SAP2000", 20_000), ("SAFE", 20_000)):
        monkeypatch.setenv("CSI_MCP_PROGRAM", prog)
        assert len(catalog.tool_description("all")) < limit, prog


def test_retention_only_removes_what_the_server_named_itself(tmp_path, monkeypatch):
    import os
    import safety
    exports = tmp_path / "exports"
    exports.mkdir()
    old = {"A_auto_20260101-101010-000001.csv": True, "B_auto_20260101-101010-000002_2.json": True,
           "asked_20260101-101010-000003.csv": False, "notes.csv": False, "C_auto_report.csv": False}
    for name in old:
        (exports / name).write_text("x", encoding="utf-8")
        os.utime(exports / name, (1_700_000_000, 1_700_000_000))
    (exports / "D_auto_20261204-101010-000004.csv").write_text("new", encoding="utf-8")
    monkeypatch.setattr(safety, "_pruned_exports", False)
    assert safety.prune_exports(exports) == 2
    assert sorted(f.name for f in exports.iterdir()) == sorted(
        [n for n, gone in old.items() if not gone] + ["D_auto_20261204-101010-000004.csv"])
    monkeypatch.setattr(safety, "_pruned_exports", False)
    monkeypatch.setenv("CSI_MCP_KEEP_EXPORT_DAYS", "0")                 # 0 = keep everything
    os.utime(exports / "D_auto_20261204-101010-000004.csv", (1_700_000_000, 1_700_000_000))
    assert safety.prune_exports(exports) == 0

    model = tmp_path / "tower.sdb"
    model.write_text("m", encoding="utf-8")
    other = tmp_path / "_csi_mcp_snapshots" / "tower_2_20260101-101010-000001.sdb"       # another model's copy
    other.parent.mkdir()
    other.write_text("o", encoding="utf-8")
    monkeypatch.setenv("CSI_MCP_KEEP_SNAPSHOTS", "3")
    made = [safety.snapshot_file(str(model), "t") for _ in range(5)]
    left = sorted(f.name for f in other.parent.iterdir())
    assert len(left) == 4 and other.name in left and made[-1]["older_snapshots_removed"] == 1
    assert all(os.path.basename(m["snapshot"]) in left for m in made[-3:])

    log = tmp_path / "out" / "change_log.jsonl"
    monkeypatch.setenv("CSI_MCP_OUTPUT", str(log.parent))
    monkeypatch.setattr(safety, "MAX_LOG_BYTES", 200)
    for i in range(40):
        safety.log_change({"action": "x", "n": i})
    names = sorted(f.name for f in log.parent.glob("change_log*"))
    assert "change_log.jsonl" in names and "change_log.1.jsonl" in names and len(names) <= 6, names
    assert log.stat().st_size < 400


def test_program_list_without_a_known_program_is_an_error(monkeypatch):
    import programs
    monkeypatch.delenv("CSI_MCP_PROGRAM", raising=False)
    monkeypatch.setenv("CSI_MCP_PROGRAMS", "ETABZ")
    with pytest.raises(ValueError, match="CSI_MCP_PROGRAMS"):
        programs.enabled()
    monkeypatch.setenv("CSI_MCP_PROGRAMS", "etabs; SAFE, nope")
    assert programs.enabled() == ("ETABS", "SAFE")


def test_automatic_exports_are_marked(tmp_path, monkeypatch):
    import pandas as pd
    import safety
    monkeypatch.setenv("CSI_MCP_OUTPUT", str(tmp_path))
    frame = pd.DataFrame({"a": [1, 2]})
    assert "_auto_" in safety.export_frame(frame, "T", "csv", auto=True).name
    assert "_auto_" not in safety.export_frame(frame, "T", "csv").name
    sap = fresh("ETABS")
    sap.analysed = True
    r = call("query_database_table", {"software": "ETABS", "table_key": "Story Drifts", "max_rows": 1})
    assert r["truncated"] and "_auto_" in r["export_path"], r
    r = call("query_database_table", {"software": "ETABS", "table_key": "Story Drifts", "max_rows": 1,
                                      "export": "csv"})
    assert "_auto_" not in r["export_path"], r
