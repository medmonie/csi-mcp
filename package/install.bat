@echo off
rem CSI MCP installer for ONE program (this package: the *-mcp-server.exe next to this file - etabs, sap2000 or
rem safe). Installs the server (a single exe, no Python needed) and adds it to Claude Desktop, Codex, Gemini CLI and
rem Antigravity (the ones found). The program itself needs nothing installed: the server talks to its Open API
rem directly. Installing removes the old combined "csi" server (0.6.0 and earlier), which the three program servers
rem replace.
setlocal
cd /d "%~dp0"
set "LOG=%~dp0install_result.txt"
echo CSI MCP install  %DATE% %TIME% > "%LOG%"
set "CLAUDE_OPEN="
for %%A in (%*) do if /i "%%~A"=="/claude_open" set "CLAUDE_OPEN=1"

set "EXE_NAME="
for %%F in (*-mcp-server.exe) do set "EXE_NAME=%%F"
if not defined EXE_NAME (
  echo The server exe ^(etabs-, sap2000- or safe-mcp-server.exe^) is missing next to install.bat. Unzip the whole package first.
  echo RESULT=FAILED: server exe missing >> "%LOG%"
  pause
  exit /b 1
)
set "NAME=%EXE_NAME:-mcp-server.exe=%"

rem Claude Desktop keeps its settings in memory and can write them back over the entry added here; it also holds the
rem server exe open. Quit it first (tray icon > Quit), then start it again after installing.
if not defined CLAUDE_OPEN tasklist /fi "imagename eq claude.exe" | find /i "claude.exe" >nul && (
  echo Claude is running. Quit Claude Desktop completely ^(tray icon ^> Quit^), then run install.bat again.
  echo ^(install.bat /claude_open installs anyway.^)
  echo RESULT=STOPPED: Claude Desktop running >> "%LOG%"
  pause
  exit /b 1
)
echo Installing the %NAME% server for %USERDOMAIN%\%USERNAME%  (%USERPROFILE%)
echo ACCOUNT %USERDOMAIN%\%USERNAME%  SERVER %NAME% >> "%LOG%"
rem The folder goes to PowerShell through an environment variable, so a name with an apostrophe cannot break the command.
set "CSIMCP_PKG=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath $env:CSIMCP_PKG -Recurse -File | Unblock-File" >> "%LOG%" 2>&1

set "SRV=%LOCALAPPDATA%\CsiMcp\%NAME%"
if not exist "%SRV%" mkdir "%SRV%"
copy /y "%EXE_NAME%" "%SRV%\" >> "%LOG%" 2>&1 || (
  echo Could not copy the server to %SRV%. If an MCP client is running it, quit the client and try again.
  echo RESULT=FAILED: server copy >> "%LOG%"
  pause
  exit /b 1
)
set "EXE=%SRV%\%EXE_NAME%"
echo SERVER %EXE% >> "%LOG%"
> "%SRV%\claude_desktop_config_snippet.json" echo { "mcpServers": { "%NAME%": { "command": "%EXE:\=\\%" } } }
> "%SRV%\gemini_config_snippet.json" echo { "mcpServers": { "%NAME%": { "command": "%EXE:\=\\%", "args": ["--gemini"], "timeout": 1800000 } } }
rem The combined server of 0.6.0 and earlier is replaced: remove its exe (its client entry is removed below).
if exist "%LOCALAPPDATA%\CsiMcp\csi-mcp-server.exe" del /q "%LOCALAPPDATA%\CsiMcp\csi-mcp-server.exe" "%LOCALAPPDATA%\CsiMcp\claude_desktop_config_snippet.json" >> "%LOG%" 2>&1

echo.
echo Connecting MCP clients:
set "CLIENTS=%SRV%\configure_clients_result.txt"
"%EXE%" --configure-clients "%EXE%" > "%CLIENTS%" 2>&1
set "CRC=%ERRORLEVEL%"
type "%CLIENTS%"
type "%CLIENTS%" >> "%LOG%"
echo CLIENTS exit %CRC% >> "%LOG%"
rem No labels or blocks below: this file has LF line ends (cmd can miss a label then) and the paths may hold brackets.
if "%CRC%"=="0" echo RESULT=OK >> "%LOG%"
if not "%CRC%"=="0" echo RESULT=PARTIAL: server installed, client settings not changed >> "%LOG%"
echo.
echo Installed:  %EXE%
if not "%CRC%"=="0" echo Some client settings could not be changed (see the lines above).
if not "%CRC%"=="0" echo Add the %NAME% entry by hand: %SRV%\claude_desktop_config_snippet.json
if not "%CRC%"=="0" echo   Claude Desktop - Settings - Developer - Edit Config, inside "mcpServers".
if not "%CRC%"=="0" echo   Gemini CLI - %%USERPROFILE%%\.gemini\settings.json: %SRV%\gemini_config_snippet.json
if not "%CRC%"=="0" echo   Antigravity - %%USERPROFILE%%\.gemini\config\mcp_config.json: the same entry with "timeoutSeconds": 1800
if not "%CRC%"=="0" echo   in place of "timeout".
if not "%CRC%"=="0" echo.
if not "%CRC%"=="0" pause
if not "%CRC%"=="0" exit /b 2
echo Next:
echo   1. Start Claude Desktop (or Codex / Gemini CLI / Antigravity) again: it shows the "%NAME%" server.
echo   2. Open the program with a model and ask for the model status.
echo.
echo This window closes in 10 seconds (press any key to close it now).
timeout /t 10 >nul
exit /b 0
