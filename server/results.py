"""Phase 2: typed analysis results through SapModel.Results (read only) and analysis-log diagnostics.

get_results reads one result type for the chosen cases / combinations with the program's own output setup
(Results.Setup): every object of the group 'All' in one call, or the named objects. The output selection and the
step options the user had are put back afterwards. Long results go in full to CSV / XLSX / JSON (export_path);
the reply keeps the first rows, the governing max / min of every component with where and in which case it
occurs, and optionally an envelope per object.

get_analysis_log reads the <model>.LOG / .OUT the solver wrote next to the model: stability check (negative
eigenvalues), warnings, cases solved, modes found, equations, start / complete time.
"""
from __future__ import annotations

import logging
import datetime as dt
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

import safety
from actions import Params, SOFTWARE, UNITS, _selection, action, bridge
from csi_bridge import (MAX_TABLE_CELLS, COMError, CSIApiError, CSIError, CSIValidationError, Software, UnitPreset,
                        api_call, api_value, as_list, describe_units, split_result, user_path)
from table_tools import TableError, py, records

OBJ_HEAD = ["LoadCase", "StepType", "StepNum"]

# result_type -> (Results method, per-object (takes Name, ItemTypeElm), column names of the out arrays after the
# count, programs that have it, short description)
RESULTS: dict[str, tuple[str, bool | str, list[str], str, str]] = {
    "joint_displacements": ("JointDispl", True, ["Joint", "Element"] + OBJ_HEAD + ["U1", "U2", "U3", "R1", "R2", "R3"],
                            "ESF", "joint displacements and rotations (global)"),
    "joint_reactions": ("JointReact", True, ["Joint", "Element"] + OBJ_HEAD + ["F1", "F2", "F3", "M1", "M2", "M3"],
                        "ESF", "support reactions per joint (global)"),
    "frame_forces": ("FrameForce", True, ["Frame", "Station", "Element", "ElementStation"] + OBJ_HEAD +
                     ["P", "V2", "V3", "T", "M2", "M3"], "ESF", "frame internal forces at the output stations (local)"),
    "frame_joint_forces": ("FrameJointForce", True, ["Frame", "Element", "PointElm"] + OBJ_HEAD +
                           ["F1", "F2", "F3", "M1", "M2", "M3"], "ESF", "frame end forces on the joints"),
    "area_forces": ("AreaForceShell", True, ["Area", "Element", "PointElm"] + OBJ_HEAD +
                    ["F11", "F22", "F12", "FMax", "FMin", "FAngle", "FVM", "M11", "M22", "M12", "MMax", "MMin",
                     "MAngle", "V13", "V23", "VMax", "VAngle"], "ESF", "shell forces / moments per length at nodes"),
    "area_stresses": ("AreaStressShell", True, ["Area", "Element", "PointElm"] + OBJ_HEAD +
                      ["S11Top", "S22Top", "S12Top", "SMaxTop", "SMinTop", "SAngleTop", "SVMTop", "S11Bot", "S22Bot",
                       "S12Bot", "SMaxBot", "SMinBot", "SAngleBot", "SVMBot", "S13Avg", "S23Avg", "SMaxAvg",
                       "SAngleAvg"], "ESF", "shell stresses top / bottom at nodes"),
    "mode_shapes": ("ModeShape", True, ["Joint", "Element"] + OBJ_HEAD + ["U1", "U2", "U3", "R1", "R2", "R3"],
                    "ESF", "modal displacements (arbitrary scale)"),
    "base_reactions": ("BaseReact", False, OBJ_HEAD + ["FX", "FY", "FZ", "MX", "MY", "MZ"], "ESF",
                       "base reaction totals"),
    # 8.23: base reactions with the centroid of each reaction component; "~" = a single value in the output list
    # (the global point GX GY GZ), skipped
    "base_reactions_centroid": ("BaseReactWithCentroid", False, OBJ_HEAD + [
        "FX", "FY", "FZ", "MX", "MY", "MZ", "~GX", "~GY", "~GZ", "XCentroidFX", "YCentroidFX", "ZCentroidFX",
        "XCentroidFY", "YCentroidFY", "ZCentroidFY", "XCentroidFZ", "YCentroidFZ", "ZCentroidFZ"], "ESF",
        "base reaction totals with the centroid (x, y, z) of each force component"),
    "modal_periods": ("ModalPeriod", False, OBJ_HEAD + ["Period", "Frequency", "CircFreq", "EigenValue"], "ESF",
                      "periods and frequencies"),
    "modal_mass_ratios": ("ModalParticipatingMassRatios", False, OBJ_HEAD +
                          ["Period", "UX", "UY", "UZ", "SumUX", "SumUY", "SumUZ", "RX", "RY", "RZ", "SumRX",
                           "SumRY", "SumRZ"], "ESF", "modal participating mass ratios"),
    "modal_participation_factors": ("ModalParticipationFactors", False, OBJ_HEAD +
                                    ["Period", "UX", "UY", "UZ", "RX", "RY", "RZ", "ModalMass", "ModalStiff"], "ESF",
                                    "modal participation factors, modal mass and stiffness"),
    "buckling_factors": ("BucklingFactor", False, OBJ_HEAD + ["Factor"], "ESF", "buckling factors"),
    "story_drifts": ("StoryDrifts", False, ["Story", "LoadCase", "StepType", "StepNum", "Direction", "Drift", "Label",
                                            "X", "Y", "Z"], "EF", "story drift ratios (ETABS / SAFE)"),
    "joint_drifts": ("JointDrifts", False, ["Story", "Label", "Joint", "LoadCase", "StepType", "StepNum",
                                            "DisplacementX", "DisplacementY", "DriftX", "DriftY"], "EF",
                     "joint drifts (ETABS / SAFE)"),
    "pier_forces": ("PierForce", False, ["Story", "Pier", "LoadCase", "Location", "P", "V2", "V3", "T", "M2", "M3"],
                    "E", "pier forces (ETABS)"),
    "spandrel_forces": ("SpandrelForce", False, ["Story", "Spandrel", "LoadCase", "Location", "P", "V2", "V3", "T",
                                                 "M2", "M3"], "E", "spandrel forces (ETABS)"),
    "section_cuts": ("SectionCutAnalysis", False, ["SectionCut"] + OBJ_HEAD + ["F1", "F2", "F3", "M1", "M2", "M3"],
                     "ESF", "section cut forces (analysis sign convention)"),
    # 0.27.0, roadmap 8.8 (layouts from the type libraries, docs/api/*.json)
    "link_forces": ("LinkForce", True, ["Link", "Element", "PointElm"] + OBJ_HEAD + ["P", "V2", "V3", "T", "M2", "M3"],
                    "ESF", "link internal forces at each end (link local axes)"),
    "link_deformations": ("LinkDeformation", True, ["Link", "Element"] + OBJ_HEAD +
                          ["U1", "U2", "U3", "R1", "R2", "R3"], "ESF", "link internal deformations (link local axes)"),
    "link_joint_forces": ("LinkJointForce", True, ["Link", "Element", "PointElm"] + OBJ_HEAD +
                          ["F1", "F2", "F3", "M1", "M2", "M3"], "ESF", "link forces on its joints (global)"),
    "joint_velocities": ("JointVel", True, ["Joint", "Element"] + OBJ_HEAD + ["U1", "U2", "U3", "R1", "R2", "R3"],
                         "ESF", "joint velocities relative to the ground (time history / steady state)"),
    "joint_accelerations": ("JointAcc", True, ["Joint", "Element"] + OBJ_HEAD + ["U1", "U2", "U3", "R1", "R2", "R3"],
                            "ESF", "joint accelerations relative to the ground (time history / steady state)"),
    "joint_velocities_absolute": ("JointVelAbs", True, ["Joint", "Element"] + OBJ_HEAD +
                                  ["U1", "U2", "U3", "R1", "R2", "R3"], "ESF",
                                  "absolute joint velocities (ground motion included)"),
    "joint_accelerations_absolute": ("JointAccAbs", True, ["Joint", "Element"] + OBJ_HEAD +
                                     ["U1", "U2", "U3", "R1", "R2", "R3"], "ESF",
                                     "absolute joint accelerations (ground motion included)"),
    "area_joint_forces": ("AreaJointForceShell", True, ["Area", "Element", "PointElm"] + OBJ_HEAD +
                          ["F1", "F2", "F3", "M1", "M2", "M3"], "ESF", "shell forces on its joints (global)"),
    "area_joint_forces_plane": ("AreaJointForcePlane", True, ["Area", "Element", "PointElm"] + OBJ_HEAD +
                                ["F1", "F2", "F3", "M1", "M2", "M3"], "S",
                                "plane / asolid element forces on their joints (SAP2000)"),
    "assembled_joint_mass": ("AssembledJointMass", True, ["PointElm", "U1", "U2", "U3", "R1", "R2", "R3"], "ESF",
                             "assembled mass per joint of the analysis model (default mass source)"),
    "generalized_displacements": ("GeneralizedDispl", "name", ["GD"] + OBJ_HEAD + ["DType", "Value"], "ESF",
                                  "generalized displacements (define them with define_generalized_displacement)"),
    "solid_stresses": ("SolidStress", True, ["Solid", "Element", "PointElm"] + OBJ_HEAD +
                       ["S11", "S22", "S33", "S12", "S13", "S23", "SMax", "SMid", "SMin", "SVM",
                        "DirCosMax1", "DirCosMax2", "DirCosMax3", "DirCosMid1", "DirCosMid2", "DirCosMid3",
                        "DirCosMin1", "DirCosMin2", "DirCosMin3"], "S", "solid stresses at the element joints (SAP2000)"),
    "solid_strains": ("SolidStrain", True, ["Solid", "Element", "PointElm"] + OBJ_HEAD +
                      ["E11", "E22", "E33", "G12", "G13", "G23", "EMax", "EMid", "EMin", "EVM",
                       "DirCosMax1", "DirCosMax2", "DirCosMax3", "DirCosMid1", "DirCosMid2", "DirCosMid3",
                       "DirCosMin1", "DirCosMin2", "DirCosMin3"], "S", "solid strains at the element joints (SAP2000)"),
    "solid_joint_forces": ("SolidJointForce", True, ["Solid", "Element", "PointElm"] + OBJ_HEAD +
                           ["F1", "F2", "F3", "M1", "M2", "M3"], "S", "solid forces on their joints (SAP2000)"),
    # 0.28.0 (roadmap 8.19): further result calls of the type libraries
    "joint_displacements_absolute": ("JointDisplAbs", True, ["Joint", "Element"] + OBJ_HEAD +
                                     ["U1", "U2", "U3", "R1", "R2", "R3"], "ESF",
                                     "absolute joint displacements (ground motion included)"),
    "area_stresses_layered": ("AreaStressShellLayered", True, ["Area", "Element", "Layer", "IntPtNum", "IntPtLoc",
                                                               "PointElm"] + OBJ_HEAD +
                              ["S11", "S22", "S12", "SMax", "SMin", "SAngle", "SVM", "S13Avg", "S23Avg", "SMaxAvg",
                               "SAngleAvg"], "ESF", "layered shell stresses per layer and integration point"),
    # area_strains_layered left out (live_819, 29 Nov): SAP2000 27.1 AreaStrainShellLayered returns the layer
    # STRESSES (E11 = S11), ETABS 23.2 / SAFE 23.3 answer return code 1 on a model with layered results.
    "panel_zone_forces": ("PanelZoneForce", True, ["Element", "PointElm"] + OBJ_HEAD +
                          ["P", "V2", "V3", "T", "M2", "M3"], "ESF", "panel zone element forces (panel zone axes)"),
    "panel_zone_deformations": ("PanelZoneDeformation", True, ["Element"] + OBJ_HEAD +
                                ["U1", "U2", "U3", "R1", "R2", "R3"], "ESF", "panel zone deformations"),
    "section_cuts_design": ("SectionCutDesign", False, ["SectionCut"] + OBJ_HEAD + ["P", "V2", "V3", "T", "M2", "M3"],
                            "ESF", "section cut forces (design sign convention: P, V2, V3, T, M2, M3)"),
    "area_stresses_plane": ("AreaStressPlane", True, ["Area", "Element", "PointElm"] + OBJ_HEAD +
                            ["S11", "S22", "S33", "S12", "SMax", "SMin", "SAngle", "SVM"], "S",
                            "plane / asolid element stresses at their joints (SAP2000)"),
    "modal_load_participation": ("ModalLoadParticipationRatios", False, ["LoadCase", "ItemType", "Item", "Static",
                                                                         "Dynamic"], "ESF",
                                 "modal load participation ratios (static and dynamic, percent) per modal case"),
}
ID_COLUMNS = {"Joint", "Element", "Frame", "Area", "PointElm", "LoadCase", "StepType", "StepNum", "Station",
              "ElementStation", "Story", "Label", "Pier", "Spandrel", "Location", "SectionCut", "Direction", "X", "Y",
              "Z", "Link", "Solid", "GD", "DType", "Layer", "IntPtNum", "IntPtLoc", "ItemType", "Item"}
TEXT_COLUMNS = {"Joint", "Element", "Frame", "Area", "PointElm", "LoadCase", "StepType", "Story", "Label", "Pier",
                "Spandrel", "Location", "SectionCut", "Direction", "Link", "Solid", "GD", "DType", "Layer", "ItemType",
                "Item"}
NUMERIC_IDS = {"Station", "ElementStation", "StepNum", "X", "Y", "Z", "IntPtNum", "IntPtLoc"}
LETTER = {"ETABS": "E", "SAP2000": "S", "SAFE": "F"}
STEP = {"envelope": 1, "step_by_step": 2, "last_step": 3}
STEP_OPTIONS = ("NLStatic", "DirectHist", "ModalHist", "MultiStepStatic", "MultiValuedCombo")
ITEM_OBJECT, ITEM_GROUP = 0, 2


class ResultsP(Params):
    software: Software = SOFTWARE
    result_type: Literal[
        "joint_displacements", "joint_reactions", "frame_forces", "frame_joint_forces", "area_forces",
        "area_stresses", "mode_shapes", "base_reactions", "base_reactions_centroid", "modal_periods", "modal_mass_ratios",
        "modal_participation_factors", "buckling_factors", "story_drifts", "joint_drifts", "pier_forces",
        "spandrel_forces", "section_cuts", "link_forces", "link_deformations", "link_joint_forces",
        "joint_velocities", "joint_accelerations", "joint_velocities_absolute", "joint_accelerations_absolute",
        "area_joint_forces", "area_joint_forces_plane", "assembled_joint_mass", "generalized_displacements",
        "solid_stresses", "solid_strains", "solid_joint_forces", "joint_displacements_absolute",
        "area_stresses_layered", "panel_zone_forces", "panel_zone_deformations",
        "section_cuts_design", "modal_load_participation", "area_stresses_plane"] = Field(description=(
            "joint_displacements | joint_reactions | frame_forces | frame_joint_forces | area_forces | "
            "area_stresses | mode_shapes | base_reactions | base_reactions_centroid | modal_periods | modal_mass_ratios | "
            "modal_participation_factors | buckling_factors | [[EF: story_drifts | joint_drifts | ]][[E: pier_forces | "
            "spandrel_forces | ]]section_cuts | link_forces | link_deformations | link_joint_forces | joint_velocities | "
            "joint_accelerations | joint_velocities_absolute | joint_accelerations_absolute | area_joint_forces | "
            "[[S: area_joint_forces_plane | ]]assembled_joint_mass | generalized_displacements[[S: | solid_stresses | "
            "solid_strains | solid_joint_forces]] | joint_displacements_absolute | area_stresses_layered (layered "
            "shells; layer strains are not given - the API answers stresses / fails) | panel_zone_forces | panel_zone_deformations (names: the panel "
            "zone joints) | section_cuts_design | modal_load_participation"))
    load_cases_or_combos: list[str] | None = Field(default=None, description=(
        "cases / combinations to output; default every case that ran and every combination"))
    names: list[str] | None = Field(default=None, max_length=2000, description=(
        "object names (joints, frames, areas, links[[S:, solids]], by result type; generalized displacement names "
        "for generalized_displacements); default every object (group) / every generalized displacement"))
    group: str | None = Field(default=None, description="a group instead of names; default the group of all objects")
    step_option: Literal["envelope", "step_by_step", "last_step"] = Field(default="envelope", description=(
        "nonlinear / history / multi-step cases and multi-valued combinations: envelope (default) | step_by_step | "
        "last_step"))
    envelope_by_object: bool = Field(default=False, description=(
        "also give max / min of each component per object over the selected cases, steps and stations"))
    component: str | None = Field(default=None, description="sort the returned rows by |this component|, e.g. M3")
    base_reaction_point: list[float] | None = Field(default=None, min_length=3, max_length=3, description=(
        "base_reactions: [x, y, z] the moments are taken about (default: the program's setting, usually the "
        "origin); worked out from the totals, the program's setting is not changed"))
    modes: list[int] | None = Field(default=None, min_length=2, max_length=2, description=(
        "mode_shapes / modal results: [first, last] mode to output (default all modes); the program's setting is "
        "put back afterwards"))
    buckling_modes: list[int] | None = Field(default=None, min_length=2, max_length=2, description=(
        "buckling_factors and buckling results: [first, last] buckling mode (default all)"))
    psd_output: Literal["rms", "sqrt_psd"] | None = Field(default=None, description=(
        "[[S:power-spectral-density cases: rms | sqrt_psd (default: the model's setting)]]"))
    steady_state_output: Literal["envelopes", "at_frequencies"] | None = Field(default=None, description=(
        "[[S:steady-state cases: envelopes | at_frequencies (default: the model's setting)]]"))
    steady_state_phase: Literal["in_and_out_of_phase", "magnitude", "all"] | None = Field(default=None, description=(
        "[[S:steady-state cases: in_and_out_of_phase | magnitude | all]]"))
    section_cuts: list[str] | None = Field(default=None, max_length=500, description=(
        "[[S:section_cuts: only these section cuts are output (default all)]]"))
    max_rows: int = Field(default=50, ge=1, le=2000, description="rows returned, default 50; statistics cover all")
    export: Literal["auto", "csv", "xlsx", "json", "none"] = Field(default="auto", description=(
        "write all rows to the output folder: auto (default) = CSV when the rows are cut | csv | xlsx | json | none"))
    units: UnitPreset = UNITS


