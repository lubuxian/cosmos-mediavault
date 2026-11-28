from __future__ import annotations

import queue
import threading
import uuid
from typing import Any, Callable

from config import load_config
from db import get_connection, utc_now_iso


class JobManager:
    """Lightweight single-worker background job runner with live progress snapshots & bounded history."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: queue.Queue[tuple[str, Callable[[Callable[[dict[str, Any]], None]], dict[str, Any]]]] = queue.Queue()
        self._current: dict[str, Any] | None = None
        self._history: list[dict[str, Any]] = []
        self._worker = threading.Thread(target=self._run_loop, daemon=True)
        self._worker.start()

    def submit(
        self,
        title: str,
        fn: Callable[[Callable[[dict[str, Any]], None]], dict[str, Any]],
    ) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._current = {
                "job_id": job_id,
                "title": title,
                "status": "queued",
                "total": 0,
                "completed": 0,
                "processed": 0,
                "skipped": 0,
                "errors": 0,
                "current_file": "",
                "current_stage": "queued",
                "current_stage_label": "等待队列执行...",
                "recent_logs": [],
                "started_at": utc_now_iso(),
                "finished_at": "",
                "error_message": "",
            }
        self._queue.put((job_id, fn))
        return job_id

    def get_current(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._current:
                return None
            snap = dict(self._current)
            snap["recent_logs"] = list(self._current["recent_logs"])
            return snap

    def get_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(h) for h in self._history]

    def _archive_current(self) -> None:
        if not self._current:
            return
        entry = {
            "job_id": self._current["job_id"],
            "title": self._current["title"],
            "status": self._current["status"],
            "total": self._current["total"],
            "completed": self._current["completed"],
            "errors": self._current["errors"],
            "started_at": self._current["started_at"],
            "finished_at": self._current["finished_at"],
            "current_stage_label": self._current["current_stage_label"],
            "recent_logs": list(self._current["recent_logs"][:15]),
        }
        self._history = [h for h in self._history if h["job_id"] != entry["job_id"]]
        self._history.insert(0, entry)
        self._history = self._history[:10]

    def _run_loop(self) -> None:
        while True:
            job_id, fn = self._queue.get()
            with self._lock:
                if self._current and self._current["job_id"] == job_id:
                    self._current["status"] = "running"
                    self._current["current_stage"] = "starting"
                    self._current["current_stage_label"] = "正在准备处理任务..."

            def on_event(ev: dict[str, Any]) -> None:
                with self._lock:
                    if not self._current or self._current["job_id"] != job_id:
                        return
                    ev_type = ev.get("type")
                    if "total" in ev:
                        self._current["total"] = int(ev["total"])
                    if ev_type == "start":
                        self._current["current_stage"] = "starting"
                        self._current["current_stage_label"] = ev.get("message", "开始扫描")
                    elif ev_type == "progress":
                        self._current["current_file"] = ev.get("file", "")
                        self._current["current_stage"] = ev.get("stage", "")
                        self._current["current_stage_label"] = ev.get("stage_label", "")
                    elif ev_type == "item":
                        self._current["completed"] += 1
                        stage = ev.get("stage", "done")
                        if stage == "done":
                            self._current["processed"] += 1
                        elif stage == "skipped":
                            self._current["skipped"] += 1
                        elif stage == "error":
                            self._current["errors"] += 1
                        self._current["current_file"] = ev.get("file", "")
                        self._current["current_stage"] = stage
                        self._current["current_stage_label"] = ev.get("stage_label", "")
                        self._current["recent_logs"].insert(
                            0,
                            {
                                "file": ev.get("file", ""),
                                "stage": stage,
                                "label": ev.get("stage_label", ""),
                            },
                        )
                        self._current["recent_logs"] = self._current["recent_logs"][:50]

            try:
                summary = fn(on_event)
                with self._lock:
                    if self._current and self._current["job_id"] == job_id:
                        self._current["status"] = "completed"
                        self._current["current_stage"] = "completed"
                        self._current["current_stage_label"] = "全部处理完成"
                        self._current["finished_at"] = utc_now_iso()
                        self._current["summary"] = summary
                        self._archive_current()
            except Exception as exc:
                with self._lock:
                    if self._current and self._current["job_id"] == job_id:
                        self._current["status"] = "failed"
                        self._current["current_stage"] = "failed"
                        self._current["current_stage_label"] = f"任务异常: {exc}"
                        self._current["error_message"] = str(exc)
                        self._current["finished_at"] = utc_now_iso()
                        self._archive_current()
            finally:
                self._queue.task_done()


job_manager = JobManager()
