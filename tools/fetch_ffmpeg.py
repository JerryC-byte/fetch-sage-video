"""Fetch a static ffmpeg build into the project's bin/ directory.

Stdlib only (no dependencies). Tries mirrors in order until one works.
Usage:  python tools/fetch_ffmpeg.py
"""

import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BIN_DIR = BASE_DIR / "bin"
TMP_DIR = BASE_DIR / ".ffmpeg_tmp"

SOURCES = [
    # faster mirrors first; community proxies may go offline over time
    "https://ghfast.top/https://github.com/GyanD/codexffmpeg/releases/download/2025.09.29/ffmpeg-2025.09.29-essentials_build.zip",
    "https://gh-proxy.com/https://github.com/GyanD/codexffmpeg/releases/download/2025.09.29/ffmpeg-2025.09.29-essentials_build.zip",
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
]


def main() -> int:
    BIN_DIR.mkdir(exist_ok=True)
    if (BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).exists():
        print("[ffmpeg] already present in bin/, nothing to do")
        return 0

    TMP_DIR.mkdir(exist_ok=True)
    archive = TMP_DIR / "ffmpeg.zip"
    ok = False
    for url in SOURCES:
        print(f"[ffmpeg] trying {url}")
        try:
            with urllib.request.urlopen(url, timeout=60) as resp, open(archive, "wb") as f:
                shutil.copyfileobj(resp, f, length=1 << 20)
            ok = archive.stat().st_size > 10_000_000  # real builds are tens of MB
            if ok:
                break
        except Exception as exc:
            print(f"[ffmpeg] failed: {exc}")
    if not ok:
        print("[ffmpeg] all sources failed; install ffmpeg manually and rerun")
        return 1

    wanted = {"ffmpeg.exe", "ffprobe.exe"}
    with zipfile.ZipFile(archive) as zf:
        for member in zf.namelist():
            base = Path(member).name
            if base in wanted:
                with zf.open(member) as src, open(BIN_DIR / base, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    found = [p.name for p in BIN_DIR.iterdir() if p.name in wanted]
    print(f"[ffmpeg] installed {found} into {BIN_DIR}")
    return 0 if "ffmpeg.exe" in found else 1


if __name__ == "__main__":
    sys.exit(main())
