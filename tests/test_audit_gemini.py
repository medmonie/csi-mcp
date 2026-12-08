"""Regression tests for the strict protocol/code audit and Gemini MCP client support."""
from __future__ import annotations

import asyncio
import json
import math
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.types import JSONRPCResponse

from test_offline import ROOT, call, fresh
import client_config
import edition
import server
import stdio_transport


# --------------------------------------------------------------------------- Gemini wire & schema tests

@pytest.mark.parametrize("program", edition.ALL)
def test_gemini_wire_and_schema(program):
    command = [sys.executable, str(ROOT / "server/server.py"), "--program", program, "--gemini"]

    async def session():
        env = {k: v for k, v in os.environ.items() if k not in ("CSI_MCP_SPLIT", "CSI_MCP_PROGRAM")}
        proc = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env=env, limit=4 << 20
        )

        async def send(method, rid=None, params=None):
            msg = {"jsonrpc": "2.0", "method": method}
            if rid is not None:
                msg["id"] = rid
            if params is not None:
                msg["params"] = params
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            await proc.stdin.drain()
            if rid is not None:
                reply = json.loads(await proc.stdout.readline())
                assert reply["id"] == rid and reply["jsonrpc"] == "2.0"
                return reply

        try:
            init = (await send("initialize", 1, {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "gemini-cli", "version": "1.0"},
            }))["result"]
            assert init["protocolVersion"] == "2025-11-25"
            assert "tools" in init["capabilities"] and "resources" not in init["capabilities"]
            await send("notifications/initialized")

            tools = (await send("tools/list", 2))["result"]["tools"]
            base = program.lower()
            assert [t["name"] for t in tools] == [f"{base}_read", f"{base}_edit"]
            for t in tools:
                schema = t["inputSchema"]
                assert len(t["description"]) < 500
                # Gemini API / Vertex AI compatibility: no additionalProperties and no anyOf with null
                assert "additionalProperties" not in schema
                assert "anyOf" not in json.dumps(schema)
                assert schema["properties"]["action"]["type"] == "string"
                assert schema["properties"]["params"]["type"] == "object"
                assert schema["required"] == ["action"]

            # Help works on read tool
            help_res = (await send("tools/call", 3, {
                "name": f"{base}_read",
                "arguments": {"action": "help", "params": {"topic": "get_model_status"}},
            }))["result"]
            assert not help_res.get("isError") and "get_model_status" in help_res["content"][0]["text"]

            # Unknown top-level argument is still refused at runtime even though schema omits additionalProperties
            extra_res = (await send("tools/call", 4, {
                "name": f"{base}_read",
                "arguments": {"action": "help", "unexpected": True},
            }))["result"]
            assert extra_res["isError"] is True and "Only action and params" in extra_res["content"][0]["text"]

            # Edit action refused on read tool
            denied = (await send("tools/call", 5, {
                "name": f"{base}_read",
                "arguments": {"action": "set_units", "params": {"unit_preset": "kN_m_C"}},
            }))["result"]
            assert denied["isError"] is True

            proc.stdin.close()
            assert await proc.stdout.read() == b""
            assert await proc.wait() == 0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(asyncio.wait_for(session(), timeout=60))


