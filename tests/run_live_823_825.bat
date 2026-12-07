@echo off
rem 8.23 and 8.25-8.27 live tests in turn. Output tests\results\live_823.txt, live_825.txt
call "%~dp0run_live_823.bat" %*
call "%~dp0run_live_825.bat" %*
