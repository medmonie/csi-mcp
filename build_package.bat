@echo off
rem Builds the distributables in dist\ (log: package_build.txt). One server build, packaged once per program:
rem   EtabsMcp.zip / Sap2000Mcp.zip / SafeMcp.zip   etabs- / sap2000- / safe-mcp-server.exe (no Python needed; the exe
rem                                                takes its program from its name), install.bat / uninstall.bat,
rem                                                INSTALL.txt, ACTIONS.md of that program
rem   CsiMcp-source.zip  clean source tree (no .venv, dist, results, logs)
rem Needs on THIS machine only: server\.venv (run setup_server.bat once).
setlocal
cd /d "%~dp0"
set "LOG=%~dp0package_build.txt"
echo CSI MCP package build  %DATE% %TIME% > "%LOG%"
if not exist "server\.venv\Scripts\python.exe" (echo server\.venv missing: run setup_server.bat first >> "%LOG%" & goto fail)
rem Keep unrelated files in existing output directories.
set "OUT=build\bin"
if not exist "%OUT%" mkdir "%OUT%"

echo [1/3] offline tests >> "%LOG%"
server\.venv\Scripts\python -m pytest tests -q -p no:cacheprovider >> "%LOG%" 2>&1 || goto fail

echo [2/3] server exe >> "%LOG%"
rem Exact versions (server\requirements.lock) so a rebuild of the same commit holds the same libraries.
server\.venv\Scripts\python -m pip install -r server\requirements.lock >> "%LOG%" 2>&1 || goto fail
server\.venv\Scripts\python -m PyInstaller --onefile --noconfirm --name csi-mcp-server --collect-all mcp --paths server ^
  --hidden-import catalog --hidden-import edition --hidden-import actions --hidden-import csi_bridge --hidden-import table_tools ^
  --hidden-import client_config --hidden-import stdio_transport --hidden-import windows_lock --hidden-import safety --hidden-import model_read --hidden-import modelling --hidden-import definitions --hidden-import objects --hidden-import db_edit --hidden-import tables_edit --hidden-import geometry --hidden-import model_spec --hidden-import design --hidden-import program_specific --hidden-import autoload --hidden-import slabs --hidden-import sap_objects --hidden-import sap_analysis --hidden-import doc_export --hidden-import excel_export --hidden-import rebar --hidden-import sections --hidden-import area_material --hidden-import loads87 --hidden-import geometry89 --hidden-import grids810 --hidden-import assign811 --hidden-import raw_api --hidden-import results88 --hidden-import analysis813 --hidden-import design_forces --hidden-import sap818 --hidden-import links817 --hidden-import cracked --hidden-import props821 --hidden-import cases822 --hidden-import cuts823 --hidden-import design824 --hidden-import detailing825 --hidden-import funcs826 --hidden-import objects827 --hidden-import cases86 --hidden-import programs --hidden-import programs.sap2000 --hidden-import programs.etabs --hidden-import programs.safe --hidden-import results --hidden-import diagrams --hidden-import report --hidden-import chatgpt_tunnel --hidden-import tomlkit --collect-all reportlab --collect-all openpyxl --collect-submodules comtypes ^
  --distpath "%OUT%" --workpath build\work --specpath build\work server\server.py >> "%LOG%" 2>&1 || goto fail
if not exist "%OUT%\csi-mcp-server.exe" goto fail

echo [3/3] edition packages and source archive >> "%LOG%"
server\.venv\Scripts\python tools\gen_docs.py >> "%LOG%" 2>&1 || goto fail
server\.venv\Scripts\python tools\package_editions.py "%OUT%\csi-mcp-server.exe" >> "%LOG%" 2>&1 || goto fail

echo RESULT=OK >> "%LOG%"
echo Packages built: dist\EtabsMcp.zip, dist\Sap2000Mcp.zip, dist\SafeMcp.zip  (see package_build.txt)
exit /b 0
:fail
echo RESULT=FAILED >> "%LOG%"
echo Package build failed: see package_build.txt
exit /b 1
