"""Regression tests for the 18 Dec 2026 audit fixes (offline, no CSI program needed)."""
import contextlib
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import actions  # noqa: E402
import csi_bridge as cb  # noqa: E402
import table_files as tf  # noqa: E402
from csi_bridge import CSIApiError, CSIValidationError  # noqa: E402

FIELDS = ["Story", "Label", "SectProp"]
ROWS = [{"Story": "S1", "Label": "B1", "SectProp": "A"}, {"Story": "S1", "Label": "B2", "SectProp": "A"},
        {"Story": "S2", "Label": "B1", "SectProp": "A"}]


@pytest.fixture
def csv_table(monkeypatch):
    monkeypatch.setattr(actions.bridge, "sap_model", lambda sw: object())
    monkeypatch.setattr(actions.bridge, "units_scope", lambda s, u: contextlib.nullcontext())
    monkeypatch.setattr(actions.bridge, "is_locked", lambda s: False)
    monkeypatch.setattr(tf, "_resolve", lambda s, k: {"key": k, "import_type": 3})
    monkeypatch.setattr(tf, "read_table", lambda s, k: (1, FIELDS, ROWS))
    monkeypatch.setattr(tf, "_editing_header", lambda s, k: [])


def test_identity_is_the_shortest_unique_prefix():
    assert tf._identity(FIELDS, ROWS) == ["Story", "Label"]


def test_import_csv_sees_rows_left_out_when_the_first_field_repeats(csv_table, tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("Story,Label,SectProp\nS1,B1,A\nS2,B1,A\n")
    dry = tf.import_table_csv(tf.ImportCsvP(software="ETABS", table_key="T", file_path=str(f), dry_run=True))
    assert dry["would"]["names_deleted"] == ["s1 / b2"] and dry["problems"]
    with pytest.raises(CSIValidationError, match="leaves out 1"):
        tf.import_table_csv(tf.ImportCsvP(software="ETABS", table_key="T", file_path=str(f)))


def test_import_csv_refuses_a_file_without_the_row_key(csv_table, tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("Story,SectProp\nS1,A\n")
    with pytest.raises(CSIValidationError, match="identify the rows"):
        tf.import_table_csv(tf.ImportCsvP(software="ETABS", table_key="T", file_path=str(f)))


@pytest.mark.parametrize("sep", ['"', "\n", "\r"])
def test_separator_that_breaks_csv_is_refused(sep):
    with pytest.raises(Exception):
        tf.ImportCsvP(software="ETABS", table_key="T", file_path="x.csv", separator=sep)


def test_selected_keeps_restore_warnings_and_the_body_error(monkeypatch):
    calls = []
    monkeypatch.setattr(tf, "_selection", lambda s, n: (["B"], []))
    monkeypatch.setattr(actions.bridge, "display_selection", lambda s: (["A"], []))
    monkeypatch.setattr(actions.bridge, "set_display_selection", lambda s, c, k: calls.append("set") or [])
    monkeypatch.setattr(actions.bridge, "restore_display_selection",
                        lambda s, c, k: calls.append("restore") or ["restored with a warning"])
    with tf._selected(None, ["B"]) as warnings:
        pass
    assert warnings == ["restored with a warning"] and calls == ["set", "restore"]

    def broken(s, c, k):
        raise CSIApiError("restore")
    monkeypatch.setattr(actions.bridge, "restore_display_selection", broken)
    with pytest.raises(KeyError):
        with tf._selected(None, ["B"]):
            raise KeyError("the real error")
    monkeypatch.setattr(actions.bridge, "display_selection", lambda s: (None, []))
    with pytest.raises(CSIApiError, match="snapshot"):
        with tf._selected(None, ["B"]):
            pass


def test_export_model_file_and_excel_window_are_edits():
    act = actions.ACTIONS["export_table_files"]
    assert act.kind == "read"
    assert act.kind_for(tf.ExportFilesP(software="ETABS", format="model_file")) == "edit"
    assert act.kind_for(tf.ExportFilesP(software="ETABS", format="excel_window", table_keys=["x"])) == "edit"
    assert act.kind_for(tf.ExportFilesP(software="ETABS", format="csv", table_keys=["x"])) == "read"


def test_release_all_shows_hidden_windows_again():
    class Program:
        shown = 0

        def Unhide(self):
            Program.shown += 1
            return 0
    bridge = cb.CSIBridge()
    bridge._connections["ETABS"] = cb.Connection("ETABS", Program(), "test", True, 0.0, hidden=True)
    bridge._connections["SAFE"] = cb.Connection("SAFE", Program(), "test", False, 0.0)
    bridge.release_all()
    assert Program.shown == 1 and not bridge._connections
