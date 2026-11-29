"""Runtime configuration. Every value can be overridden via environment variables."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Where yt-dlp writes finished files (and .part fragments while running)
DOWNLOAD_DIR = Path(os.environ.get("DOWNLOAD_DIR", BASE_DIR / "downloads"))
# Project-local static binaries (ffmpeg / ffprobe)
BIN_DIR = Path(os.environ.get("BIN_DIR", BASE_DIR / "bin"))
# Frontend assets served by the API process
STATIC_DIR = BASE_DIR / "static"

DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))

# Finished files are kept this long before the janitor deletes them
FILE_TTL_MINUTES = int(os.environ.get("FILE_TTL_MINUTES", "30"))
CLEANUP_INTERVAL_SECONDS = int(os.environ.get("CLEANUP_INTERVAL_SECONDS", "60"))
# yt-dlp workers running at the same time
MAX_CONCURRENT_DOWNLOADS = int(os.environ.get("MAX_CONCURRENT_DOWNLOADS", "2"))

MAX_URL_LENGTH = int(os.environ.get("MAX_URL_LENGTH", "2048"))

# Optional proxy for foreign platforms (YouTube etc.). Leave empty to follow
# the system HTTP(S)_PROXY environment variables, or set nothing for direct.
# Domestic platforms (Bilibili, Douyin...) always bypass the proxy.
PROXY_URL = os.environ.get("PROXY_URL", "").strip()
