"""Add or remove this edition's server ("etabs", "sap2000" or "safe") in the MCP clients on this PC (install.bat).

    etabs-mcp-server.exe --configure-clients <path of the installed exe>
    server.py --program SAP2000 --configure-clients     entry for this python + server.py --program SAP2000
    server.py --program SAP2000 --remove-clients

Configuring an edition also removes the old combined "csi" entry (0.6.0 and earlier), which the editions replace.

Done in Python rather than PowerShell: company Group Policy often blocks PowerShell scripts. Every file is backed up,
merged (other servers such as civil3d and revit, and other settings, are kept), written, then read back to confirm.
Exit code 0 when every client found was handled.

Claude Desktop: %APPDATA%\\Claude\\claude_desktop_config.json, for the Microsoft Store (MSIX) app also
%LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude\\claude_desktop_config.json, and for Claude Desktop 6.x
%LOCALAPPDATA%\\Claude-Data\\<claude_* or anthropicpbc.claude_*>\\claude_desktop_config.json (the one 6.x reads; it holds other settings too, which
are kept).
Codex: ~/.codex/config.toml (or $CODEX_HOME/config.toml).
Gemini CLI: ~/.gemini/settings.json (or $GEMINI_CLI_HOME/.gemini/settings.json), when the file exists or `gemini` is
on PATH. Antigravity: ~/.gemini/config/mcp_config.json (2.0: app, IDE and CLI share it), when that folder exists, and
~/.gemini/antigravity/mcp_config.json (the IDE before 2.0), when that file exists. Both get the server with --gemini
(server.py) and a call timeout long enough for an analysis.
"""
from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any

import edition
import tomlkit
from safety import staged_file
from windows_lock import exclusive

LEGACY = "csi"     # the combined server of 0.6.0 and earlier
# Seconds a Gemini client waits for one tool call. Their own defaults are 600 s (Gemini CLI, "timeout" in ms) and
# 180 s (Antigravity, "timeoutSeconds"); an analysis, design run or report can take longer, and a call the client
# gives up on still runs to its end in the program. 1800 s is the server's own limit for such calls
# (CSI_MCP_BUSY_AFTER_LONG in server.py). A value the user has set is kept.
GEMINI_CALL_SECONDS = 1800
GEMINI_TIMEOUT = {"cli": {"timeout": GEMINI_CALL_SECONDS * 1000}, "antigravity": {"timeoutSeconds": GEMINI_CALL_SECONDS}}


def name() -> str:
    return edition.server_name()


def _env(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


def _claude_dirs(parent: Path | None) -> list[Path]:
    """Sub-folders whose name holds "claude" (any case): Claude_<id>, claude_<id>, AnthropicPBC.Claude_<id> ..."""
    if not parent or not parent.is_dir():
        return []
    return sorted(d for d in parent.iterdir() if d.is_dir() and "claude" in d.name.lower())


def claude_files() -> list[Path]:
    appdata, local = _env("APPDATA"), _env("LOCALAPPDATA")
    files: list[Path] = []
    packages = _claude_dirs(local / "Packages" if local else None)
    # Claude Desktop 6.x reads %LOCALAPPDATA%\Claude-Data\<package>\claude_desktop_config.json, where <package> is
    # claude_<id> on one PC and anthropicpbc.claude_<id> on another (7 Dec 2026: the second was missed and install.bat
    # said "not installed"); the two older files below are no longer read by it (26 Nov 2026).
    data = _claude_dirs(local / "Claude-Data" if local else None)
    installed = bool(packages) or bool(data) or bool(local and (local / "AnthropicClaude").is_dir())
    if appdata and ((appdata / "Claude").is_dir() or installed):
        files.append(appdata / "Claude" / "claude_desktop_config.json")
    for package in packages:
        store = package / "LocalCache" / "Roaming" / "Claude"
        if store.is_dir():
            files.append(store / "claude_desktop_config.json")
    files += [d / "claude_desktop_config.json" for d in data]   # created there if the app has not written it yet
    return files


KEEP_BACKUPS = 5     # newest backups kept per settings file (each install / uninstall adds one)


def _backup(path: Path) -> None:
    if not path.exists():
        return
    path.with_name(path.name + ".bak-" + uuid.uuid4().hex).write_bytes(path.read_bytes())
    try:
        old = sorted(path.parent.glob(path.name + ".bak-*"), key=lambda f: f.stat().st_mtime)[:-KEEP_BACKUPS]
        for f in old:
            if f.is_file() and not f.is_symlink():
                f.unlink()
    except OSError:
        pass                # tidying up must never stop an install


def _claude(path: Path, entry: dict[str, Any] | None, defaults: dict[str, Any] | None = None) -> str:
    """Merge (or with entry None remove) this server in a JSON settings file with an "mcpServers" object.
    defaults: keys written only when the existing entry does not have them (a value the user set is kept)."""
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    try:
        config = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        raise RuntimeError(f"not valid JSON ({exc}); fix it or add the entry by hand") from None
    if not isinstance(config, dict):
        raise RuntimeError("the file is not a JSON object; add the entry by hand")
    servers = config.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise RuntimeError('"mcpServers" is not an object; add the entry by hand')
    key = name()
    legacy = key != LEGACY and entry is not None and LEGACY in servers
    if entry is None:
        if key not in servers:
            return f"no {key} entry"
        _backup(path)
        del servers[key]
    else:
        previous = servers.get(key, {})
        if not isinstance(previous, dict):
            raise RuntimeError("Existing MCP entry is not an object")
        updated = {**(defaults or {}), **previous, **entry}
        if "args" not in entry:
            updated.pop("args", None)
        if updated == previous and not legacy:
            return "already configured"
        _backup(path)
        servers[key] = updated
        if legacy:
            del servers[LEGACY]
    config["mcpServers"] = servers
    path.parent.mkdir(parents=True, exist_ok=True)
    with staged_file(path, overwrite=True) as tmp:
        tmp.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    check = json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {})
    if check != servers:
        raise RuntimeError("written but not found when read back")
    return "removed" if entry is None else ("configured (old combined csi entry removed)" if legacy else "configured")


