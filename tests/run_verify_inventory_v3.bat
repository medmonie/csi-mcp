@echo off
rem V3 batch 2: inventory of the candidate CSI verification models (copies only, no analysis).
rem   run_verify_inventory_v3.bat [SAP2000] [ETABS] [SAFE] [--hidden]      Output: tests\results\verify_inventory_v3.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\inventory.py" --v3 %* > "%~dp0results\verify_inventory_v3.txt" 2>&1
