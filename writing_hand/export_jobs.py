"""One active local export with bounded retention of recent results."""

from concurrent.futures import CancelledError
from dataclasses import dataclass, field
from threading import Event, Lock, Thread
import time
from uuid import uuid4
from werkzeug.exceptions import HTTPException


@dataclass
class Export:
    profile: str
    form: dict
    state: str = "running"
    error: str = ""
    result: tuple | None = None
    stop: Event = field(default_factory=Event)
    updated: float = field(default_factory=time.monotonic)


class Exports:
    def __init__(self, render):
        self.render = render
        self.jobs = {}
        self.lock = Lock()

    def start(self, profile, form):
        with self.lock:
            if any(j.state in {"running", "cancelling"} for j in self.jobs.values()):
                raise RuntimeError(
                    "An export is active. Wait for it to finish or cancel it."
                )
            for key in list(self.jobs):
                if (
                    time.monotonic() - self.jobs[key].updated > 1800
                    or len(self.jobs) >= 4
                ):
                    del self.jobs[key]
            key = uuid4().hex
            job = Export(profile, dict(form))
            self.jobs[key] = job
        Thread(
            target=self._execute, args=(job,), daemon=True, name="handwriting-export"
        ).start()
        return key

    def _execute(self, job):
        try:
            result = self.render(job.profile, job.form, job.stop)
            state, error = "ready", ""
        except CancelledError:
            result, state, error = None, "cancelled", ""
        except (ValueError, HTTPException) as exc:
            result, state, error = None, "failed", str(exc)
        except Exception:
            result, state, error = (
                None,
                "failed",
                "The export failed. Retry or choose another method.",
            )
        with self.lock:
            job.result = None if job.stop.is_set() else result
            job.state = "cancelled" if job.stop.is_set() else state
            job.error = error
            job.updated = time.monotonic()

    def inspect(self, profile, key):
        with self.lock:
            job = self.jobs.get(key)
            if job is None or job.profile != profile:
                raise KeyError(key)
            if (
                job.state not in {"running", "cancelling"}
                and time.monotonic() - job.updated > 1800
            ):
                del self.jobs[key]
                raise KeyError(key)
            return job.state, job.error, job.result, dict(job.form)

    def cancel(self, profile, key):
        with self.lock:
            job = self.jobs.get(key)
            if job is None or job.profile != profile:
                raise KeyError(key)
            if job.state in {"running", "cancelling"}:
                job.stop.set()
                job.state = "cancelling"
            return job.state

    def forget(self, profile):
        with self.lock:
            for key, job in list(self.jobs.items()):
                if job.profile == profile:
                    job.stop.set()
                    del self.jobs[key]
