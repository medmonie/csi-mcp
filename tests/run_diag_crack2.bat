@echo off
rem Probe 2: floor cracking assignments (SAFE S16 copy, ETABS one-way slab). Output tests\results\diag_crack2.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0diag_crack2.py" > "%~dp0results\diag_crack2.txt" 2>&1
