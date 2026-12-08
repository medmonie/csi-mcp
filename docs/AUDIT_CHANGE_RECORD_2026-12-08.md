# Gemini audit of 0.34.1 and Gemini support - merge record

**8 December 2026 · base v0.34.1, Git HEAD `4003f4d` · audit by Gemini in the copy folder `CSI MCP - Gemini`,
merged into `CSI MCP` by Claude the same day.**

Part A is the merge: what was taken as written, what was changed and why, what was left out. Part B is Gemini's own
record, unchanged; where the two differ, Part A describes the code.

## Part A - merge into CSI MCP

Checks after the merge (Linux, mcp 1.30.0): offline 211 passed + 1 skipped (194 + 1 before; 17 in
`tests/test_audit_gemini.py`); `ruff --select F` clean on `server/`; the wider rule set has one note fewer (the
removed `assert`). **Not run:** live tests, `build_package.bat`, any Gemini client.

### A.1 Taken as written

| File | Change |
|---|---|
| `server/stdio_transport.py` | Batch: id used twice refused, notifications release their reply reserve; a reply that cannot be serialized is answered -32603; oversized error replies replaced; oversized notifications dropped |
| `server/server.py` | `_error` payload made JSON-safe (NaN / inf -> null, objects -> text); `--configure-clients=<cmd>` guard; `WITHDRAWN` ids with a 5 s bound; `--gemini` mode (wording of comments and help adjusted) |
| `server/objects827.py` | Cable target force / deformation as plain numbers and CSys "Local" for local directions (checked against `docs/api/SAP2000v1.json`: `P`, `Rd`, `D` are `ref double`); strain_components checked; array lengths in two read-backs |
| `server/funcs826.py` | `_cast` refuses bool / NaN / inf; optional-parameter order; points are pairs; `Func` name list fails closed |
| `server/cuts823.py`, `server/analysis813.py`, `server/design824.py`, `server/detailing825.py`, `server/definitions.py`, `server/cracked.py`, `server/results88.py` | As in Part B |
| `server/cases822.py` | As in Part B, except the eigen tolerance comparison (A.2) |
| `server/model_read.py` | JSON exports through pydantic_core (the unused `json` import removed, `pydantic_core` imported at the top) |
| `.gitignore`, `setup_server.bat`, `tools/write_client_configs.py` | Gemini snippet |

### A.2 Changed

| Item | Gemini | Merged | Why |
|---|---|---|---|
| Change-log lock (`safety.log_change`) | `with exclusive("change-log")` | `exclusive("change-log", wait_ms=2000, abandoned_ok=True)`; the line is written without the lock if it cannot be had | `exclusive` does not wait: with two editions logging at the same moment the second got "busy" and its log line was dropped. `windows_lock.exclusive` gained `wait_ms` and `abandoned_ok` (defaults = the old behaviour) |
| Gemini CLI timeout | `"timeout": 600000`, described as raising a 60 s default | `"timeout": 1800000` | Gemini CLI's default is already 600 000 ms (its MCP documentation); 1800 s is the server's limit for long calls (`CSI_MCP_BUSY_AFTER_LONG`) |
| Antigravity | Only `~/.gemini/antigravity/mcp_config.json`, no timeout | Also `~/.gemini/config/mcp_config.json` (Antigravity 2.0; this PC has that folder); `"timeoutSeconds": 1800` | Antigravity's documentation: the shared file is `~/.gemini/config/mcp_config.json`; the field is `timeoutSeconds`, default 180 s per call - too short for an analysis |
| Gemini CLI detection | settings.json, or the `.gemini` folder, or `gemini` on PATH | settings.json or `gemini` on PATH | `.gemini` also belongs to Antigravity: the folder alone would create a settings.json for a client that is not installed |
| Gemini entry | `"env": {"CSI_MCP_SPLIT": "1"}` and a second read of the file to keep the user's values | No env; `_claude(path, entry, defaults)` writes the timeout only when the entry has none | `--gemini` already gives the two tools; one merge routine for all JSON clients |
| `set_area_section_design` read-back | Absolute 1e-6; notional value always compared | Relative 1e-6 (`props821._same`); notional value compared for `user`, and for `auto` only when the designer gave it | `auto` has a default value of 0 the designer did not give |
| Eigen tolerance read-back | `_close` | Relative 1e-6 | `_close` has an absolute floor of 1e-9, the size of the tolerance itself |
| README / INSTALL.txt / install.bat / uninstall.bat | Gemini CLI wording, 60 s claim | Rewritten with the facts above |  |
| `tests/test_audit_gemini.py` | 13 tests | 17: client-config tests rewritten for the merged behaviour; added tests for the log lock, `exclusive(wait_ms)`, the covers / notional size read-back | |
| `tests/live_825.py` | - | Cable local 2, target force and deformation with read-back (SAP2000) | The cable fix follows the type library but has not run in SAP2000 |

