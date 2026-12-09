import time

import pytest

import jobs


def test_job_success():
    mgr = jobs.JobManager()
    job = mgr.start("capture", lambda job: {"snapshot": "/s/x"})
    deadline = time.time() + 2
    while job.state == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert job.state == "done"
    assert job.result == {"snapshot": "/s/x"}
    assert mgr.get(job.id) is job
    assert mgr.last("capture") is job
    payload = job.to_json()
    assert payload["kind"] == "capture" and payload["state"] == "done"
    assert payload["elapsed_seconds"] >= 0


def test_job_failure_records_error():
    mgr = jobs.JobManager()

    def boom(job):
        raise RuntimeError("采集失败")

    job = mgr.start("capture", boom)
    deadline = time.time() + 2
    while job.state == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert job.state == "failed"
    assert "采集失败" in job.error


def test_busy_rejects_second_job():
    mgr = jobs.JobManager()
    started = threading_start_slow(mgr)

    def slow(job):
        time.sleep(0.4)
        return None

    mgr.start("capture", slow)
    with pytest.raises(jobs.BusyError):
        mgr.start("export", lambda job: None)
    del started


def threading_start_slow(mgr):
    return mgr.running()


def test_running_returns_active_then_none():
    mgr = jobs.JobManager()

    def slow(job):
        time.sleep(0.3)
        return 1

    job = mgr.start("export", slow)
    assert mgr.running() is job
    deadline = time.time() + 2
    while mgr.running() is not None and time.time() < deadline:
        time.sleep(0.02)
    assert mgr.running() is None


def test_detail_visible_during_run():
    mgr = jobs.JobManager()
    observed = {}

    def work(job):
        job.detail["stage"] = "pull"
        observed["during"] = job.to_json()["detail"]
        return 1

    job = mgr.start("export", work)
    deadline = time.time() + 2
    while job.state == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert observed["during"]["stage"] == "pull"
