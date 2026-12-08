# CSI MCP for Claude, ChatGPT, Codex and Gemini

A Model Context Protocol (MCP) server that lets Claude, ChatGPT, Codex and Gemini work with **CSI ETABS,
SAP2000 and SAFE** on this Windows PC through the CSI Open API (COM). It reads models and results, creates frames,
assigns loads, runs the analysis and summarises results, without a plug-in inside the programs.

It follows the same pattern as the `civil3d` and `revit` MCP servers: a catalogue of actions with `help`, live test
scripts that write to `tests\results\`, and one-exe installer packages. Since 0.7.0 there is **one server per
program**, each with one tool named after it: **`etabs(action, params)`, `sap2000(action, params)`,
`safe(action, params)`**. Each lists only what its program's API can do, in that program's terms, and fills
`software` by itself. The three are built from one code base, so a fix reaches all of them.

| Tested on (26 Nov 2026) | Version | Attach to open program | Full edit / analysis / results cycle |
|---|---|---|---|
| SAP2000 | 27.1.0 | OK | OK |
| ETABS | 23.2.0 | OK | OK |
| SAFE | 23.3.2 | OK | OK |

Windows 11, Python 3.15.1 64-bit, `mcp` 1.30.0, comtypes 1.5.0, pandas 3.1.1, reportlab 5.1.2. Version 0.35.0
(roadmap Phases 0-2 with V1 verification: 238 / 238 values match CSI's published results: foundation, full model read, results depth; report stages R1-R3; Phase 3 first batch:
area mesh, joint patterns, area loads; 0.7.0: one server per program; 0.8.0: definitions - materials, sections,
springs, patterns, cases, combinations, mass source; 0.9.0: objects - points, frames, areas, their assignments,
temperature loads, groups, selection, delete; 0.10.0: response-spectrum / time-history functions and cases - Phase 3
complete; 0.11.0: V2 - three CSI examples rebuilt through the actions alone match CSI's published values 30 / 30,
analysis options, frame point loads, line springs; 0.12.0: Phase 4 - database-table editing, geometry operations,
new models and models from a JSON / XLSX spec; 0.13.0: Phase 6 - design with the program's own engines
(configure, run, results as tables, charts and D/C diagrams; V4: CSI's ETABS design examples match) and Phase 5 first
batch - ETABS stories, diaphragms, piers / spandrels, ASCE 7-16 automatic seismic loads, links; Phase 5 completed in
0.19.0; 0.20.0 Word / RTF reports and tables to Excel; Phase 8: 0.21.0 frame rebar, 0.22.0 Section Designer and
non-prismatic sections, ETABS staged construction and ETABS design combinations; 0.22.1 audit fixes (cancellation,
path variables, frame size, help size); 0.22.2 description text and help fixes; 0.22.3 the
remaining audit items: busy watchdog, export overwrite scope, design-settings partial failure, compact results;
0.23.0 roadmap 8.5: layered shells, ETABS / SAFE deck sections, material stress-strain curves, SAP2000
time-dependent concrete; 0.24.0 roadmap 8.6, 8.7, 8.9, 8.10: buckling, direct-integration and FNA time-history,
steady-state, PSD and hyperstatic cases, staged time dependence; support displacements, area wind pressure
coefficients, SAP2000 strain / deformation / gravity loads; divide / join / trim / extend frames, divide / merge areas,
point coordinates in all three programs; grid systems and SAP2000 constraints; 0.25.0 roadmap 8.11:
lateral bracing, tension / compression limits, design procedure, panel zones, SAP2000 point local axes, area edge
constraints; selection by property / coordinate box / plane / invert; deletion of links, cables, tendons, solids;
0.25.1 third ChatGPT audit merged: stricter read-back checks in geometry, loads, cases and grids, packaging from a
file list, Windows stdout handle; 0.26.0 roadmap 8.14 / 8.15: API coverage per action (docs/API_COVERAGE.md),
read-only raw API action call_api_read, JSON-RPC batches accepted; 0.27.0 roadmap 8.8 / 8.12 / 8.13 / 8.16, tested live: 8.8 typed
results (links, velocities / accelerations, shell joint forces, assembled mass, generalized displacements, SAP2000 solids),
8.12 SAP2000 aluminum / cold-formed design, 8.13 solver options / delete results / analysis elements, 8.16 V3 first
batch and the V5 regression runner, follow-ups (ETABS grounded links refused with a reason, edge constraint copied by area divide / merge, cold-formed C section); 0.28.0 roadmap 8.19: absolute displacements, layered shell stresses, panel zone forces; 0.34.0 roadmap 8.21 - 8.27 (API gap Tier 1 and 2): section library and auto-select lists, ribbed / waffle slabs, load-case options, section cuts, design operations, detailing, code spectra and special functions, object completeness (see CHANGELOG) / deformations, section cuts in design convention, modal load participation, and get_design_forces (the forces each design check uses); V3 batch 2 (176 checks on 60 CSI example models). 0.29.0 roadmap 8.18: partial fixity (release springs), added mass, orthotropic materials, link local axes (all where the program has them); SAP2000 line springs, P-delta force, frame auto mesh, plane stress / strain and asolid sections, solid local axes / mesh / surface springs, pore pressure, rotate, solid surface pressure and temperature loads, plane / asolid stresses. 0.29.1: run_analysis reports the solver log's warnings (unstable / ill-conditioned models); solid temperature loads refused (SAP2000 27.1 cannot analyse them when set through the API). 0.30.0 roadmap 8.17 / 8.20: nonlinear link types (dampers, plastic Wen, multi-linear plastic, isolators), link weight / mass / P-delta / spring data, SAP2000 link loads; composite column design (ETABS / SAFE) and concrete shell design (design requests; SAP2000 runs it, ETABS 23.2 refuses it through the API); SAP2000 area curvature strains. 0.31.0: cracked slab analysis in ETABS and SAFE (cracking options, floor cracking, short / long-term cracked load cases, through the program tables); 0.32.0: fourth ChatGPT audit and a second Claude audit merged - opening a model while one is open needs discard_open_model, Save As onto another model needs overwrite, an edit not kept as given is a tool error; ETABS shear wall design code read from its preference tables and run_design refused with the way to run it in ETABS (no API call in 23.2 / 23.3.2); SAP2000 energy tables not read through the API; CSI's solved examples and their tests removed, tests/run_regression.bat runs the live tests; V3 batch 3 (403 SAP2000 published values: shells, planes, solids, mesh convergence, damper links) and V4 SAP2000 frame design examples (concrete As / Av/s / D/C in 15 codes, steel D/C).

## Install

**Packages (no Python needed):** `EtabsMcp.zip`, `Sap2000Mcp.zip`, `SafeMcp.zip` - install the ones you use. Quit
Claude Desktop (tray icon > Quit), unzip, double-click `install.bat`, start your client again. Each adds its own
server (`etabs`, `sap2000`, `safe`) to Claude Desktop, Codex, Gemini CLI and Antigravity (the ones found) and removes
the old combined `csi` entry of 0.6.0 and earlier. See `package/INSTALL.txt`.

**From source:**

1. Double-click `setup_server.bat` (needs 64-bit Python 3.10+). It creates `server\.venv`, installs the packages,
   pre-generates the comtypes wrappers for the CSI type libraries and writes `claude_config_snippet.json`,
   `codex_config_snippet.toml` and `gemini_config_snippet.json`. Log: `setup_result.txt`.
2. Add the entries you need (`etabs`, `sap2000`, `safe`, each `server.py --program <PROGRAM>`) to Claude: Settings >
   Developer > Edit Config, Codex (`~/.codex/config.toml`), or Gemini CLI (`~/.gemini/settings.json`), next to
   `civil3d` and `revit`, or let the server do it (backs up and merges each file, keeps your other servers, removes
   an old `csi` entry):

   ```
   server\.venv\Scripts\python server\server.py --program ETABS --configure-clients
   ```

3. Restart your MCP client completely. Open ETABS, SAP2000 or SAFE with a model and ask:
   *"Check the ETABS model status."*

## The tools

One server per program (`server/edition.py`): the packaged exe takes its program from its name
(`etabs-mcp-server.exe` ...), `server.py` from `--program` or `CSI_MCP_PROGRAM`. The tool is named after the
program: `etabs(action, params)`, `sap2000(...)`, `safe(...)`. With `CSI_MCP_SPLIT=1` there are two tools,
`etabs_read` and `etabs_edit`, so reading can be allowed without allowing changes. The read tool is not marked
read-only (exports and reports write files to the output folder) but it never changes the model.

### ChatGPT (Secure MCP Tunnel)

`--chatgpt` serves the same split tools with short descriptions over stdio. To connect ChatGPT, install OpenAI's
`tunnel-client` CLI and put it on PATH, set `CONTROL_PLANE_TUNNEL_ID` and `CONTROL_PLANE_API_KEY` in the launching
shell, then run one edition:

```
server\.venv\Scripts\python.exe server\server.py --program ETABS --run-chatgpt-tunnel
etabs-mcp-server.exe --run-chatgpt-tunnel          (packaged edition)
```

Create a tunnel associated with your ChatGPT workspace and use a key authorized to run it. In PowerShell, set its ID
and enter the key at the masked prompt before launching the edition. [OpenAI tunnel setup and client downloads](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

```powershell
$env:CONTROL_PLANE_TUNNEL_ID = Read-Host "Tunnel ID"
$env:CONTROL_PLANE_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host "Tunnel API key" -AsSecureString)).Password
.\etabs-mcp-server.exe --run-chatgpt-tunnel
```

Run this in the extracted package directory as the Windows user running CSI. Use the corresponding executable and a
separate tunnel ID for each edition running simultaneously. Leave the launcher running while using the connection.
In ChatGPT web, open **Plugins → + → Add custom MCP server**, choose **Tunnel**, select the tunnel, configure the
connection without additional server authentication, and create the plugin. Availability depends on workspace plan
and permissions. In a chat with the plugin enabled, call `etabs_read` with `{"action":"help"}` and then
`{"action":"get_model_status"}` to check the active model. SAP2000 and SAFE use their respective tool prefixes.
The edit tool operates on that same Windows session. Restrict access to people authorized to edit its active model
and files. A tunnel request has a 120-second deadline. If an edit times out, inspect CSI before repeating it.
[ChatGPT connection instructions](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) · [Tunnel limits](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

### Gemini (Gemini CLI and Antigravity)

`--gemini` serves the read / edit pair (`etabs_read` / `etabs_edit`, `sap2000_read` / `sap2000_edit`, `safe_read` /
`safe_edit`) over stdio with short descriptions and a plain input schema: `action` (text) and `params` (object),
without `anyOf` or `additionalProperties`, which Gemini function calling does not take in every client. Unknown
top-level arguments are still refused when a tool is called. `help` lists the actions and their parameters.

- **Automatic:** `install.bat` and `--configure-clients` add the server to the Gemini clients they find, with
  `"args": ["--gemini"]` and a call timeout of 1800 s (30 min, the server's own limit for analysis, design and
  reports; a value you have set is kept):
  - Gemini CLI: `%USERPROFILE%\.gemini\settings.json` (or `%GEMINI_CLI_HOME%\.gemini\settings.json`), when the file
    exists or `gemini` is on PATH - `"timeout": 1800000` (milliseconds; Gemini CLI's own default is 600 000);
  - Antigravity: `%USERPROFILE%\.gemini\config\mcp_config.json` (2.0: app, IDE and CLI share it), when that folder
    exists, and `%USERPROFILE%\.gemini\antigravity\mcp_config.json` (the IDE before 2.0), when that file exists -
    `"timeoutSeconds": 1800` (Antigravity's own default is 180 s per call).
- **By hand (from source):** merge `gemini_config_snippet.json` (written by `setup_server.bat`) into the settings
  file, or for a packaged exe in Gemini CLI:

```json
{
  "mcpServers": {
    "etabs": {
      "command": "C:\\Users\\<you>\\AppData\\Local\\CsiMcp\\etabs\\etabs-mcp-server.exe",
      "args": ["--gemini"],
      "timeout": 1800000
    }
  }
}
```

  For Antigravity, write `"timeoutSeconds": 1800` in place of `"timeout"`.
- **Check:** in Gemini CLI, `/mcp` lists `etabs` with `etabs_read` and `etabs_edit` (Antigravity: Settings >
  Customizations > Installed MCP Servers > Refresh); then ask *"Check the ETABS model status."*
- **Remove:** `uninstall.bat` or `--remove-clients` (other servers and settings are kept).
- Not yet run against a real Gemini client: the wire protocol, the schema and the settings files are covered by
  `tests/test_audit_gemini.py`.

Each edition lists only its program's actions, parameters and option values, worded for that program (for example
`set_area_mesh`, `define_joint_pattern` and `surface_pressure` only in SAP2000; `get_stories`, story drifts and labels
in ETABS / SAFE; piers and spandrels in ETABS). `software` is filled in; another program is refused with the name of
its tool; an option the program's API does not have is refused with the nearest alternative. Parameter lists:
[docs/ACTIONS.md](docs/ACTIONS.md) (one generated page per program), or `action='help'`.

The tool description names every action with one line and carries no parameters (about 14,000 - 18,000 characters
per edition; it is read in every conversation). `help` with `topic` (one action) or `topics` (up to 10) returns the
full summary and every parameter, including the fields of object parameters; `help` alone lists the actions with
their full summaries.

`server.py` without `--program` serves all three programs in one tool `csi` with `params.software` (development and
offline tests only; `CSI_MCP_PROGRAMS` limits it); it is not packaged.

| Read | Edit |
|---|---|
| `help`, `list_programs`, `get_model_status`, `list_definitions`, `list_available_tables`, `query_database_table`, `get_analysis_summary`, `get_results`, `get_analysis_log`; model reading: `get_grids`, `get_stories`, `get_groups`, `get_objects`, `get_object_assignments`, `get_definition_details`, `get_load_case_details`, `get_combo_details`, `get_mass_source`, `get_selected`; output (writes files only): `snapshot_model`, `export_model_snapshot`, `export_report` | `connect`, `disconnect`, `open_or_save_model`, `set_units`, `create_frame_element`, `assign_point_or_frame_load`, `run_analysis`; definitions: `define_material`, `define_frame_section`, `define_area_section`, `define_spring_property` (ETABS / SAFE), `define_load_pattern`, `define_load_case`, `define_combination`, `set_mass_source`, `define_function` (SAP2000 / ETABS); objects: `create_points`, `create_frames`, `create_areas`, `assign_point_properties`, `assign_frame_properties`, `assign_area_properties`, `assign_temperature_load`, `set_group`, `select_objects`, `delete_objects`; modelling: `set_area_mesh`, `define_joint_pattern` (SAP2000), `assign_area_load` |

`get_analysis_summary` gives `base_reactions` (governing max / min per component and case; modal rows excluded,
since mode shapes have arbitrary scale), `story_drifts` (ETABS: governing, per direction, per-story envelope, optional
`drift_limit` from the engineer), `modal_periods` (periods, dominant mode per direction, cumulative mass and the mode
reaching 90 %) and `joint_displacements` (peak per component with location, top 10 vertical).

`query_database_table` reads any table with case / combination selection, column filters (`'Story3'`,
`'Story3|Story4'`, `'~DCON'`, `'>=0.002'`), sorting and `max_rows`; it always returns the total and filtered row counts
and the min / max of every numeric column with where it occurs, so a large table never floods the conversation.

Model reading (0.4.0) returns the model as it is: `get_objects` (points with coordinates and supports, frames with
section, end points, length and vertical / horizontal / inclined, areas with property, corners, area and level; ETABS
/ SAFE label and story, `story` filter), `get_object_assignments` (restraints, springs, releases, end offsets,
insertion point, modifiers, local axes, diaphragm, pier / spandrel, groups and the loads on each object; defaults
left out), `get_definition_details` (materials with E, Poisson, weight; frame sections with dimensions; area sections
with thickness; springs; load patterns), cases with their loads, combinations with factors, grids, stories, groups,
mass source and the user's selection. ETABS and SAFE are read with the bulk API calls, SAP2000 object by object.
`export_model_snapshot` writes the whole model, assignments and loads included, to one JSON file.

Results (0.5.0): `get_results` reads typed results through the program's results API - joint displacements /
reactions, frame forces at stations, frame joint forces, shell forces / stresses, mode shapes, base reactions, modal
periods / mass ratios / participation factors, buckling factors, story / joint drifts and pier / spandrel forces
(ETABS), section cuts - for every object in one call (group 'All') or for named objects / a group, with the cases and
combinations asked for and `step_option` envelope / step-by-step / last step. It returns the governing max / min /
|max| per component with where and in which case, optionally an envelope per object, and writes long results to
CSV / XLSX / JSON. The output selection the user had in the program is put back. `get_analysis_log` reads the
solver's `.LOG` / `.OUT`: stability check (negative eigenvalues), warnings, cases solved, modes and periods.

`export_report` writes a PDF of the model and its results: cover (project fields), model (object counts, case status,
project information), **diagrams** (3-D overview, plan per story / level with grids, section names, columns and
supports, elevation per grid line, one load view per pattern with the values; `diagrams`, `diagram_patterns`,
`max_plans` choose them), **result diagrams** for one case / combination (deformed shape, support reactions, frame
force diagrams per elevation - by default each member's in-plane bending moment, M3 or M2 from its local axes - shell
contours per level, ETABS story drift and shear charts), definitions (materials, sections, load patterns and cases with type, combinations with
factors), any database tables asked for, and headline results (base reactions, story drifts in ETABS, modal periods
and mass, peak joint displacements). Program / version, model file and units are on every page. **A4 portrait by
default**; `page_size` (A3, A2, Letter, Legal) and `orientation` (landscape, auto) change it per request. Wide tables
are split into column groups that repeat the identifying columns; tables longer than `max_rows_per_table` are cut in
the PDF and written in full to a CSV next to it. Default location `Documents\CsiMcp\reports`.

## Output folder

`CSI_MCP_OUTPUT`, else `Documents\CsiMcp`: `reports\` (PDFs), `exports\` (full tables: `query_database_table` writes
one automatically when the rows are cut to `max_rows`, or always with `export: csv | json`), and `change_log.jsonl`.

A custom `output_path` may create a new file anywhere except system and application-data folders; it may replace an
existing file (`overwrite: true`) only in the output folder, the model's folder, Documents, Desktop or a folder listed
in `CSI_MCP_OUTPUT_DIRS` (`;`-separated, in the server's environment).

What the server writes by itself is kept in bounds; a file you asked for is never removed:

- `change_log.jsonl` is rotated at 10 MB to `change_log.1.jsonl` ... `change_log.5.jsonl`.
- Automatic table exports (written because an answer was cut to `max_rows`; named `<table>_auto_<time>.csv`) are
  removed after `CSI_MCP_KEEP_EXPORT_DAYS` days (default 30; `0` keeps all). Exports made with `export: csv | xlsx |
  json`, `export_tables_to_excel`, reports and anything at an `output_path` stay.
- `_csi_mcp_snapshots` keeps the newest `CSI_MCP_KEEP_SNAPSHOTS` copies of each model (default 20; `0` keeps all).
- The installer keeps the newest 5 `.bak-...` copies of each client settings file.

`CSI_MCP_BUSY_AFTER` (default 120 s) / `CSI_MCP_BUSY_AFTER_LONG` (default 1800 s, analysis, design, reports): once
the call the program is working on is older than this, new calls answer `Busy` at once - usually a dialog in the
program is waiting to be closed.

## Behaviour that protects the model

- **Dry run on every edit.** `dry_run: true` checks everything (names, sections, patterns, lock state, cases to run,
  files) and reports what the edit would do; nothing changes and nothing is logged. Checked live: object counts
  identical before and after.
- **Snapshots.** `snapshot: true` on create_frame_element, assign_point_or_frame_load and run_analysis, and the
  `snapshot_model` action, copy the model file as last saved to `_csi_mcp_snapshots\<model>_<date-time>.<ext>` next to
  the model. The program is not touched (no Save As), so changes not yet saved are not in the copy.
- **Change log.** Every edit that runs adds one line to `change_log.jsonl`: time, action, program, model file,
  parameters, ok / failed and the outcome.

- **Units on every call.** Actions that read or write lengths, forces or temperatures take `units` (default
  `kN_m_C`), set them, work, and put the user's display units back (checked live: ETABS left in N_mm_C stays
  N_mm_C). Actions without such values (patterns, combinations, groups, labels, angles ...) take no `units`. Only
  `set_units` changes units on purpose.
- **No silent unlocking.** A model with results is locked; changing it returns `confirmation_required` unless the call
  carries `allow_unlock: true`, which the tool description reserves for when the user has agreed (results are deleted).
- **Every return code is checked**, and load assignment reports success or failure per object. ETABS and SAFE return
  0 for a point / frame name that does not exist, so names are checked against the model first.
- **Display selection put back and verified.** Result tables need cases / combinations "selected for display"; the
  server changes the selection only when it differs, reads, restores it and reads it back. If the selection cannot be
  read first, the table is not read. A selection that was empty and cannot be emptied again (SAFE) comes back as a
  warning; any other restore failure is an error. Rows are also filtered in Python.
- **Strict parameters.** No type coercion (`"5"` is not 5), no NaN / infinity, each object name once per load call.
- **One action at a time across clients.** A Windows mutex stops two CSI MCP processes (e.g. Claude and Codex) driving
  CSI at the same time: the second gets "busy", nothing starts. Within one action the program instance is pinned; an
  edit never silently re-attaches to a different instance.
- **Analysis verified per case.** `run_analysis` needs at least one case set to run and fails unless every one of
  them reports Finished. A lock state that cannot be read blocks edits.
- **Launch path limited.** `connect` with `program_path` launches only `ETABS.exe` / `SAP2000.exe` / `SAFE.exe` under
  `%ProgramFiles%\Computers and Structures`, or the exact path set in `CSI_MCP_ETABS_EXE` / `CSI_MCP_SAP2000_EXE` /
  `CSI_MCP_SAFE_EXE`.
- **No design.** The server models, runs and reads. Sections, loads, combinations and limits come from the user.
- **One COM thread.** All CSI calls run in order on one STA thread that initialises COM once; async MCP requests wait
  for it, so there are no `CoInitialize` / wrong-thread errors. Long actions (analysis) send a progress heartbeat
  every 10 s when the client asks for progress. Logging goes to stderr; the protocol pipe is reserved at start-up, so
  even native writes from the CSI libraries cannot corrupt it. Incoming messages are size-limited (1 MB), validated,
  and tool calls are rate-limited (burst 32, 8 / s).

## Tests

| Script | What it does | Output |
|---|---|---|
| `tests\run_offline.bat` | pytest against a fake CSI model (no program needed) | `tests\results\offline.txt` |
| `tests\run_live_read.bat [ETABS] [SAP2000] [SAFE]` | every read action against the OPEN programs; checks units and display selection are unchanged | `tests\results\live_read.txt` |
| `tests\run_live_edit.bat [..] [--hidden]` | in NEW scratch instances (your models are not touched): template model, save, frame, point + frame loads (with a wrong name on purpose), units round trip, analysis, lock guard, summaries, filtered queries, close without saving | `tests\results\live_edit.txt` |
| `tests\run_protocol.bat` | starts `server.py` over stdio like Claude Desktop and checks tools, help, validation | `tests\results\protocol.txt` |
| `tests\run_exe_check.bat [exe]` | the same against the three packaged editions (tool name, program-only text, `software` filled in, another program refused) | `tests\results\exe_check.txt` |
| `tests\run_live_phase0.bat [..] [--hidden]` | 0.3.0 in NEW scratch instances: builds the reference models (saved to `tests\reference_models\`), dry runs change nothing and are not logged, snapshot + change log, analysis, stability check (< 1 m), automatic CSV export, reports A4 portrait and A3 landscape | `tests\results\live_phase0.txt`, PDFs in `tests\results\reports\` |
| `tests\run_live_phase1.bat [..] [--hidden]` | 0.4.0 in NEW scratch instances: builds the reference models and reads them back with every Phase 1 action, compared with the programs' own per-object answers (every point, frame end point, area corner, support, spring, load, section, combination factor), model JSON, report with diagrams | `tests\results\live_phase1.txt`, PDFs in `tests\results\reports\` |
| `tests\run_live_phase2.bat [..] [--hidden]` | 0.5.0 in NEW scratch instances: every result type on the reference models with hand checks (live-load base reaction = applied load, joint reactions add up, beam end shears differ by wL, periods = solver log), output selection unchanged, XLSX export, analysis log, reports with result diagrams | `tests\results\live_phase2.txt`, PDFs in `tests\results\reports\` |
| `tests\run_live_phase3.bat [..] [--hidden]` | 0.6.0 in NEW scratch instances: SAP2000 hydrostatic cantilever wall (joint pattern + surface pressure) checked against statics for meshes 4x8 / 8x16 / 16x32 and after a 2x2 divide (base fixity carried to the new joint); ETABS / SAFE uniform area load = base reaction; program refusals | `tests\results\live_phase3.txt` |
| `tests\run_live_phase3b.bat [..] [--hidden]` | 0.8.0 in NEW scratch instances: every definition made through the actions and read back (materials, frame / area sections, springs, patterns, cases, combinations, mass source); a 4 m cantilever of the new section: tip deflection = PL^3/3EI (4.000 mm), case x 2, combination 1.4 x, envelope; first period = 2 pi sqrt(m/k) (0.1269 s) with mass only from a load pattern; program refusals | `tests\results\live_phase3b.txt` |
| `tests\run_live_phase3c.bat [..] [--hidden]` | 0.9.0 in NEW scratch instances: objects and assignments made through the actions against hand values - releases (PL/4, PL^3/48EI), fixed bar under +30 deg (-E A alpha dT) and gradients (E I alpha g), point spring (P / (12EI/L^3 + k)), slab on subgrade (q / ks), API-built ETABS wall (stable, base shear); groups, selection, delete; read back of all assignments | `tests\results\live_phase3c.txt` |
| `tests\run_live_phase3d.bat [..] [--hidden]` | 0.10.0 in NEW scratch instances: single-mass cantilever, flat spectrum 0.5 g (base shear m Sa, displacement Sa / w^2) and step load in a linear modal history (peak 2F/k undamped in SAP2000, (1 + e^(-pi z / sqrt(1-z^2))) F/k at 5 % in ETABS); ETABS functions and case options through database tables; SAFE refusals | `tests\results\live_phase3d.txt` |
| `tests\run_live_phase4.bat [..] [--hidden]` | 0.12.0 in NEW scratch instances: new_model, spec build (portal / slab) and a refused spec, Load Pattern table edit (LL = 60 + 0.5 DEAD; SAP2000 stale table refused), units of table values, SAP2000 divide / replicate / mirror / radial / merge / extrude, ETABS / SAFE move and copy | `tests\results\live_phase4.txt` |
| `tests\run_live_phase56.bat [..] [--hidden]` | 0.13.0 in NEW scratch instances: SAP2000 links (U = F / k, two-joint and one-joint), ETABS stories / diaphragm / pier read back, ASCE 7-16 auto seismic (Cs = 0.08 by hand, base shear = Cs W), steel beam design with the designer's code AISC 360-16 and combination (preference round trip, LTB overwrite: ratio = Mu / phi Mp = 0.2326), design report; SAFE settings and refusals | `tests\results\live_phase56.txt`, PDFs in `tests\results\phase56_output\` |
| `tests\run_live_phase5b.bat [..] [--hidden]` | 0.14.0: SAP2000 gap / hook / multi-linear links in a nonlinear static case (U by hand, exact), user-coefficient seismic V = C W in SAP2000 and ETABS (8.25 kN) | `tests\results\live_phase5b.txt` |
| `tests\run_live_wind.bat [SAP2000] [ETABS] [--hidden]` | 0.16.0: ASCE 7-16 auto wind on diaphragms and user wind loads in SAP2000 and ETABS (3 x 2 bays, 2 storeys, a diaphragm per floor): story forces against a hand calculation (each program's own distribution), user-load base shear | `tests\results\live_wind.txt`, models in `tests\results\wind_output\` |
| `tests\run_live_autoload.bat [SAP2000] [ETABS] [--describe] [--hidden]` | 0.17.0: automatic loads by any code - describe_auto_load_code (code lists, parameters) and set_auto_load with Eurocode 1 wind and Eurocode 8 seismic on the live_wind building; story forces / base shear against hand calculations | `tests\results\live_autoload.txt` |
| `tests\run_live_slabs.bat [SAFE] [ETABS] [--hidden]` | 0.18.0: tendon property, PT load patterns, parabolic tendon and design strip on a simply supported slab (SAFE: strip axial = -P, moment = P e about mid-depth after analysis), ETABS towers | `tests\results\live_slabs.txt` |
| `tests\run_live_sap5.bat [--hidden]` | 0.19.0: SAP2000 cable (catenary H), solids (P h / E A), tendon in a beam (P e) | `tests\results\live_sap5.txt` |
| `tests\run_live_sap5c.bat [--hidden]` | 0.19.0: SAP2000 staged construction (w L^2/16), ASCE 41-17 hinge + pushover (Z Fye), H20-44 moving load (influence line) | `tests\results\live_sap5c.txt` |
| `tests\run_live_word.bat [--hidden]` | 0.20.0: export_report as docx / rtf / pdf and export_tables_to_excel on an analysed SAP2000 frame, opened by Word and Excel through COM | `tests\results\live_word.txt` |
| `tests\run_live_rebar.bat [SAP2000] [ETABS] [SAFE] [--hidden]` | 0.21.0: set_frame_rebar (rectangular tied / circular spiral columns, beams) read back in all three; SAP2000 and (0.22.0) ETABS ACI 318-19 column check under axial load = Pu / phi Pn,max | `tests\results\live_rebar.txt` |
| `tests\run_live_sections.bat [SAP2000] [ETABS] [SAFE] [--hidden]` | 0.22.0: non-prismatic tapered cantilever deflection (SAP2000, ETABS) = hand integral; Section Designer tee / I / polygon properties by hand and an SD column check (SAP2000; ETABS through its tables); ETABS staged construction M = w L^2 / 16 | `tests\results\live_sections.txt` |
| `tests\run_live_props85.bat [SAP2000] [ETABS] [SAFE]` | 0.23.0: layered-shell cantilever strip (uniform and two-material layers) tip deflection = PL^3 / 3EI of the transformed section in all three; filled deck self weight = hand (ETABS, SAFE); simple concrete / steel stress-strain curves = the parabola / hardening formulas; user curve and SAP2000 CEB-FIP 90 time dependence read back. |
| `tests\run_live_86.bat [SAP2000] [ETABS] [SAFE]` | 0.24.0: support settlement end moment = 6EId / (L^2 (1 + phi)); SAP2000 axial strain / deformation / gravity = EAe, EAd/L, wL^2/12; two-span hyperstatic moment = 1.5 M0; a loaded beam divided by the server (ETABS / SAFE) keeps wL^2/12 and wL^2/24; equal-constraint cantilever tips; join / trim / extend / divide / merge / align geometry; grid systems read back; step-load time history (linear, nonlinear direct, FNA) max = 2F/k; steady state F/k/(1 - r^2); buckling = pi^2 EI / L^2. |
| `tests\run_live_811.bat [SAP2000] [ETABS] [SAFE]` | 0.25.0: tension-only braces - linear AN / BN = +-62.5 kN, nonlinear with compression limit 0 AN = 125, BN = 0, CN = -75 (SAP2000, ETABS); SAP2000 rotated point axes: reaction F1 = 0, F2 = 10 kN; bracing / limits / design procedure / panel zones / edge constraints / link delete read back; selection by section, material, box, plane, invert. |
| `tests\run_live_815.bat [SAP2000] [ETABS] [SAFE]` | 0.26.0: call_api_read against values set by the test - FrameObj.GetSection = W1, Count = 3, GetNameList cut at max_items with total 3, material list, nested LoadCases.StaticLinear.GetLoads, SetSection / CSV-file methods refused, a point x read in m (6) and mm (6000) | `tests\results\live_815.txt` |
| `tests\run_live_88.bat [SAP2000] [ETABS] [SAFE]` | 0.27.0: link force = kL u and deformation u, generalized displacement u, assembled tip mass 100 t, step-load v_max = (F/k) w and a_max = F/m (relative = absolute), shell joint forces add up to qA, SAP2000 solid S33 = -P/A | `tests\results\live_88.txt` |
| `tests\run_live_812.bat` | 0.27.0: SAP2000 aluminum (AA 2020) and cold-formed (AISI-16, C section) tension member D/C against the code's yielding / rupture formulas | `tests\results\live_812.txt` |
| `tests\run_live_813.bat [SAP2000] [ETABS] [SAFE]` | 0.27.0: solver options read back and put back, analysis-model elements of a meshed plate, delete one case's / all results | `tests\results\live_813.txt` |
| `tests\run_live_817.bat [SAP2000] [ETABS]` | 0.30.0: multi-linear plastic link U1 = 0.055, plastic Wen 0.0600, effective stiffness 0.03 (nonlinear / linear static); link weight 2 = reactions, mass 0.4 = assembled mass; SAP2000 link deformation load k d = 10; read-backs of every link type; triple pendulum refused | `tests\results\live_817.txt` |
| `tests\run_live_818.bat [SAP2000] [ETABS] [SAFE]` | 0.29.0: partial fixity tip U3 = PL^3/3EI + PL^2/k (S, E); added mass (S 8 t, F 2 t vertical); line spring settlement P/(kL); P-delta string sag PL/(4T); orthotropic plane stress S11 = P/(Ht), U1 with E1, lateral U3 = -u12 S11 H / E2; asolid U3 = -ph/E, U1 = nu p a / E; solid on surface springs p/k + ph/E; read-backs (link axes, special loads, orthotropic E / F) | `tests\results\live_818.txt` |
| `tests\run_live_819.bat [SAP2000] [ETABS] [SAFE]` | 0.28.0: layered strip under a pure moment - layer S11 = M z / I at the outer integration point (all three); modal load participation 100 % (S, E); beam design forces M3 = w L^2 / 8, V2 = w L / 2 (S, E); panel zone results read | `tests\results\live_819.txt` |
| `tests\run_live_followups.bat [SAP2000] [ETABS] [SAFE]` | 0.27.0: ETABS grounded link refused, edge constraint kept by divide_areas, steel D/C lower with a mid-span lateral brace, uniform-to-frame table probe | `tests\results\live_followups.txt` |
| `tests\run_regression.bat` | 20 selected live suites in turn (new CSI instance per suite), one summary (about 1 h) | `tests\results\regression_summary.txt` |
| `tools\run_api_matrix.bat` | API capability matrix from the installed type libraries + run-time probe of every SapModel object (`docs\API_MATRIX.md`, `docs\api\`), then the coverage below | `tests\results\api_matrix.txt` |
| `python tools\gen_coverage.py` | 8.14: which CSI methods each action uses (static analysis of the server source; no CSI program needed) - `docs\API_COVERAGE.md`, `docs\api\coverage.csv`, column "used by MCP" in `docs\API_MATRIX.md` | console |

## CSI API facts found while testing (ETABS 23.2, SAP2000 27.1, SAFE 23.3)

- `AreaStrainShellLayered`: SAP2000 returns the layer stresses, ETABS / SAFE return code 1 (layer strains not offered).
- `DesignResults.DesignForces`: ETABS names the design combination rows '<combination> - <n>' ('C1 - 1'); SAP2000 uses the name.
- ETABS Example 03 (CSI verification): ETABS 23.2 computes the UBC97 wind case as 2.085 / 6.048 / 9.757 kip against the published 3.30 / 9.49 / 15.21.

- ETABS 23.2 refuses one-joint (grounded) links through the API: `LinkObj.AddByPoint` and `AddByCoord` both return 1.
- SAP2000 `AssembledJointMass` can return arrays padded by one empty entry; `Analyze.SetSolverOption_3` holds negative
  codes in new models (-102399, -20); analysis-element object types are 1 point, 3 area; `DeleteResults` does not
  unlock the model; cold-formed design does not design tubes; code strings are 'AA 2020' and 'AISI-16'.

- SAFE registers as **`CSI.SAFE.API.ETABSObject`**; `CSI.SAFE.API.SAFEObject` is not a registered class.
- ETABS and SAFE return `(Untitled)` from `GetModelFilename` for an unsaved model, and ETABS reports its working copy
  `model.$et` while a model is open; the server maps both (to "unsaved" and `model.edb`).
- `PointObj.SetLoadForce` returns 0 in ETABS and SAFE for a name that does not exist (SAP2000 returns 1).
- An empty display selection is reported as return code 1 with count 0 (SAFE); the server treats it as "nothing
  selected". SAFE has an internal load case `~LLRF` that can be selected but is never reported back.
- `GroupName="All"` fails for SAFE's `Base Reactions`; `""` works (the server tries both).
- Changing the display units or the table display selection, even when the server puts them back, marks the model
  as changed, so the program asks to save on exit although the model itself is the same. Reads in the program's own
  display units with the cases already selected change nothing.
- `AreaObj.AddByCoord` in SAFE 23.3 accepts areas only at the base level of a grid-only model (code 1 at the
  story level). `File.NewGridOnly` / `NewSteelDeck` exist in ETABS and SAFE only, `New2DFrame` / `New3DFrame` in
  SAP2000 only; area properties are `SetShell_1` in SAP2000 and `SetSlab` / `SetWall` in ETABS and SAFE.
- `ApplicationExit` in SAFE can return "remote procedure call failed" because SAFE exits before answering;
  `disconnect` treats that as closed when the program no longer responds.
- A concrete wall added through the API to ETABS' NewSteelDeck template made it unstable (hundreds of metres at the
  wall mesh nodes and deck-overhang corners, on an edge or interior grid line); walls are a Phase 3 item.
- 0.29.0: SAP2000 orthotropic Poisson convention is eps22 = -u12 s11 / E2 (the lateral strain uses E2). SAP2000 27.1
  `FrameObj.GetPDeltaForce` returns the forces with an empty direction array, None as csys and return code 1; `PropArea.GetAsolid`
  answers arc 0.25 whatever was set (0 and 30 tried), so the arc cannot be confirmed through the API.
  `SolidObj.SetLoadTemperature` returns 0 and stores the load, but SAP2000 27.1 then stops every analysis on "Error in
  creating Analysis Model - Solid Load Assigns" (the API still reports success), so it is refused.
- 0.30.0: PropLink.GetTypeOAPI codes: linear 1, damper 2, gap 3, hook 4, plastic Wen 5, rubber isolator 6, friction
  isolator 7, multi-linear elastic 8, multi-linear plastic 9, T/C friction isolator 10, linear exponential damper 12,
  bilinear damper 13, friction spring damper 14. SAP2000 27.1 SetTriplePendulumIsolator returns 1 for every input.
  DesignCompositeColumn.GetSummaryResults (ETABS 23.2) returns no frame names and zero / halved ratios - the
  'Composite Column Summary - <code>' table is right. DesignConcreteShell.DesignRequest lists: count n with n + 1
  items, the first None. ETABS 23.2 DesignConcreteShell.StartDesign returns 1 (SAP2000 runs it). SAP2000 AreaObj
  strain components 4-6 = curvatures 11, 22, 12; 7-8 (transverse shear) have no effect. ETABS 23.2
  PropLink.GetLinear answers 0 for a U3 stiffness that SetLinear stored (the link table has it; read from there).
  `SolidObj.SetSpring` SpringLocalOneType 1 is parallel to a local axis; 2 is normal to the face. ETABS 23.2 reads a
  frame's added mass back but leaves it out of the assembled joint masses (area added mass is included). SAFE
  assembles vertical mass only.
- 0.31.0: no API member for cracked analysis; ETABS 23.2 and SAFE 23.3 hold it in 'Analysis Options - Cracking Analysis Options', 'Area / Frame Assignments - Floor Cracking' and the CrackedOpt / LongTermOpt / CreepCoeff / ShrnkStrain fields of 'Load Case Definitions - Nonlinear Static'. ETABS considers no floor for cracking by default (a cracked case equals the linear one); SAFE considers all and keeps no imported 'No'. SAP2000 joint results are in joint local axes (Example 2-007 joint 9). SAP2000 27.1 refuses concrete shell design (StartDesign 1) with its window hidden.
- A model that is not stable (e.g. an unsupported beam) can leave result tables unreadable after the first read in
  SAFE: check the analysis log before trusting results.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Could not attach ... Operation unavailable` | The program is not running, or runs at another privilege level than Claude. Start both normally (not "Run as administrator"). |
