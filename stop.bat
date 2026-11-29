@echo off
rem Stop the downloader server that is listening on port 8000
setlocal
set FOUND=
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do (
  set FOUND=%%a
  echo stopping PID %%a ...
  taskkill /f /pid %%a >nul 2>&1
)
if defined FOUND (
  echo [stop] server stopped, port 8000 freed
) else (
  echo [stop] no server is listening on port 8000
)
pause
