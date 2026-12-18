@echo off
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_table_files.py" %* > "%~dp0results\diag_table_files.txt" 2>&1
