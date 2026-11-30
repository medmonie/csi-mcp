"""Regression checks from the ChatGPT audit of 0.24.0 (merged in 0.25.1). Set CSI_AUDIT_DIST to test installed-layout binaries."""
import asyncio
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from test_offline import ROOT, call, fresh
import catalog
import edition
import stdio_transport


@pytest.mark.skipif(os.name != "nt", reason="Win32 standard handles")
def test_native_stdout_goes_to_stderr():
    # Write as a native dependency would, after server startup without using Python's sys.stdout.
    script = """
import atexit, ctypes, runpy, sys
from ctypes import wintypes
api = ctypes.WinDLL("kernel32", use_last_error=True)
api.GetStdHandle.argtypes = (wintypes.DWORD,)
api.GetStdHandle.restype = wintypes.HANDLE
api.WriteFile.argtypes = (wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
def native_log():
    marker = b'native-log-check'
    wrote = wintypes.DWORD()
    api.WriteFile(api.GetStdHandle(-11), marker, len(marker), ctypes.byref(wrote), None)
atexit.register(native_log)
sys.path.insert(0, 'server')
sys.argv = ['server/server.py', '--program', 'SAFE', '--chatgpt']
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    proc = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, input=b"",
                          capture_output=True, timeout=45, check=True)
    assert proc.stdout == b"" and b"native-log-check" in proc.stderr


@pytest.mark.parametrize("program", edition.ALL)
@pytest.mark.parametrize("split", [False, True], ids=["claude", "chatgpt"])
def test_client_wire(program, split):
    dist = os.getenv("CSI_AUDIT_DIST")
    command = ([str(Path(dist) / edition.PACKAGE[program] / edition.EXE[program])] if dist else
               [sys.executable, str(ROOT / "server/server.py"), "--program", program])
    if split:
        command.append("--chatgpt")

    async def session():
        env = {k: v for k, v in os.environ.items() if k not in ("CSI_MCP_SPLIT", "CSI_MCP_PROGRAM")}
        proc = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env=env, limit=4 << 20)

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
            proc.stdin.write(b'{\n')
            assert json.loads(await proc.stdout.readline())["error"]["code"] == -32700
            assert "error" in await send("tools/list", "early")
            init = (await send("initialize", 0, {"protocolVersion": "2025-03-26" if split else "2025-11-25",
                "capabilities": {}, "clientInfo": {"name": "wire-check", "version": "1"}}))["result"]
            assert init["protocolVersion"] == ("2025-03-26" if split else "2025-11-25")  # the client's version is kept
            assert init["serverInfo"]["version"] == catalog.SERVER_VERSION
            assert "tools" in init["capabilities"] and "resources" not in init["capabilities"]
            assert "error" in await send("tools/list", 1)
            await send("notifications/initialized")
            if not split:
                proc.stdin.write(b'[{"jsonrpc":"2.0","id":34,"method":"ping"}]\n')
                await proc.stdin.drain()
                assert json.loads(await proc.stdout.readline())["error"]["code"] == -32600
            await send("notifications/unknown")
            tools = (await send("tools/list", "list"))["result"]["tools"]
            base = program.lower()
            assert [t["name"] for t in tools] == ([base + "_read", base + "_edit"] if split else [base])
            assert all(t["inputSchema"]["additionalProperties"] is False for t in tools)
            head = tools[0]["name"]
            help_result = (await send("tools/call", "help", {"name": head, "arguments":
                           {"action": "help", "params": {"topic": "define_grid_system"}}}))["result"]
            assert not help_result.get("isError") and "define_grid_system" in help_result["content"][0]["text"]
            assert (await send("bogus", 2))["error"]["code"] == -32601
            assert (await send("tools/call", 3, {"name": "unknown", "arguments": {}}))["error"]["code"] == -32602
            if split:
                bad = await send("tools/call", 4, {"name": head, "arguments": {"action": "divide_frames"}})
                assert bad["result"]["isError"] is True
            proc.stdin.close()
            assert await proc.stdout.read() == b""
            assert await proc.wait() == 0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(asyncio.wait_for(session(), timeout=60))


def test_frame_limit_includes_delimiter(monkeypatch):
    monkeypatch.setattr(stdio_transport, "MAX_FRAME", 15)
    stream = io.BytesIO(b"x" * 14 + b"\n" + b"x" * 15 + b"\n" + b"ok\n")
    assert len(stdio_transport._read_frame(stream)) == 15
    assert isinstance(stdio_transport._read_frame(stream), stdio_transport.Oversized)
    assert stdio_transport._read_frame(stream) == b"ok\n"
    assert stdio_transport.Oversized(b'{"id":01,', b"").rid is None


def test_failed_load_readback(monkeypatch):
    sap = fresh("ETABS")
    monkeypatch.setattr(sap.PointObj, "SetLoadDispl", lambda *args: 0)
    result = call("assign_support_displacement", {"software": "ETABS", "points": ["1"],
                  "load_pattern": "Dead", "values": [0, 0, -0.01, 0, 0, 0]})
    assert result["_error"] and result["not_kept_as_given"] == ["1"]


def test_bad_load_inventory_preserves_geometry(monkeypatch):
    sap = fresh("ETABS")
    before = list(sap.FrameObj.names)
    monkeypatch.setattr(sap.FrameObj, "GetLoadDistributed", lambda *args: [0, (), 9])
    r = call("divide_frames", {"software": "ETABS", "frames": ["F1"], "mode": "ratio", "number": 2})
    assert r["_error"] and sap.FrameObj.names == before


def test_aggregate_division_limit():
    fresh("ETABS")
    result = call("divide_areas", {"software": "ETABS", "areas": ["A1"], "n1": 200, "n2": 200})
    assert result["_error"] and "5000" in result["message"]


def test_unavailable_uniform_to_frame_preflight():
    from types import SimpleNamespace
    from csi_bridge import CSIValidationError
    import geometry89
    obj = SimpleNamespace(GetLoadUniformToFrame=lambda name: [0, (), (), (), (), (), (), -100])
    assert geometry89._load_arrays(obj, "GetLoadUniformToFrame", "A", 6) is None
    states = {"A": {"unverified_uniform_to_frame": True}}
    params = geometry89.DivideAreasP(software="ETABS", areas=["A"], n1=2, n2=2)
    with pytest.raises(CSIValidationError):
        geometry89._check_unverified(params, states, {})
    preview = {}
    geometry89._check_unverified(params.model_copy(update={"dry_run": True}), states, preview)
    assert preview["unverified_uniform_to_frame"] == ["A"]


def test_zero_grid_rotation_is_applied(monkeypatch):
    import grids810
    from types import SimpleNamespace
    sap = fresh("SAP2000")
    current = {"origin": [0, 0, 0], "rotation": 0, "rotation_x": 12, "rotation_y": 8}
    def set_grid(name, x, y, z, rz, ry, rx):
        current.update(rotation_y=ry, rotation_x=rx)
        return 0
    monkeypatch.setattr(sap, "CoordSys", SimpleNamespace(GetNameList=lambda: [1, ("G",), 0],
                        SetCoordSys=set_grid), raising=False)
    monkeypatch.setattr(grids810, "read_grid", lambda *args: dict(current))
    result = call("define_grid_system", {"software": "SAP2000", "name": "G", "rotation_x": 0})
    assert not result.get("_error") and current["rotation_x"] == 0 and current["rotation_y"] == 8


def test_tunnel_launcher(monkeypatch, capsys):
    import chatgpt_tunnel as tunnel
    from types import SimpleNamespace
    monkeypatch.setattr(tunnel.shutil, "which", lambda name: "tunnel-client.exe")
    monkeypatch.delenv("CONTROL_PLANE_API_KEY", raising=False)
    monkeypatch.setenv("CONTROL_PLANE_TUNNEL_ID", "test-id")
    assert tunnel.run("SAFE") == 2 and "CONTROL_PLANE_API_KEY" in capsys.readouterr().err
    monkeypatch.setenv("CONTROL_PLANE_API_KEY", "test-placeholder")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    calls = []
    def invoke(args, **kw):
        calls.append(args)
        return SimpleNamespace(returncode=17)
    monkeypatch.setattr(tunnel.subprocess, "run", invoke)
    assert tunnel.run("SAFE") == 17
    assert calls[0][3].endswith("--program SAFE --chatgpt")
    assert "--mcp.stdio-send-initialized-notification" in calls[0] and "test-placeholder" not in str(calls)


def test_batches():
    """MCP 2025-03-26: a server MUST accept JSON-RPC batches (0.26.0). Replies come back as one array."""
    async def session():
        proc = await asyncio.create_subprocess_exec(sys.executable, str(ROOT / "server/server.py"), "--program",
                                                    "SAP2000", stdin=asyncio.subprocess.PIPE,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                    limit=4 << 20)

        async def send(obj):
            proc.stdin.write((json.dumps(obj) + "\n").encode())
            await proc.stdin.drain()

        async def receive():
            return json.loads(await proc.stdout.readline())

        try:
            await send([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "b", "version": "1"}}}])
            got = await receive()
            assert isinstance(got, list) and got[0]["id"] == 1 and got[0]["error"]["code"] == -32600
            await send({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {
                "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "b", "version": "1"}}})
            assert (await receive())["result"]["protocolVersion"] == "2025-03-26"
            await send([{"jsonrpc": "2.0", "method": "notifications/initialized"}])   # notifications only: no reply
            await send([{"jsonrpc": "2.0", "id": "a", "method": "tools/list"},
                        {"jsonrpc": "2.0", "id": "b", "method": "ping"},
                        {"jsonrpc": "2.0", "method": "notifications/unknown"},
                        42,
                        {"jsonrpc": "2.0", "id": "c", "method": "bogus"}])
            got = await receive()
            assert isinstance(got, list) and len(got) == 4, got
            by_id = {r.get("id"): r for r in got}
            assert by_id["a"]["result"]["tools"][0]["name"] == "sap2000"
            assert by_id["b"]["result"] == {}
            assert by_id[None]["error"]["code"] == -32600 and by_id["c"]["error"]["code"] == -32601
            # one large reply among many small ones fits the shared frame (a fixed share per member refused it)
            await send([{"jsonrpc": "2.0", "id": f"p{i}", "method": "ping"} for i in range(40)] +
                       [{"jsonrpc": "2.0", "id": "big", "method": "tools/call", "params": {
                           "name": "sap2000", "arguments": {"action": "help", "params": {"topic": "all"}}}}])
            got = {r["id"]: r for r in await receive()}
            assert len(got) == 41 and len(got["big"]["result"]["content"][0]["text"]) > 200_000, list(got)
            await send([])
            assert (await receive())["error"]["code"] == -32600
            await send({"jsonrpc": "2.0", "id": 3, "method": "ping"})
            assert (await receive())["id"] == 3
            proc.stdin.close()
            assert await proc.stdout.read() == b""
            assert await proc.wait() == 0
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    asyncio.run(asyncio.wait_for(session(), timeout=60))
