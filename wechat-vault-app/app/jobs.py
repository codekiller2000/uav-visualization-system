"""后台任务管理：同一时间仅一个任务（采集与导出互斥），前端轮询状态。"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field


class BusyError(RuntimeError):
    pass


@dataclass
class Job:
    id: str
    kind: str
    state: str = "running"  # running | done | failed
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    detail: dict = field(default_factory=dict)
    result: object = None
    error: str | None = None
    log: list = field(default_factory=list)

    def to_json(self):
        elapsed = (self.finished_at or time.time()) - self.started_at
        return {
            "id": self.id,
            "kind": self.kind,
            "state": self.state,
            "elapsed_seconds": round(elapsed, 1),
            "detail": self.detail,
            "result": self.result,
            "error": self.error,
            "log": list(self.log[-50:]),
        }


class JobManager:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def running(self):
        with self._lock:
            for job in self._jobs.values():
                if job.state == "running":
                    return job
        return None

    def last(self, kind):
        with self._lock:
            found = [j for j in self._jobs.values() if j.kind == kind]
            return found[-1] if found else None

    def get(self, job_id):
        with self._lock:
            return self._jobs.get(job_id)

    def start(self, kind, fn):
        current = self.running()
        if current is not None:
            raise BusyError(f"已有任务在运行（{current.kind}），请等待完成")
        job = Job(id=uuid.uuid4().hex[:12], kind=kind)

        def _run():
            try:
                job.result = fn(job)
                job.state = "done"
            except Exception as exc:  # noqa: BLE001 - 任务边界必须兜底
                job.state = "failed"
                job.error = str(exc) or exc.__class__.__name__
            finally:
                job.finished_at = time.time()

        with self._lock:
            self._jobs[job.id] = job
        threading.Thread(target=_run, daemon=True, name=f"job-{job.id}").start()
        return job
