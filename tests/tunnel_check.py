"""Run a packaged edition through OpenAI's loopback-only tunnel test runtime, without credentials."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check(url, prefix):
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            names = [tool.name for tool in (await session.list_tools()).tools]
            assert names == [prefix + "_read", prefix + "_edit"], names
            reply = await session.call_tool(names[0], {"action": "help", "params": {"topic": "divide_areas"}})
            assert not reply.isError and "divide_areas" in reply.content[0].text
            print(prefix, init.serverInfo.version, init.protocolVersion, names, "help OK", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", type=Path)
    parser.add_argument("server", type=Path)
    args = parser.parse_args()
    server = args.server.resolve()
    prefix = server.name.split("-")[0]
    with tempfile.TemporaryDirectory() as work:
        info = Path(work) / "proxy.json"
        command = [str(args.client.resolve()), "dev", "proxy", "--listen", "127.0.0.1:0", "--url-file", str(info),
                   "--duration", "45s", "--readiness-timeout", "35s", "--mcp-command",
                   f"./{server.name} --program {prefix.upper()} --chatgpt"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("CONTROL_PLANE_")}
        env["MCP_STDIO_SEND_INITIALIZED_NOTIFICATION"] = "true"
        with subprocess.Popen(command, cwd=server.parent, env=env) as proc:
            try:
                deadline = time.monotonic() + 40
                while not info.exists() and time.monotonic() < deadline and proc.poll() is None:
                    time.sleep(0.1)
                if not info.exists():
                    raise RuntimeError("Local tunnel proxy did not become ready")
                settings = json.loads(info.read_text(encoding="utf-8"))
                url = settings["mcp_url"]
                if not url.startswith("http://127.0.0.1:"):
                    raise ValueError("Expected a loopback proxy URL")
                asyncio.run(asyncio.wait_for(check(url, prefix), 40))
            finally:
                # Let the bounded dev runtime close its stdio child and reap the packaged process.
                try:
                    proc.wait(timeout=50)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
                    raise


if __name__ == "__main__":
    main()
