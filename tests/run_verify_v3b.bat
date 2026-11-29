@echo off
rem V3 batch 3 only (SAP2000 shells, planes, solids, links from the CSI examples)  Output: tests\results\verify_v3b.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\verify_v3.py" --b3 %* > "%~dp0results\verify_v3b.txt" 2>&1
