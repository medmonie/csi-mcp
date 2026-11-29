@echo off
rem V4 (SAP2000): CSI frame design examples through the MCP design actions. Output tests\results\verify_v4_sap.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\verify_v4_sap.py" %* > "%~dp0results\verify_v4_sap.txt" 2>&1