# --------------------------------------------------------------------------- output setup (COM thread)

class _OutputSetup:
    """Select cases / combos and step options for output; put back what the user had."""

    def __init__(self, sap: Any) -> None:
        self.sap, self.setup = sap, sap.Results.Setup
        self.saved_cases: dict[str, bool] = {}
        self.saved_combos: dict[str, bool] = {}
        self.saved_opts: dict[str, int] = {}
        self.saved_extra: list[tuple[str, list[Any] | None]] = []
        self.saved_cuts: dict[str, bool] = {}
        self.changed = False

    def __enter__(self) -> "_OutputSetup":
        return self

    def select(self, cases: list[str], combos: list[str], step: str) -> None:
        sap, s = self.sap, self.setup
        for c in bridge.name_list(sap, "LoadCases"):
            self.saved_cases[c] = bool(api_call("GetCaseSelectedForOutput", s.GetCaseSelectedForOutput, c)[0])
        for c in bridge.name_list(sap, "RespCombo"):
            self.saved_combos[c] = bool(api_call("GetComboSelectedForOutput", s.GetComboSelectedForOutput, c)[0])
        for opt in STEP_OPTIONS:
            o = _quiet(f"Results.Setup.GetOption{opt}", getattr(s, f"GetOption{opt}", None))
            if o is not None:
                self.saved_opts[opt] = int(o[0])
        self.changed = True
        api_call("Results.Setup.DeselectAllCasesAndCombosForOutput", s.DeselectAllCasesAndCombosForOutput)
        for c in cases:
            api_call("Results.Setup.SetCaseSelectedForOutput", s.SetCaseSelectedForOutput, c, True)
        for c in combos:
            api_call("Results.Setup.SetComboSelectedForOutput", s.SetComboSelectedForOutput, c, True)
        for opt in self.saved_opts:
            api_call(f"Results.Setup.SetOption{opt}", getattr(s, f"SetOption{opt}"), STEP[step])

    def options(self, p: Any) -> list[str]:
        """Output options beyond cases and steps (modes, buckling modes, PSD, steady state, section cuts): saved,
        set, and put back on exit. Answers what was set."""
        s, done = self.setup, []
        self.changed = True
        if getattr(p, "modes", None):
            self.saved_extra.append(("ModeShape", _quiet("GetOptionModeShape", s.GetOptionModeShape)))
            api_call("Results.Setup.SetOptionModeShape", s.SetOptionModeShape, int(p.modes[0]), int(p.modes[1]), False)
            done.append(f"modes {p.modes[0]}-{p.modes[1]}")
        if getattr(p, "buckling_modes", None):
            self.saved_extra.append(("BucklingMode", _quiet("GetOptionBucklingMode", s.GetOptionBucklingMode)))
            api_call("Results.Setup.SetOptionBucklingMode", s.SetOptionBucklingMode, int(p.buckling_modes[0]),
                     int(p.buckling_modes[1]), False)
            done.append(f"buckling modes {p.buckling_modes[0]}-{p.buckling_modes[1]}")
        if getattr(p, "psd_output", None):
            self.saved_extra.append(("PSD", _quiet("GetOptionPSD", s.GetOptionPSD)))
            api_call("Results.Setup.SetOptionPSD", s.SetOptionPSD, {"rms": 1, "sqrt_psd": 2}[p.psd_output])
            done.append(f"PSD {p.psd_output}")
        if getattr(p, "steady_state_output", None) or getattr(p, "steady_state_phase", None):
            old = _quiet("GetOptionSteadyState", s.GetOptionSteadyState)
            self.saved_extra.append(("SteadyState", old))
            v = {"envelopes": 1, "at_frequencies": 2}.get(p.steady_state_output or "", int(old[0]) if old else 1)
            o = {"in_and_out_of_phase": 1, "magnitude": 2, "all": 3}.get(p.steady_state_phase or "",
                                                                          int(old[1]) if old else 1)
            api_call("Results.Setup.SetOptionSteadyState", s.SetOptionSteadyState, v, o)
            done.append(f"steady state {v}/{o}")
        if getattr(p, "section_cuts", None):
            cuts = bridge.name_list(self.sap, "SectCut")
            missing = [c for c in p.section_cuts if c not in cuts]
            if missing:
                raise CSIValidationError(f"Section cuts not defined: {missing[:20]}", hint=f"Defined: {cuts[:30]}")
            self.saved_cuts = {c: bool((_quiet("GetSectionCutSelectedForOutput", s.GetSectionCutSelectedForOutput, c)
                                        or [True])[0]) for c in cuts}
            api_call("Results.Setup.SelectAllSectionCutsForOutput", s.SelectAllSectionCutsForOutput, False)
            for c in p.section_cuts:
                api_call("Results.Setup.SetSectionCutSelectedForOutput", s.SetSectionCutSelectedForOutput, c, True)
            done.append(f"section cuts {len(p.section_cuts)}")
        return done

    def __exit__(self, *exc: Any) -> None:
        s = self.setup
        if not self.changed:
            return
        failures = []
        for opt, old in self.saved_extra:
            if old is None:
                continue
            if opt in ("ModeShape", "BucklingMode"):
                args: tuple = (int(old[0]), int(old[1]), bool(old[2]))
            elif opt == "PSD":
                args = (int(old[0]),)
            else:
                args = (int(old[0]), int(old[1]))
            if _quiet(f"Results.Setup.SetOption{opt}", getattr(s, f"SetOption{opt}"), *args) is None:
                failures.append(opt)
        for c, sel in self.saved_cuts.items():
            if _quiet("SetSectionCutSelectedForOutput", s.SetSectionCutSelectedForOutput, c, sel) is None:
                failures.append(c)
        cleared = _quiet("Restore result selection", s.DeselectAllCasesAndCombosForOutput) is not None
        for setter, saved in ((s.SetCaseSelectedForOutput, self.saved_cases),
                              (s.SetComboSelectedForOutput, self.saved_combos)):
            for name, selected in saved.items():
                if (selected or not cleared) and _quiet("Restore result selection", setter, name, selected) is None:
                    failures.append(name)
        for opt, v in self.saved_opts.items():
            if _quiet(f"Results.Setup.SetOption{opt}", getattr(s, f"SetOption{opt}"), v) is None:
                failures.append(opt)
        if failures:
            if exc and exc[0] is not None:   # the read already failed: report that error, log this one
                logging.getLogger("csi.results").warning("output settings not restored: %s", failures[:10])
                return
            raise TableError(f"Could not restore CSI output settings: {failures[:10]}. Check the results setup.")


