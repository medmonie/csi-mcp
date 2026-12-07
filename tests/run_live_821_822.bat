@echo off
rem 8.21 - 8.27 live tests in turn (about 12 minutes). Output tests\results\live_821.txt ... live_825.txt
call "%~dp0run_live_821.bat" %*
call "%~dp0run_live_822.bat" %*
call "%~dp0run_live_823.bat" %*
call "%~dp0run_live_825.bat" %*
