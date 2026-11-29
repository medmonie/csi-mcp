@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_819.py" %* > "%~dp0results\live_819.txt" 2>&1
