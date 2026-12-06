@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_named_display.py" %* > "%~dp0results\diag_named_display.txt" 2>&1
