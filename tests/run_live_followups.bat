@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_followups.py" %* > "%~dp0results\live_followups.txt" 2>&1
