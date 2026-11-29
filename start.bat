@echo off
rem One-click launcher for the universal video downloader (Wanneng Qujian).
rem Keep this file 100% ASCII: cmd.exe parses .bat with the ANSI codepage
rem (GBK on Chinese Windows), and any UTF-8 Chinese text corrupts parsing.
rem Also keep CRLF line endings (unix2dos) - LF-only breaks multi-line blocks.
setlocal
cd /d %~dp0

rem ===== Optional proxy for foreign platforms (YouTube etc.) =====
rem Fill in your proxy address to enable. Domestic platforms (Bilibili,
rem Douyin, Kuaishou...) always bypass the proxy automatically.
set PROXY_URL=http://127.0.0.1:7890

rem 1. ensure venv
if not exist ".venv\Scripts\python.exe" (
  echo [setup] creating venv...
  python -m venv .venv || goto :err
)

rem 2. ensure dependencies (falls back to a China mirror; add "-U" to also upgrade yt-dlp)
".venv\Scripts\python" -m pip install -r requirements.txt -q || ".venv\Scripts\python" -m pip install -r requirements.txt -q -i https://pypi.tuna.tsinghua.edu.cn/simple || goto :err

rem 3. ensure ffmpeg (project bin/ preferred; imageio-ffmpeg fallback works too)
".venv\Scripts\python" tools\fetch_ffmpeg.py

rem 4. start the server
echo.
echo [start] http://127.0.0.1:8000  (same Wi-Fi phones: see the LAN address on the page)
".venv\Scripts\python" app.py
goto :eof

:err
echo [setup] failed, please check the output above
pause
