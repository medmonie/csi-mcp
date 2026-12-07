@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_821.py" %* > "%~dp0results\live_821.txt" 2>&1
