@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_820.py" %* > "%~dp0results\diag_820.txt" 2>&1