def test_client_config_gemini_cli_and_antigravity(tmp_path, monkeypatch):
    """Gemini CLI (settings.json) and Antigravity (config\\mcp_config.json and the IDE's earlier file): the entry is
    merged, the legacy csi entry removed, the client's own timeout key written and a value the user set kept."""
    gdir = tmp_path / ".gemini"
    gdir.mkdir()
    settings = gdir / "settings.json"
    settings.write_text(json.dumps({
        "theme": "dark",
        "mcpServers": {
            "other": {"command": "other.exe"},
            "csi": {"command": "old.exe"},
            "etabs": {"command": "old-etabs.exe", "timeout": 900000, "env": {"CUSTOM": "yes"}},
        },
    }), encoding="utf-8")
    (gdir / "config").mkdir()                       # Antigravity 2.0: the folder is there, the file not yet
    shared = gdir / "config" / "mcp_config.json"
    earlier = gdir / "antigravity" / "mcp_config.json"
    earlier.parent.mkdir(parents=True)
    earlier.write_text(json.dumps({"mcpServers": {"csi": {"command": "old.exe"}}}), encoding="utf-8")

    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("GEMINI_CLI_HOME", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setenv("CSI_MCP_PROGRAM", "ETABS")

    assert client_config.run({"command": "etabs-mcp-server.exe"}) == 0

    gdata = json.loads(settings.read_text(encoding="utf-8"))
    assert gdata["theme"] == "dark"
    assert "csi" not in gdata["mcpServers"]
    assert gdata["mcpServers"]["other"] == {"command": "other.exe"}
    assert gdata["mcpServers"]["etabs"] == {"command": "etabs-mcp-server.exe", "args": ["--gemini"],
                                            "timeout": 900000,           # the user's own value is kept
                                            "env": {"CUSTOM": "yes"}}
    want = {"command": "etabs-mcp-server.exe", "args": ["--gemini"], "timeoutSeconds": 1800}
    assert json.loads(shared.read_text(encoding="utf-8"))["mcpServers"] == {"etabs": want}
    assert json.loads(earlier.read_text(encoding="utf-8"))["mcpServers"] == {"etabs": want}
    assert client_config.run({"command": "etabs-mcp-server.exe"}) == 0      # a second run changes nothing
    assert len(list(gdir.rglob("*.bak-*"))) == 2       # settings.json and the earlier file; the new file had none

    # Removal cleans every Gemini file while keeping other servers and settings
    assert client_config.run(None) == 0
    gdata_after = json.loads(settings.read_text(encoding="utf-8"))
    assert gdata_after["theme"] == "dark" and set(gdata_after["mcpServers"]) == {"other"}
    assert json.loads(shared.read_text(encoding="utf-8"))["mcpServers"] == {}
    assert json.loads(earlier.read_text(encoding="utf-8"))["mcpServers"] == {}


def test_client_config_gemini_cli_only_when_found(tmp_path, monkeypatch):
    """An Antigravity folder alone does not create Gemini CLI's settings.json; GEMINI_CLI_HOME moves that file; a new
    entry gets the 1800 s call timeout (the server's own limit for long calls)."""
    (tmp_path / ".gemini" / "config").mkdir(parents=True)
    for key in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.delenv("GEMINI_CLI_HOME", raising=False)
    monkeypatch.setattr(client_config.shutil, "which", lambda _: None)
    assert [kind for _, _, kind in client_config.gemini_files()] == ["antigravity"]
    other = tmp_path / "job"
    (other / ".gemini").mkdir(parents=True)
    (other / ".gemini" / "settings.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GEMINI_CLI_HOME", str(other))
    found = client_config.gemini_files()
    assert [(kind, path) for _, path, kind in found] == [
        ("cli", other / ".gemini" / "settings.json"), ("antigravity", tmp_path / ".gemini" / "config" / "mcp_config.json")]
    monkeypatch.setenv("CSI_MCP_PROGRAM", "SAFE")
    assert client_config.run({"command": "python.exe", "args": ["server.py", "--program", "SAFE"]}) == 0
    cli = json.loads((other / ".gemini" / "settings.json").read_text(encoding="utf-8"))["mcpServers"]["safe"]
    assert cli == {"command": "python.exe", "args": ["server.py", "--program", "SAFE", "--gemini"], "timeout": 1800000}
    assert client_config.gemini_entry({"command": "x.exe"}, "antigravity") == {
        "command": "x.exe", "args": ["--gemini"], "timeoutSeconds": 1800}


# --------------------------------------------------------------------------- Audit bug regressions

def test_error_payload_sanitizes_nan_and_non_json_objects():
    err = server._error({"value": float("nan"), "inf": float("inf"), "obj": object(), "path": Path("a/b")})
    assert err.isError is True
    # Valid RFC 8259 JSON (no NaN / Infinity tokens)
    parsed = json.loads(err.content[0].text, parse_constant=stdio_transport._invalid_constant)
    assert parsed["value"] is None and parsed["inf"] is None
    assert err.structuredContent == parsed
    # Must serialize cleanly via Pydantic without crashing stdio_transport.output()
    rpc = JSONRPCResponse(jsonrpc="2.0", id=1, result=err.model_dump(by_alias=True, exclude_none=True))
    wire = rpc.model_dump_json(by_alias=True, exclude_none=True)
    assert '"value":null' in wire


def test_batch_duplicate_id_and_notification_reserve():
    """Within one 2025-03-26 batch: duplicate IDs must be rejected and notifications must release reserve."""
    async def session():
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(ROOT / "server/server.py"), "--program", "SAP2000",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=4 << 20,
        )

        async def send(obj):
            proc.stdin.write((json.dumps(obj) + "\n").encode())
            await proc.stdin.drain()

        async def receive():
            return json.loads(await proc.stdout.readline())

        try:
            await send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
            assert (await receive())["result"]["protocolVersion"] == "2025-03-26"
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})

            # Duplicate ID "dup" in one batch must return one ok and one -32600 even if first ping completes fast
            await send([
                {"jsonrpc": "2.0", "id": "dup", "method": "ping"},
                {"jsonrpc": "2.0", "method": "notifications/unknown"},
                {"jsonrpc": "2.0", "id": "dup", "method": "ping"},
            ])
            replies = await receive()
            assert isinstance(replies, list) and len(replies) == 2
            codes = [r.get("error", {}).get("code") for r in replies]
            assert None in codes and -32600 in codes

            proc.stdin.close()
            assert await proc.stdout.read() == b""
            assert await proc.wait() == 0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(asyncio.wait_for(session(), timeout=60))


