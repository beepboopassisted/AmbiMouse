@echo off
setlocal
set "PYW=pythonw"
where pythonw >nul 2>nul || set "PYW=pyw -3"
if /i "%~1"=="stop" (%PYW% -I -S -B "%~dp0AmbiMouse.pyw" --quit) else (start "" %PYW% -I -S -B "%~dp0AmbiMouse.pyw")