### A.3 Left out

| Item | Why |
|---|---|
| Refusing `start_section: "Median"` for a wall auto-select list (`props821.AutoSelectP`) | `StartingProperty` of `PropArea.SetWallAutoSelectList` defaults to `'Median'` in `docs/api/ETABSv1.json` and `SAFEv1.json`. Unmeasured; the action already reports a start section the program did not keep |
| `claude_config_snippet.json` / `codex_config_snippet.toml` regenerated in the Gemini folder | They point at the Gemini copy; machine-specific and git-ignored |

### A.4 Open

- Run `tests\run_live_825.bat SAP2000` (cable loads) and the regression before a release; build and publish.
- Try the server in Gemini CLI / Antigravity (`/mcp`, model status, one edit, one analysis longer than 3 min).
- Gemini's deferred list (end of Part B) stays open: the two `assert` in `definitions.py` and `links817.py`,
  `max_length` on about 19 list fields, duplicated small helpers, the `actions.py` import cycle.

---

## Part B - Gemini's record (unchanged)

### CSI MCP Audit Log & Change Record

**8 December 2026 · v0.34.1 plus audit fixes and Gemini MCP support · Git HEAD `4003f4d`**

---

## 1. Change Inventory Summary

| Action | Count | Files |
|---|---:|---|
| **Created (tracked in repo)** | 2 | `tests/test_audit_gemini.py`, `docs/AUDIT_CHANGE_RECORD_2026-12-08.md` |
| **Created / Regenerated (git-ignored local snippets)** | 3 | `gemini_config_snippet.json` (new), `claude_config_snippet.json` (regenerated for this checkout), `codex_config_snippet.toml` (regenerated for this checkout) |
| **Edited (tracked in repo)** | 24 | 17 files in `server/`, 3 files in `package/`, `tools/write_client_configs.py`, `setup_server.bat`, `README.md`, `.gitignore` |
| **Deleted / Removed (files)** | 0 | No repository files were deleted. Specific buggy code paths, unsafe defaults, and unused imports removed inside edited files are itemized below. |

*(Diagnostic scratch scripts `audit_scan.py` and `audit_scan2.py` were written outside the repository under the agent scratch directory and are not part of the project tree.)*

---

## 2. Files Created

### 2.1 Tracked Repository Files

