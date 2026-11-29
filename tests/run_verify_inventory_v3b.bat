@echo off
rem V3 batch 3: inventory of the candidate CSI verification models (copies only, no analysis).
rem   run_verify_inventory_v3b.bat [--hidden]      Output: tests\results\verify_inventory_v3b.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\inventory.py" --v3b SAP2000 %* > "%~dp0results\verify_inventory_v3b.txt" 2>&1
