"""Background jobs: long work (render, transcription) runs in a thread and Claude polls job_status."""
import threading, time, traceback, uuid

_jobs = {}
_lock = threading.Lock()


class Job:
    def __init__(self, kind):
        self.id = kind + "-" + uuid.uuid4().hex[:8]
        self.kind = kind
        self.state = "running"
        self.progress = 0.0
        self.message = "starting"
        self.result = None
        self.error = None
        self.started = time.time()
        self.finished = None

    def update(self, progress=None, message=None):
        if progress is not None:
            self.progress = max(0.0, min(1.0, float(progress)))
        if message is not None:
            self.message = message

    def as_dict(self):
        d = {"job_id": self.id, "kind": self.kind, "state": self.state,
             "progress": round(self.progress, 3), "message": self.message,
             "elapsed_s": round((self.finished or time.time()) - self.started, 1)}
        if self.state == "done":
            d["result"] = self.result
        if self.state == "error":
            d["error"] = self.error
        return d


def start(kind, fn, **kwargs):
    job = Job(kind)
    with _lock:
        _jobs[job.id] = job

    def runner():
        try:
            job.result = fn(job=job, **kwargs)
            job.state = "done"; job.progress = 1.0; job.message = "done"
        except Exception as e:  # report, never crash the server
            job.state = "error"; job.error = f"{type(e).__name__}: {e}"
            job.message = "failed"
            job.trace = traceback.format_exc()
        finally:
            job.finished = time.time()

    threading.Thread(target=runner, daemon=True).start()
    return job


def get(job_id):
    with _lock:
        return _jobs.get(job_id)


def wait(job, timeout):
    """wait a little so short jobs come back finished in the same call"""
    t0 = time.time()
    while job.state == "running" and time.time() - t0 < timeout:
        time.sleep(0.25)
    return job
