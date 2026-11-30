@echo off
rem ETABS API after the 23.3.2 install: type library compared with the 23.2 dump + the 23.2 refusals tried again.
rem Output tests\results\diag_etabs_2332.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_etabs_2332.py" > "%~dp0results\diag_etabs_2332.txt" 2>&1