1. **`tests/test_audit_gemini.py`** *(Created)*
   - **What was added:** 13 pytest test cases covering:
     - `test_gemini_wire_and_schema` (parametrized across `ETABS`, `SAP2000`, `SAFE`): spawns `server/server.py --program <P> --gemini` over stdio, runs the MCP `2025-11-25` handshake, asserts tools-only capabilities, split `<prog>_read` / `<prog>_edit` tool names, concise descriptions (`< 500` chars), Gemini-compatible `inputSchema` (no `additionalProperties`, no `anyOf`), runtime refusal of unknown top-level arguments, working `help`, edit refusal on `*_read`, and clean EOF shutdown.
     - `test_client_config_gemini_cli_and_antigravity`: verifies `client_config.run()` configures and removes both Gemini CLI (`~/.gemini/settings.json` via `GEMINI_CLI_HOME`) and Antigravity (`~/.gemini/antigravity/mcp_config.json`), removes legacy `csi`, preserves user-customized `timeout` / `env` / other settings.
     - `test_error_payload_sanitizes_nan_and_non_json_objects`: verifies `server._error()` converts `NaN`/`Inf` to `null` and non-JSON objects to strings in both `content` and `structuredContent` without crashing Pydantic `model_dump_json()`.
     - `test_batch_duplicate_id_and_notification_reserve`: verifies 2025-03-26 JSON-RPC batches reject duplicate request IDs within the same batch (`-32600`) and release reserve for notifications.
     - `test_assign_cable_loads_scalar_com_args_and_local_csys`: verifies scalar floats for `SetLoadTargetForce`/`SetLoadDeformation` and `"Local"` CSys for `local_*` distributed cable loads.
     - `test_delete_loads_validates_strain_components_before_unlock`: verifies invalid frame/area `strain_components` fail Pydantic validation before unlocking a locked model.
     - `test_funcs826_validation_and_inventory`: verifies `SpecialFuncP.points` pair validation before unlock, `_cast` rejection of `bool`/`nan`/`inf`, positional optional-parameter error in `define_code_spectrum`, and fail-closed `Func.GetNameList`.
     - `test_cuts823_inventory_fails_closed`: verifies failed `SectCut.GetNameList` fails closed.
     - `test_analysis813_unknown_lock_state_fails_closed`: verifies `GetModelIsLocked` returning invalid/`None` fails closed in `delete_results`.
     - `test_cases822_props821_cracked_results88_validation`: verifies `DHSolution`/`FNASolution` bounds, `AutoSelectP` wall `"Median"` refusal, and `allow_inf_nan=False` on `CrackLoad` and `GDPoint`.
     - `test_detailing825_deduplicates_names`: verifies duplicate names in `get_detailing_results` are queried once and not double-counted in `bar_summary`.
   - **Why:** Locks in regression coverage for every confirmed audit bug and verifies the new Gemini MCP wire protocol and client-configuration behavior end-to-end.

2. **`docs/AUDIT_CHANGE_RECORD_2026-12-08.md`** *(Created)*
   - **What was added:** This audit log and change record.
   - **Why:** Provides an auditable record of every file created, added, removed, edited, and the engineering rationale for each change.

### 2.2 Machine-Specific Generated Config Snippets (Git-Ignored)

3. **`gemini_config_snippet.json`** *(Created via `tools/write_client_configs.py`)*
   - **What was added:** Ready-to-merge `mcpServers` entries for `etabs`, `sap2000`, and `safe` pointing to this checkout's `server\.venv\Scripts\python.exe` with `--program <P> --gemini`, `env.CSI_MCP_SPLIT="1"`, and `timeout: 600000`.
   - **Why:** Matches `claude_config_snippet.json` and `codex_config_snippet.toml` for local development setup with Gemini CLI.

4. **`claude_config_snippet.json`** & **`codex_config_snippet.toml`** *(Regenerated via `tools/write_client_configs.py`)*
   - **What changed:** Paths updated from `...\Desktop\CSI MCP\...` to this checkout's `...\Desktop\CSI MCP - Gemini\...`.
   - **Why:** Running `tools/write_client_configs.py` regenerates all three machine-specific snippets consistently for the active checkout.

---

## 3. Detailed Log of Edited Files (Added / Removed / Modified & Why)

### 3.1 Core MCP Server, Transport & Locking

#### `server/server.py` (`+61 / -23` lines)
- **Edited (module docstring & CLI help):** Documented Gemini CLI alongside Claude Desktop, Codex, and ChatGPT.
- **Edited (stdout-reservation guard, `_NON_STDIO_FLAGS`):** Replaced `set(sys.argv[1:])` intersection with `any(a in _NON_STDIO_FLAGS or a.startswith("--configure-clients=") for a in sys.argv[1:])`.
  - *Why:* Passing `--configure-clients=<path>` with `=` (valid in `argparse`) previously bypassed the guard and redirected CLI status output to `stderr`.
- **Added (`WITHDRAWN: set[Any]` tracking in `may_cancel` and `_on_com_thread`):** Recorded request IDs explicitly withdrawn by `may_cancel`; gated the post-cancel wait in `_on_com_thread` on `key in WITHDRAWN` with a `5.0 s` `anyio.move_on_after` safety bound; cleaned up `WITHDRAWN.discard(key)` in `finally`.
  - *Why:* Previously, if `ComExecutor.shutdown()` cancelled queued futures (not `may_cancel`), `future.cancelled() and ctx is not None` caused `_on_com_thread` to block forever in `await anyio.sleep_forever()`.
