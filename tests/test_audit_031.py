"""Regressions from the November 30 review of the unreleased 0.31 working tree."""
import subprocess
import sys
from types import SimpleNamespace

from test_offline import ROOT, call, fresh
import run_regression


def test_crack_readback_failure_is_tool_error(monkeypatch):
    import cracked
    sap = fresh("ETABS")
    pat = sap.LoadPatterns.names[0]
    monkeypatch.setattr(cracked, "read_cracked_case", lambda *_: {
        "found": True, "term": "short_term", "loads": [{"pattern": pat, "factor": 1.0}], "initial_case": "other"})
    r = call("define_cracked_load_case", {"software": "ETABS", "name": "Mismatch", "loads": [
        {"pattern": pat, "factor": 1.0}], "term": "short_term"})
    assert r["_error"] and r["not_kept_as_given"]["initial_case"]["read_back"] == "other"
    assert r["applied"] is True and r["error_type"] == "NotKeptAsGiven"      # the edit ran: say so


def test_raw_table_reads_use_typed_actions():
    fresh("SAP2000")
    for method in ("GetTableForDisplayArray", "GetTableForEditingArray"):
        result = call("call_api_read", {"software": "SAP2000", "path": "DatabaseTables", "method": method})
        assert result["_error"] and "query_database_table" in result["message"]


def test_link_edit_refuses_unreadable_inventory(monkeypatch):
    sap = fresh("SAP2000")
    monkeypatch.setattr(sap.PropLink, "GetNameList", lambda *_: [0, (), 8])
    r = call("define_nonlinear_link_property", {"software": "SAP2000", "name": "D", "type": "damper",
             "stiffness": {"U1": 500.0}, "nonlinear": {"U1": {"k": 1000.0, "c": 50.0, "c_exp": 0.5}}})
    assert r["_error"] and "GetNameList" in r["message"]


def test_regression_requires_fresh_exact_success(tmp_path, monkeypatch):
    monkeypatch.setattr(run_regression, "TESTS", tmp_path)
    monkeypatch.setattr(run_regression, "RESULTS", tmp_path)
    monkeypatch.setattr(run_regression, "LIVE", ["example"])
    bat = tmp_path / "run_example.bat"
    log = tmp_path / "example.txt"
    log.write_text("RESULT=OK\n")
    assert run_regression.main() == 1
    bat.touch()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    assert run_regression.main() == 1
    def failed(*args, **kwargs):
        log.write_text("RESULT=OK\nRESULT=FAILED\n")
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(subprocess, "run", failed)
    assert run_regression.main() == 1


def test_cleanup_keeps_files_if_process_identity_uncertain(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import cleanup_test_scratch as cleanup
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(cleanup, "V6", tmp_path)
    (tmp_path / "pid_ETABS.txt").write_text("1234")
    def inventory(argv, **kwargs):
        assert argv[0] in ("powershell", "tasklist")
        return SimpleNamespace(stdout="[]" if argv[0] == "powershell" else '"ETABS.exe","1234"')
    monkeypatch.setattr(cleanup.subprocess, "run", inventory)
    assert not cleanup.processes_clear()
    assert (tmp_path / "pid_ETABS.txt").exists()


# --------------------------------------------------------------------------- Claude re-audit, 30 Nov

def test_save_as_does_not_replace_another_model(tmp_path):
    sap = fresh("ETABS")
    mine, other = tmp_path / "mine.edb", tmp_path / "other.edb"
    mine.write_bytes(b"m")
    other.write_bytes(b"o")
    sap.filename = str(mine)
    r = call("open_or_save_model", {"software": "ETABS", "action": "save", "file_path": str(other)})
    assert r["_error"] and "not the open model" in r["message"] and sap.filename == str(mine)
    d = call("open_or_save_model", {"software": "ETABS", "action": "save", "file_path": str(other), "dry_run": True})
    assert "overwrite: true" in d["would"]["needs"]
    # in place (with or without the path) and to a new file need nothing; another model needs overwrite: true
    assert call("open_or_save_model", {"software": "ETABS", "action": "save"})["saved"] == str(mine)
    assert call("open_or_save_model", {"software": "ETABS", "action": "save", "file_path": str(mine)})["saved"]
    assert call("open_or_save_model", {"software": "ETABS", "action": "save",
                                       "file_path": str(tmp_path / "new.edb")})["saved"].endswith("new.edb")
    sap.filename = str(mine)
    r = call("open_or_save_model", {"software": "ETABS", "action": "save", "file_path": str(other), "overwrite": True})
    assert r["saved"] == str(other)


def test_open_does_not_discard_the_open_model(tmp_path):
    sap = fresh("ETABS")
    mine, other = tmp_path / "mine.edb", tmp_path / "other.edb"
    mine.write_bytes(b"m")
    other.write_bytes(b"o")
    sap.filename = str(mine)
    r = call("open_or_save_model", {"software": "ETABS", "action": "open", "file_path": str(other)})
    assert r["_error"] and "closes it without saving" in r["message"] and sap.filename == str(mine)
    r = call("connect", {"software": "ETABS", "model_path": str(other)})
    assert r["_error"] and "discard_open_model" in r["hint"] and sap.filename == str(mine)
    d = call("open_or_save_model", {"software": "ETABS", "action": "open", "file_path": str(other), "dry_run": True})
    assert d["would"]["closes_without_saving"] == str(mine)
    r = call("open_or_save_model", {"software": "ETABS", "action": "open", "file_path": str(other),
                                    "discard_open_model": True})
    assert r["opened"] == str(other) and sap.filename == str(other)


def test_busy_limit_counts_from_the_start_of_the_work(monkeypatch):
    import threading
    from concurrent.futures import Future
    import server
    running = Future()
    running.set_running_or_notify_cancel()
    monkeypatch.setenv("CSI_MCP_BUSY_AFTER", "5")
    import time
    now = time.time()
    # queued 100 s ago behind another call, CSI started on it 1 s ago: not stuck
    server.CALLS["q"] = server.Call("get_model_status", now - 100, running, running_since=now - 1)
    try:
        assert server._stuck_call() is None
        server.CALLS["q"].running_since = now - 60
        assert server._stuck_call()["error_type"] == "Busy"
    finally:
        server.CALLS.clear()
        running.set_result(None)
        del threading
