"""FastAPI application: REST API + static frontend hosting."""

import re
import socket
import urllib.parse
from contextlib import asynccontextmanager
from mimetypes import guess_type
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import downloader
from config import HOST, PORT, MAX_URL_LENGTH, STATIC_DIR, PROXY_URL
from tasks import TaskStore

store = TaskStore()


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.start()
    yield
    store.stop()


app = FastAPI(title="万能取件 · 视频下载", lifespan=lifespan)


class ParseBody(BaseModel):
    url: str


class TaskBody(BaseModel):
    url: str
    preset: str = "best"


# ------------------------------------------------------------------ helpers
PRIVATE_HOST_RE = re.compile(
    r"^(localhost|127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|\[::1\])",
    re.IGNORECASE,
)


def validate_url(url: str) -> str:
    """Basic input hygiene: http(s) only, has a host, not a local address."""
    url = (url or "").strip()
    if not url or len(url) > MAX_URL_LENGTH:
        raise HTTPException(400, "链接为空或过长")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise HTTPException(400, "请粘贴以 http(s):// 开头的完整视频链接")
    host = urllib.parse.urlparse(url).hostname or ""
    if not host:
        raise HTTPException(400, "链接缺少主机名，请检查是否完整")
    if PRIVATE_HOST_RE.match(host):
        raise HTTPException(400, "不支持本地或内网地址")
    return url


def lan_url() -> str:
    """Best-effort LAN address so phones on the same Wi-Fi can connect."""
    ip = "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80), )
            ip = s.getsockname()[0]
    except OSError:
        pass
    return f"http://{ip}:{PORT}/"


# --------------------------------------------------------------------- api
@app.get("/api/health")
def api_health():
    import os

    foreign = PROXY_URL or (
        "env" if (os.environ.get("HTTP_PROXY") or os.environ.get("HTTPS_PROXY")) else ""
    )
    return {"ok": True, "lan_url": lan_url(), "proxy_foreign": foreign}


@app.post("/api/parse")
def api_parse(body: ParseBody):
    url = validate_url(body.url)
    try:
        return downloader.parse_video(url)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, downloader.friendly_error(exc)) from exc


@app.post("/api/tasks")
def api_create_task(body: TaskBody):
    url = validate_url(body.url)
    if body.preset not in downloader.PRESETS:
        raise HTTPException(400, "未知的画质档位")
    task_id = store.create(url, body.preset)
    return {"id": task_id}


@app.get("/api/tasks")
def api_list_tasks():
    return [store.snapshot(t) for t in store.list()]


@app.get("/api/tasks/{task_id}")
def api_get_task(task_id: str):
    task = store.get(task_id)
    if not task:
        raise HTTPException(404, "运单不存在")
    return store.snapshot(task)


@app.delete("/api/tasks/{task_id}")
def api_cancel_task(task_id: str):
    if not store.cancel_or_remove(task_id):
        raise HTTPException(404, "运单不存在")
    return {"ok": True}


@app.get("/api/tasks/{task_id}/file")
def api_task_file(task_id: str):
    task = store.get(task_id)
    if not task:
        raise HTTPException(404, "运单不存在")
    if task["status"] != "done" or not task["filepath"]:
        raise HTTPException(400, "文件还没准备好，等下载完成后再试")
    path = Path(task["filepath"])
    if not path.exists():
        raise HTTPException(404, "文件已过期被清理，请重新下载")
    media_type = guess_type(path.name)[0] or "application/octet-stream"
    # FileResponse sets an RFC 5987 filename* for non-ascii names
    return FileResponse(path, media_type=media_type, filename=task["filename"])


# frontend last, so /api/* always wins
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)
