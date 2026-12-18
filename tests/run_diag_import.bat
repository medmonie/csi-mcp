@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_import.py" %* > "%~dp0results\diag_import.txt" 2>&1
