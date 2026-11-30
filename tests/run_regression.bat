@echo off
rem Regression run for a release: selected live suites in turn, one summary (tests\results\regression_summary.txt).
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0run_regression.py" %* > "%~dp0results\regression_run.txt" 2>&1