def test_assign_cable_loads_scalar_com_args_and_local_csys(monkeypatch):
    sap = fresh("SAP2000")
    recorded = []
    cable_obj = SimpleNamespace(
        GetNameList=lambda: [1, ("C1",), 0],
        SetLoadDistributed=lambda *a: (recorded.append(("dist", a)), 0)[1],
        SetLoadTargetForce=lambda *a: (recorded.append(("tf", a)), 0)[1],
        SetLoadDeformation=lambda *a: (recorded.append(("def", a)), 0)[1],
    )
    monkeypatch.setattr(sap, "CableObj", cable_obj, raising=False)

    pat = sap.LoadPatterns.names[0]
    r1 = call("assign_cable_loads", {
        "software": "SAP2000", "cables": ["C1"], "load_pattern": pat,
        "load_type": "distributed", "direction": "local_2", "value": 5.0,
    })
    assert "_error" not in r1, r1
    assert recorded[-1][0] == "dist" and recorded[-1][1][5] == "Local"

    r2 = call("assign_cable_loads", {
        "software": "SAP2000", "cables": ["C1"], "load_pattern": pat,
        "load_type": "target_force", "target_force": 100.0, "target_location": 0.5,
    })
    assert "_error" not in r2, r2
    assert recorded[-1] == ("tf", ("C1", pat, 100.0, 0.5, 0))

    r3 = call("assign_cable_loads", {
        "software": "SAP2000", "cables": ["C1"], "load_pattern": pat,
        "load_type": "deformation", "deformation": -0.02,
    })
    assert "_error" not in r3, r3
    assert recorded[-1] == ("def", ("C1", pat, -0.02, 0))


def test_delete_loads_validates_strain_components_before_unlock():
    sap = fresh("SAP2000")
    sap.locked = True
    r = call("delete_loads", {
        "software": "SAP2000", "object_type": "frame", "load_types": ["strain"],
        "load_pattern": "DEAD", "names": ["F1"], "strain_components": ["bogus"],
        "allow_unlock": True,
    })
    assert r["_error"] and r["error_type"] == "InvalidParameters" and sap.locked is True
    r2 = call("delete_loads", {
        "software": "SAP2000", "object_type": "area", "load_types": ["strain"],
        "load_pattern": "DEAD", "names": ["A1"], "strain_components": ["99"],
        "allow_unlock": True,
    })
    assert r2["_error"] and r2["error_type"] == "InvalidParameters" and sap.locked is True


def test_funcs826_validation_and_inventory(monkeypatch):
    import funcs826
    sap = fresh("SAP2000")
    sap.locked = True
    # Malformed points pair must fail schema validation before unlocking
    r = call("define_special_function", {
        "software": "SAP2000", "name": "P1", "source": "periodic",
        "shape": "user_periodic", "cycles": 2, "points": [[0.0], [1.0, 2.0]],
        "allow_unlock": True,
    })
    assert r["_error"] and r["error_type"] == "InvalidParameters" and sap.locked is True

    # _cast must reject bool and non-finite floats
    with pytest.raises(funcs826.CSIValidationError):
        funcs826._cast("float", True, "DampRatio")
    with pytest.raises(funcs826.CSIValidationError):
        funcs826._cast("float", "nan", "DampRatio")
    with pytest.raises(funcs826.CSIValidationError):
        funcs826._cast("float", math.inf, "DampRatio")

    # Optional param omitted followed by later optional param provided must raise clear validation error
    monkeypatch.setattr(funcs826, "spectrum_codes", lambda _: {
        "TestCode": {
            "set": "SetTestCode", "get": None, "ver": 0,
            "params": [("ReqA", "float", 1), ("OptB", "float", 17), ("OptC", "float", 17)],
        }
    })
    r_opt = call("define_code_spectrum", {
        "software": "SAP2000", "name": "RS1", "code": "TestCode",
        "parameters": {"ReqA": 1.0, "OptC": 0.5},
    })
    assert r_opt["_error"] and "earlier optional parameter 'OptB'" in r_opt["message"]

    # Failed Func.GetNameList must fail closed (not treat inventory as empty)
    monkeypatch.setattr(sap.Func, "GetNameList", lambda: [0, (), 9])
    r_inv = call("define_special_function", {
        "software": "SAP2000", "name": "P2", "source": "periodic",
        "shape": "sine", "period": 1.0, "steps_per_cycle": 10, "cycles": 2, "amplitude": 1.0,
    })
    assert r_inv["_error"] and "Func.GetNameList" in r_inv["message"]