def _quiet(method: str, func: Any, *args: Any) -> list[Any] | None:
    if func is None:
        return None
    try:
        return api_call(method, func, *args)
    except (CSIError, COMError, AttributeError, TypeError, OSError):
        return None


def _all_group(sap: Any) -> str:
    groups = bridge.name_list(sap, "GroupDef")
    return next((g for g in groups if g.lower() == "all"), "ALL")


def _call(sap: Any, method: str, per_object: bool | str, cols: list[str], name: str | None = None,
          item: int = ITEM_GROUP) -> list[list[Any]]:
    """One Results call -> rows. An empty result (no rows for this selection) is returned as []."""
    func = getattr(sap.Results, method)
    args = (name,) if per_object == "name" else (name, item) if per_object else ()
    ret, outs = split_result(api_value(f"Results.{method}", func, *args))
    n = outs[0] if outs else None
    if type(n) is not int or n < 0 or len(outs) < 1 + len(cols):
        raise CSIApiError(f"Results.{method}", detail="unknown result layout")
    if n * len(cols) > MAX_TABLE_CELLS:
        raise TableError("Result exceeds the processing limit. Select fewer objects or cases.")
    if type(ret) is not int or (ret != 0 and not (ret == 1 and n == 0)):
        raise CSIApiError(f"Results.{method}", ret=ret)
    arrays = [as_list(outs[i]) for i, c in zip(range(1, 1 + len(cols)), cols) if not c.startswith("~")]
    lens = {len(a) for a in arrays}
    if len(lens) == 1 and lens.pop() > n:
        # SAP2000 27.1 AssembledJointMass (live_88, 29 Nov): n = 3 with arrays of 4 items. Keep the rows that name
        # their object; accept only if that leaves exactly n rows.
        keep = [i for i, v in enumerate(arrays[0]) if str(v or "").strip()]
        if len(keep) == n:
            arrays = [[a[i] for i in keep] for a in arrays]
    if any(len(a) != n for a in arrays):
        raise CSIValidationError(f"Results.{method}: arrays do not have {n} items each "
                                 f"(lengths {[len(a) for a in arrays]}).")
    return [list(r) for r in zip(*arrays)]