| `CreateObject('ETABSv1.Helper') ... Invalid class string` | The API is not registered: run `RegisterETABS.exe` / `RegisterSAP2000.exe` / `RegisterSAFE.exe` as administrator from the program folder. `setup_result.txt` lists which type libraries were found. |
| The wrong version answers | The most recently registered version answers COM; re-run the Register tool of the one you want, or `connect` with `launch` and `program_path`. |
| Errors after upgrading a CSI program | Delete everything except `__init__.py` in `server\.venv\Lib\site-packages\comtypes\gen` and run `setup_server.bat` again. |
| A call hangs | A dialog is open in the program; close it. |
| Claude does not show the tool | Check `%APPDATA%\Claude\logs\mcp-server-etabs.log` (or `-sap2000`, `-safe`); the entry must point at the installed exe, or at `server\.venv\Scripts\python.exe` with `server\server.py --program <PROGRAM>`. |

## Layout

```
server/        server.py (MCP, CLI --program / --configure-clients), edition.py (which program this server is),
               actions.py (each action: parameters + implementation), catalog.py (wording per program, help),
               programs/ (sap2000.py, etabs.py, safe.py: program-only API code, capabilities, usage notes), csi_bridge.py (COM thread, connection, units, lock, tables),
               table_tools.py (filters, summaries; no COM), safety.py (output folder, export, change log, snapshots),
               model_read.py (Phase 1 model reading), definitions.py + objects.py + modelling.py + db_edit.py (Phase 3), results.py (Phase 2 results, analysis log), report.py (export_report PDF), diagrams.py (report
               drawings), client_config.py, requirements.txt
tests/         offline tests + fake CSI model, reference_models.py, live_read / live_edit / live_phase0 / live_phase1 / live_phase2 / live_phase3 / live_phase3b / live_phase3c / live_phase3d /
               protocol_check / diag, run_*.bat
tools/         write_client_configs.py, gen_typelibs.py, gen_docs.py (docs/ACTIONS*.md), package_editions.py,
               gen_api_matrix.py, gen_coverage.py (8.14)
docs/          ACTIONS.md + ACTIONS-ETABS / -SAP2000 / -SAFE.md, API_MATRIX.md, API_COVERAGE.md, api/ (per-library JSON,
               methods.csv, runtime_probe.json, coverage.csv)
package/       install.bat, uninstall.bat, INSTALL.txt (build_package.bat makes dist\EtabsMcp.zip, Sap2000Mcp.zip,
               SafeMcp.zip from one server build)
```

`publish_to_github.bat` pushes to `github.com/medmonie/csi-mcp` (create the empty repository first; commit message in
`tools\commit_message.txt`).

## Licence

Copyright (c) 2026 Mohamed Ahmed Hamed.

This project is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE.md):

- You may read, modify and use it for non-commercial purposes (personal projects, study, research, hobby work, and
  use by charities, schools and public bodies).
- Commercial use, including use on paid projects and selling, needs written permission from the copyright holder.
  Contact the author via GitHub to ask for a commercial licence.

Contributions are welcome through pull requests. By submitting one, you agree that it may be distributed under this
licence.

ETABS, SAP2000 and SAFE are products of Computers and Structures, Inc.; this project is not affiliated with CSI. CSI's
verification models and PDFs are not part of this repository. The verification on CSI's solved examples (V1-V6) was
removed on 30 Nov 2026; earlier releases' notes keep its results.
