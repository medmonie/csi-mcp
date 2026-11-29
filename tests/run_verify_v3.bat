@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\verify_v3.py" %* > "%~dp0results\verify_v3.txt" 2>&1