def codex_lines(entry: dict[str, Any], key: str | None = None) -> list[str]:
    key = key or name()
    lines = [f"[mcp_servers.{key}]", "command = " + json.dumps(entry["command"])]
    if entry.get("args"):
        lines.append("args = [" + ", ".join(json.dumps(a) for a in entry["args"]) + "]")
    lines += ["", f"[mcp_servers.{key}.env]", 'CSI_MCP_SPLIT = "1"']
    return lines


def _codex(path: Path, entry: dict[str, Any] | None) -> str:
    key = name()
    original = path.read_text(encoding="utf-8-sig")
    doc = tomlkit.parse(original)
    servers = doc.setdefault("mcp_servers", tomlkit.table())
    if entry is None:
        if key not in servers:
            return f"no {key} entry"
        del servers[key]
    else:
        target = servers.setdefault(key, tomlkit.table())
        target["command"] = entry["command"]
        if entry.get("args"):
            target["args"] = entry["args"]
        else:
            target.pop("args", None)
        target.setdefault("env", tomlkit.table()).setdefault("CSI_MCP_SPLIT", "1")
        if key != LEGACY:
            servers.pop(LEGACY, None)
    revised = tomlkit.dumps(doc)
    if revised == original:
        return "already configured"
    if tomlkit.parse(revised).unwrap() != doc.unwrap():
        raise RuntimeError("TOML round-trip validation failed")
    _backup(path)
    with staged_file(path, overwrite=True) as tmp:
        tmp.write_text(revised, encoding="utf-8")
    return "removed" if entry is None else "configured"


def gemini_entry(entry: dict[str, Any], client: str | None = None) -> dict[str, Any]:
    """The entry for a Gemini client: the same server started with --gemini (read / edit tools, plain input schema).
    client "cli" or "antigravity" adds that client's call timeout (for the snippets; run() merges it as a default)."""
    args = list(entry.get("args") or [])
    if "--gemini" not in args:
        args.append("--gemini")
    return {"command": entry["command"], "args": args, **(GEMINI_TIMEOUT[client] if client else {})}


def gemini_files() -> list[tuple[str, Path, str]]:
    """(label, settings file, "cli" or "antigravity") for the Gemini clients found for this user."""
    user = _env("USERPROFILE") or Path.home()
    out: list[tuple[str, Path, str]] = []
    settings = (_env("GEMINI_CLI_HOME") or user) / ".gemini" / "settings.json"
    if settings.exists() or shutil.which("gemini"):
        out.append(("Gemini CLI", settings, "cli"))
    shared = user / ".gemini" / "config"
    if shared.is_dir():
        out.append(("Antigravity", shared / "mcp_config.json", "antigravity"))
    earlier = user / ".gemini" / "antigravity" / "mcp_config.json"
    if earlier.exists():
        out.append(("Antigravity (earlier location)", earlier, "antigravity"))
    return out


def run(entry: dict[str, Any] | None) -> int:
    """entry: {"command": ..., "args"?: [...]} to add, or None to remove. Prints one line per client."""
    failed = 0
    files = claude_files()
    if not files:
        print("Claude Desktop: not installed for this user (no Claude folder or app found)")
    for path in files:
        try:
            with exclusive("client-config"):
                print(f"Claude Desktop: {_claude(path, entry)}: {path}")
        except Exception as exc:  # noqa: BLE001 - report every client, then fail at the end
            failed += 1
            print(f"Claude Desktop: FAILED: {path}: {exc}")
    codex = (_env("CODEX_HOME") or ((_env("USERPROFILE") or Path.home()) / ".codex")) / "config.toml"
    if codex.exists():
        try:
            with exclusive("client-config"):
                print(f"Codex: {_codex(codex, entry)}: {codex}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"Codex: FAILED: {codex}: {exc}")
    for label, path, client in gemini_files():
        try:
            with exclusive("client-config"):
                done = _claude(path, gemini_entry(entry) if entry else None, GEMINI_TIMEOUT[client])
                print(f"{label}: {done}: {path}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"{label}: FAILED: {path}: {exc}")
    if failed:
        sample = entry or {"command": "<path of the installed server exe>"}
        print("Add the entry by hand: Claude Desktop > Settings > Developer > Edit Config, inside \"mcpServers\": "
              + json.dumps({name(): sample}))
        print("Gemini CLI (~/.gemini/settings.json), inside \"mcpServers\": "
              + json.dumps({name(): gemini_entry(sample, "cli")}))
        print("Antigravity (~/.gemini/config/mcp_config.json), inside \"mcpServers\": "
              + json.dumps({name(): gemini_entry(sample, "antigravity")}))
    return 1 if failed else 0