def test_cuts823_inventory_fails_closed(monkeypatch):
    sap = fresh("SAP2000")
    monkeypatch.setattr(sap, "SectCut", SimpleNamespace(GetNameList=lambda: [0, (), 7]), raising=False)
    r = call("define_section_cut", {"software": "SAP2000", "name": "C1", "group": "All"})
    assert r["_error"] and "SectCut.GetNameList" in r["message"]


def test_analysis813_unknown_lock_state_fails_closed(monkeypatch):
    sap = fresh("SAP2000")
    monkeypatch.setattr(sap, "GetModelIsLocked", lambda: "bad")
    r = call("delete_results", {"software": "SAP2000"})
    assert r["_error"] and "GetModelIsLocked" in r["message"]


def test_cases822_props821_cracked_results88_validation():
    fresh("SAP2000")
    r1 = call("set_load_case_options", {
        "software": "SAP2000", "name": "X",
        "direct_solution_control": {
            "max_substep": 0.01, "min_substep": 0.05,
            "max_constant_stiffness_iterations": 10, "max_newton_iterations": 10,
            "convergence_tolerance": 1e-4,
        },
    })
    assert r1["_error"] and "min_substep" in r1["message"]

    r2 = call("set_load_case_options", {
        "software": "SAP2000", "name": "X",
        "fna_solution_control": {
            "static_period": 0.0, "max_substep": 0.01, "min_substep": 0.001,
            "force_tolerance": 1e-4, "energy_tolerance": 1e-4,
            "max_iterations": 5, "min_iterations": 10, "convergence_factor": 1.0,
        },
    })
    assert r2["_error"] and "min_iterations" in r2["message"]

    # CrackLoad and GDPoint must inherit Params (allow_inf_nan=False)
    import cracked
    import results88
    assert cracked.CrackLoad.model_config.get("allow_inf_nan") is False
    assert results88.GDPoint.model_config.get("allow_inf_nan") is False


def test_detailing825_deduplicates_names(monkeypatch):
    sap = fresh("ETABS")
    calls = []
    detailing = SimpleNamespace(
        GetDetailingAvailable=lambda: True,
        GetDetailedBeamLines_1=lambda: [1, ("B1",), 0],
        GetDetailedColumnStacks=lambda: [0, (), 0],
        GetDetailedSlabs=lambda: [0, (), 0],
        GetNumberDetailedWallStacks=lambda: [0, 0],
        GetBeamLongRebarData=lambda n: (
            calls.append(n),
            [1, ("#5",), (0.0002,), (2,), ("Top",), (0.04,), (0.0,), (5.0,), (0.0,), (0.0,), ("g1",), 0],
        )[1],
        GetBeamTieRebarData=lambda n: [0, (), (), (), (), (), (), (), (), (), 0],
        GetColumnLongRebarData=lambda n: [0, (), (), (), (), (), (), (), (), 0],
        GetColumnTieRebarData=lambda n: [0, (), (), (), (), (), (), (), (), (), (), (), (), 0],
    )
    monkeypatch.setattr(sap, "Detailing", detailing, raising=False)
    r = call("get_detailing_results", {"software": "ETABS", "kind": "frames", "names": ["F1", "F1"]})
    assert "_error" not in r, r
    assert calls == ["F1"] and r["beam_long_bars_count"] == 1
    assert r["bar_summary"]["beam_long_bars"] == [{"bar_size": "#5", "bars": 2, "total_length": 10.0}]


# --------------------------------------------------------------------------- merge adaptations (Claude, 8 Dec 2026)