def read_results(sap: Any, software: str, rt: str, cases: list[str], combos: list[str], step: str,
                 names: list[str] | None, group: str | None, options: Any = None):
    import pandas as pd
    method, per_object, cols, progs, _ = RESULTS[rt]
    if LETTER[software] not in progs:
        raise CSIValidationError(f"{rt} is not available in {software}.")
    with _OutputSetup(sap) as out:
        out.select(cases, combos, step)
        trim = False
        if options is not None:
            out.options(options)
            # measured, SAP2000 27: with a mode range set, ModeShape still answers NumberResults for every mode and
            # leaves the other rows empty (no joint): drop them
            trim = bool(getattr(options, "modes", None) or getattr(options, "buckling_modes", None))
        rows: list[list[Any]] = []
        if per_object == "name":                  # generalized displacements: one call per definition, by name
            for n in dict.fromkeys(names or bridge.name_list(sap, "GDispl")):
                rows += _call(sap, method, "name", cols, n)
        elif per_object and names and rt == "assembled_joint_mass":
            # SAP2000 27.1 answered a per-joint AssembledJointMass with arrays of the wrong length (live_88,
            # 29 Nov): read the whole model (group) and keep the named joints
            want = set(names)
            rows = [r for r in _call(sap, method, True, cols, group or _all_group(sap), ITEM_GROUP)
                    if str(r[0]) in want]
        elif per_object and names:
            for n in dict.fromkeys(names):
                rows += _call(sap, method, True, cols, n, ITEM_OBJECT)
                if len(rows) * len(cols) > MAX_TABLE_CELLS:
                    raise TableError("Combined results exceed the processing limit. Select fewer objects.")
        elif per_object:
            rows = _call(sap, method, True, cols, group or _all_group(sap), ITEM_GROUP)
        else:
            rows = _call(sap, method, False, cols)
        if trim:
            rows = [r for r in rows if str(r[0] if r else "").strip() not in ("", "None")]
    df = pd.DataFrame(rows, columns=[c for c in cols if not c.startswith("~")])
    for c in df.columns:
        if c in NUMERIC_IDS or c not in TEXT_COLUMNS:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        else:
            df[c] = df[c].astype(str)
    return df


