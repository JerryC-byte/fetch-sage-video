"""In-memory task store: bounded worker pool + TTL janitor.

No database. Tasks live in a lock-guarded dict; finished files live in
DOWNLOAD_DIR and are deleted FILE_TTL_MINUTES after their task ends.
"""

import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import downloader
from config import (
    CLEANUP_INTERVAL_SECONDS,
    DOWNLOAD_DIR,
    FILE_TTL_MINUTES,
    MAX_CONCURRENT_DOWNLOADS,
)

ACTIVE_STATUSES = {"queued", "parsing", "downloading", "merging"}


class TaskStore:
    def __init__(self):
        self._tasks: dict[str, dict] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT_DOWNLOADS, thread_name_prefix="dl"
        )
        self._stop = threading.Event()
        self._janitor = threading.Thread(target=self._cleanup_loop, daemon=True)

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        # re-entrant: a stopped Thread object cannot restart, so recreate it
        with self._lock:
            if self._janitor is not None and self._janitor.is_alive():
                return
            self._stop.clear()
            self._janitor = threading.Thread(
                target=self._cleanup_loop, daemon=True, name="janitor"
            )
            self._janitor.start()

    def stop(self):
        # just signal the janitor; the pool lives as long as the process
        self._stop.set()

    # -------------------------------------------------------------------- api
    def create(self, url: str, preset_id: str) -> str:
        with self._lock:
            task_id = self._new_id()
            self._tasks[task_id] = {
                "id": task_id,
                "url": url,
                "preset": preset_id,
                "status": "queued",
                "title": "",
                "thumbnail": "",
                "platform": "",
                "uploader": "",
                "duration": None,
                "progress": 0.0,
                "speed": None,
                "eta": None,
                "filename": None,
                "filepath": None,
                "filesize": None,
                "error": None,
                "created_at": time.time(),
                "finished_at": None,
            }
            self._cancel_events[task_id] = threading.Event()
        self._pool.submit(self._run, task_id)
        return task_id

    def get(self, task_id: str) -> dict | None:
        with self._lock:
            task = self._tasks.get(task_id)
            return dict(task) if task else None

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(t) for t in reversed(list(self._tasks.values()))]

    def cancel_or_remove(self, task_id: str) -> bool:
        """Cancel a running/queued task, or drop a finished one (and its file)."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False
            if task["status"] in ACTIVE_STATUSES:
                self._cancel_events[task_id].set()
                task["status"] = "cancelled"
                task["finished_at"] = time.time()
                return True
            # finished / error / cancelled: remove entry + file
            filepath = task.get("filepath")
            self._tasks.pop(task_id, None)
            self._cancel_events.pop(task_id, None)
        if filepath:
            _silent_unlink(filepath)
        return True

    def snapshot(self, task: dict) -> dict:
        """Public shape of a task: everything except the server-side path."""
        out = {k: v for k, v in task.items() if k != "filepath"}
        out["active"] = task["status"] in ACTIVE_STATUSES
        return out

    # ----------------------------------------------------------------- worker
    def _run(self, task_id: str):
        task = self._tasks[task_id]
        cancel = self._cancel_events[task_id]
        try:
            if cancel.is_set():
                raise downloader.DownloadCancelled()

            self._patch(task_id, status="parsing")
            meta = downloader.parse_video(task["url"])
            if cancel.is_set():
                raise downloader.DownloadCancelled()

            self._patch(
                task_id,
                status="downloading",
                title=meta["title"],
                thumbnail=meta["thumbnail"],
                platform=meta["platform"],
                uploader=meta["uploader"],
                duration=meta["duration"],
            )

            def on_progress(status, percent, speed, eta):
                fields = {"status": status}
                if percent is not None:
                    fields["progress"] = percent
                if speed:
                    fields["speed"] = speed
                if eta is not None:
                    fields["eta"] = eta
                self._patch(task_id, **fields)

            result = downloader.download_video(
                task["url"], task["preset"], task_id, on_progress, cancel
            )
            filepath = Path(result["filepath"])
            self._patch(
                task_id,
                status="done",
                filepath=str(filepath),
                filesize=filepath.stat().st_size,
                filename=downloader.safe_filename(
                    self._tasks[task_id]["title"], filepath.suffix.lstrip(".")
                ),
                progress=100.0,
                finished_at=time.time(),
            )
        except downloader.DownloadCancelled:
            self._patch(task_id, status="cancelled", finished_at=time.time())
        except Exception as exc:  # noqa: BLE001 - surface as task error
            self._patch(
                task_id,
                status="error",
                error=downloader.friendly_error(exc),
                finished_at=time.time(),
            )
        finally:
            self._cancel_events.pop(task_id, None)

    def _patch(self, task_id: str, **fields):
        with self._lock:
            task = self._tasks.get(task_id)
            if task:
                task.update(fields)

    def _new_id(self) -> str:
        # waybill-style id: YD11221508-a3f2
        while True:
            task_id = f"YD{time.strftime('%m%d%H%M')}-{secrets.token_hex(2)}"
            if task_id not in self._tasks:
                return task_id

    # ---------------------------------------------------------------- janitor
    def _cleanup_loop(self):
        while not self._stop.wait(CLEANUP_INTERVAL_SECONDS):
            try:
                self._cleanup_once()
            except Exception:  # janitor must never die
                pass

    def _cleanup_once(self):
        now = time.time()
        ttl = FILE_TTL_MINUTES * 60
        with self._lock:
            expired = [
                task_id
                for task_id, t in self._tasks.items()
                if t["status"] not in ACTIVE_STATUSES
                and t.get("finished_at")
                and now - t["finished_at"] > ttl
            ]
        for task_id in expired:
            self.cancel_or_remove(task_id)
        # sweep orphaned fragments/files (e.g. after a crash) older than TTL
        for f in DOWNLOAD_DIR.iterdir():
            try:
                if f.is_file() and now - f.stat().st_mtime > ttl:
                    f.unlink()
            except OSError:
                pass


def _silent_unlink(path):
    try:
        Path(path).unlink()
    except OSError:
        pass
