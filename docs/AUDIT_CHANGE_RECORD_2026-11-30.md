# CSI MCP re-audit and explained change record

**30 November 2026 · v0.31.0 plus unreleased working-tree changes · Git HEAD `b20b514`**

## Executive summary

**Suitable for supervised testing on one Windows engineer’s session. Unattended edits still have an unresolved recovery risk.** The principal defects found in this pass were edit receipts reporting success after CSI returned different values, a raw COM route around the new table-read protection, and a scratch cleanup tool that could force-close a different CSI process. The patch changes the source and tests. Existing distribution ZIPs predate this audit.

The input was a dirty working tree. The shear-wall design changes, SAP2000 energy-table guard, removed verification examples/tests, and initial versions of the new cleanup and regression utilities were already present. They belong to the incoming update. This record describes the changes made during the re-audit. The [previous v0.24 audit](MCP_AUDIT.md) is historical. In particular, this revision has implemented March-protocol batching.

## Confirmed findings and applied fixes

Severity reflects the consequence if the code path is taken. No production model damage was observed. No new Critical defect was confirmed in the paths examined.

| Severity | Location | Defect, consequence and correction |
|---|---|---|
| High | `tools/cleanup_test_scratch.py`, process discovery and `main` | The script force-killed cmd/Python processes based on words in the command line. For native CSI it compared a historical PID and executable name. Windows can reuse that PID for the engineer’s current model. Removed automatic process termination from this legacy cleanup path. A possible live runner, matching CSI process, or failed inventory blocks destructive cleanup. Dry-run lists candidates. The script checks resolved target containment and reparse points, reports deletion failures with a failing exit status, and counts only successful deletions as freed space. The ownership test uses a simulated process inventory. |
| High | `server/actions.py:Action.execute`, `server/server.py:dispatch`, `server/model_spec.py:build_model_from_spec` | Multiple handlers return a receipt containing a nonempty `not_kept_as_given`. The dispatcher logged an edit as successful, and a model-spec step could continue. Added a shared check for registered edit actions at both entry points. A mismatch preserves its receipt and raises `ActionFailed`, yielding MCP `isError: true`. A client receiving this error must inspect the model because the setter already ran. This check covers reported mismatches; it cannot detect a property the handler never reads back. |
| High | `server/raw_api.py:_readable`, `call_api_read` | Raw method selection allowed direct database display and edit-table getters. These bypassed the typed table handler's checks, including the incoming SAP2000 energy-table guard. Raw discovery and dispatch now exclude these getter families. The error directs callers to the typed table actions. Regular Get/Count methods remain available. The live test exercised the refusal without invoking the native energy-table call. |
| High | `server/links817.py:define_nonlinear_link_property` and `set_link_property_options` | A failed property inventory became an empty list. A setter could proceed past an existence guard, or the user could receive a false “not defined” diagnosis. Both handlers now require a successful inventory. Creation checks collisions case-insensitively before allowing replacement. |
| High | `server/stdio_transport.py:_Batch`, `deliver`, `flush` | The 8 MiB response limit applied to each member of a 64-member batch. Replies were decoded, retained, then serialized together, allowing a much larger combined response. Keep encoded replies, allocate each member a share of the response budget, return a correlated delivery error when a member exceeds its share, and check the final frame size. In the extreme case where even error envelopes and their IDs exceed the cap, the server emits a single delivery error. Budgeting per member can reject a large reply even if other replies are small. |
| Medium | `server/stdio_transport.py:serve`; `tests/test_protocol_audit.py` | Batches were accepted after negotiating a revision that had removed them. Record the version the SDK actually returned. Keep batch handling for 2025-03-26 and reject arrays after negotiating other supported revisions. Added a wire assertion for 2025-11-25 alongside the existing March test. An invalid initialize notification inside a batch no longer receives a request error just for its method name. [March specification](https://modelcontextprotocol.io/specification/2025-03-26/basic) · [June removal of batching](https://modelcontextprotocol.io/specification/2025-06-18/changelog) |
| Medium | `server/cracked.py:define_cracked_load_case` | The replacement guard used exact spelling, pattern inventory failure looked like an empty model, and the readback omitted a comparison of the initial case. Require the existing case spelling on a case-insensitive collision, require a valid inventory, and compare the returned initial case. The regression injects a different initial case and verifies the public tool-error receipt. |
| Medium | `tests/run_regression.py:last_result/main` | A missing suite was skipped, the subprocess exit code was ignored, and an old or earlier success marker could pass the run. Require the configured batch file, zero exit code, a newly written log and an exact final `RESULT=OK`. Stop dispatching suites after timeout because a native child may remain alive. Create the results directory for direct invocation. The simulated tests cover missing, stale and failed runs. |
| Low | `server/raw_api.py:_interface/_plain` | Empty path segments were silently discarded, and truncating a tuple copied every element before slicing it. Validate every segment with a full match and slice before converting output elements. Native allocation still happens before truncation. |

## Protocol, structure and operational limits

- **Handshake and JSON-RPC.** Source-process tests exercise requests before readiness, initialize/initialized ordering, integer and string IDs, unknown methods/tools, notification silence, the split edit boundary and shutdown. The server reserves the original protocol pipe and redirects diagnostics, including Windows native stdout. No application HTTP or SSE listener is required by this stdio implementation. The ChatGPT launcher delegates the remote connection to OpenAI’s tunnel client. [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) · [Official tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
- **Control flow, concurrency and retries.** Edits use a COM worker and participating-process mutex. A native call already in progress can outlive client cancellation. A multi-step edit has no durable operation journal or atomic rollback. For unattended deployment, bind requests to an expected model revision and persist enough step information to reconcile before retrying. This remains a High operational limitation.
- **Memory and I/O.** Batch limits constrain delivered messages. A native getter can still materialize a complete array, and Python serializes a single result before enforcing the output cap. For very large models, prefer vendor-side filtering or pagination where supported. The raw read facade still depends on vendor method naming and registered type libraries.
- **Test orchestration.** Log freshness is checked by modification time. The runner does not isolate two simultaneous launches using the same results directory. A dedicated run directory per invocation would give stronger attribution. Several older live scripts manage their own fixed output directories. The full live runner was not executed in this audit.
- **Scope of verification.** Current discovery lists 112 ETABS, 124 SAP2000 and 95 SAFE actions, plus help. A passing fixture or a successful live check of one action does not verify every load combination, design code, vendor build or assignment. The removed verification examples were not restored or rerun.

## Redundancies and cleanup opportunities

The shared edit-outcome check replaces duplicated policy decisions at the MCP and model-spec call sites. Native readback comparisons must stay specific to each method’s return layout. The raw read facade still duplicates parts of the typed capability inventory; generating its exclusions and documentation from one capability policy would reduce future drift. The audit did not reorganize the action registry or the vendor modules.

## Changes outside the runtime

- `tests/test_audit_031.py` adds regressions for unreadable link inventory, cracked-case readback disagreement, raw table routing, regression log attribution and uncertain cleanup-process identity. `tests/test_protocol_audit.py` extends the revision-specific wire test.
- `README.md`, `tests/run_regression.bat` and the Python runner now describe the selected suite list accurately. `tests/run_cleanup_tests.bat` and `tests/run_cleanup_tests_check.bat` describe the changed process handling.
- `docs/ACTIONS-ETABS.md`, `docs/ACTIONS-SAP2000.md` and `docs/ACTIONS-SAFE.md` were regenerated for the revised raw tool description. `CHANGELOG.md` records this unreleased patch. This document is the new change record.

## Verification evidence

| Check | Result |
|---|---|
| Incoming source suite | 155 passed, one skipped. Local log `tests/results/audit031-baseline.txt`. |
| Patched source suite | 160 passed, one skipped. The optional PDF parsing test requires `pypdf`, absent from this checkout’s environment. Includes subprocess tests for all three editions in single-tool and split-tool modes. Local log `tests/results/audit031-final.txt`. |
| Live CSI applications | Fresh blank models in ETABS, SAP2000 and SAFE returned the expected units. ETABS and SAFE created and read back a short-term cracked case. SAP2000 rejected a direct raw table read before invoking the native getter. All three test application instances closed. Local log `tests/results/audit031-live.txt`. |
| Distribution and hosted client | Source audit only. Existing executables were not rebuilt or certified. The source tests exercised the ChatGPT stdio mode. Authenticated hosted workspace access was not tested in this pass. |
