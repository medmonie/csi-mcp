@echo off
rem Dry run of run_cleanup_tests.bat: lists what could block cleanup and which files would be removed. Output tests\results\cleanup_check.txt
"%~dp0..\server\.venv\Scripts\python" "%~dp0..\tools\cleanup_test_scratch.py" --dry-run > "%~dp0results\cleanup_check.txt" 2>&1
