@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_loads_compare.py" %* > "%~dp0results\live_loads_compare.txt" 2>&1