- **Removed / Replaced (`_error` raw `json.dumps` & un-sanitized `structuredContent`):** Replaced `json.dumps(payload, ..., default=str)` + raw `structuredContent=payload` with `pydantic_core.to_json(payload, fallback=str, inf_nan_mode="null")` -> `json.loads(...)` for `structuredContent` and `json.dumps(..., allow_nan=False)` for `TextContent`.
  - *Why:* **Critical fix.** Python's `json.dumps` defaults to `allow_nan=True` (emitting invalid RFC 8259 `NaN`/`Infinity`), and passing un-sanitized objects in `structuredContent` raised an uncaught `PydanticSerializationError` in `stdio_transport.output()`, crashing the entire server process.
- **Added (`--gemini` CLI flag, `CsiServer(gemini=...)`, `create_server(gemini=...)`):**
  - Added `--gemini` to the mutually exclusive CLI mode group.
  - Enabled split `<prog>_read` / `<prog>_edit` tools with concise descriptions in Gemini mode (matching `--chatgpt`).
  - Added Gemini-compatible `inputSchema` generation in `CsiServer.list_tools()` omitting `additionalProperties` and `anyOf` with `null` (which Gemini API / Vertex AI function calling can reject), while keeping strict runtime argument checking in `CsiServer.call_tool()`.
  - *Why:* Adds first-class Gemini MCP support without altering Claude/ChatGPT schemas or weakening runtime input validation.

#### `server/stdio_transport.py` (`+25 / -3` lines)
- **Added (`_Batch.seen_ids` and `_Batch.skip_reply()`):**
  - Called `batch.skip_reply()` whenever a batch member produces no reply (notifications, invalid notifications, ignored client responses).
  - Checked `rid in batch.seen_ids` alongside `rid in pending` and recorded `batch.seen_ids.add(rid)` when accepting a batched request.
  - *Why:* Previously, notifications never decremented `batch.left`, falsely reserving 512 bytes each and triggering spurious `"Batch response limit exceeded"` errors in mixed batches. Also, because `await source.send(...)` yields on a zero-buffer stream, a fast request in a batch could complete and leave `pending` before a duplicate ID later in the same batch was checked.
- **Added (serialization error guard & error-size cap in `output()`):**
  - Wrapped `response.model_dump_json(by_alias=True, exclude_none=True)` in `try/except Exception` so serialization failures return JSON-RPC `-32603` instead of crashing the task group.
  - Extended the `MAX_RESPONSE` check to cover `types.JSONRPCError` (replacing oversized errors with a bounded `-32603`) and drop oversized server notifications.
  - *Why:* **Critical hardening.** Prevents any single response serialization bug or oversized error payload from terminating the MCP stdio transport.

#### `server/windows_lock.py` (`+16 / -6` lines)
- **Added / Refactored (`_KERNEL32` + `_api()`):** Cached `ctypes.WinDLL("kernel32", use_last_error=True)` and its `argtypes`/`restype` declarations once at module level instead of recreating and mutating the `WinDLL` wrapper on every `exclusive()` call.
  - *Why:* Eliminates repeated per-request FFI handle/descriptor setup overhead and avoids re-mutating `argtypes`/`restype` across calls.

#### `server/safety.py` (`+10 / -6` lines)
- **Edited (`log_change`):**
  - Switched `json.dumps(..., default=str)` to `pydantic_core.to_json(..., fallback=str, inf_nan_mode="null").decode()`.
  - Wrapped `_rotate_log(path)` and file append in `with exclusive("change-log"):`.
  - *Why:* Guarantees valid RFC 8259 JSONL lines (no `NaN`/`Infinity`) and serializes concurrent `change_log.jsonl` writes/rotations across simultaneous edition processes (e.g., `etabs` + `sap2000`, which hold separate `model-access-*` locks).

---

### 3.2 Client Configuration, Packaging, Installers & Documentation (Gemini Support)

