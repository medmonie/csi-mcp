@echo off
rem Can the ETABS shear wall design code be set through the API? New hidden ETABS, blank model, nothing saved.
rem Output tests\results\diag_shearwall_code.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_shearwall_code.py" > "%~dp0results\diag_shearwall_code.txt" 2>&1
