"""Lightweight thread-safe background task manager for long-running GameChronicle operations.

Powers non-blocking folder scans, video extraction, AI session summaries, AI reviews,
and HD poster rendering with live progress updates polled by the collapsible floating task dock.
"""
from __future__ import annotations

import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Callable


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class TaskReporter:
    """Passed to background job callables so they can stream live progress & status text."""

    def __init__(self, manager: "TaskManager", task_id: str) -> None:
        self._mgr = manager
        self._id = task_id

    def update(
        self,
        progress: int | None = None,
        detail: str | None = None,
        title: str | None = None,
    ) -> None:
        self._mgr._update(self._id, progress=progress, detail=detail, title=title)


class TaskManager:
    def __init__(self, max_workers: int = 2, max_history: int = 16) -> None:
        self._lock = threading.RLock()
        self._tasks: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._max_history = max_history
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="gc-bg-task")

    def submit(
        self,
        kind: str,
        title: str,
        fn: Callable[[TaskReporter], Any],
        detail: str = "准备中...",
        indeterminate: bool = False,
        refresh_hint: str = "all",
    ) -> dict[str, Any]:
        tid = secrets.token_hex(6)
        now = _now_iso()
        task: dict[str, Any] = {
            "id": tid,
            "kind": kind,
            "title": title,
            "status": "queued",  # queued | running | done | error
            "progress": 0,
            "indeterminate": bool(indeterminate),
            "detail": detail,
            "refresh_hint": refresh_hint,
            "result": None,
            "error": "",
            "created_at": now,
            "updated_at": now,
            "finished_at": "",
        }
        with self._lock:
            self._tasks[tid] = task
            self._order.insert(0, tid)
            self._trim_locked()
            snapshot = dict(task)

        def _runner() -> None:
            reporter = TaskReporter(self, tid)
            with self._lock:
                t = self._tasks.get(tid)
                if t:
                    t["status"] = "running"
                    t["updated_at"] = _now_iso()
            try:
                res = fn(reporter)
                with self._lock:
                    t = self._tasks.get(tid)
                    if t:
                        t["status"] = "done"
                        t["progress"] = 100
                        t["indeterminate"] = False
                        t["result"] = res
                        t["finished_at"] = _now_iso()
                        t["updated_at"] = t["finished_at"]
                        if isinstance(res, dict) and res.get("summary_text"):
                            t["detail"] = str(res["summary_text"])
            except Exception as exc:
                with self._lock:
                    t = self._tasks.get(tid)
                    if t:
                        t["status"] = "error"
                        t["indeterminate"] = False
                        t["error"] = str(exc) or exc.__class__.__name__
                        t["detail"] = f"失败：{t['error']}"
                        t["finished_at"] = _now_iso()
                        t["updated_at"] = t["finished_at"]

        self._pool.submit(_runner)
        return snapshot

    def _update(
        self,
        task_id: str,
        progress: int | None = None,
        detail: str | None = None,
        title: str | None = None,
    ) -> None:
        with self._lock:
            t = self._tasks.get(task_id)
            if not t:
                return
            if progress is not None:
                t["progress"] = max(0, min(100, int(progress)))
                t["indeterminate"] = False
            if detail is not None:
                t["detail"] = str(detail)
            if title is not None:
                t["title"] = str(title)
            t["updated_at"] = _now_iso()

    def _trim_locked(self) -> None:
        # Keep all active tasks + up to _max_history finished tasks
        finished_ids = [
            tid for tid in self._order
            if self._tasks.get(tid, {}).get("status") in ("done", "error")
        ]
        if len(finished_ids) > self._max_history:
            drop = set(finished_ids[self._max_history:])
            for tid in drop:
                self._tasks.pop(tid, None)
            self._order = [tid for tid in self._order if tid not in drop]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            t = self._tasks.get(task_id)
            return dict(t) if t else None

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(self._tasks[tid]) for tid in self._order if tid in self._tasks]

    def dismiss(self, task_id: str) -> bool:
        with self._lock:
            t = self._tasks.get(task_id)
            if not t or t["status"] in ("queued", "running"):
                return False
            self._tasks.pop(task_id, None)
            self._order = [x for x in self._order if x != task_id]
            return True

    def clear_finished(self) -> int:
        with self._lock:
            keep = []
            removed = 0
            for tid in self._order:
                t = self._tasks.get(tid)
                if not t:
                    continue
                if t["status"] in ("queued", "running"):
                    keep.append(tid)
                else:
                    self._tasks.pop(tid, None)
                    removed += 1
            self._order = keep
            return removed


task_manager = TaskManager(max_workers=2)
