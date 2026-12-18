# Changelog

## 0.36.0 - 2026-12-18

ETABS 24 and SAFE 24 (API 2.17.0, additive over 23). All 20 live suites pass on ETABS 24 and SAFE 24 with no change
to the server; new features below are measured on ETABS 24.0.0 / SAFE 24.0.0 (tests/live_plots.py,
tests/live_v24.py). Calls to methods that are new in 24 are gated on the program's major version
(csi_bridge.has_v24_method), so ETABS / SAFE 23 keep the earlier route.

- plot_results (new): slab and wall contours (M11 / M22 / M12 / V13 / V23 / F11 / F22 / F12 ...), SAFE design-strip
  diagrams and frame diagrams as PNG, drawn by the MCP from the program's results (the API cannot export the
  program's own display). Drawn with reportlab and Pillow, which are bundled in the exe.
- define_grid_system (ETABS / SAFE 24): grid lines go through GridSys.SetGridSysCartesian_1; the other axis,
  general lines, reference planes, bubble size and colour are kept. Older programs use the table edit as before.
- add_or_delete_story (new, ETABS 24): Story.AddStory / DeleteStory.
- assign_point_or_frame_load: load_size [x, y] on point loads (punching shear), PointObj.SetLoadForce_1, read back.
- create_frames / create_areas: 10 or more objects by coordinates go in one AddMultipleByCoord call (ETABS /
  SAFE 24); the answer says added_by.
- set_load_case_options: sign_method (unsigned | dominant_mode | governing_sign_group | user_mode) and
  sign_user_mode for response-spectrum cases (ETABS 24).
