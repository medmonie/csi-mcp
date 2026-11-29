@echo off
rem V3: rerun only the models fixed after the last full run (29 Nov: ETABS 03, SAP2000 6-008 and 6-009).
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\verify_v3.py" --only "Example 03" --only "Example 6-008" --only "Example 6-009" %* > "%~dp0results\verify_v3_recheck.txt" 2>&1