def _governing(df, comps: list[str], where: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for c in comps:
        s = df[c].dropna()
        if s.empty:
            continue
        i_max, i_min, i_abs = s.idxmax(), s.idxmin(), s.abs().idxmax()
        loc = lambda i: {k: py(df.at[i, k]) for k in where if str(df.at[i, k]) not in ("", "nan")}  # noqa: E731
        out[c] = {"max": py(s[i_max]), "max_at": loc(i_max), "min": py(s[i_min]), "min_at": loc(i_min),
                  "abs_max": py(s[i_abs]), "abs_max_at": loc(i_abs)}
    return out


@action("get_results", "Typed analysis results through the program's results API for chosen cases / combinations: "
        "joint displacements / reactions, frame forces at stations, frame joint forces, shell forces / stresses, "
        "mode shapes, base reactions, modal periods / mass ratios / participation factors, buckling factors[[EF:, "
        "story and joint drifts]][[E:, pier / spandrel forces]], section cuts, link forces / deformations, joint velocities / "
        "accelerations (relative or absolute), shell joint forces, assembled joint mass, generalized displacements[[S:, "
        "solid stresses / strains / joint forces]], absolute displacements, layered shell stresses, panel "
        "zone forces / deformations, section cuts in design convention, modal load participation. All objects in one call (or named objects / "
        "a group); governing max / min with location, optional envelope per object; long results to CSV / XLSX. "
        "Output options: mode / buckling mode range[[S:, PSD and steady-state output, section cuts]]. "
        "The user's output selection is put back.", "Results", "read", ResultsP, long_running=True,
        options={"result_type": {k: v[3] for k, v in RESULTS.items() if v[3] != "ESF"}},
        fields={"psd_output": "S", "steady_state_output": "S", "steady_state_phase": "S", "section_cuts": "S"})
def get_results(p: ResultsP) -> dict[str, Any]:
    import pandas as pd
    sap = bridge.sap_model(p.software)
    reference_point: list[float] = []
    if not bridge.is_locked(sap):
        raise TableError("The model has no analysis results.", hint="Run run_analysis first (with the user's go-ahead).")
    cases, combos = _selection(sap, p.load_cases_or_combos)
    status = bridge.case_status(sap)
    if not p.load_cases_or_combos:
        cases = [c for c in cases if status.get(c) == "Finished"]
    not_run = [c for c in cases if status.get(c) != "Finished"]
    if not_run:
        raise TableError(f"These cases have no results: {not_run}.", hint="Run them, or leave them out.")
    if p.base_reaction_point is not None and p.result_type not in ("base_reactions", "base_reactions_centroid"):
        raise TableError("base_reaction_point applies to result_type base_reactions / base_reactions_centroid.")
    with bridge.units_scope(sap, p.units):
        if p.software != "SAP2000" and (p.psd_output or p.steady_state_output or p.steady_state_phase
                                        or p.section_cuts):
            raise CSIValidationError("psd_output, steady_state_* and section_cuts are SAP2000 output options.")
        df = read_results(sap, p.software, p.result_type, cases, combos, p.step_option, p.names, p.group, p)
        if p.base_reaction_point is not None and not df.empty:
            # 8.22: moments about the designer's point from the totals: M_P = M_G + (G - P) x F, G = the program's
            # reference point (Results.Setup.GetOptionBaseReactLoc). ETABS / SAFE ignore SetOptionBaseReactLoc for
            # BaseReact (live_822, 7 Dec: 30 kNm about the origin and about the top); SAP2000 applies it - the
            # formula gives the same there and needs no change of the user's setting.
            g = api_call("Results.Setup.GetOptionBaseReactLoc", sap.Results.Setup.GetOptionBaseReactLoc)
            dx, dy, dz = (float(g[i]) - float(p.base_reaction_point[i]) for i in range(3))
            fx, fy, fz = (pd.to_numeric(df[c], errors="coerce") for c in ("FX", "FY", "FZ"))
            df["MX"] = pd.to_numeric(df["MX"], errors="coerce") + dy * fz - dz * fy
            df["MY"] = pd.to_numeric(df["MY"], errors="coerce") + dz * fx - dx * fz
            df["MZ"] = pd.to_numeric(df["MZ"], errors="coerce") + dx * fy - dy * fx
            reference_point = [float(g[i]) for i in range(3)]
    method, _, cols, _, desc = RESULTS[p.result_type]
    cols = [c for c in cols if not c.startswith("~")]
    ids = [c for c in cols if not _is_value(c)]
    comps = [c for c in cols if _is_value(c)]
    res: dict[str, Any] = {"software": p.software, "result_type": p.result_type, "description": desc,
                           "source": f"Results.{method}", "units": describe_units(p.units),
                           "cases": cases, "combinations": combos, "step_option": p.step_option,
                           "total_rows": int(len(df)),
                           **({"base_reaction_point": p.base_reaction_point,
                               "moments_note": f"MX MY MZ about {p.base_reaction_point}: M_P = M_G + (G - P) x F "
                                               f"from the program's totals about G = {reference_point}"}
                              if p.base_reaction_point and not df.empty else {})}
    if df.empty:
        res.update(rows=[], governing={}, note="No rows for this selection (check the cases / combinations and "
                                               "that these objects exist in the analysis).")
        return res
    res["governing"] = _governing(df, comps, ids)
    obj_col = next((c for c in ("Frame", "Area", "Joint", "Link", "Solid", "GD", "Pier", "Spandrel", "SectionCut",
                                "Story", "Element", "Item", "PointElm") if c in df.columns), None)
    if p.envelope_by_object and obj_col:
        g = df.groupby(obj_col)[comps]
        env = g.max().add_suffix("_max").join(g.min().add_suffix("_min")).reset_index()
        res["envelope_by_object"] = {"by": obj_col, "count": int(len(env)), "rows": records(env, p.max_rows),
                                     "truncated": len(env) > p.max_rows}
        if len(env) > p.max_rows and p.export != "none":
            res["envelope_by_object"]["export_path"] = str(safety.export_frame(
                env, f"{p.software}_{p.result_type}_envelope", "csv" if p.export in ("auto", "none") else p.export,
                auto=p.export == "auto"))
    shown = df
    if p.component:
        col = next((c for c in comps if c.lower() == p.component.lower()), None)
        if col is None:
            raise CSIValidationError(f"component must be one of {comps}.")
        shown = df.reindex(df[col].abs().sort_values(ascending=False).index)
    res["rows"] = records(shown, p.max_rows)
    res["truncated"] = len(df) > p.max_rows
    fmt = {"auto": "csv" if len(df) > p.max_rows else None, "none": None}.get(p.export, p.export)
    res["export_path"] = (str(safety.export_frame(shown, f"{p.software}_{p.result_type}", fmt, auto=p.export == "auto"))
                          if fmt else None)
    return res


def _is_value(col: str) -> bool:
    return col not in ID_COLUMNS


# --------------------------------------------------------------------------- analysis log

class LogP(Params):
    software: Software = SOFTWARE
    model_path: str | None = Field(default=None, description="a saved model file; default the open model")
    max_lines: int = Field(default=60, ge=5, le=500, description="most warning / info lines returned (default 60)")


_SPACED = re.compile(r"\b(?:[A-Z] ){3,}[A-Z]\b")
_KV = re.compile(r"^\s*([A-Z][A-Z0-9 /().,'-]+?)\s*=\s*(.+?)\s*$")
_BAD = re.compile(r"WARNING|ERROR|INSTAB|ILL-COND|SINGULAR|LOST\b.*ACCURACY|NOT\s+CONVERGE|FAIL|NEGATIVE\s+STIFF",
                  re.I)


def _unspace(line: str) -> str:
    """'A N A L Y S I S   C O M P L E T E    2026/..' -> 'ANALYSIS COMPLETE 2026/..'"""
    line = _SPACED.sub(lambda m: m.group().replace(" ", ""), line)
    return re.sub(r"\s+", " ", line).strip()


def parse_log(text: str, max_lines: int = 60) -> dict[str, Any]:
    lines = [_unspace(l) for l in text.replace("\r", "").split("\n")]
    out: dict[str, Any] = {"program": next((l for l in lines if "Build" in l and "64-bit" in l), ""),
                           "counts": {}, "cases_solved": [], "modes_found": None, "negative_eigenvalues": None,
                           "began": None, "completed": None, "messages": [], "periods": []}
    block: list[str] | None = None
    for i, l in enumerate(lines):
        if l.startswith("BEGIN ANALYSIS"):
            out["began"] = l.replace("BEGIN ANALYSIS", "").strip()
        elif l.startswith("ANALYSIS COMPLETE"):
            out["completed"] = l.replace("ANALYSIS COMPLETE", "").strip()
        elif l.startswith("Found mode"):
            m_ = re.search(r"T=\s*([-+0-9.Ee]+)", l)
            if m_:
                out["periods"].append(float(m_.group(1)))
        elif l.startswith("CASE:"):
            name = l[5:].strip()
            if name not in out["cases_solved"]:
                out["cases_solved"].append(name)
        m = _KV.match(l)
        if m:
            key, val = m.group(1).strip(), m.group(2).strip()
            if key.startswith("NUMBER OF NEGATIVE EIGENVALUES") or key.startswith("NUMBER FOUND AT FINAL CONVERGED"):
                # linear cases: "NUMBER OF NEGATIVE EIGENVALUES = 0, OK."; nonlinear (force-controlled) cases:
                # "NUMBER FOUND AT FINAL CONVERGED STATE = 0, OK." - keep the worst over all cases
                m_ = re.match(r"-?\d+", val)
                if m_:
                    n_ = int(m_.group())
                    prev = out["negative_eigenvalues"]
                    out["negative_eigenvalues"] = n_ if not isinstance(prev, int) else max(prev, n_)
                    out["stability_checks"] = out.get("stability_checks", 0) + 1
            elif key == "NUMBER OF EIGEN MODES FOUND":
                out["modes_found"] = int(val) if val.isdigit() else val
            elif key.startswith(("NUMBER OF", "WITH ", "TOTAL NUMBER")) and re.fullmatch(r"-?\d+", val):
                out["counts"][key.title()] = int(val)
        if re.match(r"^\*\s*\*\s*\*", l):          # '* * * W A R N I N G * * *' / INFO blocks
            kind = re.sub(r"[*\s]", "", l)
            block = [kind]
            out["messages"].append(block)
            continue
        if block is not None:
            if l:
                block.append(l)
            elif len(block) > 1:
                block = None
        elif _BAD.search(l) and "SHOULD BE ZERO" not in l and "LIMITED INSTABILITY" not in l:
            out["messages"].append(["LINE", l])
    msgs = [{"kind": b[0], "text": " ".join(b[1:])[:400]} for b in out["messages"]]
    out["messages"] = msgs[:max_lines]
    out["warnings"] = sum(1 for m in msgs if m["kind"] not in ("INFO",))
    neg = out["negative_eigenvalues"]
    out["stable"] = (neg == 0) if isinstance(neg, int) else None
    out["finished"] = out["completed"] is not None
    return out


@action("get_analysis_log", "Diagnostics from the solver's log next to the model (<model>.LOG / .OUT): stability "
        "check (negative stiffness eigenvalues), warnings and info messages, cases solved, modes found with their "
        "periods, equations, start / complete time.", "Results", "read", LogP)
def get_analysis_log(p: LogP) -> dict[str, Any]:
    if p.model_path:
        model = Path(user_path(p.model_path))
        if model.suffix.lower() not in bridge.spec(p.software).model_extensions or not model.is_file():
            raise CSIValidationError("model_path must be an existing model for the selected program.")
    else:
        name = bridge.model_filename(bridge.sap_model(p.software), p.software)
        if not name:
            raise CSIValidationError("The open model is not saved; the solver log sits next to the model file.")
        model = Path(name)
    out: dict[str, Any] = {"software": p.software, "model_file": str(model), "files": {}}
    log = None
    for ext in (".LOG", ".OUT"):
        f = model.with_suffix(ext)
        if f.is_file():
            safety.check_input_file(f)
            out["files"][ext[1:]] = {"path": str(f), "modified": _mtime(f)}
            if ext == ".LOG":
                log = f
    if log is None:
        raise TableError(f"No {model.with_suffix('.LOG').name} next to the model.",
                         hint="Run the analysis (the solver writes the log when it runs), or give model_path.")
    out.update(parse_log(log.read_text(encoding="latin-1", errors="replace"), p.max_lines))
    if "OUT" in out["files"]:
        extra = parse_log(Path(out["files"]["OUT"]["path"]).read_text(encoding="latin-1", errors="replace"),
                          p.max_lines)["messages"]
        out["out_file_messages"] = extra
    return out


def _mtime(f: Path) -> str:
    return dt.datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- report R3 data (COM thread)

def default_case(sap: Any, status: dict[str, str]) -> str | None:
    """First combination, else the first finished linear static case that is not internal (~...)."""
    combos = bridge.try_name_list(sap, ["RespCombo"])[0] or []
    if combos:
        return combos[0]
    for c in bridge.name_list(sap, "LoadCases"):
        if status.get(c) != "Finished" or c.startswith("~"):
            continue
        t = _quiet("LoadCases.GetTypeOAPI", sap.LoadCases.GetTypeOAPI, c)
        if t and int(t[0]) == 1:
            return c
    return None


def _peak_by(df, key: str, cols: list[str]) -> dict[str, tuple[float, ...]]:
    """Per key, the row with the largest magnitude over cols (envelope combos give Max and Min rows)."""
    out: dict[str, tuple[float, ...]] = {}
    for k, g in df.groupby(key):
        mag = (g[cols].astype(float) ** 2).sum(axis=1)
        out[str(k)] = tuple(float(x) for x in g.loc[mag.idxmax(), cols])
    return out


def diagram_data(sap: Any, sw: str, case: str, views: list[str], frame_comp: str, shell_comp: str,
                 max_points: int = 20000, wall_comp: str = "F22") -> dict[str, Any]:
    cases, combos = _selection(sap, [case])
    out: dict[str, Any] = {"case": case, "skipped": []}

    def get(rt: str):
        try:
            return read_results(sap, sw, rt, cases, combos, "envelope", None, None)
        except (CSIError, CSIValidationError, TableError, COMError, AttributeError) as exc:
            out["skipped"].append((rt.replace("_", " "), str(exc)[:200]))
            return None

    if "deformed" in views:
        df = get("joint_displacements")
        if df is not None and not df.empty:
            out["disp"] = _peak_by(df, "Joint", ["U1", "U2", "U3"])
    if "reactions" in views:
        df = get("joint_reactions")
        if df is not None and not df.empty:
            out["react"] = _peak_by(df, "Joint", ["F1", "F2", "F3", "M1", "M2", "M3"])
    if "frame_forces" in views:
        df = get("frame_forces")
        if df is not None and not df.empty:
            comps = ["P", "V2", "V3", "T", "M2", "M3"]
            forces: dict[str, list[tuple[float, dict[str, float]]]] = {}
            for (fr, sta), g in df.groupby(["Frame", "Station"]):
                vals = {c: float(g[c].astype(float).loc[g[c].astype(float).abs().idxmax()]) for c in comps}
                forces.setdefault(str(fr), []).append((float(sta), vals))
            out["forces"] = forces
            axes = {}
            if len(forces) <= 5000:
                for fr in forces:
                    m = _quiet("FrameObj.GetTransformationMatrix", getattr(sap.FrameObj, "GetTransformationMatrix", None), fr)
                    vals = [float(x) for x in as_list(m[0])] if m else []
                    if len(vals) == 9:   # local -> global: columns are the local 1, 2, 3 axes
                        axes[fr] = ((vals[0], vals[3], vals[6]), (vals[1], vals[4], vals[7]), (vals[2], vals[5], vals[8]))
            out["axes"] = axes
    if "shell_contours" in views:
        df = get("area_forces")
        if df is not None and not df.empty:
            pts = df["PointElm"].unique()
            if len(pts) > max_points:
                out["skipped"].append(("shell contours", f"{len(pts)} element joints (more than {max_points})"))
            else:
                xyz = {}
                for p_ in pts:
                    c = _quiet("PointElm.GetCoordCartesian", sap.PointElm.GetCoordCartesian, str(p_), 0.0, 0.0, 0.0)
                    if c:
                        xyz[str(p_)] = (float(c[0]), float(c[1]), float(c[2]))
                comps = [c_ for c_ in dict.fromkeys([shell_comp, wall_comp]) if c_ in df.columns]
                elems = []
                for el, g in df.groupby("Element", sort=False):
                    first = g.drop_duplicates("PointElm")
                    nodes = [str(n) for n in first["PointElm"]]
                    if len(nodes) < 3 or any(n not in xyz for n in nodes):
                        continue
                    # value at each element corner (envelopes: the larger magnitude of max and min)
                    corner = {c_: g.groupby("PointElm", sort=False)[c_].apply(
                        lambda s_: float(s_.astype(float).loc[s_.astype(float).abs().idxmax()])) for c_ in comps}
                    elems.append({"nodes": nodes, "xyz": [xyz[n] for n in nodes],
                                  "values": {c_: [corner[c_][n] for n in first["PointElm"]] for c_ in comps}})
                out["shells"] = elems
    if "story_charts" in views and sw == "ETABS":
        df = get("story_drifts")
        if df is not None and not df.empty:
            out["drifts"] = [{"Story": s, "Series": f"drift {d_}", "Drift": float(g["Drift"].abs().max())}
                             for (s, d_), g in df.groupby(["Story", "Direction"])]
        out["shears"] = _story_shears(sap, sw, cases, combos, out["skipped"])
    return out


def _story_shears(sap: Any, sw: str, cases: list[str], combos: list[str], skipped: list) -> list[dict[str, Any]]:
    from actions import _read_selected
    from table_tools import rows_to_dataframe
    try:
        keys = [t["key"] for t in bridge.available_tables(sap)]
        if "Story Forces" not in keys:
            skipped.append(("story shear chart", "table 'Story Forces' not available"))
            return []
        fields, rows, _, _ = _read_selected(sw, sap, "Story Forces", cases, combos)
        df = rows_to_dataframe(fields, rows)
    except (CSIError, TableError) as exc:
        skipped.append(("story shear chart", str(exc)[:200]))
        return []
    if "Location" in df.columns:
        df = df[df["Location"].astype(str).str.lower() == "bottom"]
    out = []
    for s, g in df.groupby("Story"):
        for comp in ("VX", "VY"):
            if comp in g.columns:
                out.append({"Story": s, "Series": comp, "Shear": float(g[comp].astype(float).abs().max())})
    return out
