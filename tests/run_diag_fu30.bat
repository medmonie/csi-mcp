@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_fu30.py" %* > "%~dp0results\diag_fu30.txt" 2>&1
