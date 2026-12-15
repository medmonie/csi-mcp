@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_plots_finish.py" %* > "%~dp0results\live_plots_finish.txt" 2>&1
