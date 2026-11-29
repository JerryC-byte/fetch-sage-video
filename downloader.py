"""Thin wrapper around yt-dlp's Python API.

We only use two stock capabilities of yt-dlp (no source modification):
  - metadata parsing:   extract_info(url, download=False)
  - full download:      extract_info(url, download=True)
Each quality preset maps to a single yt-dlp format selector string.
"""

import os
import re
import shutil
import urllib.parse

import yt_dlp

from config import BIN_DIR, DOWNLOAD_DIR, PROXY_URL

# Quality presets shown in the UI. `format` is a yt-dlp format selector;
# audio presets add a postprocessor to re-extract the best audio stream.
PRESETS = {
    "best": {
        "label": "最佳画质",
        "format": "bv*+ba/b",
        "audio": False,
    },
    "1080p": {
        "label": "1080p 以内",
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b",
        "audio": False,
    },
    "720p": {
        "label": "720p 以内",
        "format": "bv*[height<=720]+ba/b[height<=720]/b",
        "audio": False,
    },
    "audio": {
        "label": "仅音频 MP3",
        "format": "ba/b",
        "audio": True,
    },
}


class DownloadCancelled(Exception):
    """Raised inside progress hooks to abort an in-flight download."""


# Platforms reachable directly from mainland China: never route them
# through the proxy even when one is configured.
DOMESTIC_DOMAINS = (
    "bilibili.com", "b23.tv", "hdslb.com",
    "douyin.com", "iesdouyin.com",
    "kuaishou.com", "weibo.com", "weibo.cn",
    "qq.com", "youku.com", "iqiyi.com", "mgtv.com",
    "ixigua.com", "toutiao.com",
    "xiaohongshu.com", "xhslink.com",
    "acfun.cn", "163.com", "sohu.com", "ku6.com", "ifeng.com",
)


def _is_domestic(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host.endswith(".cn"):
        return True
    return any(host == d or host.endswith("." + d) for d in DOMESTIC_DOMAINS)


def _proxy_for_url(url: str) -> str | None:
    """Split routing: domestic -> forced direct, foreign -> configured proxy.

    yt-dlp semantics: proxy="" bypasses environment proxies (direct),
    proxy=None follows HTTP(S)_PROXY environment variables.
    """
    if _is_domestic(url):
        return ""
    return PROXY_URL or None


def _base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        # Take the first entry if the URL points at a playlist
        "noplaylist": True,
        "playlist_items": "1",
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 30,
        "concurrent_fragment_downloads": 4,
    }
    # yt-dlp only enables deno by default; YouTube needs a JS runtime to
    # solve its signature challenges or every stream is dropped (leaving
    # only storyboards -> "Requested format is not available").
    if shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}
    return opts


def _ffmpeg_location() -> str | None:
    """Find an ffmpeg binary: project bin/ → system PATH → imageio-ffmpeg."""
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    if (BIN_DIR / exe).exists():
        return str(BIN_DIR)
    found = shutil.which("ffmpeg")
    if found:
        return None  # on PATH already; let yt-dlp resolve it itself
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def parse_video(url: str) -> dict:
    """Resolve metadata without downloading. Returns a small normalized dict."""
    opts = _base_opts()
    opts["proxy"] = _proxy_for_url(url)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.sanitize_info(ydl.extract_info(url, download=False))
    if info.get("_type") == "playlist" and info.get("entries"):
        info = info["entries"][0]
    return {
        "title": info.get("title") or "未命名视频",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail") or "",
        "platform": info.get("extractor_key") or info.get("ie_key") or "",
        "webpage_url": info.get("webpage_url") or url,
    }


def download_video(url: str, preset_id: str, task_id: str,
                   on_progress, cancel_event) -> dict:
    """Run a full download for the given preset. Returns {"filepath": ...}.

    on_progress(status, percent, speed, eta) is called from the worker
    thread while yt-dlp runs. Raises DownloadCancelled when cancel_event
    is set (checked inside the progress hook).
    """
    preset = PRESETS[preset_id]

    def hook(d):
        if cancel_event.is_set():
            raise DownloadCancelled()
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            percent = round(done / total * 100, 1) if total else None
            on_progress("downloading", percent, d.get("speed"), d.get("eta"))
        elif status == "finished":
            # Download done, yt-dlp is now merging / post-processing
            on_progress("merging", None, None, None)

    opts = _base_opts()
    opts["proxy"] = _proxy_for_url(url)
    opts.update({
        "format": preset["format"],
        # task-scoped filename on disk; the friendly title only appears in
        # the Content-Disposition header when the file is served
        "outtmpl": {"default": str(DOWNLOAD_DIR / f"{task_id}.%(ext)s")},
        "progress_hooks": [hook],
    })
    ffmpeg = _ffmpeg_location()
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if preset["audio"]:
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]
    else:
        opts["merge_output_format"] = "mp4"

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        reqs = info.get("requested_downloads") or []
        if not reqs and info.get("_type") == "playlist" and info.get("entries"):
            first = info["entries"][0]
            reqs = first.get("requested_downloads") or []
        filepath = reqs[0]["filepath"] if reqs else ydl.prepare_filename(info)

    if cancel_event.is_set():
        _silent_unlink(filepath)
        raise DownloadCancelled()
    return {"filepath": filepath}


def safe_filename(title: str, ext: str) -> str:
    """Turn a video title into a safe download filename for Content-Disposition."""
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", title)
    name = re.sub(r"\s+", " ", name).strip()[:80]
    return f"{name or 'video'}.{ext}"


def friendly_error(exc: Exception) -> str:
    """Map raw yt-dlp errors to short, plain-Chinese messages."""
    raw = str(exc)
    text = raw.replace("ERROR: ", "").strip()
    lower = text.lower()
    if "unsupported url" in lower:
        return "暂不支持这个链接，检查一下是否完整"
    if "video unavailable" in lower or "private video" in lower:
        return "视频不可用（可能已删除或设为私密）"
    if "sign in" in lower or "cookies" in lower or "login" in lower:
        return "该平台需要登录才能下载这条内容"
    if "http error 404" in lower:
        return "视频不存在（404）"
    if "http error 403" in lower:
        return "没有访问权限（403）"
    # specific network causes first, the generic "unable to download" fallback last
    if "proxy" in lower or "tunnel connection failed" in lower:
        return "代理连不上，请检查 start.bat 里 PROXY_URL 的地址和端口是否填对"
    if "connection refused" in lower or "积极拒绝" in text:
        return "连接被拒绝：若已配置代理请检查 PROXY_URL 是否填对，未配置则是网络不稳定"
    if "requested format is not available" in lower:
        return "平台没有返回可下载的视频流，常见原因：网络不稳定或该内容需要登录，可稍后重试"
    if "unable to download" in lower or "network" in lower or "timed out" in lower:
        return "网络请求失败，请检查网络后重试"
    if "is not a valid url" in lower:
        return "链接格式不对，请检查后重试"
    return text[:200] or "下载失败，请稍后重试"


def _silent_unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass
