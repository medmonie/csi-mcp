@echo off
rem Live test: cracked slab analysis (SAFE on a copy of CSI Example 16; ETABS one-way slab). Output tests\results\live_crack.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0live_crack.py" %* > "%~dp0results\live_crack.txt" 2>&1