#### `server/client_config.py` (`+61 / -4` lines)
- **Added:**
  - `GEMINI_TIMEOUT_MS = 600_000` (10 minutes in milliseconds).
  - `gemini_entry(entry, *, include_timeout=True)`: builds a Gemini MCP server config entry with `--gemini` appended to `args`, `env: {"CSI_MCP_SPLIT": "1"}`, and optional `timeout: 600000`.
  - `gemini_files()`: discovers Gemini CLI (`($GEMINI_CLI_HOME or %USERPROFILE%)\.gemini\settings.json` when present, when `.gemini` exists, or when `gemini` is on `PATH`) and Antigravity (`...\.gemini\antigravity\mcp_config.json` when present).
  - `_gemini(path, entry, *, include_timeout=True)`: delegates JSON backup/merge/legacy-`csi`-removal/read-back verification to `_claude`, while preserving existing user-customized `env` keys and `timeout` values.
  - Wired Gemini CLI and Antigravity into `run(entry)` for both `--configure-clients` and `--remove-clients`, and added manual Gemini CLI fallback instructions on failure.
- **Why:** Enables zero-friction automatic installation and uninstallation for Gemini clients identical to Claude Desktop and Codex.

#### `tools/write_client_configs.py` (`+6 / -1` lines)
- **Added:** Generation of `gemini_config_snippet.json` using `client_config.gemini_entry()` alongside `claude_config_snippet.json` and `codex_config_snippet.toml`.
- **Why:** Gives source-checkout users a ready-made Gemini configuration snippet during `setup_server.bat`.

#### `.gitignore` (`+1 / -0` lines)
- **Added:** `gemini_config_snippet.json`.
- **Why:** Machine-specific paths in generated config snippets must stay out of git commits (matching `claude_config_snippet.json` and `codex_config_snippet.toml`).

#### `setup_server.bat` (`+3 / -1` lines)
- **Edited:** Updated header comment and final console output to mention `gemini_config_snippet.json` and `%USERPROFILE%\.gemini\settings.json`.
- **Why:** Guides source-install users on configuring Gemini CLI alongside Claude Desktop and Codex.

#### `package/install.bat` (`+7 / -5` lines)
- **Added:** Writes `%LOCALAPPDATA%\CsiMcp\<name>\gemini_config_snippet.json` next to the installed server exe; mentions Gemini CLI in header, manual fallback instructions, and completion instructions.
- **Why:** Ensures packaged edition installers provide the same manual fallback and guidance for Gemini CLI as for Claude Desktop.

#### `package/uninstall.bat` (`+4 / -4` lines)
- **Edited:** Deletes `%SRV%\gemini_config_snippet.json` during uninstall and updates messages to mention Gemini CLI.
- **Why:** Leaves no orphan snippet files behind after uninstalling a packaged edition.

#### `package/INSTALL.txt` (`+10 / -8` lines)
- **Edited:** Updated quick-install guide to document Gemini CLI (`~/.gemini/settings.json`), split `<name>_read` / `<name>_edit` tools, and `/mcp` connection verification alongside Claude Desktop and Codex.
- **Why:** Keeps packaged user documentation synchronized with installer behavior.

#### `README.md` (`+41 / -12` lines)
- **Edited:** Updated title and Install section to include Gemini alongside Claude, ChatGPT, and Codex; added a dedicated **Gemini (Gemini CLI, Antigravity & Gemini API)** section documenting `--gemini`, automatic setup, manual JSON config, timeout rationale, `/mcp` verification, and removal.
- **Why:** Documents Gemini usage, schema compatibility, and setup instructions clearly in the main project documentation.

---

### 3.3 Domain & Schema Bug Fixes

#### `server/objects827.py` (`+24 / -9` lines)
- **Removed / Replaced (COM API calls in `assign_cable_loads`):**
  - Replaced `[True, p.target_force], [p.target_location]` with scalar `float(p.target_force), float(p.target_location)` in `CableObj.SetLoadTargetForce`.
  - Replaced `[p.deformation]` with scalar `float(p.deformation)` in `CableObj.SetLoadDeformation`.
  - Replaced hardcoded `"Global"` CSys with `csys = "Local" if code <= 3 else "Global"` in `CableObj.SetLoadDistributed`, and added `_refresh_view(sap)`.
  - *Why:* **Critical & High fixes.** `SAP2000v1.json` confirms `SetLoadTargetForce` (`P`, `Rd`) and `SetLoadDeformation` (`D`) are scalar `ref double` parameters (lists fail COM marshaling), and `local_1..local_3` distributed loads require `"Local"` CSys.
