"""import_model_file offline: formats per program, foreign files refused, the open-model guard, the empty-import check."""
import os

from test_offline import call, fresh


def _file(tmp_path, name):
    p = tmp_path / name
    p.write_text("x")
    return str(p)


def test_foreign_formats_are_refused_with_the_api_formats(tmp_path):
    fresh("ETABS")
    for name in ("plan.dxf", "plan.dwg", "model.ifc"):
        r = call("import_model_file", {"software": "ETABS", "file_path": _file(tmp_path, name)})
        assert r["_error"] and "cannot import" in r["message"] and ".e2k" in r["hint"]
    fresh("SAP2000")
    r = call("import_model_file", {"software": "SAP2000", "file_path": _file(tmp_path, "plan.dxf")})
    assert r["_error"] and ".s2k" in r["hint"]
    r = call("import_model_file", {"software": "SAP2000", "file_path": _file(tmp_path, "m.e2k")})
    assert r["_error"] and "not '.e2k'" in r["message"]


def test_add_to_model_only_in_etabs(tmp_path):
    for sw, f in (("SAFE", "m.f2k"), ("SAP2000", "m.s2k")):
        fresh(sw)
        r = call("import_model_file", {"software": sw, "file_path": _file(tmp_path, f), "mode": "add_to_model"})
        assert r["_error"] and "add_to_model" in r["message"]


def test_import_calls_and_guards(tmp_path):
    sap = fresh("ETABS")
    calls = []

    def imp(path, kind, typ):
        calls.append((os.path.basename(path), kind, typ))
        return 0

    sap.File.ImportFile = imp
    xl = _file(tmp_path, "tables.xlsx")
    r = call("import_model_file", {"software": "ETABS", "file_path": xl, "dry_run": True})
    assert r["changed"] is False and "FileType 2, Type 1" in r["would"]["call"] and r["problems"]
    r = call("import_model_file", {"software": "ETABS", "file_path": xl})
    assert r["_error"] and "discard_open_model" in r["hint"] and not calls
    r = call("import_model_file", {"software": "ETABS", "file_path": xl, "discard_open_model": True})
    assert calls == [("tables.xlsx", 2, 1)] and r["objects"]["frames"] > 0 and r["format"].endswith("Excel")
    r = call("import_model_file", {"software": "ETABS", "file_path": _file(tmp_path, "m.e2k"), "mode": "add_to_model"})
    assert calls[-1] == ("m.e2k", 1, 2) and r["added"]["frames"] == 0
    for ext, kind in ((".mdb", 3), (".txt", 4), (".xml", 5)):
        call("import_model_file", {"software": "ETABS", "file_path": _file(tmp_path, "t" + ext),
                                   "discard_open_model": True})
        assert calls[-1][1] == kind


def test_empty_import_is_an_error(tmp_path):
    sap = fresh("SAFE")
    sap.File.ImportFile = lambda *a: 0
    sap.FrameObj.GetNameList = sap.PointObj.GetNameList = sap.AreaObj.GetNameList = lambda *a: [0, (), 0]
    r = call("import_model_file", {"software": "SAFE", "file_path": _file(tmp_path, "m.f2k"),
                                   "discard_open_model": True})
    assert r["_error"] and "no objects" in r["message"]


def test_sap2000_goes_through_openfile(tmp_path):
    sap = fresh("SAP2000")
    opened = []
    sap.File.OpenFile = lambda p: opened.append(p) or 0
    r = call("import_model_file", {"software": "SAP2000", "file_path": _file(tmp_path, "m.$2k"),
                                   "discard_open_model": True})
    assert opened and opened[0].endswith("m.$2k") and r["format"] == "text model"
