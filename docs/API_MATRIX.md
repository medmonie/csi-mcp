# CSI API capability matrix

Updated 2026-12-18 14:04. Interfaces and methods: tools/gen_api_matrix.py, from the type libraries installed on the PC with the CSI programs (ETABS 24.0, SAP2000 27.1, SAFE 24.0 when dumped on 15 Dec 2026). Full member list with signatures: [api/methods.csv](api/methods.csv); per library: api/<lib>.json; run-time probe: api/runtime_probe.json.

Methods per interface in each program's library, and whether the SapModel property that returns it answered at run time (blank model, hidden instance). A method present in SAFE's library is not proof SAFE implements it: check the run-time column and test before relying on it. Column 'used by MCP' = methods of the interface that the MCP actions offered in that program call (tools/gen_coverage.py; per action: [API_COVERAGE.md](API_COVERAGE.md), per method: [api/coverage.csv](api/coverage.csv)).

| interface | SapModel property | ETABS | SAP2000 | SAFE | runtime E / S / F | used by MCP E / S / F |
|---|---|---|---|---|---|---|
| cAnalysisResults | Results | 37 | 40 | 37 | ok / ok / ok | 34 / 35 / 34 |
| cAnalysisResultsSetup |  | 21 | 28 | 21 |  | 6 / 10 / 6 |
| cAnalyze | Analyze | 21 | 21 | 21 | ok / ok / ok | 12 / 12 / 12 |
| cAreaElm | AreaElm | 13 | 18 | 13 | ok / ok / ok | 10 / 15 / 10 |
| cAreaObj | AreaObj | 65 | 77 | 65 | ok / ok / ok | 44 / 49 / 42 |
| cAutoSeastate |  |  | 3 |  |  |  |
| cAutoSeismic |  | 6 | 60 | 6 |  | 3 / 5 / 0 |
| cAutoWind |  |  | 75 |  |  |  / 4 /  |
| cCableObj | CableObj |  | 55 |  |  / ok /  |  / 14 /  |
| cCaseBuckling |  |  | 7 |  |  |  / 1 /  |
| cCaseDirectHistoryLinear |  | 1 | 11 | 1 |  |  |
| cCaseDirectHistoryNonlinear |  | 1 | 17 | 1 |  | 0 / 3 / 0 |
| cCaseExternalResults |  |  | 2 |  |  |  / 2 /  |
| cCaseHyperStatic |  | 3 | 3 | 3 |  | 1 / 1 / 1 |
| cCaseModalEigen |  | 9 | 9 | 9 |  | 5 / 5 / 5 |
| cCaseModalHistoryLinear |  | 3 | 18 | 3 |  | 3 / 13 / 3 |
| cCaseModalHistoryNonlinear |  | 1 | 20 | 1 |  | 0 / 4 / 0 |
| cCaseModalRitz |  | 7 | 7 | 7 |  | 3 / 3 / 3 |
| cCaseMovingLoad |  |  | 11 |  |  |  / 6 /  |
| cCasePowerSpectralDensity |  |  | 12 |  |  |  / 2 /  |
| cCaseResponseSpectrum |  | 18 | 24 | 18 |  | 13 / 15 / 13 |
| cCaseStaticLinear |  | 5 | 5 | 5 |  | 2 / 2 / 2 |
| cCaseStaticLinearMultistep |  |  | 7 |  |  |  |
| cCaseStaticNonlinear |  | 21 | 21 | 21 |  | 9 / 9 / 9 |
| cCaseStaticNonlinearMultistep |  |  | 5 |  |  |  |
| cCaseStaticNonlinearStaged |  | 29 | 30 | 29 |  | 11 / 11 / 11 |
| cCaseSteadyState |  |  | 12 |  |  |  |
| cCombo | RespCombo | 12 | 18 | 12 | ok / ok / ok | 10 / 14 / 10 |
| cConstraint | ConstraintDef | 4 | 24 | 4 | ok / ok / ok | 3 / 7 / 3 |
| cCoordSys | CoordSys |  | 10 |  |  / ok /  |  / 2 /  |
| cDAlAA_2015 |  |  | 4 |  |  |  |
| cDAlAA_2020 |  |  | 4 |  |  |  |
| cDAlAA_ASD_2000 |  |  | 4 |  |  |  |
| cDAlAA_LRFD_2000 |  |  | 4 |  |  |  |
| cDAlEurocode_9_2007 |  |  | 4 |  |  |  |
| cDCdAISI_16 |  |  | 4 |  |  |  |
| cDCdAISI_ASD96 |  |  | 4 |  |  |  |
| cDCdAISI_LRFD96 |  |  | 4 |  |  |  |
| cDCdEuroCold06 |  |  | 4 |  |  |  |
| cDCoACI318_08_IBC2009 |  | 4 | 4 | 4 |  |  |
| cDCoACI318_11 |  | 4 | 4 | 4 |  |  |
| cDCoACI318_14 |  | 4 | 4 | 4 |  |  |
| cDCoACI318_19 |  | 4 | 4 | 4 |  |  |
| cDCoACI318_25 |  | 4 | 4 | 4 |  |  |
| cDCoACI350_20 |  |  | 4 |  |  |  |
| cDCoAS_3600_09 |  | 4 | 4 | 4 |  |  |
| cDCoAS_3600_2018 |  | 4 |  | 4 |  |  |
| cDCoBNBC_2020 |  | 4 |  | 4 |  |  |
| cDCoBS8110_97 |  | 4 | 4 | 4 |  |  |
| cDCoCSA_A23_3_04 |  |  | 4 |  |  |  |
| cDCoCSA_A23_3_14 |  |  | 4 |  |  |  |
| cDCoCSA_A23_3_19 |  |  | 4 |  |  |  |
| cDCoCSA_A23_3_24 |  |  | 4 |  |  |  |
| cDCoChinese_2002 |  |  | 4 |  |  |  |
| cDCoChinese_2010 |  | 4 | 4 | 4 |  |  |
| cDCoEurocode_2_2004 |  | 4 | 4 | 4 |  |  |
| cDCoEurocode_2_2023 |  | 4 | 4 | 4 |  |  |
| cDCoHong_Kong_CP_2013 |  | 4 | 4 | 4 |  |  |
| cDCoIndian_IS_456_2000 |  | 4 | 4 | 4 |  |  |
| cDCoItalianNTC2008C |  | 4 | 4 | 4 |  |  |
| cDCoKCI_1999 |  |  | 4 |  |  |  |
| cDCoKDS1420_2022 |  | 4 |  | 4 |  |  |
| cDCoMexican_RCDF_2004 |  | 4 | 4 | 4 |  |  |
| cDCoMexican_RCDF_2017 |  | 4 |  | 4 |  |  |
| cDCoNZS_3101_2006 |  | 4 | 4 | 4 |  |  |
| cDCoSP63133302011 |  | 4 | 4 | 4 |  |  |
| cDCoSingapore_CP_65_99 |  |  | 4 |  |  |  |
| cDCoTCVN5574_2018 |  | 4 | 4 | 4 |  |  |
| cDCoTS_500_2000 |  | 4 | 4 | 4 |  |  |
| cDCoTS_500_2000_R2018 |  | 4 |  | 4 |  |  |
| cDCompColAISC360_22 |  | 4 | 4 | 4 |  |  |
| cDCompColCSAS16_19 |  | 4 | 4 | 4 |  |  |
| cDCompColCSAS16_24 |  | 4 | 4 | 4 |  |  |
| cDCompColEurocode_4_2004 |  | 4 | 4 | 4 |  |  |
| cDCompColIS11384_2022 |  | 4 | 4 | 4 |  |  |
| cDCompColKDS143100_2022 |  | 4 | 4 | 4 |  |  |
| cDConcShellACI350_20 |  |  | 4 |  |  |  |
| cDConcShellEurocode_2_2004 |  | 4 | 4 | 4 |  |  |
| cDConcSlabACI318_14 |  | 1 |  | 1 |  |  |
| cDConcSlabACI318_19 |  | 1 |  | 1 |  |  |
| cDConcSlabACI318_25 |  | 1 |  | 1 |  |  |
| cDConcreteShellDesignRequest |  | 9 | 9 | 9 |  | 5 / 5 / 5 |
| cDStAISC360_05_IBC2006 |  | 4 | 4 | 4 |  |  |
| cDStAISC360_10 |  | 4 | 4 | 4 |  |  |
| cDStAISC360_16 |  | 4 | 4 | 4 |  |  |
| cDStAISC360_22 |  | 4 | 4 | 4 |  |  |
| cDStAISC_ASD89 |  | 4 | 4 | 4 |  |  |
| cDStAISC_LRFD93 |  | 4 | 4 | 4 |  |  |
| cDStAPI_4F_2020 |  |  | 4 |  |  |  |
| cDStAPI_RP2A_LRFD97 |  |  | 4 |  |  |  |
| cDStAPI_RP2A_WSD2000 |  |  | 4 |  |  |  |
| cDStAPI_RP2A_WSD2014 |  |  | 4 |  |  |  |
| cDStASCE_10_97 |  |  | 4 |  |  |  |
| cDStAustralian_AS4100_2020 |  | 4 | 4 | 4 |  |  |
| cDStAustralian_AS4100_98 |  | 4 | 4 | 4 |  |  |
| cDStBS5950_2000 |  | 4 | 4 | 4 |  |  |
| cDStCanadian_S16_09 |  | 4 | 4 | 4 |  |  |
| cDStCanadian_S16_14 |  | 4 | 4 | 4 |  |  |
| cDStCanadian_S16_19 |  | 4 | 4 | 4 |  |  |
| cDStCanadian_S16_24 |  | 4 | 4 | 4 |  |  |
| cDStChinese_2002 |  |  | 4 |  |  |  |
| cDStChinese_2010 |  | 4 | 4 | 4 |  |  |
| cDStChinese_2018 |  | 4 | 4 | 4 |  |  |
| cDStEN1993_1_1_2005 |  | 4 | 4 | 4 |  |  |
| cDStEN1993_1_1_2022 |  | 4 | 4 | 4 |  |  |
| cDStEurocode_3_2005 |  | 4 | 4 | 4 |  |  |
| cDStIndian_IS_800_2007 |  | 4 | 4 | 4 |  |  |
| cDStItalianNTC2008S |  | 4 | 4 | 4 |  |  |
| cDStItalianNTC2018S |  | 4 | 4 | 4 |  |  |
| cDStKDS143100_2022 |  | 4 | 4 | 4 |  |  |
| cDStNewZealand_NZS3404_97 |  | 4 | 4 | 4 |  |  |
| cDStNorsok_N0042013 |  |  | 4 |  |  |  |
| cDStSP16_13330_2011 |  | 4 | 4 | 4 |  |  |
| cDStSP16_13330_2017 |  | 4 | 4 | 4 |  |  |
| cDatabaseTables | DatabaseTables | 25 | 37 | 25 | ok / ok / ok | 11 / 11 / 11 |
| cDesignAluminum | DesignAluminum |  | 20 |  |  / ok /  |  |
| cDesignColdFormed | DesignColdFormed |  | 20 |  |  / ok /  |  |
| cDesignCompositeBeam | DesignCompositeBeam | 22 |  | 22 | ok /  / ok |  |
| cDesignCompositeColumn | DesignCompositeColumn | 22 |  | 22 | ok /  / ok |  |
| cDesignConcrete | DesignConcrete | 14 | 17 | 14 | ok / ok / ok | 6 / 3 / 6 |
| cDesignConcreteShell | DesignConcreteShell | 5 | 5 | 5 | ok / ok / ok |  |
| cDesignConcreteSlab | DesignConcreteSlab | 4 |  | 4 | ok /  / ok | 2 /  / 2 |
| cDesignForces |  | 5 | 3 | 5 |  |  |
| cDesignResults | DesignResults |  |  |  | ok / ok / ok |  |
| cDesignShearWall | DesignShearWall | 6 |  | 6 | ok /  / ok | 4 /  / 4 |
| cDesignSteel | DesignSteel | 24 | 26 | 24 | ok / ok / ok | 1 / 2 / 1 |
| cDesignStrip |  | 7 |  | 7 |  | 7 /  / 7 |
| cDetailing | Detailing | 49 |  | 49 | ok /  / ok | 8 /  / 8 |
| cDiaphragm | Diaphragm | 5 |  | 5 | ok /  / ok | 3 /  / 3 |
| cEditArea | EditArea | 1 | 7 | 1 | ok / ok / ok | 1 / 6 / 1 |
| cEditFrame | EditFrame | 1 | 7 | 1 | ok / ok / ok | 1 / 7 / 1 |
| cEditGeneral | EditGeneral | 1 | 11 | 1 | ok / ok / ok | 1 / 11 / 1 |
| cEditPoint | EditPoint |  | 6 |  | ok / ok / ok |  / 2 /  |
| cEditSolid | EditSolid |  | 1 |  |  / ok /  |  / 1 /  |
| cExternalAnalysisResults | ExternalAnalysisResults |  | 8 |  |  / ok /  |  / 6 /  |
| cFile | File | 8 | 9 | 8 | ok / ok / ok | 4 / 3 / 4 |
| cFrameObj | FrameObj | 75 | 102 | 75 | ok / ok / ok | 55 / 69 / 55 |
| cFunction | Func | 7 | 7 | 7 | ok / ok / ok | 3 / 3 / 3 |
| cFunctionPSD |  |  | 4 |  |  |  / 2 /  |
| cFunctionRS |  | 4 | 74 | 4 |  | 0 / 2 / 0 |
| cFunctionSS |  |  | 4 |  |  |  / 2 /  |
| cFunctionTH |  |  | 18 |  |  |  / 3 /  |
| cGenDispl | GDispl | 13 | 12 | 13 | ok / ok / ok | 6 / 6 / 6 |
| cGenRefLine | GenRefLine |  | 10 |  |  / ok /  |  / 8 /  |
| cGridSys | GridSys | 16 |  | 16 | ok /  / ok | 7 /  / 7 |
| cGroup | GroupDef | 8 | 8 | 8 | ok / ok / ok | 4 / 4 / 4 |
| cHelper |  | 11 | 11 | 11 |  |  |
| cLineElm | LineElm | 16 | 22 | 16 | ok / ok / ok | 13 / 19 / 13 |
| cLinkElm | LinkElm |  | 11 |  | ok / ok / ok |  / 8 /  |
| cLinkObj | LinkObj | 22 | 32 | 22 | ok / ok / ok | 10 / 17 / 10 |
| cLoadCases | LoadCases | 7 | 13 | 7 | ok / ok / ok | 6 / 8 / 6 |
| cLoadPatterns | LoadPatterns | 11 | 12 | 11 | ok / ok / ok | 9 / 9 / 8 |
| cMassSource | SourceMass |  | 8 |  |  / ok /  |  / 4 /  |
| cModifierArea |  |  | 6 |  |  |  |
| cModifierCable |  |  | 6 |  |  |  |
| cModifierFrame |  |  | 6 |  |  |  |
| cNamedAssign | NamedAssign |  |  |  |  / ok /  |  |
| cNamedDisplay | NamedDisplay |  | 5 |  |  / ok /  |  |
| cNamedSet | NamedSet |  | 7 |  |  / ok /  |  / 2 /  |
| cOAPI |  | 9 | 9 | 9 |  |  |
| cOptions | Options | 2 | 4 | 2 | ok / ok / ok |  |
| cPattern | PatternDef |  | 5 |  | ok / ok / ok |  / 2 /  |
| cPierLabel | PierLabel | 6 |  | 6 | ok /  / ok | 1 /  / 0 |
| cPlaneElm | PlaneElm |  | 15 |  |  / ok /  |  / 12 /  |
| cPluginCallback |  | 1 | 1 | 1 |  |  |
| cPluginContract |  | 2 | 2 | 2 |  |  |
| cPointElm | PointElm | 20 | 23 | 20 | ok / ok / ok | 12 / 15 / 12 |
| cPointObj | PointObj | 60 | 67 | 60 | ok / ok / ok | 41 / 47 / 41 |
| cPropArea | PropArea | 35 | 25 | 35 | ok / ok / ok | 16 / 14 / 16 |
| cPropAreaSpring | PropAreaSpring | 5 |  | 5 | ok /  / ok | 3 /  / 3 |
| cPropCable | PropCable |  | 8 |  |  / ok /  |  / 2 /  |
| cPropFrame | PropFrame | 105 | 103 | 105 | ok / ok / ok | 27 / 26 / 26 |
| cPropFrameSDShape |  | 13 | 45 | 13 |  | 10 / 35 / 10 |
| cPropLineSpring | PropLineSpring | 5 |  | 5 | ok /  / ok | 3 /  / 3 |
| cPropLink | PropLink | 39 | 41 | 39 | ok / ok / ok | 16 / 14 / 16 |
| cPropMaterial | PropMaterial | 46 | 59 | 46 | ok / ok / ok | 24 / 31 / 24 |
| cPropMaterialTD |  |  | 8 |  |  |  / 8 /  |
| cPropPointSpring | PropPointSpring | 7 |  | 7 | ok /  / ok | 5 /  / 5 |
| cPropRebar | PropRebar | 4 | 7 | 4 | ok / ok / ok | 1 / 3 / 1 |
| cPropSolid | PropSolid |  | 8 |  |  / ok /  |  / 2 /  |
| cPropTendon | PropTendon | 6 | 6 | 6 | ok / ok / ok | 3 / 3 / 3 |
| cReleaseFrame |  |  | 6 |  |  |  |
| cSapModel |  | 21 | 21 | 21 |  | 11 / 13 / 11 |
| cScheduler | Scheduler |  | 12 |  |  / ok /  |  / 6 /  |
| cSchedulerCallBack |  |  | 2 |  |  |  |
| cSectionCut | SectCut | 17 | 17 | 17 | ok / ok / ok | 16 / 16 / 16 |
| cSelect | SelectObj | 6 | 22 | 6 | ok / ok / ok | 6 / 11 / 6 |
| cSolidElm | SolidElm |  | 13 |  |  / ok /  |  / 10 /  |
| cSolidObj | SolidObj |  | 45 |  |  / ok /  |  / 15 /  |
| cSpandrelLabel | SpandrelLabel | 6 |  | 6 | ok /  / ok | 1 /  / 0 |
| cStory | Story | 19 |  | 17 | ok /  / ok | 13 /  / 10 |
| cTendonObj | TendonObj | 17 | 45 | 17 | ok / ok / ok | 3 / 13 / 3 |
| cTower | Tower | 8 |  | 8 | ok /  / ok | 8 /  / 0 |
| cView | View | 2 | 2 | 2 | ok / ok / ok | 1 / 1 / 1 |

- ETABS: 131 interfaces, 1359 methods, 557 used by MCP actions

- SAP2000: 171 interfaces, 2135 methods, 766 used by MCP actions

- SAFE: 131 interfaces, 1357 methods, 537 used by MCP actions
