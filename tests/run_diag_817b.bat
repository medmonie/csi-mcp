@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_817b.py" %* > "%~dp0results\diag_817b.txt" 2>&1
