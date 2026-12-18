"""export_table_files / import_table_csv offline (fake program)."""
import csv

from test_offline import call, fresh


def _csv_setter(tables):
    def set_csv(key, version, path, sep):
        with open(path, encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh, delimiter=sep))
        tables.pending = (key, [{f: r.get(f, "") or "" for f in tables.EDIT_FIELDS[key]} for r in rows])
        return [version, 0]
    return set_csv


def _write(tmp_path, name, rows, sep=","):
    p = tmp_path / name
    p.write_text("\n".join(sep.join(r) for r in rows) + "\n", encoding="utf-8")
    return str(p)


def test_import_checks_header_and_deletion(tmp_path):
    sap = fresh("ETABS")
    t = sap.DatabaseTables
    t.SetTableForEditingCSVFile = _csv_setter(t)
    head = ["Name", "Kind", "Value", "GUID"]
    r = call("import_table_csv", {"software": "ETABS", "table_key": "Generic Test Table",
                                  "file_path": _write(tmp_path, "bad.csv", [["Nonsense", "Fields"], ["1", "2"]])})
    assert r["_error"] and "unknown fields" in r["message"] and not hasattr(t, "applied_generic")
    r = call("import_table_csv", {"software": "ETABS", "table_key": "Generic Test Table",
                                  "file_path": _write(tmp_path, "noname.csv", [["Kind", "Value"], ["Beam", "1"]])})
    assert r["_error"] and "first field must be 'Name'" in r["message"]
    short = _write(tmp_path, "short.csv", [head, ["A", "Beam", "1.5", "g1"], ["D", "Slab", "4", ""]])
    r = call("import_table_csv", {"software": "ETABS", "table_key": "Generic Test Table", "file_path": short,
                                  "dry_run": True})
    assert r["changed"] is False and r["would"]["names_deleted"] == ["b", "c"] and r["would"]["names_added"] == ["d"]
    assert r["problems"]
    r = call("import_table_csv", {"software": "ETABS", "table_key": "Generic Test Table", "file_path": short})
    assert r["_error"] and "allow_row_deletion" in r["hint"] and not hasattr(t, "applied_generic")
    r = call("import_table_csv", {"software": "ETABS", "table_key": "Generic Test Table", "file_path": short,
                                  "allow_row_deletion": True})
    assert r["applied"] and r["rows_in_table_now"] == 2 and [g["Name"] for g in t.generic] == ["A", "D"]


def test_import_refused_by_program_is_cancelled(tmp_path):
    sap = fresh("ETABS")
    t = sap.DatabaseTables
    t.SetTableForEditingCSVFile = _csv_setter(t)
    f = _write(tmp_path, "t.csv", [["Name", "Kind", "Value", "GUID"], ["A", "Beam", "1", ""], ["B", "Beam", "2", ""],
                                   ["C", "Column", "3", ""], ["BAD", "x", "1", ""]], sep=";")
    r = call("import_table_csv", {"software": "ETABS", "table_key": "Generic Test Table", "file_path": f,
                                  "separator": ";"})
    assert r["_error"] and t.pending is None


def test_export_formats(tmp_path):
    sap = fresh("ETABS")
    t = sap.DatabaseTables
    seen = []

    def disp(key, fields, group, ver, path, sep):
        seen.append(("csv", key, sep))
        open(path, "w").write("Name,Kind\nA,Beam\nB,Beam\n")
        return [(), 1, 0]

    def edit(key, group, ver, path, sep):
        seen.append(("edit", key))
        open(path, "w").write("Name,Kind\nA,Beam\n")
        return [1, 0]

    t.GetTableForDisplayCSVFile = disp
    t.GetTableForEditingCSVFile = edit
    t.GetTableForDisplayXMLString = lambda key, f, g, schema, v, s: [(), 1, "<DocumentElement/>", 0]
    sap.File.ExportFile = lambda path, kind: (open(path, "w").write("$ e2k"), 0)[1]
    r = call("export_table_files", {"software": "ETABS", "format": "csv", "table_keys": ["Generic Test Table"],
                                    "output_path": str(tmp_path), "separator": ";"})
    assert r["files"][0]["rows"] in (0, 2) and seen[-1] == ("csv", "Generic Test Table", ";")
    r = call("export_table_files", {"software": "ETABS", "format": "csv", "table_keys": ["Generic Test Table"],
                                    "output_path": str(tmp_path)})
    assert r["_error"] and "exists" in r["message"]
    r = call("export_table_files", {"software": "ETABS", "format": "xml", "table_keys": ["Generic Test Table"],
                                    "output_path": str(tmp_path)})
    assert open(r["files"][0]["file"]).read() == "<DocumentElement/>"
    r = call("export_table_files", {"software": "ETABS", "format": "editing_csv", "table_keys": ["Generic Test Table"],
                                    "output_path": str(tmp_path), "overwrite": True})
    assert r["files"][0]["rows"] == 1
    r = call("export_table_files", {"software": "ETABS", "format": "model_file",
                                    "output_path": str(tmp_path / "m.e2k")})
    assert r["written"].endswith("m.e2k") and r["bytes"] > 0
    r = call("export_table_files", {"software": "ETABS", "format": "model_file",
                                    "output_path": str(tmp_path / "m.f2k")})
    assert r["_error"] and ".e2k" in r["message"]
    fresh("SAP2000")
    r = call("export_table_files", {"software": "SAP2000", "format": "model_file"})
    assert r["_error"] and "not available in SAP2000" in r["message"]
