"""Roadmap 8.14: the coverage tool runs without COM and finds the CSI calls of known actions."""
import sys

from test_offline import ROOT

sys.path.insert(0, str(ROOT / "tools"))
import gen_coverage  # noqa: E402


def test_coverage_finds_known_calls():
    libs = gen_coverage.load_libraries()
    cov = gen_coverage.build(libs)
    uses = {name: set(a["methods"]) for name, a in cov["actions"].items()}
    assert ("cFrameObj", "SetLateralBracing") in uses["assign_lateral_bracing"]
    assert ("cCaseStaticLinear", "SetCase") in uses["define_load_case"]          # attribute chain through LoadCases
    assert ("cAnalysisResults", "JointDispl") in uses["get_results"]           # module-level result table
    assert ("cAnalysisResultsSetup", "DeselectAllCasesAndCombosForOutput") in uses["get_results"]   # class + alias
    assert ("cLoadCases", "GetNameList") in uses["define_advanced_load_case"]  # bridge.name_list(sap, "LoadCases")
    assert all(a["methods"] for name, a in cov["actions"].items() if name not in ("help", "list_programs")), \
        [n for n, a in cov["actions"].items() if not a["methods"]]
    counts = gen_coverage.counts(libs, cov)
    assert counts["cPointObj"]["SAP2000"] >= counts["cPointObj"]["ETABS"] > 0