- **Added (`DeleteLoadsP` validation):** Bounded `strain_components` (`max_length=16`) and validated frame (`FRAME_STRAIN_DOF`) and area (`"1".."9"`) values in `_check`.
  - *Why:* **High fix.** Prevents unhandled `KeyError` / `ValueError` after `_start_edit` has already unlocked the model and deleted earlier load types.
- **Edited (`assign_coupled_springs` & `assign_area_overwrites` readback checks):** Added `len(v) != len(k)` and `len(rec[...]["values"]) != len(expected)` before `zip(...)` comparisons.
  - *Why:* **Medium fix.** Prevents truncated or empty arrays returned by CSI from silently passing readback verification.

#### `server/funcs826.py` (`+23 / -8` lines)
- **Added (`import math`) & Edited (`_cast`):** Rejected `bool` values and non-finite floats (`not math.isfinite(val)`) for `float` and `int` casts.
  - *Why:* **High fix.** Untyped `parameters: dict[str, Any]` bypassed Pydantic float checks, allowing `True`, `"nan"`, or `"inf"` to reach COM.
- **Removed / Replaced (`break` in `define_code_spectrum` optional-parameter loop):** Replaced `break` with `skipped_opt` tracking so all remaining required parameters are still validated and providing a later optional parameter after omitting an earlier positional optional raises a clear `CSIValidationError`.
  - *Why:* **High fix.** `break` previously skipped required parameters after an optional one and falsely reported valid later optional parameters as unknown.
- **Added (`SpecialFuncP._check`):** Validated `all(len(pt) == 2 for pt in self.points)` when `points` is provided.
  - *Why:* **High fix.** Prevents unhandled `IndexError` on `[x[1] for x in pts]` after `_start_edit` has unlocked the model.
- **Replaced (`bridge.try_name_list(sap, ["Func"])[0] or []` -> `bridge.name_list(sap, "Func")` in both actions):**
  - *Why:* **High fix.** Prevents a failed `Func.GetNameList` call from silently becoming `[]` and bypassing the `replace=False` overwrite guard.

#### `server/cuts823.py` (`+3 / -3` lines)
- **Replaced:** Three `bridge.try_name_list(sap, [...])[0] or []` calls (`SectCut` before edit, `SectCut` after delete, `GroupDef` check) with fail-closed `bridge.name_list(sap, ...)`.
  - *Why:* **High fix.** Prevents a failed `SectCut.GetNameList` from bypassing `replace=False` or falsely reporting `deleted: True` when post-delete verification failed.

#### `server/analysis813.py` (`+7 / -5` lines)
- **Edited (`delete_results`):** Changed `locked = bool(bridge.is_locked(sap))` to check `if locked is None: raise CSIApiError(...)`.
  - *Why:* **High fix.** Previously coerced unreadable lock state (`None`) to `False` (unlocked), bypassing the `allow_unlock: true` safeguard before `Analyze.DeleteResults`.
- **Edited (`set_solver_options`):** Moved the unknown `solver`/`process` code check above `if p.dry_run:`.
  - *Why:* **Medium fix.** Ensures `dry_run: true` catches the same validation failure as the real call.

#### `server/design824.py` (`+3 / -2` lines)
- **Edited (`design_operations`):**
  - Changed target-list readback comparison from `p.target_displacements or p.target_periods` to `p.target_displacements if p.operation == "target_displacements" else p.target_periods`.
  - Changed `GetDesignSection` mismatch check from `v not in (None, p.section)` to `v != p.section`.
  - *Why:* **Medium fix.** Prevents comparing against the wrong target list when extra fields are present, and stops completely failed `GetDesignSection` readbacks (`None`) from silently passing.

#### `server/cases822.py` (`+29 / -9` lines)
- **Added (`DHSolution._check_substep`, `FNASolution._check_bounds`):** Validated `min_substep <= max_substep` and `min_iterations <= max_iterations`.
- **Edited (`set_load_case_options` & `_apply`):**
  - Verified `modal_combination_parameters` was readable in `before` **before** `_start_edit` unlocks the model and runs earlier setters, passing `before` into `_apply`.
  - Removed production `assert di` (replaced with explicit `elif p.damping_interpolated is not None:`).
