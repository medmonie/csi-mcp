@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_slab_compare.py" %* > "%~dp0results\live_slab_compare.txt" 2>&1