def test_change_log_line_is_valid_json_and_written_without_the_lock(tmp_path, monkeypatch):
    """NaN / inf become null and other objects text; a lock that cannot be had does not drop the line (the three
    editions share the file - Gemini's non-blocking lock would have dropped a line whenever two logged together)."""
    import contextlib
    import safety
    monkeypatch.setenv("CSI_MCP_OUTPUT", str(tmp_path))
    safety.log_change({"action": "a", "outcome": {"v": float("nan"), "w": float("inf"), "p": Path("x/y")}})
    asked = []

    @contextlib.contextmanager
    def busy(name, wait_ms=0, abandoned_ok=False):
        asked.append((name, wait_ms, abandoned_ok))
        raise ValueError("Another CSI MCP process is busy. This request did not start.")
        yield

    monkeypatch.setattr(safety, "exclusive", busy)
    safety.log_change({"action": "b"})
    lines = (tmp_path / "change_log.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(x, parse_constant=stdio_transport._invalid_constant) for x in lines]
    assert [r["action"] for r in rows] == ["a", "b"]
    assert rows[0]["outcome"]["v"] is None and rows[0]["outcome"]["w"] is None
    assert asked == [("change-log", 2000, True)]


def test_exclusive_waits_only_when_asked(monkeypatch):
    """wait_ms and abandoned_ok reach the Windows calls; the default stays the refusal at once (model access)."""
    import windows_lock
    waits, state = [], {"status": 0}
    api = SimpleNamespace(CreateMutexW=lambda *a: 7, WaitForSingleObject=lambda h, ms: (waits.append(ms),
                                                                                       state["status"])[1],
                          ReleaseMutex=lambda h: 1, CloseHandle=lambda h: 1)
    monkeypatch.setattr(windows_lock, "_api", lambda: api)
    monkeypatch.setattr(windows_lock.os, "name", "nt")
    with windows_lock.exclusive("x"):
        pass
    with windows_lock.exclusive("x", wait_ms=2000):
        pass
    assert waits == [0, 2000]
    state["status"] = 258
    with pytest.raises(ValueError, match="busy"):
        with windows_lock.exclusive("x"):
            pass
    state["status"] = 128                      # the holder exited while holding it
    with pytest.raises(ValueError, match="exited"):
        with windows_lock.exclusive("x"):
            pass
    with windows_lock.exclusive("x", abandoned_ok=True):
        pass


def test_props821_covers_and_notional_size_are_read_back(monkeypatch):
    sap = fresh("ETABS")
    given = {"software": "ETABS", "name": "Slab200", "rebar_material": "A615Gr60", "layout": "two_layers",
             "cover_top_1": 0.03, "cover_top_2": 0.04, "cover_bottom_1": 0.03, "cover_bottom_2": 0.04}
    assert "_error" not in call("set_area_section_design", given)
    kept = sap.PropArea.GetShellDesign
    monkeypatch.setattr(sap.PropArea, "GetShellDesign",
                        lambda name, *a: [*kept(name)[:5], 0.05, 0], raising=False)     # bottom 2 not as given
    r = call("set_area_section_design", given)
    assert r["_error"] and r["error_type"] == "NotKeptAsGiven", r
    # a wall list may start from 'Median' (the type library's default for SetWallAutoSelectList): not refused;
    # the read-back says what the program kept
    import props821
    wall = props821.AutoSelectP(software="ETABS", name="WLIST", kind="wall", sections=["Wall200"],
                                start_section="Median")
    assert wall.start_section == "Median"
    with pytest.raises(ValueError, match="start_section"):
        props821.AutoSelectP(software="ETABS", name="WLIST", kind="wall", sections=["Wall200"], start_section="W9")

    sap = fresh("SAP2000")
    size = {"value": 0.25}
    monkeypatch.setattr(sap.PropArea, "SetNotionalSize", lambda *a: 0, raising=False)
    monkeypatch.setattr(sap.PropArea, "GetNotionalSize", lambda name, *a: ["User", size["value"], 0], raising=False)
    sec = sap.PropArea.GetNameList()[1][0]
    ok = call("set_area_section_design", {"software": "SAP2000", "name": sec,
                                          "notional_size": {"type": "user", "value": 0.25}})
    assert "_error" not in ok, ok
    size["value"] = 0.2
    bad = call("set_area_section_design", {"software": "SAP2000", "name": sec,
                                           "notional_size": {"type": "user", "value": 0.25}})
    assert bad["_error"] and bad["error_type"] == "NotKeptAsGiven", bad
    assert props821._same(0.030000001, 0.03) and not props821._same(None, 0.03)