- **Edited (`_compare`):** Added `tolerance` comparison for `eigen_parameters`.
- **Why:** **Medium fixes.** Prevents invalid solver bounds, avoids unlocking/partial mutation before discovering `GetModalComb_1` is unavailable, removes an `-O`-strippable `assert`, and closes a readback verification gap.

#### `server/props821.py` (`+17 / -5` lines)
- **Edited (`AutoSelectP._check`):** Rejected `start_section="Median"` when `kind == "wall"`.
- **Edited (`set_area_section_design`):** Extended readback verification to check the 4 `cover_*` values (tolerance `1e-6`) and `notional_size.value` (when `type != "none"`).
- **Why:** **Medium fixes.** `"Median"` is only valid for frame auto-select lists, and cover/notional-size mismatches were previously ignored on readback.

#### `server/cracked.py` (`+4 / -5` lines) & `server/results88.py` (`+4 / -5` lines)
- **Removed / Replaced:** Removed standalone `BaseModel` / `ConfigDict(extra="forbid", strict=True)` from `CrackLoad` (`cracked.py`) and `GDPoint` (`results88.py`) and inherited both from `Params`.
- **Why:** **Medium fix.** `Params` enforces `allow_inf_nan=False` consistently across all action schemas; these two sub-models were the only ones missing it.

#### `server/detailing825.py` (`+3 / -3` lines)
- **Edited (`get_detailing_results`):** Deduplicated `p.names` with `list(dict.fromkeys(p.names))` for both `frames` and `slabs`.
- **Why:** **Medium fix.** Prevents duplicate COM queries and double-counted bars in `bar_summary`.

#### `server/model_read.py` (`+6 / -2` lines)
- **Edited (`get_object_assignments`, `export_model_snapshot`):** Replaced `json.dumps(..., indent=1, default=str)` with `pydantic_core.to_json(..., indent=1, fallback=str, inf_nan_mode="null").decode()`.
- **Why:** **Medium fix.** Guarantees exported `.json` files are strictly valid RFC 8259 JSON with no bare `NaN`/`Infinity` tokens.

#### `server/definitions.py` (`+5 / -2` lines)
- **Edited (`FrameSectionP._check`):** Separated missing keys (`want - got`) from extra unknown keys (`got - want`) in `general_properties`.
- **Why:** **Low fix.** Passing an extra unknown key previously produced the confusing error `"general needs general_properties ()"`.

---

## 4. Verification Evidence

| Check | Command / Scope | Result |
|---|---|---|
| Baseline offline + protocol suite | `server\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` | 194 passed, 1 skipped (25.06 s) |
| New audit & Gemini test suite | `server\.venv\Scripts\python.exe -m pytest tests/test_audit_gemini.py -q -p no:cacheprovider` | 13 passed (8.75 s) |
| Full patched suite | `server\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` | **207 passed, 1 skipped (30.39 s)** |
| COM API signature cross-check | AST check of all `api_call` / `_try` calls in `server/*.py` vs `docs/api/{ETABS,SAP2000,SAFE}v1.json` | **0 signature mismatches** (down from 3 in `objects827.py`) |
| Client snippet generation | `server\.venv\Scripts\python.exe tools\write_client_configs.py` | Exit 0; wrote Claude, Codex, and Gemini snippets |
| CLI surface check | `server\.venv\Scripts\python.exe server\server.py --help` | Exit 0; `--gemini` and updated client-config help verified |

---

## 5. Deliberately Untouched / Open Follow-Ups

- **Packaged executables (`dist\EtabsMcp.zip`, `dist\Sap2000Mcp.zip`, `dist\SafeMcp.zip`):** Not rebuilt in this audit; run `build_package.bat` to package these changes into distributable `.exe` archives.
- **Live CSI COM runs:** Not executed in this turn (offline fixtures and type-library JSON dumps were used).
- **Behavior-preserving structural refactors:** Deferred to keep bug fixes cleanly isolated from structural churn (38-module `actions.py` circular import cycle, duplicated helper functions `_close`/`_f`/`_r`/`_num`/`_same`, client-neutral wording in `catalog.py`, remaining `max_length` caps on ~19 list fields, and the 2 remaining `assert` statements in `definitions.py:375` and `links817.py:246`).
