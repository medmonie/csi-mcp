@echo off
rem Remove test / V6 scratch after checking for leftover V6 runners (see tools\cleanup_test_scratch.py). Output tests\results\cleanup.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0..\tools\cleanup_test_scratch.py" %* > "%~dp0results\cleanup.txt" 2>&1
