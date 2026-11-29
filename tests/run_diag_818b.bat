@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_818.py" --second > "%~dp0results\diag_818b.txt" 2>&1
