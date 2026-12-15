@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_checks.py" %* > "%~dp0results\live_checks.txt" 2>&1
