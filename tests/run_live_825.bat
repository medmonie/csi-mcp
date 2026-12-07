@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_825.py" %* > "%~dp0results\live_825.txt" 2>&1
