@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\run_v5.py" %* > "%~dp0results\v5_run.txt" 2>&1
