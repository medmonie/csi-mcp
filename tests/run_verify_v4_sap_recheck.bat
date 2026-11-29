@echo off
rem V4 (SAP2000) re-check of three examples. Output tests\results\verify_v4_sap_recheck.txt
if not exist "%~dp0results" mkdir "%~dp0results"
"%~dp0..\server\.venv\Scripts\python" "%~dp0verify\verify_v4_sap.py" --only "AS 3600-2009 CFD Ex003" --only "EN 2-2004 CEN CFD Ex002" --only "NZS 3101-2006 CFD Ex001" --only "ACI 318-08 CFD Ex001" %* > "%~dp0results\verify_v4_sap_recheck.txt" 2>&1
