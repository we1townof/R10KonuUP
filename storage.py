"""R10 Konu UP — hafif Python masaüstü botu."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
JOBS_FILE = ROOT / "jobs.json"


def load_jobs() -> list[dict[str, Any]]:
    if not JOBS_FILE.exists():
        save_jobs([])
        return []
    try:
        data = JOBS_FILE.read_text(encoding="utf-8").strip()
        return json.loads(data or "[]")
    except (json.JSONDecodeError, OSError):
        return []


def save_jobs(jobs: list[dict[str, Any]]) -> None:
    JOBS_FILE.write_text(
        json.dumps(jobs, ensure_ascii=False, indent=4),
        encoding="utf-8",
    )


def add_job(job: dict[str, Any]) -> dict[str, Any]:
    jobs = load_jobs()
    job = dict(job)
    job["id"] = str(int(time.time() * 1000))
    job["lastRun"] = 0
    jobs.append(job)
    save_jobs(jobs)
    return job


def delete_job(job_id: str) -> bool:
    jobs = [j for j in load_jobs() if j.get("id") != job_id]
    save_jobs(jobs)
    return True


def update_job(updated: dict[str, Any]) -> bool:
    jobs = load_jobs()
    for i, job in enumerate(jobs):
        if job.get("id") == updated.get("id"):
            updated = dict(updated)
            updated["lastRun"] = job.get("lastRun") or 0
            jobs[i] = updated
            save_jobs(jobs)
            return True
    return False