- plot_results compared with the programs' own displays on a continuous slab (tests/live_slab_compare.py, 15 Dec
  2026): values identical in ETABS, SAP2000 and SAFE; ETABS / SAFE legend step 12 added (it was drawn with 20, so
  the colours did not match the program's); each contour now carries the program's status line, Max / Min and
  where they are.
- plot_results finishing (tests/live_plots_finish.py, ETABS 24, SAP2000 27, SAFE 24, 15 Dec 2026):
  - plans carry the grid lines with bubbles and labels (close lines stagger their bubbles), supports and columns;
    strip diagrams too.
  - slab_deflection: Uz / Ux / Uy contours per level from the joint displacements (= get_results, all three).
  - punching (ETABS / SAFE): critical perimeters and D/C ratios per level from 'Concrete Slab Design - Punching
    Shear Data'; red above 1.0. The table is in the model's database units whatever the present units (measured on
    CSI's kip-in example RC-PN Ex001): checks are placed at their points' API coordinates and the perimeter scaled
    to match. Ratios identical to SAFE's Punching Shear Design display.
  - soil_pressure: mats / footings on area springs per level, from the 'Soil Pressures' table in ETABS / SAFE (range
    = the table, same picture as SAFE's Soil Pressure display) and as area spring stiffness x Uz in SAP2000, which
    has no such output (= k x U3); compression only / tension only springs give 0 where they separate. Elements
    with tension or separated joints are outlined in red and counted (uplift_elements).
  - export_report: plots section (plots: [{plot, load_case_or_combo, components, levels}]) puts these pictures in
    the PDF / Word / RTF report; the slab contours of result_diagrams carry grids and supports too.
- Model checks and assignments (tests/live_checks.py, ETABS 24, SAP2000 27, SAFE 24, 15 Dec 2026, 79 checks):
  - check_model (new, read): the programs' Check Model is not in their API, so the MCP checks the geometry
    itself: duplicate joints, free joints, zero-length / duplicate / overlapping frames, crossing frames and
    joints on frame spans or area edges without a joint (junctions, with whether the analysis mesh connects them
    anyway), duplicate / degenerate / warped / badly shaped areas.
  - fix_model (new, edit, fix by fix, dry_run first): merge duplicate joints (SAP2000 EditPoint.Merge; ETABS / SAFE
    frames reconnected), delete free joints (none with a restraint, spring or load), zero-length / duplicate
    frames and areas (same section / property only), degenerate areas, split frames at junctions (ETABS / SAFE
    emulated divide; SAP2000 DivideAtDistance - DivideAtIntersections cuts only at selected objects and missed
    cuts here), edge constraints; checks again and answers before / after. Measured: all three programs refuse a
    frame or area drawn on top of an existing one through the API.
  - define_diaphragm: floors (story names, or 'all') assigns every floor area of those levels; SAP2000 makes one
    constraint per level. An existing diaphragm of the same type is no longer set again (ETABS 24 answered 1).
  - assign_pier_spandrel: auto labels the walls as piers, walls in one plane with overlapping plan lines over
    the stories forming one pier (P1, P2 ...).
  - modify_load_case (new): change a case in place - pattern scale factors (add / remove), spectrum / history
    factors, linear <-> nonlinear static keeping the loads, P-Delta, initial case, design load type, name.
  - plot_results loads: each pattern's input loads. load_view 3d (default) draws the whole model as the programs'
    3-D Display > Load Assigns, compared side by side with ETABS 24, SAP2000 27 and SAFE 24
    (tests/live_loads_compare.py, tests/loads_compare_sheet.py): load diagrams standing on the frames in the load
    direction with arrows onto them, values at the ends of a varying load and the middle of a uniform one, point
    and joint loads as single arrows with the value at the tail, area loads as the value at the centre (SAP2000:
    the global vector "0, 0, -4"), black ink (SAP2000 blue), global axes, title "Load Assigns (pattern) [units]"
    and the load directions. Values read back equal the assigned ones in all three. load_view both (default) adds
    the plan per level as the programs' plan view (Plan View - level - Z, values only for gravity, SAP2000 area
    vector, in-plane joint forces as arrows, Fz marked), areas coloured by value, frame loads laid flat with arrows,
    grids; load_view 3d or plan gives one of them. Also in export_report plots.
  - Run flags and active DOF were already in set_analysis_options; checked again live in all three.
  - Tool description budget 21 000 characters per program (was 20 000) for the new actions.
- assign_nonuniform_area_load (new, all three; tests/live_nonuniform.py): p = A*x + B*y + C*z + D or hydrostatic
  (fluid unit weight, free-surface level) on walls, tanks and slabs. ETABS / SAFE have no API setter, but their
  editable table 'Area Load Assignments - Non-uniform' carries Assign > Shell Loads > Non-uniform (measured: Dir
  Local-1/2/3, Global-X/Y, Gravity, ... Proj; Restriction Use All Values / Zero Negative Values / Zero Positive
  Values, 'None' refused). SAP2000: joint pattern by XYZ on the areas' joints + surface pressure (value 1, face
  bottom, or top with reverse). Checked by base reactions: wall 6 m x 4 m, water to 3 m: 270 kN (ETABS, SAP2000);
  slab p = 2x + 1 on 6 m x 6 m: 252 kN (SAFE). Measured: SAP2000 interpolates a joint pattern between an area
  object's own joints (one undivided wall gave 360 kN); the action warns when the free surface cuts an area and
  says to divide it. Drawn in the 3-D load plot (arrows normal to the shell, outline on the outer edges, each value
  once). PointObj.SetPatternByPressure (SAP2000) is not wrapped: the hydrostatic rule gives the same pattern.
- Coverage plan phase 1 (gaps G01 - G08; tests/live_cov1.py, ETABS 24, SAP2000 27.1, SAFE 24, all checks pass):
  - manage_definitions (new): rename / delete named definitions of 29 kinds (materials, sections, springs, links,
    tendons, patterns, cases, combinations, groups, functions, constraints, diaphragms, pier / spandrel labels, grid /
    coordinate systems, mass sources, joint patterns, named modifier / release sets), SAP2000 group clear and default
    mass source, function convert to user. Delete checks the references first (frames / areas using a section,
    sections using a material, cases using a pattern, combinations using a case or combination) and refuses what is
    in use; dry run lists them.
  - get_project_info / set_project_info (new): project information items, SAP2000 user comment and present
    coordinate system, merge tolerance. Measured: ETABS / SAFE keep only their own item names (others are reported
    as not_kept); SAP2000 keeps any item.
  - tree_suspended: ETABS / SAFE TreeSuspendUpdateData around manage_definitions and build_model_from_spec.
  - set_imperfections (new): mode / buckling shape scaled to a maximum displacement, or a case's displacements x a
    factor; reset. Hand check (SAP2000): cantilever 4 m, mode 1 scaled to 20 mm, P = 100 kN at the top gives a base
    moment of 2.000 kN m = P x 0.02. Measured: the shape must be read with the results present (an unlock deletes
    them and the call fails); SAFE moves joints opposite to the case's displacements, so the factor is sent negated
    (a slab's middle joint then moves 10 x its 8.36 mm deflection downwards); ETABS 24 moves joints only vertically
    whatever mode or direction is given, so only reset is offered there (use notional loads).
  - create_analysis_model (new): Analyze.CreateAnalysisModel with element counts. Measured: SAP2000 waits on a
    hidden save prompt for a never-saved model (refused); ETABS and SAFE skip the next run until the model is
    reopened, so it is saved and reopened afterwards.
  - get_design_details (new): ETABS / SAFE rebar selection preferences (beams 24 items, columns 12, ETABS piers 24
    and spandrels 15, names from the API help) and seismic framing type per frame; SAP2000 steel design detail tables
    per member (GetDetailResultsValue / Text, any 'Steel Design <n>' table) and combination auto-generation flags.
    Measured: with AISC 360-16 the detail values equal the design table (123 fields); with Chinese 2018 the calls
    answer zeros, so the same table is read instead (183 fields equal).
  - modify_combination (new): set / add factors and remove items in all three; SAP2000 also type, note and name.
  - add_quick_material (new, SAP2000): PropMaterial.AddQuick by grade name (15 steel, 15 concrete, 11 rebar, 2
    tendon grades, names measured) or the program's code number (aluminum, cold-formed).
  - get_results: modes / buckling_modes ranges (the program's setting is put back; SAP2000 answers empty rows for
    the other modes, now dropped), SAP2000 psd_output, steady_state_output / _phase and section_cuts.
  - new_model: SAP2000 templates frame_2d (portal / braced), frame_3d (open / perimeter / beam-slab / flat plate),
    beam, wall, solid_block; ETABS / SAFE steel_deck.
- MAT_TYPES: 9 = Soil. Stale units arguments removed from live_86 / live_88 / live_811.
- Coverage plan phase 2 (gaps G09, G12 - G17; tests/live_cov2.py, ETABS 24, SAP2000 27.1, SAFE 24, all checks pass):
  - assign_object_extras (new): advanced local axes (SAP2000 points / frames / areas / solids, links in all three;
    frames and areas take only the plane reference), group add / remove (points, frames, areas, links, tendons;
    SAP2000 cables / solids), material temperature, special points, mass by volume / by weight, merge numbers,
    joint-pattern values by pressure and their deletion, curved / straight frames, fireproofing and P-delta force
    removal, frequency-dependent link properties. Measured: ETABS 24 / SAFE 24 store SetMassByWeight x 1000 in
    kN-m units, so the mass (weight / g) is set with SetMass there; SAP2000 27.1's FrameObj.GetCurved cannot be
    called (the type library lacks its Name argument), so curves read back from 'Frame Curve Data'.
  - define_named_set (new): SAP2000 named frame / area modifier and frame release sets, rebar sizes; ETABS / SAFE
    point spring properties made of links. Named cable modifier sets are left out: SAP2000 27.1 accepts them, then
    deletes them on save behind a blocking message box.
  - query_database_table: read_mode csv (GetTableForDisplayCSVString), named_sets (load patterns in all three;
    SAP2000 section cuts, generalized displacements, pushover / joint response spectra / virtual work / plot function
    sets) and output_options (base reaction point, mode / buckling mode ranges, step options, combinations; SAP2000
    steady state and PSD) for one read, the program's own put back afterwards. Measured: SAP2000 answers an empty
    table's CSV string with the Program Control table (now read as empty); ETABS 24 keeps a mode range but its
    'Modal Participating Mass Ratios' table ignores it.
  - edit_database_table: transfer csv (Get / SetTableForEditingCSVString); rows are written with CR LF (SAP2000
    imports LF-only rows with errors).
  - design_operations: delete_results for each design kind that has it (SAFE slab design has none), concrete shell
    design requests (rename, combinations, auto combinations, groups), ETABS / SAFE design strips (rename, delete).
  - add_or_delete_story: edit (ETABS / SAFE) - elevation or height, master / similar-to, splice, GUID.
  - Load cases: define_advanced_load_case linear / nonlinear static multistep (SAP2000); set_load_case_options
    mass_source (nonlinear static and staged in all three, SAP2000 nonlinear direct history), staged_results_saved,
    SAP2000 proportional damping of linear modal history, PSD interpolated damping and design action;
    define_staged_construction in SAFE; set_link_property_options acceptance criteria (ETABS / SAFE). Measured:
    SAP2000 reads staged and multistep cases as nonlinear static with sub type 2 / 3; ETABS 24's
    StaticNonlinear.GetMassSource fails (the setter works; left unconfirmed); ETABS / SAFE 24 apply
    SetAcceptanceCriteria, then fail handing the Active array back (the read-back confirms).
  - define_section_cut: extra_quads (AddQuad) and advanced_axes (SetLocalAxesAdvancedAnalysis);
    define_generalized_displacement set_type (deleted and defined again with the same factors: SetTypeOAPI
    rescales them x 1000 in ETABS / SAFE and SetPoint then adds a second entry).
  - define_frame_section: precast_i (all three), SAP2000 precast_u / precast_box / precast_super_t / hybrid_u with
    the programs' form dimensions. Measured: SAP2000 27.1 refuses SetPrecastI_1 for every input tried; SetPrecastI
    is used. define_nonlinear_link_property, define_link_property and assign_links work in SAFE too.
  - Left for later: ShowTablesInExcel, the XML table strings, LoadCases.SetScheduleName and
    ExternalResults.SetNumberSteps (phase 3). Exit check of the remaining 'edit table (likely)' items in these gaps:
    PropArea.SetDeck* go through SetDeck_1 (define_deck_section); SAP2000 SDShape setters -> 'Section Designer
    Properties 01 - 35' (importable); SetScheduleName -> 'Schedule 1 - General' / '2 - Task Data' / '3 -
    Parameters'; ExternalResults.SetNumberSteps has no editable table (left out).
  - Tool descriptions grew with these fields: the help budget is now 22 500 characters per program (was 21 000).
- Coverage plan phase 3 (gaps G10, G18 - G22; tests/live_cov3.py, all checks pass: SAP2000 43, ETABS and SAFE 35):
  - get_analysis_elements (mesh QA): kinds lines (frame elements, all three; GetObj gives the object and the
    relative end distances) and SAP2000 planes, and `details` per element: property, local axes, transformation
    matrix, modifiers, material overwrite, releases, end offsets, insertion point, T / C limits, offsets,
    thickness, connectivity, constraints, coupled springs, loads (with `load_pattern`) and SAP2000 material
    temperature, P-delta force, frequency-dependent link property, merge number, cylindrical / spherical
    coordinates; plus element counts (restrained, with springs, constraint assignments, joint loads in a
    pattern). Measured: ETABS / SAFE reopen the model after create_analysis_model, which drops the analysis
    model, so the elements need run_analysis there (SAP2000 keeps it); an empty LineElm list answers return code 1.
  - edit_object_identity (new): rename objects (ChangeName), set or regenerate GUIDs (SetGUID, '' = a new one,
    read back), select links / tendons / SAP2000 cables / solids by name and SAP2000 area edges.
  - edit_mesh_objects (new): SAP2000 points at area edge midpoints (PointAdd), area corner point removal
    (PointRemove), solid division (EditSolid.Divide); ETABS / SAFE merge of floors into one object with a user
    mesh (MergeToCreateUserMesh).
  - extrude_objects: areas_to_solids, radial extrusions of points, frames and areas, and solids along the area
    normal. create_points: SAP2000 cylindrical and spherical coordinates.
  - define_sap_extras (new, SAP2000): general reference lines (plan and elevation curves, conversion to a bridge
    layout line, delete), construction schedules (add, nonlinear parameters, rename, delete), joint response
    spectrum named sets, external analysis results (case with steps, frame stations, forces per step, delete).
    Measured: Scheduler.GetNameList / GenRefLine.GetNameList answer return code 1 when there is none.
  - connect: process_id (cHelper.GetObjectProcess, an instance of several), host / port (another computer through
    CSiAPIService.exe: GetObjectHost / ...Port, with launch CreateObjectProgIDHost / ...Port), window show / hide,
    active (Set / UnsetAsActiveObject); a picked instance is never swapped for the local one. get_model_status
    gives api_version. Measured: ETABS 24 / SAFE 24 Visible() reads true even while hidden and Hide / Unhide
    answer 0 either way; SAP2000 27.1 Hide / Unhide answer 1 when already so, and after Hide its main window is
    still listed as visible by Windows. Remote host connection is not tested (no second computer here, and
    CSiAPIService.exe is not installed on this one).
  - Fixed: a SAP2000 instance started hidden refused every add with a user name (PointObj.AddCartesian,
    AddCylindrical, AreaObj.AddByCoord answer 1) until its window had been shown once; a hidden start now shows
    the window for a moment first.
  - Left out (measured, SAP2000 27.1): the ...WithGUID load overloads (every load reads back the same GUID text
    'CSIMDIForm.SAP2000Form.GUID' and DeleteLoad...WithGUID removes nothing); AutoSeastate.SetNone (answers 1 for
    every pattern type tried; offshore); bridge response named sets (need CSiBridge bridge objects);
    cOAPI.InternalExec (undocumented); cHelper.CreateObjectHost with a program path (CreateObjectProgIDHost is used).
- Coverage plan phase 4 (gaps G11, G23, G24, G99; tests/live_cov4.py, all checks pass: SAP2000 9, ETABS and SAFE 3):
  - delete_loads: frame / cable / link target forces, area rotate loads and tendon force-stress loads (SAP2000;
    object types link and tendon added). assign_object_extras: loaded_group of tendons (TendonObj.SetLoadedGroup,
    read back with GetLoadedGroup).
  - define_special_function: a function from a file answers file_settings, the file and how it is read as the
    program keeps them (FuncRS / FuncPSD / FuncSS GetFromFile, FuncTH GetFromFile_1).
  - assign_coupled_springs: `coupled` per point (PointObj.IsSpringCoupled; it answers return code 1 with false for
    an uncoupled spring, measured on SAP2000 27.1).
  - manage_definitions: named displays (SAP2000) rename and delete (NamedDisplay.ChangeName / Delete); the API has
    no call that makes one.
  - select_objects: link_fd_property (SAP2000 SelectObj.PropertyLinkFD); the API has no list of these properties,
    so an unknown name is reported from the program's return code.
  - define_grid_system: cylindrical grid systems in ETABS 24 / SAFE 24 (r_lines by radius, t_lines by angle;
    GridSys.SetGridSysCylindrical_1, read back with GetGridSysCylindrical_1).
  - Left out: LoadPatterns.AutoSeismic.SetIBC2006 (a superseded code; set_auto_seismic offers ASCE 7-16),
    NamedDisplay.SaveToFile (writes a program display file only SAP2000 reads), and the gated call_api_write of
    the plan: the server keeps writing only through actions that check, snapshot and read back.
- Coverage plan phase 5 (materials, Section Designer, decks, strips; tests/live_cov5.py, all checks pass: SAP2000 9,
  ETABS and SAFE 7 each):
  - define_material_model (new): the temperatures a material's properties are given at and anisotropic properties
    (all three; SetMPAnisotropic needs all 15 Poisson terms, measured); SAP2000 coupled nonlinear models (2D: steel
    Von Mises, concrete modified Darwin-Pecknold; 3D: concrete Faria damage plasticity), Von Mises hardening, Faria
    parameters and tendon relaxation (CEB-FIP 90 class, integration, scale factor). Each is read back. Measured on
    SAP2000 27.1: the Von Mises yield stress is kept only for 'no design' materials (others use their Fy).
  - define_section_designer_section (SAP2000): double angles, solid sectors and segments, reference lines and
    circles, read back. Left out (measured): SetReinfRectangular answers 1 inside a solid shape, and
    SetShapeConcreteModel / SetShapeReinforcement are 'not implemented' in SAP2000 27.1.
  - Design strips (ETABS / SAFE): create_strips answers each strip's stations (coordinates, widths before / after)
    and GUID from GetDesignStrip_1; edit_object_identity renames strips and sets their GUID (GUID form or '' for a
    new one; other text answers 1).
  - Not added: the older deck calls (SetDeck, SetDeckFilled / Unfilled / SolidSlab and getters). define_deck_section
    already sets and reads every field with SetDeck_1 / GetDeck_1, and GetDeckSolidSlab still reads the stud Fu a
    million times too large on ETABS 24 / SAFE 24. Strip rename / delete were already in design_operations; the
    coverage count now sees them, and the Section Designer getters and steel shape setters it missed.
- import_model_file (new; tests/diag_import.py, tests/live_import.py, 18 Dec 2026): builds a model from a file the
  program's API imports, and nothing else. What the API offers, from the type libraries and CSI API help of ETABS
  24, SAFE 24 and SAP2000 27.1:
  - ETABS / SAFE: File.ImportFile with eFileTypeIO, which has five members only: TextFile (.e2k / .f2k),
    DBTablesExcel, DBTablesAccess, DBTablesText and DBTablesXML; Type 1 new model, 2 add to the open model.
  - SAP2000: no ImportFile or ExportFile in cFile; File.OpenFile imports .s2k / .$2k, .xlsx / .xls and .mdb.
  - No DXF, DWG, IFC, CIS/2 or SDNF import in any of the three APIs (GUI File > Import only): the action refuses
    them before any call.
  - Measured: every kind ETABS / SAFE export imports back with the same objects; SAP2000 opens its .$2k / .s2k.
    ImportFile answers 0 for a DXF or IFC passed as TextFile (and for FileType values outside the enum) and builds
    nothing, so the action reads the model back and fails when it is empty. SAFE's OpenFile answers 0 for an .f2k
    and opens an empty model. add_to_model is ETABS only: SAFE 24 never returned from Type 2.
- Table files (tests/diag_table_files.py, tests/live_table_files.py, all checks pass in ETABS 24, SAP2000 27.1 and
  SAFE 24, 18 Dec 2026): the last DatabaseTables file calls and File.ExportFile.
  - export_table_files (new, read): per table, the program's own CSV file (GetTableForDisplayCSVFile, results
    tables with the cases / combinations asked for and the user's selection put back), XML
    (GetTableForDisplayXMLString, schema optional) or the editable CSV (GetTableForEditingCSVFile); the whole model
    as .e2k / .f2k, Excel, Access, text or XML tables (File.ExportFile, ETABS / SAFE); or the tables opened in Excel
    on the screen (ShowTablesInExcel; not run live, it opens Excel on the desktop). Measured: ETABS 24's text export
    renames the open model to the .e2k (the other kinds keep its name); the answer says so and how to save it back.
  - import_table_csv (new, edit): SetTableForEditingCSVFile + ApplyEditedTables. The file replaces the whole table.
    Measured on all three: a file without the table's name field is applied with one import error and still deletes
    rows, so the header is checked first, rows the file leaves out are deleted only with allow_row_deletion, dry_run
    lists names added / kept / deleted, the pending edit is cancelled on refusal and the table is read back. ETABS /
    SAFE write display names in their editing CSV header ('Is Auto Load' for IsAuto): both spellings are taken.
  - Measured, SAFE 24: GetAvailableTables answers 1 after AreaObj.AddByCoord until the model is saved (every table
    action needs a saved model there).
- Code audit fixes (18 Dec 2026; tests/test_audit_1218.py, 9 tests):
  - import_table_csv: rows are matched on a composite row key (the shortest run of leading fields that makes every
    row unique), not the first field only. A file that dropped one row of a table keyed by Story + name passed the
    deletion guard and the whole table was replaced. Deletions, additions, kept rows and the read-back use that key;
    a file that leaves out a key field is refused; the answer names row_key_fields.
  - export_table_files with format model_file (ETABS renames the open model to the export) or excel_window (opens
    Excel) is now an edit: refused on the read tool in split mode, run in edit scope and written to the change log.
  - import_model_file: a failure found after the open model was replaced is answered as NotKeptAsGiven with
    applied: true (it was a plain refusal), and the hint says the earlier model was closed.
  - Program windows this server hid (connect visible:false or window:"hide") are shown again at shutdown, so a
    running program is never left invisible with an unsaved model; it is not closed.
  - Display selection for results-table exports: refused when the current selection cannot be read, put back
    without masking the real error on failure, and its warnings now reach the answer.
  - A request withdrawn with notifications/cancelled gets no reply (the SDK sent an error with code 0); the
    transport releases its slot so the id can be reused.
  - The table CSV separator cannot be a quote or a line break; the shared table reader is no longer swapped out
    during a selected-results read.

## 0.35.0 - 2026-12-08

Gemini audit of 0.34.1 (8 Dec 2026, copy folder "CSI MCP - Gemini") merged, and Gemini support added. Record with
what was taken, changed and left out: docs/AUDIT_CHANGE_RECORD_2026-12-08.md. Offline 211 passed + 1 skipped
(tests/test_audit_gemini.py is new). Not yet run against a Gemini client.

- Gemini support (Gemini CLI and Antigravity), like Claude Desktop and Codex:
  - `--gemini` serves the read / edit pair (`etabs_read` / `etabs_edit` ...) with short descriptions and a plain
    input schema (`action` text, `params` object; no `anyOf`, no `additionalProperties`). Unknown top-level
    arguments are still refused when the tool is called.
  - install.bat / `--configure-clients` / uninstall.bat handle Gemini CLI (`~/.gemini/settings.json`, or under
    `GEMINI_CLI_HOME`; when the file exists or `gemini` is on PATH) and Antigravity
    (`~/.gemini/config/mcp_config.json` when that folder exists, and the IDE's earlier
    `~/.gemini/antigravity/mcp_config.json` when that file exists). Each file is backed up and merged; the old
    `csi` entry is removed.
  - Call timeout written with the entry: 1800 s, the server's own limit for analysis, design and reports
    (`"timeout": 1800000` for Gemini CLI, whose default is 600 000 ms; `"timeoutSeconds": 1800` for Antigravity,
    whose default is 180 s). A value already set by the user is kept.
  - setup_server.bat writes gemini_config_snippet.json; install.bat writes one next to the installed exe.
- Fixed (SAP2000 cables): assign_cable_loads sent lists to CableObj.SetLoadTargetForce and SetLoadDeformation,
  whose values are plain numbers in the type library (never run live); local_1 / local_2 / local_3 distributed
  loads were sent with CSys "Global" and now go with "Local". tests/live_825.py covers them from the next run.
- Server and transport:
  - A tool error whose details hold NaN / infinity or a non-JSON object is answered as valid JSON (null / text)
    instead of failing while the reply is written; a reply that cannot be written is answered -32603 and the
    server keeps running; an oversized error reply is replaced by a short one.
  - JSON-RPC batches (2025-03-26): an id used twice in one batch is refused; notifications no longer hold part of
    the batch's reply budget.
  - `--configure-clients=<command>` (with "=") prints to the console like the spaced form.
  - A queued call cancelled by something other than the client no longer leaves its request waiting for ever.
  - change_log.jsonl: NaN / infinity written as null; the three editions write it one at a time (a 2 s wait; the
    line is written anyway if the lock cannot be had).
  - JSON exports (get_object_assignments, export_model_snapshot): NaN / infinity written as null.
- Checks before a model is unlocked:
  - delete_loads: strain_components checked (frame names, area 1 - 9; an empty list is refused);
  - define_special_function: each point is [time, value];
  - set_load_case_options: min <= max for substeps and iterations; the modal combination must be readable before
    the edit starts;
  - define_code_spectrum / define_special_function / define_section_cut: a name list that cannot be read stops the
    action (it was taken as "no such name yet");
  - delete_results: a lock state that cannot be read stops the action (it was taken as "not locked");
  - define_code_spectrum: true / false, NaN and infinity are refused as numbers; a later optional parameter given
    after an omitted earlier one is refused with a clear message;
  - set_solver_options: an unknown solver / process code in the model is also reported by dry_run;
  - cracked-analysis loads and generalized-displacement points refuse NaN / infinity;
  - define_frame_section general: unknown keys in general_properties are named.
- Read-backs:
  - set_area_section_design: the covers given, and the notional size value when given, are compared with what the
    program kept (NotKeptAsGiven);
  - set_load_case_options: the eigen tolerance is compared;
  - assign_coupled_springs / assign_area_overwrites: a shorter array read back is a difference;
  - design_operations: set_design_section that cannot be read back is reported; the target list compared is the
    operation's own;
  - get_detailing_results: a name given twice is read once.
- Not taken from the audit: refusing 'Median' as the start section of a wall auto-select list (it is the default of
  SetWallAutoSelectList in the ETABS and SAFE type libraries; the read-back already reports what the program
  kept); `"env": {"CSI_MCP_SPLIT": "1"}` in the Gemini entry (`--gemini` already gives the two tools); the
  non-blocking lock around the change log (it would drop a log line whenever two editions logged together).

## 0.34.1 - 2026-12-07

- install.bat / uninstall.bat find Claude Desktop's settings in %LOCALAPPDATA%\Claude-Data\anthropicpbc.claude_<id>
  (and any Claude-Data or Packages folder whose name holds "claude"), not only Claude-Data\claude_<id>. On a second
  PC install.bat said "Claude Desktop: not installed for this user" because of this. The file is created in that
  folder if the app has not written it yet.

## 0.34.0 - 2026-12-07

API vs MCP gap, Tier 1 and 2 (roadmap 8.21 - 8.27; project doc csi-mcp-api-gap-2026-12-07). Every value comes
from the designer; every edit reads back. Live tests: tests/live_821.py, live_822.py, live_823.py, live_825.py
(run_live_821_822.bat runs all of them, about 12 minutes).

- 8.21 Section library and auto-select:
  - define_frame_section: 21 more shapes - double angle / channel, trapezoidal (S), cover-plated I, cold-formed hat,
    Z (and box, I, L, pipe, T in S), hybrid I (S), concrete box / cross / L / pipe / tee, plate, rod, steel angle /
    tee (E F). Double angle `width` is the overall width of the pair. ETABS / SAFE tubes use SetTube_1 (corner
    radius) and fall back to SetTube.
  - define_area_section: ribbed and waffle slabs (overall depth, stem widths, rib spacing, rib direction).
  - define_auto_select_list (steel E S F; aluminum / cold-formed S; wall E F - a wall type is created first, as
    SetWallAutoSelectList refuses a name that is not a wall section).
  - set_area_section_design: shell rebar layout and covers; SAP2000 notional size.
  - get_frame_sections reads every new shape (including auto-select lists); ribbed / waffle read back.
- 8.22 Load-case completeness and results output:
  - set_load_case_options: response-spectrum eccentricity (E S F), diaphragm eccentricities, damping overrides /
    interpolated damping, modal-combination parameters (S), eigen parameters, nonlinear solution control, hinge
    unloading and target force, direct-integration / FNA solution control, motion type and directional factors (S).
    Options are checked against the case type. Hinge unloading reads 0 in all three programs after a set: not
    compared, the answer says so.
  - get_results: base_reactions_centroid; base reactions about a reference_point (computed from the global
    reactions, as ETABS / SAFE ignore SetOptionBaseReactLoc).
- 8.23 Section cuts: define_section_cut by group or quadrilateral (analysis / wall / spandrel / slab cut, result
  point, side, local axes), delete; get_results section_cuts. Checked: cut shear H and moment H (L - z) of a
  cantilever in all three programs.
- 8.24 Design depth:
  - design_operations: reset overwrites (E F; SAP2000 refused - its confirmation box blocks the call), set design
    section / back to the analysis section, stop auto-selection, target displacements and periods. Design actions do
    not unlock the model. SAP2000 27.1 GetTargetPeriod fails after a good set: the answer carries read_back_note.
  - get_design_results: joint results (S), spandrels (E), slab span definitions (F).
- 8.25 Detailing (E F): run_detailing (start / clear), get_detailing_results (summary, frames, slabs; bar summary by
  size). OPEN: ETABS 23.3.2 made no detailing for the API-built test frame (GetDetailingAvailable False after
  StartDetailing, 30 s); the tool says so. To be confirmed on a model detailed in the program.
- 8.26 Functions: describe_code_spectrum / define_code_spectrum (every FuncRS code of the program, parameters from
  the type library; read back from Func.GetValues), define_special_function (S: from file, periodic sine / cosine /
  ramp / sawtooth / triangular / user periodic).
- 8.27 Object completeness: delete_loads, reset_modifiers, set_material_damping, assign_coupled_springs (21 terms),
  assign_frame_extras (S end skew / fireproofing / load transfer; E F column splice), assign_area_overwrites (S
  thickness and offsets per point or joint pattern), assign_cable_loads (S), connect_points (S, on the given points
  through the selection), select_objects previous (E S F), supported_points / parallel_to_axis / parallel_to_line
  (S).

CSI API facts (live, 7 Dec): SAP2000 GetModifiers fails once none are assigned; EditPoint.Connect / Disconnect act on
the selection (the arrays are outputs; Connect also needs the connected objects selected); AreaObj.SetThickness / SetOffsets type 1 = joint pattern, 2 = per point;
ETABS Detailing.GetDetailingAvailable answers a bool.

## 0.33.0 - 2026-12-05

Behaviour changes:
- The tool description lists every action by name with one line and no parameters (14,400 - 17,900 characters per
  edition, from 37,000 - 48,000): call `help` with `topic` (or `topics`, up to 10 names) before the first use of an
  action.
- 15 actions that take no length, force or temperature values no longer accept `units` (a call that sends it gets a
  parameter error naming the field).
- A read-back that differs after an edit answers error_type NotKeptAsGiven with `applied: true`; a CSI call that
  fails inside an edit carries `edit_may_be_partly_applied: true`.
- Automatic table exports are named `<table>_auto_<time>.csv` and removed after 30 days; snapshots keep the newest
  20 per model (CSI_MCP_KEEP_EXPORT_DAYS / CSI_MCP_KEEP_SNAPSHOTS, 0 = keep all).

- Open items of the 5 Dec audit:
  - Tool description (M4 of 30 Nov): names and the first sentence of each summary only; `help` takes `topics` (several
    actions in one call) and now shows the fields of object parameters (`points: [{xyz, name}]`, releases, stages
    ...) with their descriptions, defaults and allowed values - before, `help` said "points to add" and the shape
    was learnt from validation errors (34 actions). docs/ACTIONS-*.md list those fields too.
  - Retention (safety.py): change_log.jsonl rotates at 10 MB (five older files kept); automatic exports older than
    CSI_MCP_KEEP_EXPORT_DAYS are removed (only files named ..._auto_<time>; exports that were asked for, reports
    and output_path files are never touched); _csi_mcp_snapshots keeps the newest CSI_MCP_KEEP_SNAPSHOTS copies of
    each model; the installer keeps the newest 5 backups of each client settings file.
  - server/requirements.lock: the exact versions of the build environment; build_package.bat installs from it.
  - install.bat writes RESULT=PARTIAL (and waits for a key, exit code 2) when the server was installed but a
    client's settings could not be changed; it wrote RESULT=OK.
  - CSI_MCP_PROGRAMS naming no known program stops the development server with a message instead of serving no
    actions.
  - tunnel-client flags (L6 of 30 Nov): --mcp.command, --mcp.stdio-send-initialized-notification and
    --health.listen-addr (port 0 allowed) agree with OpenAI's tunnel-client configuration reference; how it splits
    the command string and which folder it starts it in is not documented - tests/tunnel_check.py on the laptop.
  - One `_inv` (model_read) instead of four copies; program_specific had two tolerance helpers with one body.

- set_design_settings `add_default_combinations: true` (only when the designer asks for the program's default
  combinations): RespCombo.AddDesignDefaultCombos for steel / concrete (E S F) and aluminum / cold-formed (S);
  AddDesignDefaultCombos_1 for composite beam / column (SAFE 23.3, ETABS 23.3.2; ETABS 23.2 is refused with a hint).
  The answer lists the combinations the program added, or says it added none.
- Audit 30 Nov, lows:
  - L2: `units` removed from define_load_pattern, define_function, define_combination, delete_objects, create_links,
    define_diaphragm, assign_pier_spandrel, define_solid_property, define_staged_construction, define_vehicles,
    define_moving_load_case, assign_area_wind_pressure, assign_design_procedure, assign_point_local_axes,
    assign_area_edge_constraint (it was accepted and had no effect). assign_frame_hinges keeps it (table values).
  - L3: select_objects takes `dry_run`: the request is checked and the answer says what would be selected and
    whether the current selection is cleared; the selection is not touched (ETABS / SAFE list the objects their
    emulated property / box / plane selection would pick).
  - L4: exports, reports and templates are refused in hidden folders of the user profile (.claude, .codex, .ssh ...).
  - L5: build_model_from_spec `write_template` and the long get_object_assignments export go through the same path
    checks and staged (atomic) writes as the other exports; the template's dry run checks the destination.
  - L6 (tunnel-client flags) still open: needs `tunnel-client run --help` on the laptop.
- tests/diag_shearwall_code.py (run_diag_shearwall_code.bat): whether ETABS lets a shear wall design code be set
  through its tables (DesignShearWall has no SetCode in 23.2 or 23.3.2).

- Third Claude audit (5 Dec, of this tree; protocol probes, a check of every CSI call against the type-library
  dumps, a fuzz of all actions on the fake model):
  - assign_area_wind_pressure read the pattern's automatic wind code through LoadPatterns.AutoWind.GetAutoCode,
    a method none of the three programs has, so `pattern_auto_wind_code` was always null; it is
    LoadPatterns.GetAutoWindCode. tests/test_audit_1205.py now checks every literal "Interface.Method" label
    against docs/api.
  - set_design_settings refuses a setting the design kind has no API call for (design_groups for concrete frame
    design, which has no SetGroup in any program; code for slab / shear wall design ...) before anything is
    written. It used to stop part-way with an AttributeError after the settings before it had been applied.
  - new_model `file_path`, build_model_from_spec `spec_file` and `save_as`, edit_database_table `rows_file` and
    get_analysis_log `model_path` go through the same path rules as every other path parameter (~ and folder
    variables expanded, made absolute). new_model checked "exists" on the path as typed while the program saved
    it, so for a relative path the overwrite check and the save could mean different files.
  - A read-back that differs after an edit is answered as error_type NotKeptAsGiven with `applied: true` in the
    37 places that raised it as a plain validation error ("Read back differs ..."), like the edits that report
    `not_kept_as_given` (new CSIReadBackError; still a CSIValidationError for callers that catch one).
  - A CSI call that fails inside an edit (not a dry run) carries `edit_may_be_partly_applied: true` and a note:
    what the call handled before the failure may already be in the model.
  - delete_objects: when a delete fails the answer lists what is already gone (`deleted_names`, `not_deleted`);
    frames / areas / links ... that are still in the model after the program answered 0 are an error, no longer
    listed under the reason for connected points.
  - set_analysis_options: the dry run asks for allow_unlock for floor_mesh on a locked model as the real call
    does; an empty active_dof list is refused; active_dof and run_cases are compared with what the program reads
    back (not_kept_as_given).
  - Server: a call cancelled while the program is working on it by anything other than notifications/cancelled
    is remembered like an ignored cancellation (later calls answer Busy, then the note). Blank lines between
    frames are skipped instead of answered with a parse error. A lost connection during an edit says to call
    connect. Exports are refused as dot-files directly in the user profile (e.g. ~/.claude.json), as in its
    dot-folders. run_analysis reads the solver log as get_analysis_log does (latin-1).
  - Name checks build their set once (they rebuilt it per name: slow with thousands of names in a large model).

## 0.32.0 - 2026-11-30

Audit release. Behaviour changes: opening a model while one is open needs `discard_open_model: true`; Save As onto
another existing model needs `overwrite: true`; an edit the program did not keep as given is a tool error.

- Fourth ChatGPT audit (30 Nov, of this unreleased tree; its record: docs/AUDIT_CHANGE_RECORD_2026-11-30.md) merged,
  and a second Claude audit of the whole server:
  - An edit whose read-back differs from what was asked is now a tool error (`error_type` NotKeptAsGiven,
    `applied: true`, the receipt kept) instead of a success with `not_kept_as_given` inside it; build_model_from_spec
    stops at such a step (Action.execute, used by dispatch and the spec build).
  - open_or_save_model / connect: opening a model while the program has one open needs `discard_open_model: true`
    (File.OpenFile closes the open model without saving and without a question; new_model already asked for this).
    Save As onto another existing model file needs `overwrite: true` (File.Save replaced it silently); saving in
    place and to a new file are unchanged. build_model_from_spec checks `save_as` before it builds.
  - call_api_read no longer reaches GetTableForDisplay* / GetTableForEditing* (they went round the table actions'
    checks, e.g. the SAP2000 energy-table guard); empty path segments refused; arrays cut before conversion.
  - define_nonlinear_link_property / set_link_property_options and define_cracked_load_case: a failed name-list
    read is an error, not an empty model; names compared without letter case; the cracked case's initial case is
    compared in the read-back.
  - JSON-RPC batches only when 2025-03-26 was negotiated (later revisions removed them); the replies of a batch
    share one 8 MiB frame (a reply is kept while room is left for every member still to answer).
  - Busy watchdog: the time limit counts from when the program started on a call, not from when the call was queued
    behind another one; the note on an earlier cancelled call is no longer lost when the next call is answered Busy.
  - run_analysis does not read a solver log over 16 MiB for its summary.
  - tests/run_regression.py: a missing suite, a non-zero exit code, a log that was not rewritten or a last RESULT=
    line other than RESULT=OK fail the run; it stops after a timeout. tools/cleanup_test_scratch.py no longer stops
    processes (a recorded PID can belong to the engineer's own CSI session by now); it refuses to delete while one
    may be running, checks every target is inside tests\results, and reports what it could not delete.
  - Live tests that save over their own scratch file or reopen a model pass the new flags.

- ETABS shear wall design: ETABS 23.2 and 23.3.2 have no DesignShearWall.GetCode / StartDesign (measured on CSI's
  wall examples and the 23.3.2 type library). The code is now read from the 'Shear Wall Design Preferences - <code>'
  tables (one per wall type: concrete, masonry, composite) instead of refusing with "No design code is set";
  run_design kind shear_wall refuses with the way to run it in ETABS (Design > Shear Wall Design > Start Design),
  after which get_design_results reads the results.
- SAP2000 energy tables are no longer read through the API: SAP2000 27.1 opens a blocking 'Error in recovering Group
  Energy results' box on 'Element Nonlinear Energy By Group' (CSI cable example 7-001) and the call waits for a click.
- ETABS 23.3.2 checked (tests/run_diag_etabs_2332.bat): only cCombo.AddDesignDefaultCombos_1 and the KDS 14 20 00:2022
  concrete preference interface are new; concrete shell design, grounded links and uniform-to-frame loads are still
  refused - the messages name both versions.
- V6 (29-30 Nov): all 591 remaining CSI examples run through the MCP; published values matched in the right design /
  summary column for ETABS 246, SAP2000 249, SAFE 204 values (results in the project notes). Afterwards the CSI
  Solved Examples and every test built on them (V1-V6 verification, live_820, live_crack, live_diagrams) were removed
  at the user's request; tests/run_regression.bat runs the remaining live tests in turn.
- tools/cleanup_test_scratch.py (tests/run_cleanup_tests.bat, dry run run_cleanup_tests_check.bat): removes test
  scratch in tests\results.

## 0.31.0 - 2026-11-29

Cracked slab analysis (ETABS / SAFE), roadmap 8.16 batch 3 (SAP2000 analysis examples) and SAP2000 frame design
examples. Tested live 29 Nov: live_crack, run_verify_v3b (batch 3) and run_verify_v4_sap.
- set_cracking_analysis_options and define_cracked_load_case (module cracked.py, ETABS and SAFE). The API has no
  setters for either, so both go through the program's own tables (diag_crack):
  - 'Analysis Options - Cracking Analysis Options': reinforcement source Quick (bars and spacings) or User and
    Designed, and the minimum tension / compression ratios;
  - 'Area / Frame Assignments - Floor Cracking': which floors and beams crack;
  - 'Load Case Definitions - Nonlinear Static': CrackedOpt Short Term / Long Term, with the designer's creep
    coefficient and shrinkage strain (User Specified).
  Every value comes from the designer; dry_run, snapshot and read-back as usual.
- Measured (diag_crack2):
  - ETABS 23.2 considers no floor for cracking until it is set considered: a cracked case then equals the linear one.
  - SAFE 23.3 considers every floor. It accepts an imported "No" but keeps nothing, so not_considered is refused there
    with that reason.
  - Results: get_results joint_displacements for the case; cracked stiffness factors in 'Shell Element Cracked
    Section Modifiers'.
- live_crack (SAFE, on a copy of CSI's Example 16, S16.FDB: b 0.3 m, h 0.65 m, span 8 m, w 17.1 kN/m):
  - The example's own cases give 13.30 / 24.08 mm in SAFE 23.3. CSI's PDF gives 13.55 / 24.51 mm and the independent
    values are 14.4 / 23.9 mm. This -1.8 % is KNOWN: it comes from the program version.
  - The cases made by the MCP give 13.44 / 24.34 mm. They keep the program's default iteration controls
    (tolerance 1E-4), where the example's cases use 1E-5.
  - The cracked stiffness factors go down to 0.31.
- live_crack (ETABS, the same slab as a floor with the example's bars): 12.89 mm short term (hand 14.4 mm) and
  21.98 mm long term. The linear value is 4.25 mm (gross section, hand 4.43 mm).
- V3 batch 3 (8.16, roadmap gap list): 403 published values from SAP2000_Verification.xls, on copies of 112 SAP2000
  models. Result: 401 MATCH, 2 CLOSE and 0 DIFF. The 2 CLOSE values are solid tip axial displacements published
  as 2.96e-05 / 2.92e-05, where the program gives 2.965e-05 / 2.915e-05.
  - Coverage: mesh convergence (1-014, 1-016, 1-029b), shells 2-001 to 2-019 (patch tests, MacNeal-Harder beams,
    plates, Scordelis-Lo roof thick, hemisphere, plate modes, pressurised cylinder, cooling tower, thermal stress,
    orthotropic plates, large displacement), planes 3-001 to 3-003, solids 5-001 to 5-011, and damper link time
    histories 6-005.
  - Fixed on the way:
    - The harness used no tolerance for values printed with an exponent, such as 1.7e-06; it now takes the printed
      decimals.
    - SAP2000 joint results are given in the joint's local axes: hemisphere joint 9 is turned 90 degrees, so its
      local U1 is global Y.
    - The plate centre is read at the centre joint: the largest deflection is not always there.
  - New harness selections: averages over joints, and element stress rows at a joint.
- V4 (SAP2000): run_verify_v4_sap.bat runs CSI's SAP2000 frame design examples through the design actions, with
  values from SAP2000_Verification_CFD / SFD.xls:
  - concrete beams: As and Av/s, for ACI 318-08 / 11 / 14, AS 3600, BS 8110, CSA A23.3-04 / 14, EN 2, IS 456,
    NTC 2008, KBC 2009, RCDF 2004, NZS 3101, SS CP 65 and TS 500;
  - concrete columns: D/C;
  - steel: D/C for AISC LRFD-93 Ex002 and NTC 2008 / 2018 Ex001.
  KNOWN: for EN 2-2004 Ex002, SAP2000 27.1 reports a column D/C of 0.652 against CSI's 1.006, using the example's own
  combination.
- V5: run_v5.py now also runs live_817, live_818, live_819, live_820, live_crack and verify_v4_sap.
- Fix found by the V5 run: set_area_mesh in ETABS failed with "'MeshP' object has no attribute 'load_type'" - the 0.25.1 audit merge had put the uniform-to-frame read check of assign_area_load into the ETABS mesh function; moved back (offline test added).
- Measured in the V5 run: SAP2000 27.1 refuses concrete shell design (StartDesign returns 1) when it runs with its window hidden; the same model designs with the window shown. run_design now says so; V5 runs live_820 visible.
- V5 full regression (29 Nov, 29 suites, 57 min): all live tests OK after the two fixes above; V1 238 / 238, V2, V4 (ETABS, SAFE), V4 SAP2000 50 MATCH + 1 KNOWN, V3 575 checks: 571 MATCH, 3 CLOSE, 1 KNOWN.
- Help index kept under its 40,000-character limit: the ETABS note in define_advanced_load_case was shortened.

## 0.30.0 - 2026-11-29

Roadmap 8.17 (links), 8.20 (design) and follow-ups. Tested live 29 Nov: live_817 (links, against hand values) and
live_820 (design, on copies of CSI's own verification models).
- define_nonlinear_link_property (module links817.py, ETABS and SAP2000): dampers (exponential, bilinear, friction
  spring; linear exponential in SAP2000), plastic (Wen), multi-linear plastic (kinematic / Takeda / pivot), rubber
  isolator, friction isolator, tension / compression friction isolator; effective stiffness / damping for linear cases.
  Live: multi-linear plastic U1 = 0.055 for F = 15 (0.01 + 5 / 111.1), plastic Wen U1 = 0.0600, linear case with
  k_eff 500: 0.03 (both programs). Type codes measured: damper 2, Wen 5, rubber 6, friction 7, multi-linear plastic 9,
  T/C friction 10, linear exponential 12, bilinear 13, friction spring 14.
- Triple pendulum isolators refused: SAP2000 27.1 PropLink.SetTriplePendulumIsolator returns 1 for every input tried
  (diag_817, seven variants).
- set_link_property_options (E S): weight, mass and rotational inertia (live: self-weight reactions 2 = W, assembled
  mass 0.4 = M in both programs), P-delta parameters, line / area spring "defined for" length / area.
- assign_link_load (SAP2000): link deformation load and target force, read back. Measured: SAP2000 27.1 stored a
  deformation load on a two-joint linear link but a linear static case did not apply it (free end moved 0) - said
  in the tool's description.
- Design kinds composite_column (ETABS / SAFE) and concrete_shell (E S F): set_design_settings shell_design_request
  {name, groups, combinations}; get_design_results reads the program's summary tables.
  - Composite column results come from 'Composite Column Summary - <code>': DesignCompositeColumn.GetSummaryResults
    returns no frame names and zero / wrong ratios (diag_820). Live, AISC-360-22 Example 001: ratio 0.47 = 172.8 / 368
    (CSI 0.4696). Example 002 (tension): the model's Pu is the PDF's 71.2 kips but ETABS 23.2 reports 0.076 = Pu / 936,
    twice CSI's published phiPn 468 - a KNOWN program difference, reported as the program gives it.
  - Concrete shell, SAP2000 ACI 350-20 Example 001: a joint with As1Top 0.1933, As2Top 0.0606, As1Bot 0.1738, As2Bot 0
    in2/in (CSI 0.193 / 0.061 / 0.174 / 0.000). The design request lists come back with a leading None (count n,
    n + 1 items) - handled.
  - ETABS 23.2 DesignConcreteShell.StartDesign returns 1, also on CSI's EN 2-2004 Example 001 after a clean analysis:
    run_design refuses it with that reason; results can be read once the design is run in ETABS.
- Follow-ups: SAP2000 area strain components 4-6 = curvatures 11 / 22 / 12 now offered (diag_fu30: k L^2 / 2 = 0.008
  on cantilever strips; 7-8 transverse shear had no effect, not offered). ETABS frame added mass confirmed not
  assembled even with free beam ends (documented). ETABS linear link U3: GetLinear answers 0 although SetLinear
  stored it (diag_817b: the 'Link Property Definitions - Linear' table shows the value) - define_link_property now
  reads U3 from that table in ETABS, so U3 springs no longer fail their read-back.
- assign_link_load target force read-back fixed (one argument too many).

## 0.29.1 - 2026-11-29

- run_analysis now reports the solver log's warnings (`analysis_log`: count, first messages, negative eigenvalues)
  when the log is not clean, e.g. "the structure is unstable or ill-conditioned". Every case can still finish on such
  a model, so the answer no longer stays silent. Its description also says that a visible program can stop on warning
  messages that someone must close.
- assign_special_load refuses solid_temperature with the measured reason. SAP2000 27.1 stores a solid temperature
  load set through the API (return code 0), but every analysis then stops on the message "Error in creating Analysis
  Model - Solid Load Assigns" (diag_818: with and without auto mesh, with a joint pattern, with a thermal
  coefficient; reported by the user from the 0.29.0 live test). Pressure, springs and meshing on solids are clean.
- live_818 models made stable: the solid on surface springs runs with translations only (the spring links added
  rotations a solid has no stiffness for, and SAP2000 stopped on warning messages during the 0.29.0 test, reported by
  the user); the ETABS / SAFE added-mass model is fixed, not pinned (a frame pinned at both ends can spin about its
  axis).

## 0.29.0 - 2026-11-29

Roadmap 8.18: assignments and loads the CSI verification examples use (module sap818.py). Tested live 29 Nov:
live_818 (38 hand checks in SAP2000, ETABS, SAFE: tip U3 0.002952 with a root spring, line spring settlement 0.025,
P-delta string sag 0.098 vs 0.1, orthotropic plane stress S11 1000, asolid U3 -4e-5, solid on springs 0.010004).
- assign_frame_advanced: partial fixity (end release springs, E S F); line springs, P-delta force (tension
  stiffening) and automatic subdivision (SAP2000).
- assign_added_mass: mass per length on frames, mass per area on areas (E S F).
- set_material_orthotropic: E1-E3, nu12 / nu13 / nu23, a1-a3, G12 / G13 / G23 (E S F).
- define_plane_section: plane stress / plane strain / asolid sections (SAP2000).
- assign_solid_properties: solid local axes, automatic mesh, surface springs (SAP2000).
- assign_special_load: pore pressure (areas / solids), rotate (asolids), solid surface pressure and temperature (x a
  joint pattern), link / solid gravity multipliers (SAP2000).
- assign_link_local_axes (E S F); get_results area_stresses_plane (SAP2000 plane / asolid stresses).
- Measured: SAP2000 orthotropic lateral strain uses E2 (eps22 = -u12 s11 / E2); GetPDeltaForce answers return code 1
  with the forces (read raw); GetAsolid answers arc 0.25 whatever was set (arc reported as not confirmed); solid
  surface springs need SpringLocalOneType 2 (normal to face); ETABS 23.2 leaves a frame's added mass out of the
  assembled joint masses; SAFE assembles vertical mass only.

## 0.28.0 - 2026-11-29

Roadmap 8.19 (results the API has that get_results did not read) and design forces. Tested live 29 Nov (live_819):
- Layered shell cantilever strip under a pure tip moment (all three programs): layer |S11| max 1183.0127 kPa = M0 z / I
  at the outer integration point (z = 0.05 + 0.05 / sqrt 3); absolute tip U3 = relative (static case).
- Modal load participation (SAP2000, ETABS): cantilever with a tip mass, acceleration UX static and dynamic 100 %.
- Design forces (SAP2000, ETABS): 8 m beam, w 20 kN/m, AISC 360-16 with C1 (test values): |M3| 160.000 = w L^2 / 8,
  |V2| 80.000 = w L / 2. ETABS names the rows 'C1 - 1' (the combos filter accepts both forms).
- Panel zone forces / deformations answer rows (SAP2000, ETABS; read only).
- First run found: SAP2000 27.1 AreaStrainShellLayered returns the layer stresses, ETABS / SAFE return code 1 - so
  area_strains_layered is not offered; ETABS design-force combination names - filter fixed.
- get_results new types: joint_displacements_absolute (JointDisplAbs), area_stresses_layered
  (AreaStressShellLayered: per layer and integration point), panel_zone_forces /
  panel_zone_deformations (PanelZoneForce / PanelZoneDeformation), section_cuts_design (SectionCutDesign: P V2 V3 T M2
  M3), modal_load_participation (ModalLoadParticipationRatios: static / dynamic % per load item); all three programs.
  Not added: JointRespSpec (needs a named set), StepLabel (SAP2000) and layered shell strains (see above).
  section_cuts_design is checked offline only (no section cut in the live models).
- New action get_design_forces (module design_forces.py): DesignResults.DesignForces - beam / column / brace forces at
  the design stations per design combination (E S F), pier / spandrel forces (E F); governing max / min, combination
  filter, CSV / XLSX.
- V3 batch 2 (test files, 29 Nov): 60 CSI example models, 176 checks - 174 MATCH, 1 CLOSE, 1 KNOWN (ETABS 03 UBC97 wind:
  ETABS 23.2's own table differs from the PDF); new selectors in verify_v3.py, inventory --v3,
  run_verify_inventory_v3.bat, run_verify_v3_recheck.bat.

## 0.27.0 - 2026-11-29

Roadmap 8.8, 8.12, 8.13, 8.16 (first part) and follow-ups. Written from the type libraries (docs/api/*.json), then
tested live 29 Nov on ETABS 23.2, SAP2000 27.1, SAFE 23.3: live_88, live_812, live_813, live_followups RESULT=OK;
verify_v3 16/16 MATCH; offline 140 + 1 skipped.
- Measured (live_88): link P = kL u and U1 = u, generalized displacement = u, step-load v_max 0.07349 and
  a_max 0.99986 (absolute = relative), assembled tip mass 100, shell joint forces add up to qA = 40 in all three,
  SAP2000 solid S33 -100 / SVM 100 and top-joint forces 100.
- Measured (live_812): AA 2020 tension D/C 0.13392 = max(P / (0.9 Fty Ag), P / (0.75 Ftu Ag)) with 6061-T6 Fty
  241316.5, Ftu 262000.8; AISI-16 D/C 0.21578 = P / (0.9 Fy Ag), Fy 344737.9, Ag 0.000747. The program adds its
  default combinations (DALM1 / DCLD1) when it designs. Code strings as SAP2000 names them: 'AA 2020', 'AISI-16'.
- Measured (live_followups): a mid-span lateral brace takes the steel D/C 1.4204 -> 0.4930 (SAP2000), 1.4083 -> 0.4921
  (ETABS).
- Fixes found live: get_results trims padded result arrays (SAP2000 AssembledJointMass returned 4 entries for 3
  rows) and reads assembled mass for named joints through group "All"; the result-call error shows array lengths;
  new frame shape cold_c (PropFrame.SetColdC; SAP2000 / ETABS, with lip_depth and corner_radius) because cold-formed
  design does not design tubes; set_solver_options accepts the negative codes new models hold (response file size
  -102399, threads -20); get_analysis_elements object types measured (1 point, 3 area); delete_results does not
  change the model lock (description fixed); ETABS refuses one-joint (grounded) links through the API - AddByPoint
  and AddByCoord both return 1 - so create_links now refuses them before editing, with a hint (two-joint link to a
  fully restrained point). Uniform-to-frame: ETABS / SAFE have only "Uniform Load Sets" tables - closed as not
  applicable. V3: 7-002 publishes combination COMB1; 7-003 publishes case POINT (measured).
- The original plan for each item follows.
- 8.8 get_results new result types: link_forces, link_deformations, link_joint_forces, joint_velocities,
  joint_accelerations, joint_velocities_absolute, joint_accelerations_absolute, area_joint_forces,
  assembled_joint_mass, generalized_displacements (E S F); area_joint_forces_plane, solid_stresses, solid_strains,
  solid_joint_forces (S). Layouts from the type libraries. New action define_generalized_displacement (E S F;
  GDispl.Add / SetPoint / GetPoint / GetTypeOAPI / Delete; module results88.py). Story forces stay a table
  (query_database_table): no typed call.
- 8.12 design kinds aluminum_frame and cold_formed_frame (SAP2000): DesignAluminum / DesignColdFormed have the
  DesignSteel calls, so get_design_settings / set_design_settings / run_design / get_design_results take them
  (code, combinations, groups, D/C per member). D1 unchanged: the code and combinations come from the designer.
- 8.13 (module analysis813.py): set_solver_options (E S F; Analyze.SetSolverOption_3 - solver, process, parallel
  runs, response file size, threads, stiffness case; only the options given change, all read back),
  delete_results (E S F; one case's or all results; allow_unlock when the model has results; case status before /
  after), get_analysis_elements (read; point / area elements in all three, link / solid elements in SAP2000 -> their
  objects and element points; no FrameElm interface exists in the type libraries).
- 8.16: tests/verify/verify_v3.py + expected_v3.py (local, git-ignored, not in the source zip like expected_v1.py):
  first V3 batch - SAP2000 cable examples 7-002 / 7-003 and multi-linear link 6-002 (published values from the
  example PDFs). tests/verify/run_v5.py (run_verify_v5.bat): every live test and verification in turn, one summary
  tests/results/v5_summary.txt. Still to add to V3: moving loads, staged construction, hinges / pushover, strips / PT.
- Follow-ups: ETABS one-joint links refused (see above); ETABS / SAFE divide_areas / merge_areas copy the area
  edge constraint (readable since 8.11; removed from not_copied); uniform-to-frame closed (see above).
- Tests: offline 140 + 1 skipped locally (test_027_*); fake model adds the new results, GDispl, DesignAluminum /
  DesignColdFormed, solver options, DeleteResults, PointElm / AreaElm.

## 0.26.0 - 2026-11-29

Roadmap 8.14 and 8.15, and JSON-RPC batches. Tested 29 Nov 07:35-07:42: offline 136 + 1 skipped (also in the
build), build_package RESULT=OK, run_exe_check ALL=OK (three exes 0.26.0), live_815 RESULT=OK (42 checks).
- 8.14 tools/gen_coverage.py: which CSI API methods each action uses, by static analysis of the server source
  (attribute chains resolved from SapModel through the type-library dump, "Collection.Method" strings given to
  api_call / _try, name_list / count with literal collections, module-level tables, class methods; an action uses
  what its handler and every server function it refers to use - over-approximates shared helpers, misses names built
  at run time). Writes docs/API_COVERAGE.md (per action), docs/api/coverage.csv (per method: libraries, used,
  actions) and the new column "used by MCP E / S / F" of docs/API_MATRIX.md. No COM needed;
  tools/gen_api_matrix.py runs it after a new type-library dump. First result: 117 actions use 441 of the 2478
  methods (ETABS 317 of 1338, SAP2000 369 of 2135, SAFE 282 of 1343). tests/test_coverage.py.
- 8.15 call_api_read (new module server/raw_api.py, hidden import added): read-only raw API. Without `method` it
  lists an interface's readable methods with their parameters (from the program's type library at run time) and its
  sub-interfaces; with `method` it calls one Get* / Count* method with the given inputs and answers the return code
  and the outputs by name (arrays cut at max_items, length given; direct values such as Count as `value`). The path
  is walked by interface properties only, so no Set / Add / Delete / Run method can be reached; methods writing a
  file (...File, CSV, XML, Export, Save, Print) are refused. Units per call. Kind read (ChatGPT read tool).
  Results (SapModel.Results) are not reachable this way - get_results / query_database_table cover them.
  tests/live_815.py (run_live_815.bat): RESULT=OK in SAP2000, ETABS and SAFE - typed listings with parameter
  directions (in / inout / out), FrameObj.GetSection(F1) -> PropName W1 named from the type library, Count = 3 as a
  value, GetNameList cut at 2 with total 3, LoadCases.StaticLinear.GetLoads, a point x 6 m / 6000 mm by units,
  SetSection / CSV-file / unknown path refused, F1 unchanged.
- Transport: JSON-RPC batches accepted (MCP 2025-03-26 servers MUST accept them; the server already answers that
  version when a client asks for it - see 0.25.1). Each member is handled as its own message; the replies go back
  as one array once every request of the batch is answered; a batch of notifications gets no reply; initialize in
  a batch, an empty batch or more than 64 members are refused. test_protocol_audit.test_batches.

## 0.25.1 - 2026-11-29

Third ChatGPT audit (on 0.24.0, report in docs/MCP_AUDIT.md, done in the `CSI MCP - ChatGPT` copy and tested there
on 0.24.0) merged onto 0.25.0. Taken:
- Geometry (geometry89.py): load getters are checked (status, count, array lengths) instead of read as "no loads" on
  failure; frame / area states are read before the model is unlocked; ETABS / SAFE join_frames refuses frames whose
  captured assignments differ or that carry end releases; merge_areas compares every captured assignment;
  divide_frames / divide_areas check the total piece count (5000) first, refuse a 1 x 1 division, stop at the first
  failed area and list the pieces made before it, and refuse a reused area name; the selection is saved before the
  model is unlocked (merge, expand / shrink, point coordinates); `not_copied` shows in the dry run.
- ETABS / SAFE uniform-to-frame area loads: GetLoadUniformToFrame and SetLoadUniformToFrame return -100 in ETABS
  23.2 and SAFE 23.3 (measured by ChatGPT, tests/results/audit-024-layout.txt in its copy). assign_area_load refuses
  uniform_to_frame there before unlocking; divide_areas / merge_areas stop on such areas unless
  allow_unverified_uniform_to_frame is true.
- Loads (loads87.py): assign_support_displacement and assign_area_wind_pressure answer as errors when the read-back
  differs (not_kept_as_given), support displacement also compares the coordinate system; strain / deformation /
  gravity compare the read-back with the request; deformation replace deletes only where the pattern is assigned and
  checks the delete; the wind-pattern check no longer passes when the pattern type cannot be read.
- Checked name lists (bridge.name_list) instead of "empty on failure" in cases86, grids810 (also define_constraint)
  and area_material; case type read strictly (GetTypeOAPI_1, else GetTypeOAPI); hyperstatic refuses unused fields;
  frequency sweeps need last >= first; define_grid_system applies a given 0 rotation (SAP2000 X / Y), refuses a
  rotated GLOBAL, compares rotations, visibility and bubble location on read-back, and refuses to change a grid
  system it cannot read; define_constraint reports a failed read-back and checks the name list after delete.
- server.py: on Windows the Win32 standard-output handle follows the redirected descriptor (native code writing to
  stdout no longer reaches the protocol pipe or an invalid handle - found with the ChatGPT tunnel).
- stdio_transport.py: the frame limit counts the line end; an undecodable id in an oversized frame no longer escapes
  the handler.
- Packaging: the source zip is built from a list of release files (tools/package_editions.py source_archive; the old
  robocopy copy also took tests\reference_models models, logs and snapshots); edition zips hold exactly their eight
  files; zips and exes are written atomically; build_package.bat no longer deletes dist (work files in build\).
- README: ChatGPT tunnel set-up steps. tests/live_86.py: a new scratch folder per run, `--hidden`.
- Tests: tests/test_protocol_audit.py (wire checks of every edition in Claude and ChatGPT mode, frame limit, failed
  read-backs, division limit, uniform-to-frame, grid rotation, tunnel launcher; native stdout check on Windows),
  tests/tunnel_check.py (manual, needs OpenAI tunnel-client).

Not taken (kept rejecting, as for the earlier ChatGPT audits): answering an initialize that asks for 2025-03-26 with
2025-11-25. The client's requested version is kept; test_protocol_audit expects that.

## 0.25.0 - 2026-11-28

Roadmap 8.11: assignments and selection. New module server/assign811.py; select_objects and delete_objects extended
(objects.py); modelling._targets reads groups for links, cables, tendons and solids. The API was probed in each
program first (tests/diag_811.py, diag_811b.py, diag_811c.py). Offline tests 116 -> 120.
- assign_lateral_bracing (ETABS, SAP2000, SAFE): point or uniform bracing of the top, bottom or both flanges at
  relative or absolute distances (always sent relative: ETABS / SAFE read absolute distances in the model's database
  units, e.g. mm, whatever the present units - measured); replace / delete in SAP2000 (DeleteLateralBracing) and
  ETABS (its DeleteLateralBracing returns 0 and deletes nothing, so the frames' rows are dropped from the 'Steel Frame
  Lateral Bracing - Point / Uniform' tables); SAFE adds only (no working delete, no such tables). Read back relative
  and absolute (relative x length).
- assign_frame_tc_limits (all three): compression / tension force limits (the programs store compression negative;
  given and reported as positive magnitudes), for nonlinear cases.
- assign_design_procedure: from_material / no_design (all), composite_beam (ETABS, SAFE). Measured codes: SAP2000 1 /
  2 (read 1 steel, 2 concrete, -9 no design); ETABS / SAFE 0 / 3 / 7.
- assign_panel_zone (all three): elastic from the column with a doubler plate, rotational springs, or a link property
  (ETABS, SAP2000); user local-axis angle; connectivity beams / braces (SAP2000 - ETABS / SAFE ignore it); delete.
  Measured: the connectivity and local-axis codes are zero-based (SAP2000 connectivity 0 beams / 1 braces; axis 0
  column / 1 user), not 1 / 2 as documented.
- assign_point_local_axes (SAP2000): angles a, b, c (ETABS / SAFE have no setter).
- assign_area_edge_constraint (all three): on / off (new ETABS / SAFE areas start on, SAP2000 areas off).
- select_objects: new modes property (frame / area section, material; link property ETABS / SAP2000; cable / tendon
  / solid property SAP2000), coordinate_range (box; include_intersections SAP2000), plane (XY / XZ / YZ through a
  point) and invert; the answer now lists the selected names. SAP2000 uses its SelectObj calls; ETABS / SAFE have
  none of them (measured), so the objects are picked from their own data (sections, materials, coordinates) and
  selected one by one - the answer says so.
- delete_objects: links (ETABS, SAP2000), cables / tendons / solids (SAP2000).
- tests/live_811.py (run_live_811.bat), against hand values:
  - tension-only braces (three pin-ended bars, H = 100 kN): linear AN / BN = +62.5 / -62.5 kN, CN = 0; nonlinear
    with compression limit 0: AN = 124.9998, BN = -0.0002, CN = -74.9998 (hand 125 / 0 / -75), the same numbers in
    SAP2000 and ETABS;
  - SAP2000 base rotated a = 90 deg: reaction in the point's local axes F1 = 0, F2 = 10.0000 kN (unrotated F1 = -10);
  - bracing (incl. absolute 1.5 m -> 0.25), replace / delete (SAP2000, ETABS), T/C limits, design procedure, panel
    zones, edge constraints and link deletion read back; selection by section, material, box, plane and invert gave
    the expected objects in all three.
- Found, not changed: ETABS 23.2 refuses a one-joint (grounded) link through LinkObj.AddByPoint (return code 1), so
  create_links in ETABS works for two-joint links only (to look into).
## 0.24.0 - 2026-11-28

Roadmap 8.6 (load cases), 8.7 (loads), 8.9 (geometry edits) and 8.10 (grid systems, constraints). New modules
server/cases86.py, loads87.py, geometry89.py, grids810.py; the API was probed in each program first
(tests/diag_86.py, diag_86b.py). Offline tests 108 -> 116.
- define_advanced_load_case: buckling, linear and nonlinear direct-integration time history (steps, Rayleigh damping
  by coefficients / periods / frequencies, Newmark / Wilson / collocation / HHT / Chung-Hulbert integration,
  geometric nonlinearity, initial case), nonlinear modal (FNA) time history (modal case, constant damping),
  steady-state and PSD (functions with phase angles, frequency range, added modal / specified frequencies, hysteretic
  damping) and hyperstatic (base case) load cases. SAP2000: typed calls. ETABS 23.2 has no setters for these
  (measured: the interfaces carry only GetLoads), so it goes through its 'Load Case Definitions - ...' tables (FNA
  damping in '... - Damping - Modal'); '... - Damping - Hysteretic' refuses every import, so ETABS steady-state
  cases keep the program's hysteretic damping (stiffness coefficient 0.05, read back) and hysteretic coefficients are
  SAP2000 only; its PSD table import turns the case into a steady-state case with the default function, so PSD is
  SAP2000 only; steady-state results are in the 'Joint Displacements' table (Real / Imag rows), not the results API.
  SAFE: hyperstatic only. Hyperstatic results: SAP2000 for any linear static base case; ETABS / SAFE run the case
  but report results only from tendon loads (no HYP rows for a base case without tendons, measured).
  Read back with the case type code (GetTypeOAPI_1) and the program's getters or table rows.
- define_function: steady-state and power-spectral-density functions (frequency, value) - SAP2000 FuncSS / FuncPSD,
  ETABS 'Functions - Steady State / Power Spectral Density - User Defined'.
- define_staged_construction: time_dependent_material (creep, shrinkage, aging) through
  StaticNonlinearStaged.SetMaterialNonlinearity, read back (ETABS, SAP2000).
- assign_support_displacement (all): ground displacements / rotations in a load pattern (PointObj.SetLoadDispl), with
  the joints where a value meets a free direction listed (no effect there).
- assign_area_wind_pressure (all): windward / other-face Cp in a wind pattern (refused on other pattern types; the
  program takes them on any pattern). SAP2000's SetLoadWindPressure_1 distribution codes are not documented and are
  not used.
- assign_strain_or_gravity_load (SAP2000): frame strain / curvature components (axial checked: P = E A e), area
  membrane strains 11 / 22 / 12 (the order of the other area components could not be confirmed, so they are not
  offered), frame deformations, gravity (self-weight multipliers on chosen objects).
- set_mass_source: SAP2000 keeps element self mass and additional masses together - additional masses alone read
  back off (measured), so that combination is refused with the reason and the read-back is compared in all programs
  (not_kept_as_given).
- divide_frames now in ETABS and SAFE (built from the typed calls: the frame keeps its first piece, new frames carry
  the rest with the section, releases split I / J, local axis, modifiers, insertion point, end offsets, material
  overwrite, groups, line spring, ETABS pier / spandrel, and the distributed / point / temperature loads split by
  distance). join_frames, trim_or_extend_frame, divide_areas, merge_areas, set_point_coordinates in all three
  (SAP2000 typed tools; ETABS / SAFE built from ChangeConnectivity, AddByCoord / AddByPoint / Delete, the move tool and
  the assignment getters and setters - what is copied is listed in each answer); expand_shrink_areas (SAP2000).
  Measured: ETABS deletes a deleted frame's free end points, judged on the connectivity as of the last view refresh
  (join reconnects, refreshes, then deletes); SAP2000's area merge keeps a corner that lies on a straight edge.
- define_grid_system (all): origin, rotation and grid lines (an axis given replaces that axis's lines; SAP2000 also Z
  lines and rotations about Y / X - its grid systems are coordinate systems), or delete. ETABS / SAFE:
  GridSys.SetGridSys + 'Grid Definitions - Grid Lines'; SAP2000: CoordSys.SetCoordSys + 'Grid Lines'; read back by
  GetGridSys_2 / GetCoordSys_2.
- define_constraint (SAP2000): body, equal, local, weld, line, plate, rod, beam and diaphragm constraints, assigned
  to / removed from points, deleted; read back from the 'Constraint Definitions - <type>' and 'Joint Constraint
  Assignments' tables (GetEqual / GetWeld answer 1 through comtypes).
- define_load_case: the type list reads "modal_ritz | response_spectrum" (a space was missing).
- tests/live_86.py (run_live_86.bat), against hand values, in SAP2000 27.1, ETABS 23.2 and SAFE 23.3 (E = 2.5e7,
  nu 0.2, beam 0.3 x 0.5): support settlement 0.01 m on a fixed-fixed 6 m beam - end moment 127.6552 = 6 EI d /
  (L^2 (1 + phi)) in all three; SAP2000 axial strain 0.001 -> P -3750 = E A e, axial deformation 0.002 -> -1250 =
  E A d / L, gravity multiplier -> 11.25 = w L^2 / 12; two spans with end couples M0 = 10 - base case 4.9254 and
  SAP2000 hyperstatic 14.9254 = 1.5 M0 / (1 + 12 EI / (G As (2L)^2)); a fixed-fixed beam with w 10 divided in three by
  the server (ETABS / SAFE) or the program (SAP2000) - end 30.000 / midspan 15.000; SAP2000 equal constraint on two
  cantilever tips - both 5.8752e-4 = 5 L^3 / 3EI + 5 L / G As; join / trim / extend / divide / merge / expand / align
  coordinates and grid systems (origin, rotation, lines, replace, delete) read back; cantilever with a 100 t tip mass,
  step load 100 kN - linear direct 0.0234974, nonlinear direct 0.0234974, FNA 0.0235007 vs 2 F / k 0.0235008 (SAP2000,
  ETABS); steady state at half the natural frequency 0.0156672 = F / k / 0.75 (SAP2000) and 0.015633 with ETABS's own hysteretic
  damping 0.05 (= F / k / sqrt(0.75^2 + 0.05^2), from the Joint Displacements table); buckling of a pinned column
  in 8 pieces 30842.80 vs pi^2 E I / L^2 30842.51 (SAP2000, ETABS).

## 0.23.0 - 2026-11-28

Roadmap 8.5: layered shells, deck sections, material stress-strain curves and time-dependent concrete. New module
server/area_material.py; the API was probed in each program first (tests/diag_85.py, diag_85b.py). Offline tests
104 -> 108.
- define_layered_shell (ETABS, SAP2000, SAFE): layers with distance from the reference surface, thickness, behaviour
  (shell / membrane / plate), material, angle, integration points and S11 / S22 / S12 behaviour (inactive / linear /
  nonlinear). A layered property is shell type 6 in all three programs (SAP2000 SetShell_1; ETABS / SAFE SetSlab or
  SetWall - `use: slab | wall`), then PropArea.SetShellLayer_1, read back by GetShellLayer_1 and compared
  (not_kept_as_given). The answer gives the layer extent (top, bottom, depth) as well.
- define_deck_section (ETABS, SAFE): filled, unfilled or solid-slab deck through PropArea.SetDeck_1 (all fields from
  the designer, each deck type refuses the fields it does not use), read back through GetDeck_1. Measured: the
  program models a deck as a membrane; GetDeckSolidSlab returns the stud Fu a million times too large, so it is not
  used.
- set_material_stress_strain (ETABS, SAP2000, SAFE): user curve (points in increasing strain through the origin;
  the origin is labelled A unless the designer labels points) or the program's parametric curve - concrete simple /
  Mander, steel simple, rebar simple / Park, tendon 250 / 270 strand - with the designer's strains, final slope and
  hysteresis type; answers with the settings and the curve the program draws (GetSSCurve). Measured: Mander curves
  are not returned by the API (said in the answer); SAP2000 refuses the 'Concrete' hysteresis for a concrete material
  (ETABS / SAFE take it); simple concrete is the parabola from the origin in SAP2000, while ETABS / SAFE start with
  E e up to 0.2 f'c.
- set_material_time_dependence (SAP2000): CEB-FIP 90 age / creep / shrinkage switches and parameters (s, RH, h,
  beta_sc, drying start), creep integration (full or Dirichlet series) and scale factors, through
  PropMaterial.TimeDep. Not offered in ETABS 23.2 (its TimeDep interface has no methods and its 'Material Properties
  - Time Dependence - CEB-FIP 90' table imports with no error but keeps nothing) or SAFE 23.3 (its time-dependence
  tables cannot be opened for editing, -96).
- get_definition_details: area sections show their layers (layered) or deck data; concrete, steel, rebar and tendon
  materials show their stress-strain settings and, in SAP2000, their time dependence.
- tests/live_props85.py (run_live_props85.bat), against hand values, in SAP2000 27.1, ETABS 23.2 and SAFE 23.3:
  cantilever strip L 4 m, b 1 m, P 10 kN, nu 0 - plain shell 0.2 m tip 0.012800 m = PL^3 / 3EI exactly; layered
  shell of two equal 0.1 m layers 0.012769 m (-0.24 %); two-material layers (E 2.5e7 / 5e7) 0.0092855 m vs the
  transformed section 0.0093091 m (-0.25 %), ratio to the equal layers 0.72718 vs 0.72727 - the same numbers in all
  three programs. Filled deck 3 x 3 m self weight 23.29875 kN = 9 x [25 (0.065 + 0.075 x 0.135 / 0.3) + 0.12] in
  ETABS and SAFE (so the rib widths are the concrete ribs). Simple concrete curve points on f'c [2 e/e0 - (e/e0)^2]
  with the peak at (e0, f'c); simple steel hardening on Fye [1 + r e^(1-r) (Fue/Fye - 1)] (the curve uses the
  expected strengths Fye, Fue) with yield at (Fye / E, Fye); user curve and CEB-FIP 90 parameters read back.

## 0.22.3 - 2026-11-28

The open items of the 0.22.0 code audit (project note csi-mcp-audit-0.22.0.md), checked one by one and taken where
they hold. Offline tests 101 -> 104.
- M3: a call stuck in the program (usually a dialog holding the COM thread) no longer makes later calls wait with no
  answer. When the running call is older than its limit - CSI_MCP_BUSY_AFTER, default 120 s, or
  CSI_MCP_BUSY_AFTER_LONG, default 1800 s, for long-running actions (analysis, design, reports, exports, opening
  files) - new calls answer Busy at once ("if the program shows a dialog, close it"); help is never refused. The
  progress messages of the stuck call say the same.
- M4: exports with output_path (export_report, export_tables_to_excel, export_model_snapshot) go through one check
  (safety.output_target, which also replaces the two copies of `_target`): a NEW file may be written anywhere except
  system and application-data folders (AppData, ProgramData, Program Files, Windows; TEMP is allowed); an
  EXISTING file may be
  replaced (overwrite: true) only in the output folder, the model's folder, Documents, Desktop (also the OneDrive
  ones) or a folder listed in CSI_MCP_OUTPUT_DIRS. So overwrite can no longer replace claude_desktop_config.json.
  export_model_snapshot now also takes the folder variables of 0.22.1 in output_path.
- M5: set_design_settings applies code, combinations and groups before preferences and overwrites; a failure after
  the first change is now reported with what was already applied (`applied_before_failure`, `done`, settings read
  back) instead of a plain validation error. `allow_unlock` removed from it: it was never read, and design settings
  change without unlocking (measured in ETABS and SAP2000).
- L6: the safety note says which actions take dry_run (select_objects changes only the on-screen selection).
- L7: assign_frame_hinges now works in the units asked for (its table values and the read-back actual_distance, a
  length, were in the display units). The other 11 actions named in the audit take `units` but carry no quantities
  with units (factors, angles, ages in days, names) - unchanged.
- L9: results are sent as single-line JSON (the SDK indented them by 2: about 27 % more characters for the same
  content), with NaN / infinity as null so the text is valid JSON.
- L15: install.bat passes its folder to PowerShell through an environment variable (a folder name with an apostrophe
  broke the unblock step) and keeps the client-setup output in the server's own folder instead of a %RANDOM% name
  in TEMP; uninstall.bat removes that file.
- L16: the COM thread starts with the first CSI call, not when the server is imported (--configure-clients during
  install no longer initialises COM).
- Clean-up (audit section 5): db_edit.write_table is write_tables with one table; unused imports removed;
  requirements pin `mcp==1.30.0` (the `[cli]` extra only added typer / rich, which the server never uses).
- Not taken, with the reason: L8 (one tool with a free-form params object is the design; per-action help exists),
  L10 / L11 (MCP SDK behaviour), L12 (needs the installed tunnel-client to check its flags), L13 (rows_file is a
  path the user gives on purpose; its header is echoed only to name unknown fields), L14 (no case found where a CSI
  array pair differs in length; a blanket change would touch 108 places), moving `same` / `_txt` (naming only).

## 0.22.2 - 2026-11-28

Findings of the live capability check of the installed 0.22.1 (project note csi-mcp-live-check-0.22.1.md). Text and
help fixes; no new actions, no change to what any action does; offline tests 100 -> 101.
- Fix: words ran together where a program-specific piece of text was glued to the word before or after it ("blankor"
  in new_model, "read backand" in set_auto_wind, "multiplier)or" in get_definition_details, "namewith" in
  create_frame_element, "read back.ETABS" in define_section_designer_section). The edition text is now assembled
  with a space wherever a kept or dropped piece meets a word, for every action at once.
- create_frames no longer says "Answers with" twice in ETABS / SAFE.
- define_section_designer_section: the description no longer says "in SAP2000" in the ETABS edition, lists the
  shapes each program takes, and gives the axes as measured in 0.22.0: x horizontal along local 3, y vertical along
  local 2 (I33 about the horizontal axis). 0.22.0 had them the other way round in the text (the code and the tests
  were right).
- get_definition_details: the summary names what frame sections show since 0.21 / 0.22 (concrete reinforcement,
  non-prismatic segments, Section Designer shapes and section properties).
- Fix: `help` for define_lane and assign_frame_hinges (SAP2000) showed the default of `values` as
  "PydanticUndefined"; fields with a computed default now show it ({}).
- Checked, not changed: SAP2000 has no define_spring_property because its API has no named spring properties
  (PropPointSpring / PropLineSpring / PropAreaSpring exist in ETABS and SAFE only - docs/api/methods.csv); springs are
  assigned directly to joints and frames.

## 0.22.1 - 2026-11-27

Audit of 0.22.0 (protocol, transport, threading, paths). 7 fixes, no new actions; offline tests 93 -> 99.
- Fix: cancelling a call that CSI is already working on. The MCP SDK answered "Request cancelled" at once while the
  edit still completed in the program, so a retry repeated it (a duplicate frame, a second import). A CSI call
  cannot be stopped, so the cancellation of a running call is now ignored (as the MCP specification allows) and the
  call answers with its real outcome; a call still waiting in the queue is withdrawn and never runs. While a
  cancelled call is still running, new calls are refused with `Busy` (they used to queue silently behind it), and
  the first call after it finished carries `earlier_cancelled_call` with how it ended.
- Fix: path parameters no longer expand every environment variable. `%NAME%` / `$NAME` in file_path / output_path
  was expanded and echoed in the answer or the error ("Model file not found: ..."), which let a prompt read any
  variable of the server process - for the ChatGPT tunnel that includes CONTROL_PLANE_API_KEY. Only folder
  variables are expanded now (USERPROFILE, APPDATA, LOCALAPPDATA, TEMP, OneDrive ...; csi_bridge.user_path); other
  names stay as typed.
- Fix: a request over the frame limit was answered with id null, so the client waited for its own id until it timed
  out. The limit was 1 MiB although edit_database_table allows 20 000 rows (1.2 MB): it is 8 MiB now, and a larger
  frame is answered with the request's own id (read from the start or the end of the frame, never from params).
- Fix: `help` without a topic returned the parameters of every action (about 195 000 characters in one answer). It
  now lists the actions with their summaries (about 23 000); `topic` = an action gives its parameters, `topic`
  'all' the whole catalogue.
- Fix: the server advertised the prompts and resources capabilities (FastMCP registers both, empty). It is a
  tools-only server and says so now; prompts/list and resources/list answer "Method not found".
- Fix: change log. edit_database_table in its read mode was logged as an edit, with the rows it returned; an entry
  is now at most 64 000 characters (large params / outcome are shortened, the entry is kept).
- Fix: small ones. Shutdown waited twice (2 x 30 s) for a running CSI call; the per-program lock had another name
  for list_programs ("sap2000" / "SAP2000": Windows object names are case-sensitive); an unknown CSI_MCP_LOG value
  stopped the server at start; the progress message said "CSI" instead of the program.

## 0.22.0 - 2026-11-27

Roadmap 8.4 (Section Designer and non-prismatic sections), staged construction in ETABS, and the ETABS design
combination fix. 2 new actions, 2 extended, 1 fix.
- Fix: ETABS concrete frame (and shear wall) design combinations. ETABS 23.2 has `SetComboStrength` but no
  `GetComboStrength` there (type-library dump), so a selection made through `set_design_settings` read back as not
  selected and `run_design` refused. The selection is now read from the program's table '<Kind> Design Load
  Combination Data' (rows ComboType / ComboName). Measured: the selection is kept, and also deselected, through
  SetComboStrength; ETABS lists the table once the model has members of that kind (a selection made before shows
  then). With no such members yet, `set_design_settings` says the selection cannot be confirmed yet instead of
  failing. Checked: ETABS column, ACI 318-19, axial load only - PMM ratio 0.7000 against Pu / phi Pn,max = 0.7000,
  designed with the selected combination.
- `define_nonprismatic_section` (ETABS, SAP2000, SAFE): segments from the I to the J end, each from a start to an
  end section over an absolute or variable length, with the EI33 / EI22 variation (linear, parabolic, cubic) - through
  PropFrame.SetNonPrismatic, read back with GetNonPrismatic. Checked: cantilever L = 4 m, 0.3 m wide, 0.8 m deep
  tapering to 0.4 m (EI33 cubic), tip load 100 kN - tip deflection 11.170 mm in SAP2000 and ETABS against the hand
  integral of bending and shear 11.170 mm. SAFE: read back.
- `define_section_designer_section` (SAP2000, ETABS): Section Designer sections from the designer's shapes and bars,
  at their coordinates (x along local 2, y along local 3; measured: I33 is about the horizontal axis), with the design
  type (none, general steel, concrete column check / design); answers with the shapes and the section properties.
  SAP2000 through PropFrameSDShape: solid rectangles, circles, polygons (optionally reinforced: edge / corner bars,
  circular bars), steel I / tee / angle / channel / tube / pipe / plate, single / line / circular bars. ETABS 23.2 has
  no shape setters (SetSDSection returns 1 - measured), so the section row and its shapes go through its tables
  'Frame Section Property Definitions - Section Designer' and 'Section Designer Shapes - ...' in ONE import (a shape
  imported apart from its section row is refused on 'Section Name' - measured): concrete rectangles and circles, steel
  I / tube / pipe / plate, single / line / circular bars. Not in ETABS: polygons (its polygon import fails inside the
  program with return code 1 and no log, leaves a broken shape, and blocks the next imports - measured), bars inside
  a solid shape (draw them as bar shapes), steel tee / angle / channel. SAFE has no setters and no such tables:
  Section Designer sections are read back only.
  Checked (SAP2000 and ETABS): a T of two rectangles - area 0.3800 m2, I33 0.021225 m4, I22 0.018017 m4 equal to the
  hand values; an I shape's area; SAP2000: an L polygon's area, a reinforced circle read back, and a 0.4 x 0.4 m
  column of one rectangle and 8 single 25M bars checked to ACI 318-19 - PMM ratio 0.7000 against 0.7000.
  ETABS draws a circle as a polygon: its area is 0.6 % under pi d^2 / 4 (measured).
- ETABS 23.2 limit (measured): a Section Designer concrete column stored 'Designed? = No' is still reported by its
  concrete frame design as designed (DesignOpt 'Design', no PMM ratio, As = the drawn bars); the action says so.
- `define_staged_construction` now also in ETABS (the typed StaticNonlinearStaged calls exist there). Checked: two
  spans of 8 m, span 2 added in stage 2 - M_B = 39.84 kN m against w L^2 / 16 = 40 (one-shot 79.68 against 80).
- `get_definition_details` frame_sections: non-prismatic segments, Section Designer shapes and the section
  properties.
- Table edits: several tables can be set and applied in one import (`write_tables`); a refused import with a
  non-zero return code now reports the program's log lines.
- Tests: tests/live_sections.py (+ run_live_sections.bat); live_rebar.py now also checks the ETABS column design;
  diagnostics diag_sd_tables*.py (the ETABS Section Designer tables).

## 0.21.0 - 2026-11-27

Roadmap 8.3: reinforcement on concrete frame sections. 1 new action, 2 extended, 1 fix.
- `set_frame_rebar` (ETABS, SAP2000, SAFE): the designer's reinforcement on a concrete frame section - beam (covers to
  the bar centroids, top / bottom longitudinal areas at the I and J ends) or column (rectangular / circular pattern,
  ties / spiral, clear cover, bar counts and size, tie size, spacing and legs, check or design) through
  PropFrame.SetRebarBeam / SetRebarColumn; bar sizes checked against the model's rebar list; read back and compared.
- `get_definition_details` frame_sections shows each section's reinforcement.
- Measured: GetTypeRebar 1 = column, 2 = beam; a rectangular tied column reads back confinement 0 (all three
  programs), a circular spiral one 2.
- Checked in SAP2000 (ACI 318-19, named by the test as the designer would): 0.4 x 0.4 m column, 8 x 25M, f'c 30 MPa,
  fy 420 MPa, checked under axial load only - PMM ratio 0.7000 against Pu / phi Pn,max = 0.7000 (ACI 318-19 22.4.2.1).
- Fix: concrete column design results gave Option 'design' for 'check' and the reverse (the API's code 1 is check -
  measured: with check bars the program reports code 1 and no required area).
- `get_design_results` help says that SAFE / ETABS slab results include punching shear (returned since 0.14.0).
- README: the probe runners removed in the folder clean-up are gone from the test table.
- Not yet: ETABS concrete design combinations selected through set_design_settings read back as not selected in a
  new model (SetComboStrength returns 0); to investigate.

## 0.20.1 - 2026-11-27

Second external code audit (ChatGPT) on 0.20.0, reviewed and merged selectively; offline tests 87 -> 91.

- ChatGPT: `--run-chatgpt-tunnel` launches OpenAI's `tunnel-client` for one edition (`chatgpt_tunnel.py`); README
  section added. The read tool is no longer marked read-only (exports write files) but is not destructive.
- Case type 17 is `NonlinearStaticMultiStep` (was mislabelled; checked against the SAP2000v1 type library).
- Whole-table edits: edit-table layout and dimensions checked; an empty table SAP2000 refuses is confirmed empty
  through `GetAllTables`; the import receipt must have the documented layout; only import types 1-3 are editable;
  duplicate upsert keys refused; numeric matching treats 1 and 1.0 alike but keeps 001 as text; retained, changed
  and added rows all verified after the import, and a difference is an error; rows files limited to 5000 rows and
  64 MB; a failed cancel after a failed import reports both errors.
- Name lists: count and array must agree; name clashes checked case-insensitively, duplicates in one request refused.
- `build_model_from_spec`: a step failure is a tool error (not a normal result); `software` in items must match the
  edition; `save_as` checked up front and saved through the normal save path; names kept as text from Excel; spec
  files size-checked; template files never overwritten; `new_model` always needs `discard_open_model` (an
  untitled model can hold definitions).
- Geometry: the object selection is read before the edit and restored and verified after it; an object type that
  cannot be restored blocks the edit; merge search bounded; coordinates no longer rounded.
- Results: output selection read strictly and restored (failures reported); result layout and size checked; only
  code 1 with zero rows counts as "no results"; `export: none` respected for envelopes; analysis log path checked.
- Files: every report, export, snapshot, model snapshot JSON and client config is written to a temporary file and
  then moved into place (no half-written files); `model_snapshot_json` needs `overwrite` to replace; CSV / Excel
  text that Excel would run as a formula is stored as text; RTF writes characters outside the basic plane correctly.
- Client config: Codex `config.toml` edited with `tomlkit` (comments and other servers preserved), `CODEX_HOME`
  honoured, existing entry fields kept, both clients written under a lock. New requirement: `tomlkit`.
- Protocol: an incomplete last frame or a message mixing request and response fields is refused; pending-request
  limit checked first. Change-log lines no longer re-attach to a program just to name the model.
- `CSI_MCP_PROGRAM` with an unknown value is an error; `CSI_MCP_PROGRAMS` with only unknown values enables nothing;
  action registration checks no longer use `assert`; a launched instance that disappears is never silently replaced.
- Not taken from the audit: dropping the `(count, list)` fallback for `Set...SelectedForDisplay` and narrowing the
  empty-table rule to code 1 (both measured on the installed versions), swapping the Excel header rows (CSI's own
  order is field names then units), hiding the exception text, one lock shared by all editions (now one per
  program), rewriting the client's protocol version 2025-03-26, escaping negative numbers stored as text in CSV,
  and restore errors replacing the real error after a failed edit or read.

## 0.20.0 - 2026-11-27

Reports in Word and tables to Excel, as the programs offer them. 1 new action, 2 extended.
- `export_report` format: pdf (default) | docx | rtf - the same report (cover, model, diagrams, definitions,
  tables, results, result diagrams, design) in Word: headings, notes, tables with the header row repeated on every
  page, diagrams as pictures (each with its heading and note kept on one page), the report's page size,
  orientation and margins, header (title, program) and footer (model, units, page number). Written without extra
  packages (Office Open XML / RTF; diagrams rasterised with Pillow at 144 dpi). Checked: Microsoft Word opens both
  (docx 10 pages, rtf 8 pages, 8 pictures and 20 tables each, for a SAP2000 portal frame with results).
- `export_tables_to_excel`: the chosen database tables in one .xlsx, a sheet per table (as Export > Tables to
  Excel): table name, program and model, units and cases on top, field names and each field's units, the rows with
  numbers as numbers, header frozen and filters on, plus an Index sheet. Checked: Excel opens it; joint reactions
  4 rows (2 joints x 2 cases).
- `query_database_table` export xlsx.
- Report templates stay outside the server (the user's decision: a skill or agent fills a firm's template).

## 0.19.0 - 2026-11-27

Phase 5 completed for SAP2000: cables, solids, tendon objects, staged construction, frame hinges with pushover,
moving loads. 11 new actions (sap_objects.py, sap_analysis.py), 2 extended; each checked against a hand calculation.
- `define_cable_property`, `create_cables`: cables between points with the designer's shape parameter (tension at
  an end, horizontal tension, maximum or low-point sag, undeformed length) and segments; the shape the program
  computed is read back (tensions, sags, lengths). Measured: 20 m span, w = 0.077 kN/m, maximum sag 1 m - nonlinear
  self weight with large displacements gives an end horizontal reaction of 3.86270 kN against the catenary 3.86277 kN.
- `define_solid_property`, `create_solids`: 8-node solids by corner points or coordinates; volume computed and read
  back (zero or negative means a wrong corner order). Measured: two stacked 1 m cubes, 100 kN - top settlement
  8.000e-6 m = P h / (E A) exactly.
- `create_tendon_objects` and `define_tendon_property` in SAP2000 (modelled as loads or as elements): 3D tendon paths
  with jacking force or stress, jacking end, friction, anchorage set and losses from the designer. Measured: 10 m
  beam, straight tendon 0.2 m below the axis, 1000 kN - M3 = 200.0 kN m, P = -1000.0 kN.
- `define_staged_construction`: stages with duration and operations (add / remove structure by group with age, load
  on new or all objects, section / modifier / release changes), geometric nonlinearity, initial case; read back.
  Measured: two 8 m spans built one after the other, each loaded as it is added - M at the middle support 39.84 kN m
  (w L^2 / 16 = 40) against 79.68 kN m (w L^2 / 8 = 80) for the same loads at once.
- `describe_hinge_tables`, `assign_frame_hinges`: auto hinges by ASCE 41-13 / 41-17, FEMA 356, Caltrans or user
  hinge properties through the program's hinge tables, values from the designer; refused when the table's material
  (steel / concrete) does not match the frames (SAP2000 otherwise shows a blocking 'Error in regenerating hinges'
  message). The program places a point hinge at the middle of its hinge length (relative distance 0 with a 0.3 m
  length = 0.15 m from the end) - read back as actual_distance.
- `define_load_case` nonlinear_static: load_control displacement (pushover to a target displacement at a monitored
  point and degree of freedom) and multiple saved states. Measured: steel cantilever 3 m with an ASCE 41-17 M3 hinge -
  the generated hinge's yield moment = Z Fye (235.1194 kN m) and the pushover yields at V (H - 0.15) = 235.1194 kN m.
- `define_lane`, `define_vehicles`, `define_moving_load_case`: lanes along frames, the program's standard vehicles
  (HL-93, Hn-44, HSn-44 ...; written as one set because the program's vehicle table cannot be read back through the
  API), vehicle classes, moving-load cases with lanes loaded and multi-lane factors. Measured: H20-44 on a 20 m simple
  span - maximum moment 815.2908 kN m against the influence-line maximum 815.2907 kN m; end shear 170.34 kN.
- Database table edits: SAP2000 refuses the editing read for empty tables - their fields now come from
  GetAllFieldsInTable; a field left out of a new row is filled with the program's default; the import counts were
  read one place off (the return code was taken as the info count) - fixed.

## 0.18.0 - 2026-11-27

Phase 5: floors - design strips, post-tensioning tendons, towers. 4 new actions (slabs.py), 2 extended.
- `define_tendon_property` (SAFE, ETABS): a tendon section (material, area of one strand); read back.
- `create_strips` (SAFE, ETABS): design strips by centre line, widths left / right, layer A / B / other, optional
  column / middle strip design type (strip-based design overwrites); existing names refused; read back.
- `create_tendons` (SAFE, ETABS): straight-in-plan tendons with a parabola or reverse-parabola profile (end heights
  and low point measured from the slab top, low-point position), tendon property, strands, bonded / unbonded,
  jacking stress and end, transfer / final load patterns, fixed losses; written through the program's tendon tables
  and read back.
- `manage_towers` (ETABS): list, allow multiple towers, add, copy, rename, delete, set active.
- `define_load_pattern`: prestress types prestressfinal / prestresstransfer (SAFE, ETABS; codes 34 / 59 measured).
- `define_material` type tendon (and rebar): the programs keep these as uniaxial materials, so E and the thermal
  coefficient go through the uniaxial calls (Poisson not used); material reads show uniaxial: true.
- Measured in SAFE (10 m simply supported one-way slab, 0.25 m, parabolic tendon with 0.085 m drape, 4 x 98.7 mm2
  at 1400 MPa, no losses): strip axial force -552.71 kN against P = 552.72 kN; SAFE gives the strip moment about the
  slab top (the area object's plane): 69.06 kN m at the ends (P t/2) and 116.07 kN m at midspan, i.e. 46.98 kN m
  about mid-depth = P e exactly.
- ETABS -> SAFE export: measured, there is no API route (SAFE ImportFile returns 0 but imports nothing, or opens
  its import dialogs), so it moves to the Later item model translation.

## 0.17.0 - 2026-11-27

Phase 5: automatic wind and seismic loads by every code the programs offer. 2 new actions (autoload.py).
- `describe_auto_load_code` (SAP2000, ETABS): the wind or seismic codes the program offers (SAP2000 27.1: 28 wind,
  22 seismic; ETABS 23.2: 28 wind and its seismic tables), or one code's parameters - SAP2000: the API call's
  parameter names and types, read from the program's type library at run time, with the program's own field
  descriptions and units; ETABS: the code's input table fields with units and descriptions.
- `set_auto_load` (SAP2000, ETABS): a wind / quake pattern becomes an automatic load by any of those codes
  (Eurocode 1 / 8, IS 875 / 1893, NBCC, ASCE 7, BS 6399, Chinese, Italian NTC, AS/NZS 1170, KBC, TCVN ...) with the
  designer's parameters. SAP2000: the code's own typed call (all parameters required except the program-decided load
  range; types checked; unknown names refused); ETABS: the code's input table (unknown fields refused; fields not
  given take ETABS' value, listed as program_values_not_given). Read back and compared; values the chosen options do
  not use (e.g. Ct with a user period) are reported as not kept by the program.
- Measured with Eurocode 8 (CEN Default, type 1, ground B, ag 0.16 g, q 3.9, T 0.4 s): SAP2000's integer options are
  Country 1 = CEN Default, GroundType 2 = B, PeriodFlag 3 = user, DirFlag 1 = X (its table read back S 1.2, Tb 0.15,
  Tc 0.5); base shear = Sd(T) W exactly in both programs (Sd 0.123077; 427.292 kN SAP2000, 417.877 kN ETABS, each
  with its own seismic weight).
- Measured with Eurocode 1 (vb 26 m/s, terrain II = 2, rho 1.25, Cpw 0.8, Cpl 0.5): SAP2000 takes the leeward
  pressure as qp at z_min for every level (55.680 / 21.436 kN, matched to 1e-10); ETABS takes windward and leeward
  qp at each height z, integrated (39.490 / 23.237 kN, matched to 1e-4). EN 1991-1-4 7.2.2 (h <= b) uses z_e = h for
  the leeward face - the action's answer says so.

## 0.16.0 - 2026-11-27

Phase 5: wind loads. 2 new actions, 1 extended.
- `set_auto_wind` (SAP2000, ETABS): a wind pattern becomes an ASCE 7-16 automatic wind load with the designer's
  parameters - exposure from diaphragms (direction angle, Cpw / Cpl) or shells, ASCE case 1-4 (ETABS: or all), V
  in mph, m/s or km/h (converted to mph exactly), exposure category, Kzt, G, Kd, ETABS Ke and parapet, load range
  (SAP2000 elevations, ETABS stories). SAP2000 through LoadPatterns.AutoWind.SetASCE716; ETABS has no wind API
  (its AutoWind object has no methods - measured) so through 'Load Pattern Definitions - Auto Wind - ASCE 7-16'.
  Read back, with the exposure widths ETABS works out per diaphragm.
- `set_wind_user_loads` (SAP2000, ETABS): the designer's Fx / Fy / Mz per diaphragm at a point - for codes CSI does
  not list (e.g. ECP 201). SAP2000 SetUserLoad; ETABS 'Load Pattern Definitions - Auto Wind - User Loads'.
- `define_diaphragm` works in SAP2000: a rigid diaphragm constraint about Z on the joints (areas give their corner
  joints) - SAP2000 puts diaphragm wind on these.
- Measured (tests\run_live_wind.bat, V = 40 m/s, exposure C, Cpw 0.8, Cpl 0.5, G 0.85, Kd 0.85, 12 m wide, levels
  3.5 / 7 m): the two programs distribute the same ASCE 7-16 load differently. SAP2000 takes the pressure at each
  diaphragm's elevation over its tributary height, the lowest diaphragm down to the base: 51.073 / 17.973 kN (hand:
  same to 1e-7). ETABS integrates the pressure over the height and gives each storey's load to the levels below and
  above as simple spans, the base half to the supports: 34.214 / 17.554 kN (hand: same to 2e-5). Base shear 69.05
  vs 51.77 kN for the same building - stated in the action's answer. User loads: base shear -50.000 kN in both.

## 0.15.2 - 2026-11-27

- `set_area_mesh` works in ETABS (it has no API call; through the program's own tables): walls get auto
  rectangular mesh, and the model's wall / floor mesh size is set (mode max_size), or walls go back to Default (mode
  none). Measured: an ETABS wall on 'Default' is one analysis element per panel - its contour was one bilinear patch
  per storey; 'Auto Rectangular' at 1 m gives 24 elements per 6 x 3.5 m panel. The size tables follow the units
  given (checked in kN-m, kip-in, N-mm). Read back in the answer.
- Contour scale as the programs make it, measured again: 15 bands of a round step starting just below the minimum
  (SAP2000 M11 -35 ... 17.5 by 3.5; ETABS M11 -32 ... 28 by 4, F22 -220 ... 80 by 20), the programs' own 15 colours
  (sampled from their colour bars; the same palette in SAP2000, ETABS and SAFE), inner boundaries labelled. The
  0.15.0 'symmetric about zero' ETABS / SAFE scale was wrong.
- Finer interpolation inside each element (quads on a 4 x 4 bilinear grid up to 400 elements per view).
- Report parameter `contour_averaging`: program_default (SAP2000 averaged, ETABS / SAFE not) | joints | none.
- live_diagrams: meshes the ETABS slabs and wall at 1 m too; writes to a new folder when the last output is still
  held by a program (an ETABS model left open locks its result files: 'FILE OPERATION ERROR 232' in the .LOG).

## 0.15.1 - 2026-11-27

- Shell contours are smooth and continuous like the programs' displays: each element is split into linear triangles
  (quads with bilinear values on a 3 x 3 / 2 x 2 grid) and each triangle is clipped exactly at the band boundaries,
  so the band edges run straight across the elements instead of in steps. Mesh lines are left out above 800
  elements per view.
- tests\run_live_diagrams_b.bat (live_diagrams.py --out=<folder>): writes to another folder while the models of
  the last run are open in the programs.

## 0.15.0 - 2026-11-27

Result diagrams drawn as SAP2000, ETABS and SAFE draw them (report `result_diagrams`). No new actions; 1 new report
parameter. Checked side by side with the programs' displays on multi-bay, multi-storey models (12 slabs, a wall,
SAP2000 meshed at 1 m) and a SAFE example copy (tests\run_live_diagrams.bat).
- Frame diagrams (M, V, P, T): split at the zero crossings and drawn on the tension side for moments; the moment
  is curved between the output stations from the shear (exact for distributed loads: the 2-span test beam gives
  9wL2/128 and wL2/8). SAP2000 reports: filled, positive blue / negative red, as SAP2000 shows them. ETABS / SAFE
  reports: one colour, not filled, hatched across, as those programs show them by default. Values at the member
  ends and at each peak.
- Shell contours, slabs per level and walls per plane (new `wall_component`, default F22): values interpolated over
  each element and coloured in bands with the program's colours and labels. SAP2000: averaged at all joints (its
  default), round band values from max to min (e.g. 14 / 10.5 / ... / -31.5), blue = most positive ... purple = most
  negative, vertical bar. ETABS / SAFE: not averaged (their default), a scale symmetric about zero (e.g. -32 ... 32
  by 4; -350 ... 350 by 50), purple ... yellow below zero and green ... blue above, horizontal bar. The ranges in
  the reports matched the programs' own min / max (ETABS M11 -31.57 / 16.58; SAP2000 max 16.42 vs 16.44). SAP2000
  reports also give the unaveraged range.
- Fixed: whole members were coloured by the sign of their peak, diagrams crossed themselves at zero, stations were
  joined by straight lines only, and the contour palette was reversed with no averaging.

## 0.14.0 - 2026-11-27

Phase 5 second batch and SAFE design verification. 1 new action, 3 extended.
- `set_seismic_coefficient` (ETABS / SAP2000): a user-coefficient seismic load, V = C x W (W from the mass source)
  distributed with the height exponent K - for codes CSI does not list (e.g. ECP 201), with C worked out by the
  designer; direction, eccentricity, load range (ETABS stories, SAP2000 elevations), read back. SAP2000 through
  AutoSeismic.SetUserCoefficient; ETABS has no API setter, so the program's input table 'Load Pattern Definitions -
  Auto Seismic - User Coefficient' is written and read back. Live hand check (both programs): all mass from a 100 kN
  point load (mass source: loads only), C = 0.0825 -> base shear 8.25 kN exactly.
- `define_link_property` adds nonlinear types: gap (compression after an opening), hook (tension after an opening)
  and multi-linear elastic (force-deformation points through 0, 0), with the effective linear stiffness per
  direction; read back by type (GetTypeOAPI codes measured: linear 1, gap 3, hook 4, multi-linear elastic 8).
- `define_load_case` adds nonlinear_static (load patterns with factors, geometric nonlinearity none / P-delta /
  P-delta + large displacements (SAP2000), initial case); the readers report nonlinear static loads, geometric
  nonlinearity and initial case. Live hand check (SAP2000, nonlinear static): gap 0.01 m / 1000 kN/m with a 1 kN/m
  spring under 20 kN -> U = -(20 + 10) / 1001 = -0.029970 m; hook the same in tension (+0.029970); multi-linear
  elastic 40 kN on (0.02, 30) - (0.1, 50) -> 0.060 m - all exact.
- Design: punching shear checks (ETABS / SAFE, from 'Concrete Slab Design - Punching Shear Data') in
  get_design_results for concrete_slab and in the report (table and a punching D/C bar chart).
- **V4 SAFE** (tests\run_verify_v4_safe.bat, CSI's SAFE examples, copies): ACI 318-19 RC-PN Ex001 punching at grid
  B-2: D/C 1.2230 (CSI 1.22), stress 0.193 ksi (0.193), capacity 0.158 ksi (0.158); ACI 318-19 RC-SL Ex001
  slab strip: As+ 0.2127 in2 (CSI 0.213), strip moment 55.63 k-in (CSI's table 55.22: +0.7 %, accepted at 1 % - the
  FE strip integration in SAFE 23.3; the steel area matches).

## 0.13.0 - 2026-11-27

Phase 6 (design with the program's own engines) and Phase 5 first batch (program-specific modelling). 10 new actions.

**Design (group Design).** Configure -> run the program's own design -> results as tables, charts and printed
diagrams. Claude never chooses a code, combination, preference, overwrite or limit: the code is the one set in the
model or named by the designer, and every answer states the code, the combinations and the units.
- `get_design_settings`: code, strength / deflection combinations, design groups, whether results exist, and the
  program's own preferences table for that code (e.g. 'Steel Frame Design Preferences - AISC 360-16': frame type,
  SDC, R, Omega0, Cd, Sds, phi factors, D/C limit ...) and its overwrites tables. Kinds: steel_frame, concrete_frame
  (all three), concrete_slab (ETABS / SAFE), shear_wall (ETABS).
- `set_design_settings`: the code the designer names (SetCode, read back; the old code is restored if the program
  reports another), preferences through the program's preferences table (any field, read back), strength /
  deflection combinations and design groups (checked against the model, read back), member overwrites through the
  overwrites table (match / set rows), dry_run, snapshot. Works for every code in the program's list - no per-code
  mapping.
- `run_design`: needs a code and, for frames, selected strength combinations - otherwise it stops and asks for them;
  program_default_combinations: true only when the designer accepts the program's own default design combinations
  (CSI's examples are delivered that way). Needs analysis results (run_analysis_first: true runs it). Answers with
  the combinations actually used (the program adds DStlS / DStlD / DConS ... combinations), failing and unchecked
  members, design sections that differ from the analysis sections.
- `get_design_results`: steel (governing ratio and type, station, combination, errors / warnings, design section),
  concrete beams (top / bottom / shear / torsion steel per station) and columns (PMM area or ratio, shear), slab
  strips, shear-wall piers; governing top 20, members over 1.0; CSV / XLSX export; the program's own design result
  tables listed.
- Report section `design` (export_report, R5): code and combinations, the preferences table, summary sentence,
  steel / concrete / slab / pier tables, members over 1.0 or with errors, D/C ratio 3-D view, bar chart of the
  highest ratios, D/C band histogram and elevations with the ratio on each member (blue < 0.5, green, yellow,
  orange 0.9-1.0, red > 1.0). Kinds without a design-results flag (slab strips, piers) are only read when asked:
  reading them before a design made ETABS 23.2 hang the report (measured).
- **V4 (CSI's ETABS design examples, copies):** ACI 318-19 Ex001 As = 2.3706 in2 (CSI 2.37), Av/s at the critical
  section 0.04102 in2/in (CSI 0.041); Ex002 column D/C 0.99998 (CSI 1.000); AISC 360-16 Ex001 phi Mn from the
  ratios 378.750 / 307.109 / 94.361 k-ft (CSI 378.750 / 307.108 / 94.361); Ex002 phi Pn 497.935 kips (CSI 497.9).
- **Live hand check:** I-section d 18 / bf 7.5 / tf 0.57 / tw 0.355 in, Fy 50, simply supported 240 in, wu 0.145 k/in:
  with the LTB overwrite 0.1 (Lb 24 in < Lp) ratio = Mu / phi Mp = 1044 / 4488 = 0.2326 - ETABS and SAP2000 both 0.232602; with the
  full length LTB governs (ETABS 0.4289, SAP2000 0.4317).

**Program-specific modelling (Phase 5, first batch).**
- `define_stories` (ETABS): base elevation and stories (height, master / similar-to, splice), read back with
  elevations (measured 144 / 264 in).
- `define_diaphragm` (ETABS / SAFE): rigid or semi-rigid, assigned to points and / or floor areas, read back.
- `assign_pier_spandrel` (ETABS): pier / spandrel label (made if missing) on wall areas and frames, read back.
- `set_auto_seismic` (ETABS / SAP2000): ASCE 7-16 automatic seismic load on a quake pattern with the designer's
  parameters only (directions, eccentricity, period option, R, Omega, Cd, Ie, Ss, S1, TL, site class, Fa / Fv for F,
  load elevations; ETABS: top / bottom story), read back with the program's site coefficients Fa / Fv. Measured:
  ETABS 23.2 returned 1 for every SetASCE716 call and 0 for SetASCE716_1 (used first; SAP2000's plain call stored
  Fa = Fv = 0, the _1 call fills them from the site class); the Get call's direction array is not laid out like the
  Set call's (7 flags in ETABS, 3 in SAP2000), so directions are read from the program's input table; and the ETABS
  API leaves the load's story range at Base - Base (base shear 0), so the range is set through 'Load Pattern
  Definitions - Auto Seismic - ASCE 7-16' (designer's stories, else the highest story and Base, stated). Live hand
  check (ETABS, site B: Fa 0.9 / Fv 0.8 read back, R 8, T 0.5 s): Cs = min(0.9 / 8, 0.32 / 4) = 0.08; base shear /
  W ('Mass Summary by Story' above the base x g) = 0.08001.
- `define_link_property` / `create_links` (ETABS / SAP2000): linear link properties (spring stiffness and damping per
  direction, rigid directions) and two-joint or one-joint links, read back. Live hand check (SAP2000): U = F / k =
  -0.010 m (k 1000 kN/m) and -0.020 m (k 500 kN/m, one-joint link), exact.
- SAP2000 table names ('Preferences - Steel Design - ...') are found as well as ETABS / SAFE ones; slab design
  reports the concrete design code (no code call of its own).

## 0.12.0 - 2026-11-26

Phase 4: bulk editing, geometry operations and models built from a spec. 9 new actions.

- `edit_database_table` (group Bulk editing): read any table with its editing field keys (filters), or edit an
  importable one - add rows, upsert rows on key fields, update / delete rows matched by field values (with an
  optional expected row count), rows from CSV / XLSX. dry_run returns the diff (rows added, changed field old -> new,
  deleted). Applying reads the table, keeps every row it was not asked to change, applies with the import log, cancels
  the pending edit on errors, and reads the table back to verify every value it was given (numbers compared as
  numbers). Results tables are refused; import-type-2 tables need allow_unlock on an analysed model; an edit that
  would empty a table needs allow_empty. Values follow `units` (Joint Coordinates: m -> mm = x 1000, measured).
  **Stale-table guard:** for load patterns, materials, sections, points, frames, areas, groups, cases and
  combinations, every name the program's API lists must be in the table before it is written - SAP2000 27.1 kept
  'Load Pattern Definitions' at DEAD only after DL / LL / WX were added through the API (also after saving and
  reopening, measured), and writing that table back would have deleted them. The edit is refused and the specific
  action named instead.
- Geometry (group Geometry): `move_objects` (all three; the objects' points are selected too, and a move that moves
  nothing is an error), `replicate_objects` (SAP2000 linear / radial / mirror with every assignment and load;
  ETABS / SAFE linear copies made with the create calls, carrying section, restraints, frame releases and local axis,
  restraints read back; loads and other assignments listed as not copied), `divide_frames` (SAP2000: ratio, distance,
  intersections), `merge_points` (SAP2000; pair by pair, judged by which points are gone - Merge with the pair
  selected merged it but returned 1, measured), `extrude_objects` (SAP2000: points to frames, frames to areas),
  `change_connectivity` (frames in all three, areas in SAP2000). ETABS / SAFE refusals name what to do instead.
- `new_model` (group Model): blank (all) or grid-only (ETABS / SAFE: stories, grid lines) in `units`, saved at once;
  an open model is closed only with discard_open_model: true.
- `build_model_from_spec` (group Bulk editing): a JSON object, .json or .xlsx (a sheet per section, header row =
  fields, lists as JSON, a.b for nested fields, a settings sheet) for materials, functions, sections, springs,
  patterns, points, frames, areas, assignments, groups, loads, cases, combinations, mass source, analysis options and
  table edits, optionally starting with new_model and ending with save_as. Every step is validated with its action's
  parameters, references (materials, sections, points, load patterns) and clashes with existing definitions
  (case-insensitive, needs replace: true) are checked before anything changes; then the steps run in dependency order
  through the same actions and stop at the first refusal with the step, what was done and the snapshot. Object names
  the program does not keep (an existing point at the place) stop the run. write_template writes an example workbook
  (portal frame) and its JSON.
- create_points reports points the program merged on creation as an error with the surviving names: SAP2000
  replaces a point drawn within its merge tolerance of another (measured: Q2 0.5 mm from Q1 removed Q1; NEAR 0.5 mm
  from a frame end removed that end point and the frames now end at NEAR). Definitions refuse a name that differs
  from an existing one only in case (ETABS / SAFE LoadPatterns.Add returned 1 for DEAD next to Dead).
- Tests: offline 63 -> 74; live_phase4 (new_model, spec build of the portal / slab, refused spec, table edit with
  LL = 60 + 0.5 DEAD (240 + 0.5 DEAD in SAFE), units, divide / replicate (LL x 2) / mirror / radial / merge / extrude
  in SAP2000, move / copy in ETABS and SAFE); diag_phase4.

## 0.11.0 - 2026-11-26

V2 verification: three of CSI's verification examples rebuilt from a blank model through the edit actions alone and
checked against CSI's published values - all 30 values match (SAP2000 Example 1-001 7 / 7, ETABS Example 01 19 / 19,
SAFE S03a 4 / 4). Every gap the rebuild found is now an action or a reader fix:

- `set_analysis_options` (new, group Analysis): active degrees of freedom (presets space, plane_xz, plane_yz,
  plane_xy, grid_xy, truss_xz, truss_3d, or a list), which load cases run (`{"*": false}` clears all), ETABS / SAFE
  automatic floor mesh (general / rectangular, maximum size, localized, merge joints; database table). Read back, and
  part of `export_model_snapshot` (`analysis_options`). Example 1-001 is a 2-D frame (UX UZ RY): with all six DOF
  the rebuilt model was unstable out of plane and 3-5 % off; S03a uses a rectangular 480 in mesh ("mesh a"): with
  the 48 in default the deflections were 0.3-2.3 % lower (nearer the exact plate solution, not CSI's mesh-a values).
- `assign_point_or_frame_load`: concentrated forces / moments on frames (`frame_load_shape: point`, values
  [P, relative distance]).
- `assign_frame_properties`: output stations (max segment or min sections, at element ends / point loads) and, ETABS
  / SAFE, a line spring property along the frame. `create_frames` takes section `none` in ETABS / SAFE (null line,
  e.g. a support line).
- `define_spring_property`: line springs (U1 U2 U3 R1 per length) and a compression- / tension-only option for line
  and area springs. SAFE line springs go through the database table: SAFE 23.3's GetLineSpringProp does not return
  the stiffness the model holds (measured: table VertStiff 1.751e12 kN/m/m, getter U2 = 0.001).
- Readers: material strengths (f'c, fy, fu), section-level property modifiers (1-001: A x1000, As2 = As3 = 0), the
  full properties of General sections (GetSectProps), frame output stations, ETABS / SAFE frame supports and line
  springs, spring properties in the model snapshot. Small magnitudes keep 7 significant digits (unit weight 8.68e-05
  was rounded to 8.7e-05). ETABS end offsets are reported when automatic offsets are OFF (new ETABS frames have them
  on; with them on, Ex 01's output stations moved).
- Tests: offline 58 -> 63; `tests\run_verify_v2.bat` (all three) and `run_verify_v2_safe.bat` RESULT=OK; V1 re-run
  238 / 238. The rebuild script also lists every raw API difference between the original and the rebuilt model.

## 0.10.0 - 2026-11-26

Phase 3, last part: response-spectrum and time-history functions and cases. Phase 3 is complete.

- `define_function` (SAP2000 / ETABS): user response-spectrum function (period, value, damping ratio) or time-history
  function (time, value) from the user's points; read back with Func.GetValues.
- `define_load_case` gains `response_spectrum` (accelerations U1 / U2 / U3 ... with function and scale, modal case,
  modal combination CQC / SRSS / ABS, directional combination SRSS / ABS; SAP2000 damping) and
  `linear_modal_history` (load patterns or accelerations with functions, steps and step size, modal case; SAP2000
  damping). Read back with the loads, modal case, combinations, damping, steps.
- ETABS has no API setter for user functions or for these case options (type libraries: SAP2000 only), so they go
  through the program's database tables (`server/db_edit.py`): the table is read first and every other row kept
  (SetTableForEditingArray replaces the whole table), field keys from GetTableForEditingArray, ApplyEditedTables
  with the import log, errors stop the action with the log lines. ETABS cases use the model's modal damping (0.05).
- SAFE: no functions, RS or TH cases (refused with the reason; SAFE takes RS cases with floors exported from ETABS).
- Build: definitions, objects and db_edit added to the hidden imports.
- Tests: offline 56 -> 58; `tests/run_live_phase3d.bat` RESULT=OK: single-mass cantilever (T = 0.126897 s = hand),
  flat spectrum 0.5 g -> base shear 5.0000 kN = m Sa and tip 2.0000 mm = Sa / w^2 in SAP2000 and ETABS; step load in
  a linear modal history, step Td / 40 -> peak 8.0001 mm = 2F/k (SAP2000, damping 0) and 7.4179 mm = (1 + e^(-pi z
  / sqrt(1-z^2))) F/k (ETABS, 5 %).

## 0.9.0 - 2026-11-26

Phase 3, batch 3: objects. Ten actions (new group "Objects"); edits take dry_run, snapshot, allow_unlock and units,
targets by names or a group, names checked first, answers read back.

- `create_points` (by coordinates, optional restraint), `create_frames` (between point names or coordinates, one
  section; ETABS / SAFE labels and stories), `create_areas` (by points or coordinates, one section, or openings;
  answers with the corner points).
- `assign_point_properties`: restraint (presets or six flags), spring stiffnesses, additional mass; ETABS / SAFE
  spring property and diaphragm (a missing diaphragm is created rigid).
- `assign_frame_properties`: section, end releases, rigid end offsets, insertion point, modifiers, local axis angle.
- `assign_area_properties`: section, modifiers, local axis, opening; ETABS / SAFE diaphragm and area spring property;
  SAP2000 area springs from a subgrade modulus (bottom face, normal).
- `assign_temperature_load`: uniform or gradient on frames and areas. SAFE: frames refused (SAFE ignores frame
  temperature loads, measured), areas with a note (bending-only analysis).
- `set_group` (define, add, remove, delete), `select_objects` (names, group, all, clear; the model is not changed),
  `delete_objects` (frames / areas; points only when nothing uses them, the rest listed; end points the program
  removes with a frame are reported).
- ETABS: create actions warn when they leave a free joint at the Base level - ETABS holds such joints fixed in the
  analysis (measured: a free Base-level joint gave zero displacement and moment where the same beam at Story1 gives
  PL/4). Noted in the ETABS usage text.
- Fix: SAP2000 frame / area modifiers were never read (FrameObj.GetModifiers returns code 1 through comtypes unless
  the ref array is passed in; get_object_assignments and the read-backs now pass it).
- The ETABS "API-built wall unstable" item from 0.6: a wall made with create_areas on a grid-only model is stable,
  base shear = the load; the instability was specific to the steel-deck template.
- Tests: offline 51 -> 56; `tests/run_live_phase3c.bat` RESULT=OK (52 checks): releases PL/4 = 10.000 kNm and
  PL^3/48EI = 0.25000 mm, fixed bar under +30 deg -1188.00 kN = -E A alpha dT (SAP2000, ETABS), gradients
  E I alpha g = 5.2800 kNm (SAP2000, ETABS), point spring 5.0000 mm, slab on subgrade q / ks = 0.5000 mm, in all
  three programs where they apply.

## 0.8.0 - 2026-11-26

Phase 3, batch 2: definitions. Eight edit actions (new group "Definitions"), each with dry_run, snapshot,
allow_unlock, name checks, `replace` to change an existing definition, and an answer read back from the program.

- `define_material`: concrete / steel / rebar / tendon / aluminum / cold-formed / other from the user's E, Poisson, unit
  weight and f'c or fy / fu (only the values given are set; the program's defaults for the type are kept for the
  rest, e.g. stress-strain parameters, and listed), or from the program's library (region, standard, grade).
- `define_frame_section`: rectangle, circle, I, pipe, tube, angle, channel, tee, general (12 properties from the user)
  or from a property file; optional modifiers; read back with the program's section properties (GetSectProps).
- `define_area_section`: SAP2000 shell / plate (thin, thick) / membrane with bending thickness; ETABS / SAFE slab
  (slab, drop, stiff, mat, footing) or wall as thin / thick shell or membrane; optional modifiers. Kinds and
  parameters are per edition.
- `define_spring_property` (ETABS / SAFE): point (6 stiffnesses) or area (subgrade-type) spring properties;
  `get_definition_details` kind springs now reports the stiffnesses.
- `define_load_pattern` (type, self-weight multiplier, own linear static case), `define_load_case` (linear static
  with factors, modal eigen, modal Ritz with starting vectors), `define_combination` (linear add, envelope, absolute
  add, SRSS, range; cases and combinations found by name), `set_mass_source` (elements / added masses / load patterns;
  SAP2000 named mass sources).
- Tests: offline 46 -> 51 (stateful fake definitions); `tests/run_live_phase3b.bat`: in all three programs every
  definition read back, and a 4 m cantilever of the new 0.4 x 0.4 section (E = 25 GPa) matches hand values: tip
  deflection PL^3/3EI = 4.000 mm (4.00003, shear deformation suppressed by modifiers), case x 2 = 8.000, combination
  1.4 SDL = 5.600, envelope 5.600; SAP2000 / ETABS first period with mass only from a 10 kN load = 2 pi sqrt(m/k) =
  0.12690 s (0.126897). RESULT=OK.

## 0.7.1 - 2026-11-26

- Installers: Claude Desktop 6.x reads `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude_desktop_config.json`, not the
  two files install.bat wrote (`%APPDATA%\Claude\` and the Store package's `LocalCache`), so 0.7.0 added `etabs`,
  `sap2000`, `safe` and removed `csi` in files Claude no longer reads. That file is now configured too (its other
  settings kept, backed up first). `tools/diag_claude_config.py` (`tests\run_diag_claude_config.bat`) lists every
  Claude config file with its server names, read-only.
- Tests: offline 45 -> 46.

## 0.7.0 - 2026-11-26

One server per program: ETABS, SAP2000 and SAFE each get their own package, MCP server and tool. One code base.

- Editions (`server/edition.py`): `etabs-mcp-server.exe`, `sap2000-mcp-server.exe`, `safe-mcp-server.exe` are one build
  under three names; the exe takes its program from its name (`server.py --program X` or `CSI_MCP_PROGRAM` in
  development). Server and tool name `etabs` / `sap2000` / `safe` (split: `etabs_read` / `etabs_edit` ...).
- Each edition lists only its program's actions, parameters and option values, worded for that program; the tool
  text opens with the program's usage notes (`programs/*.py` USAGE). `software` is hidden and filled in; another
  program is refused with the name of its tool. Program-only options (`surface_pressure`, `joint_patterns`,
  `springs`, `story_drifts`, `pier_forces`, `story_charts` ...) and parameters (`face`, `joint_pattern`, `story`,
  `drift_limit`) are declared on the action, hidden from the other editions and refused there with the program's
  own alternative (e.g. "split the wall into strips ... per strip uniform load" in ETABS).
- Audit of the shared code against the installed type libraries: every remaining program branch matches an API
  difference (bulk readers, grid / story API, diaphragms and spring properties in ETABS / SAFE; auto mesh, divide,
  joint patterns, surface pressure in SAP2000), so the engine stays shared. Changes from it:
  `create_frame_element` returns `label` / `story` in SAFE as well as ETABS (`FrameObj.GetLabelFromName` exists in
  both; the keys were `etabs_label` / `etabs_story`); pier / spandrel forces offered in ETABS only (SAFE's API has
  the call but SAFE models have no piers).
- Packages: `build_package.bat` builds the server once and `tools/package_editions.py` makes `EtabsMcp.zip`,
  `Sap2000Mcp.zip`, `SafeMcp.zip` (exe, install / uninstall, INSTALL.txt and ACTIONS.md of that program). install.bat
  installs to `%LOCALAPPDATA%\CsiMcp\<program>\`, adds the program's entry to Claude Desktop / Codex and removes the
  old combined `csi` entry and exe. Windows lock per program, so the three servers do not block each other.
- `server.py` without `--program` still serves all three in one tool `csi` (development and offline tests; not
  packaged).
- Docs: `docs/ACTIONS-ETABS.md`, `-SAP2000.md`, `-SAFE.md` (generated), `docs/ACTIONS.md` index.
- Tests: offline 41 -> 45 (edition from exe name, tool names, program-only text and options, software filled in,
  other program refused, client config replaces `csi`); `run_exe_check.bat` checks the three packaged exes.

## 0.6.0 - 2026-11-26

Phase 3, first batch: one package with a program layer, area mesh, joint patterns and area loads.

- Program layer (`server/programs/`): `CSI_MCP_PROGRAMS` (e.g. `ETABS,SAFE`) limits the server to some programs -
  only their actions are listed (shorter tool text), other `software` values are refused, `list_programs` checks
  only them. Each action declares the programs whose API has it; the listing tags program-only actions
  (`get_stories [ETABS, SAFE]`, `set_area_mesh [SAP2000]`). Program-specific code and the capability table (from
  the API matrix) are in `programs/sap2000.py`, `etabs.py`, `safe.py`; a request a program's API cannot do is
  refused with the nearest alternative.
- `set_area_mesh` (SAP2000): auto mesh of areas by divisions, max size or the general divide tool, or none; or
  divide areas into smaller area objects; restraints carried to the new edge joints by default. Divide uses
  `EditArea.Divide` (through comtypes `Divide_1` refuses every argument count on SAP2000 27.1, see
  `tests/diag_divide.py`); since `Divide` has no edge-restraint option, the server gives each new joint on an
  original edge the restraint its two corners share.
- `define_joint_pattern` (SAP2000): hydrostatic (unit weight x depth below a fluid level, 0 above) or linear
  (A*x + B*y + C*z + D, with positive / negative-only restriction); reports values at the highest and lowest joints.
- `assign_area_load`: uniform and uniform-to-frame (one- / two-way) in all programs; surface pressure on a shell
  face scaled by a joint pattern in SAP2000 (hydrostatic / earth pressure on walls). Names checked first (ETABS /
  SAFE answer 0 for unknown names).
- Reading: `get_object_assignments` shows area auto mesh, surface-pressure and uniform-to-frame loads and joint
  pattern values; `get_definition_details` kind `joint_patterns` (joints with a value, min / max and where).
- Tests: offline 37 -> 41; `tests/run_live_phase3.bat`: hydrostatic cantilever wall in SAP2000 checked against
  statics for three meshes (|FY| = 160 kN, |MX| = 213.33 kNm to 1e-7; tip deflection converges 6.042 -> 5.983 ->
  5.968 mm), divide 2 x 2 with the base fixity carried and statics unchanged, uniform area loads in ETABS and SAFE
  against the base reaction. RESULT=OK.

## 0.5.1 - 2026-11-26

V1 verification against CSI's own verification examples (closes Phase 2).

- `tests/run_verify_v1.bat`: 38 of CSI's example models (SAP2000 frames, response spectrum, modal and direct
  time history, buckling, plates and shells; ETABS Examples 01, 02, 04, 05, 06; SAFE plate Examples 1-3 in three
  meshes) are copied, opened, analysed and read through the MCP's own actions (`run_analysis`, `get_results`,
  `get_analysis_log`) and compared with CSI's published program values: 238 / 238 match (within the rounding of
  the published value or 0.05 %), every solver log stable. `tests/run_verify_inventory.bat` lists the models'
  cases, joints and frames (used to write the expected values). The examples stay in "CSI Solved Examples"
  (excluded from Git and from the source zip); the expected values file is local only.
- `get_analysis_log`: also reads the stability check of nonlinear cases ("NUMBER FOUND AT FINAL CONVERGED STATE")
  and keeps the worst count over all cases (`stability_checks` = number of checks found).

## 0.5.0 - 2026-11-26

Phase 2 (results depth) and report stage R3 (result diagrams) of the roadmap. All read only.

- `get_results` (server/results.py): typed results through the program's results API - joint displacements /
  reactions, frame forces at the output stations, frame joint forces, shell forces and stresses, mode shapes, base
  reactions, modal periods / participating mass ratios / participation factors, buckling factors, story and joint
  drifts (ETABS / SAFE), pier / spandrel forces (ETABS), section cuts. Every object of the group 'All' in one call
  (or named objects / a group); chosen cases and combinations; `step_option` envelope | step_by_step | last_step for
  nonlinear, history, multi-step cases and multi-valued combinations; governing max / min / |max| per component with
  where and in which case; `envelope_by_object`; `component` sorts the rows; `export` auto | csv | xlsx | json.
  The output selection and step options the user had in Results.Setup are put back afterwards.
- `get_analysis_log`: the solver's <model>.LOG / .OUT - stability check (negative stiffness eigenvalues), warning
  and info messages, cases solved, modes found, model counts, start / complete time.
- Report R3: section `result_diagrams` in `export_report` for one case / combination (`result_case`, default the
  first combination, else the first linear static case): deformed shape, support reactions with F3, frame force
  diagrams per elevation (default `bending` = each member's in-plane moment, M3 or M2 from its local axes read with
  FrameObj.GetTransformationMatrix, drawn on its local -2 / -3 side), shell contours per level
  (`shell_component`), ETABS story drift and story shear charts (`drift_limit` from the engineer).
- Newest method variants where CSI has them, older ones as fallback: RespCombo.GetCaseList_1 (mode numbers),
  LoadCases.GetTypeOAPI_1 (design type, auto-created), PropFrame.GetISection_1 / GetTube_1 (fillet / corner radius).
- XLSX export (openpyxl, new requirement: run setup_server.bat again).
- Tests: offline 32 -> 37; `tests/run_live_phase2.bat` with hand checks on the reference models.

## 0.4.0 - 2026-11-26

Phase 1 (full model read) and report stage R2 (model diagrams) of the roadmap. All read only.

- New group "Model reading" (`server/model_read.py`): `get_grids` (ETABS / SAFE grid API; SAP2000 'Grid Lines'
  table), `get_stories`, `get_groups` (counts per object type, members on request), `get_objects` (points with
  coordinates and support, frames with section, end points, coordinates, length and vertical / horizontal /
  inclined, areas with property, corner points, area and levels; ETABS / SAFE label and story; `story` filter),
  `get_object_assignments` (points: restraint, springs, diaphragm, mass, groups, joint loads; frames: section,
  releases, end offsets, insertion point, modifiers, local axis, material overwrite, pier / spandrel, groups,
  distributed and point loads; areas: property, modifiers, local axis, opening, diaphragm, springs, pier /
  spandrel, groups, uniform loads; defaults left out unless `non_default_only` is false), `get_definition_details`
  (materials, frame sections, area sections, springs, load patterns), `get_load_case_details`, `get_combo_details`,
  `get_mass_source`, `get_selected`, and in Output `export_model_snapshot` (the whole model, assignments and loads
  included, to one JSON file).
- ETABS / SAFE use the bulk readers (PointObj.GetAllPoints, FrameObj.GetAllFrames, AreaObj.GetAllAreas,
  PropFrame.GetAllFrameProperties_2, *.GetLabelNameList); SAP2000 has none and is read object by object. Lists
  longer than max_rows also go in full to CSV / JSON in the output folder (export_path).
- Report R2: new `diagrams` section in `export_report` (on by default): 3-D overview, plan per story / level (grid
  lines with bubbles, beams with section names, columns as squares, areas, supports), elevation per grid line (or
  per frame plane in SAP2000) with story lines, and one load view per load pattern with the assigned values; drawn
  with reportlab.graphics (`server/diagrams.py`, no new dependency). Parameters `diagrams`, `diagram_patterns`,
  `max_plans`; the result gives the number of `figures`.
- Tests: offline 26 -> 32 (fake model now has geometry, grids, stories, groups, loads); `tests/run_live_phase1.bat`
  reads the three reference models back and compares with the programs' per-object answers.

## 0.3.0 - 2026-11-26

Phase 0 (foundation) and report stage R1 of the roadmap. Decisions recorded: design with the code the designer
chooses is allowed (Phase 6); report layout per request, A4 portrait by default.

- API capability matrix (`tools/run_api_matrix.bat`): every interface, method and signature of the installed type
  libraries (ETABS 23.2: 129 interfaces / 1338 methods, SAP2000 27.1: 171 / 2135, SAFE 23.3: 130 / 1343) in
  `docs/api/` and `docs/API_MATRIX.md`, plus a run-time probe of every SapModel object in each program (all answer).
- Edit safety: `dry_run` on every edit action (checks everything, reports what would happen, changes nothing);
  `snapshot` on create_frame_element, assign_point_or_frame_load and run_analysis, and the `snapshot_model` action
  (copy of the model file as last saved in `_csi_mcp_snapshots` next to the model; the program is not touched);
  change log `Documents\CsiMcp\change_log.jsonl`, one line per edit that ran (ok or failed), dry runs not logged.
- Large-output policy: `query_database_table` `export` = auto (default: full filtered table to CSV in
  `Documents\CsiMcp\exports` when the rows are cut to max_rows) | csv | json | none; `export_path` returned.
  Output folder: `CSI_MCP_OUTPUT`, else `Documents\CsiMcp`.
- Report R1: `export_report` - PDF (reportlab) with cover, model (counts, case status, project information),
  definitions (materials, sections, patterns, cases, combinations with factors), chosen database tables and headline
  results; program / version, model file and units on every page; wide tables split into column groups; tables
  longer than max_rows_per_table also written to CSV; A4 portrait by default, page_size A3 / A2 / Letter / Legal and
  orientation landscape / auto on request.
- Reference models (`tests/reference_models.py`): SAP2000 portal + shell plate, ETABS 3-storey steel deck + wall,
  SAFE mat on soil springs with column loads; built and saved by `tests/run_live_phase0.bat`.
- requirements: reportlab.

## 0.2.1 - 2026-11-26

Hardening from an external code audit (ChatGPT), reviewed and merged selectively; offline tests 13 -> 21.

- Parameters: Pydantic strict mode, NaN / infinity refused, duplicate object names in one load call refused; tool
  arguments other than `action` / `params` refused with a tool error.
- COM thread: bounded queue (32 pending), COM-initialisation failure reported to callers, shutdown cancels pending
  calls and releases COM on the STA thread; COM released on every exit.
- Protocol: original stdout pipe reserved before COM loads; own stdio framing (1 MB frames, strict JSON-RPC validation,
  initialisation order, duplicate ids, rate limit, 8 MB result cap); heartbeat only with a progress token; `help`
  answers without waiting for the COM thread; `--chatgpt` mode (split tools, short descriptions).
- Model safety: Windows mutex between CSI MCP processes; connection pinned per action (no silent re-attach during an
  edit); lock state that cannot be read blocks edits; `program_path` limited to the CSI install folder or the
  configured `CSI_MCP_<PROGRAM>_EXE`; `disconnect` keeps the connection if `ApplicationExit` fails; a new blank model
  failing on launch is reported.
- Return codes: a missing / non-integer return code is an error; table record count x field count must equal the data
  length; duplicate column keys refused; 10 M-cell limit per table read.
- Analysis: run flags must be readable and at least one case selected; every selected case must finish (status read
  failure reported); frame created but section assignment failed -> error naming the frame.
- Display selection: snapshot required before changing it; restored and read back; errors during restore never hide
  the read error.
- Units: restore checked against `GetPresentUnits`; a restore failure is raised only when it is the only failure.
- Tables: values no longer rounded to 6 decimals (small rotations / drifts kept); numeric columns validated before
  summaries; `!=` filter ignores blanks; OR filters limited to 64 parts; `LoadCombo` kept as text.
- Not taken from the audit: dropping the `(count, list)` signature fallback for `Set...SelectedForDisplay`, dropping
  the keyword fallback for summary tables (both proven on the installed versions), hiding the exception text from the
  model, the unused `tomlkit` requirement, and failing a read when SAFE cannot re-set an empty selection.

## 0.2.0 - 2026-11-26

Restructured to the civil3d / revit MCP pattern and tested live on SAP2000 27.1.0, ETABS 23.2.0 and SAFE 23.3.2.

- One tool `csi(action, params)` (split into `csi_read` / `csi_edit` with `CSI_MCP_SPLIT=1`); every action defined
  once in `server/actions.py` (Pydantic parameters, unknown parameters refused); `catalog.py` renders the tool
  description and `help`; `docs/ACTIONS.md` generated from it.
- Actions: help, list_programs, connect, disconnect, get_model_status, list_definitions, open_or_save_model,
  set_units, create_frame_element, assign_point_or_frame_load, run_analysis, list_available_tables,
  query_database_table, get_analysis_summary.
- Failures come back as tool errors with error_type, message and hint; partial load assignment and analysis problems
  return the full result as the error.
- Progress heartbeat every 10 s while an action runs (analysis, opening files).
- Fixes found by the live tests:
  - SAFE ProgID is `CSI.SAFE.API.ETABSObject` only.
  - `(Untitled)` and ETABS' `.$et` working copy no longer break save / run_analysis.
  - Point / frame names are checked against the model (ETABS and SAFE return 0 for unknown names).
  - Empty display selection (code 1, count 0) read as "nothing selected"; SAFE's internal `~LLRF` case skipped.
  - Display selection changed only when it differs, and restored.
  - Identifier columns (Label, Joint, Story ...) stay text.
  - Base reaction summaries leave out modal (mode-shape) rows.
- `setup_server.bat` (server\.venv, comtypes wrappers pre-generated, client config snippets), `--configure-clients`
  / `--remove-clients`, `build_package.bat` (one-exe package), `install.bat` / `uninstall.bat`,
  `publish_to_github.bat`.
- Tests: offline (fake CSI model), live_read (open programs, units and selection unchanged), live_edit (scratch
  instances, full cycle), protocol / exe checks, SAFE table diagnostic.

## 0.1.0 - 2026-11-26

First version: FastMCP server with nine tools, STA COM thread, units scoping, lock guard, table filters and summaries
(not tested on the CSI programs).
