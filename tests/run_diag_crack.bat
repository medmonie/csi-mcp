@echo off
rem Probe: cracked slab analysis tables in SAFE (copy of S16) and ETABS. Output tests\results\diag_crack.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_crack.py" > "%~dp0results\diag_crack.txt" 2>&1
