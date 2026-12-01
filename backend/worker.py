from __future__ import annotations

import contextlib
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil

from .core import (
    DATA,
    ROOT,
    STAGES,
    execute,
    has_space,
    later,
    now,
    one,
    record,
    rows,
    settings,
    quietly_unlink,
    local,
    load_json,
    write_json,
)
from .stages import work_paths


def kill_tree(proc):
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    for child in reversed(children):
        with contextlib.suppress(psutil.Error):
            child.kill()
    with contextlib.suppress(OSError):
        proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=6)


class Worker:
    def __init__(self):
        self.halt = threading.Event()
        self.kick = threading.Event()
        self.thread = None
        self.tasks = {}
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="clip")
        self.fd = None

    def lock(self):
        self.fd = (DATA / "database" / "worker.lock").open("a+b")
        self.fd.seek(0)
        if os.name == "nt":
            import msvcrt

            if self.fd.read(1) == b"":
                self.fd.write(b"0")
                self.fd.flush()
            self.fd.seek(0)
            msvcrt.locking(self.fd.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def start(self):
        self.lock()
        for marker in (DATA / "temporary").glob("*/child.json"):
            try:
                saved = load_json(marker)
                child = psutil.Process(saved["pid"])
                args = child.cmdline()
                if (
                    abs(child.create_time() - saved["created"]) < 1
                    and "backend.stages" in args
                    and marker.parent.name in args
                ):
                    for sub in reversed(child.children(recursive=True)):
                        with contextlib.suppress(psutil.NoSuchProcess):
                            sub.kill()
                    child.kill()
                    child.wait(5)
            except (psutil.Error, ValueError, OSError, KeyError):
                pass
            quietly_unlink(marker)
        execute(
            "UPDATE jobs SET status='pending',due=?,operation='Resuming saved stage',updated=? WHERE status='running'",
            (now(), now()),
        )
        self.thread = threading.Thread(target=self.loop, daemon=True, name="studio-worker")
        self.thread.start()

    def stop(self):
        self.halt.set()
        self.kick.set()
        if self.thread:
            self.thread.join(timeout=8)
        self.pool.shutdown(wait=True, cancel_futures=True)
        if self.fd:
            self.fd.close()

    def loop(self):
        while not self.halt.is_set():
            try:
                self.tasks = {k: v for k, v in self.tasks.items() if not v.done()}
                cfg = settings()
                limit = cfg.cpu_workers if cfg.device == "CPU" else 1
                if not cfg.stopped and len(self.tasks) < limit and has_space():
                    job = one(
                        "SELECT * FROM jobs WHERE status IN ('pending','retry') AND due<=? ORDER BY created,id LIMIT 1",
                        (now(),),
                    )
                    if job and execute(
                        "UPDATE jobs SET status='running',started=COALESCE(started,?),updated=? WHERE id=? AND status IN ('pending','retry')",
                        (now(), now(), job["id"]),
                    ):
                        self.tasks[job["id"]] = self.pool.submit(self.process, job)
            except Exception as e:
                record("Worker error", type(e).__name__)
            self.kick.wait(1.5)
            self.kick.clear()

    def process(self, job):
        jid = job["id"]
        temp, *_ = work_paths(jid)
        try:
            for stage in range(max(1, job["stage"]), 9):
                if self.halt.is_set() or settings().stopped:
                    execute(
                        "UPDATE jobs SET status='pending',operation='Paused at checkpoint' WHERE id=?",
                        (jid,),
                    )
                    return
                execute(
                    "UPDATE jobs SET stage=?,operation=?,updated=? WHERE id=?",
                    (stage, STAGES[stage], now(), jid),
                )
                errfile = temp / "stage-error.txt"
                quietly_unlink(errfile)
                if os.name == "nt" and settings().prevent_sleep:
                    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
                proc = subprocess.Popen(
                    [sys.executable, "-m", "backend.stages", jid, str(stage)],
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                with contextlib.suppress(psutil.NoSuchProcess):
                    write_json(
                        temp / "child.json",
                        {"pid": proc.pid, "created": psutil.Process(proc.pid).create_time()},
                    )
                started = time.monotonic()
                last_speech = -1
                srcinfo = one("SELECT info FROM sources WHERE id=?", (job["source_id"],))
                duration = json.loads(srcinfo["info"] or "{}").get("duration", 60)
                timeout = max(1800, duration * 15)
                while proc.poll() is None:
                    auth = one("SELECT permission FROM sources WHERE id=?", (job["source_id"],))
                    if auth and json.loads(auth["permission"]).get("revoked"):
                        kill_tree(proc)
                        raise ValueError("Source authorization was revoked.")
                    if self.halt.wait(0.8) or settings().stopped:
                        kill_tree(proc)
                        execute(
                            "UPDATE jobs SET status='pending',operation='Paused at checkpoint',updated=? WHERE id=?",
                            (now(), jid),
                        )
                        return
                    if time.monotonic() - started > timeout:
                        kill_tree(proc)
                        raise TimeoutError("Stage exceeded its local processing timeout.")
                    if stage == 2 and (temp / "speech.progress").is_file():
                        try:
                            value = float((temp / "speech.progress").read_text())
                            if value == last_speech:
                                continue
                            last_speech = value
                            execute(
                                "UPDATE jobs SET progress=?,operation=? WHERE id=?",
                                (
                                    round((1 + value / 100) * 12.5, 1),
                                    f"Transcribing speech · {value:.0f}%",
                                    jid,
                                ),
                            )
                        except (OSError, ValueError):
                            pass
                if proc.returncode:
                    raise RuntimeError(
                        errfile.read_text(encoding="utf8")
                        if errfile.is_file()
                        else f"{STAGES[stage]} exited unexpectedly. Check the installed dependencies."
                    )
                quietly_unlink(temp / "child.json")
                execute(
                    "UPDATE jobs SET stage=?,progress=?,updated=?,attempts=0 WHERE id=?",
                    (stage + 1, stage * 12.5, now(), jid),
                )
            execute(
                "UPDATE jobs SET status='ready',progress=100,operation='Clips added to library',error=NULL,finished=?,updated=? WHERE id=?",
                (now(), now(), jid),
            )
            if temp.parent == DATA / "temporary" and temp.name == jid:
                shutil.rmtree(temp, ignore_errors=True)
            record(
                "Source complete",
                one("SELECT title FROM sources WHERE id=?", (job["source_id"],))["title"],
            )
        except Exception as e:
            detail = str(e)[:950]
            tries = one("SELECT attempts FROM jobs WHERE id=?", (jid,))["attempts"] + 1
            permanent = any(
                t in detail.lower()
                for t in (
                    "no distinct",
                    "no new clips",
                    "duration falls",
                    "no audio",
                    "no intelligible",
                    "permission is required",
                    "was revoked",
                    "viewing page",
                    "could not provide",
                    "did not provide",
                    "retained source",
                )
            )
            status = "failed" if tries >= 3 or permanent else "retry"
            execute(
                "UPDATE jobs SET status=?,error=?,attempts=?,due=?,updated=?,operation=? WHERE id=?",
                (
                    status,
                    detail,
                    tries,
                    later(15 * 2**tries),
                    now(),
                    "Needs attention" if status == "failed" else "Waiting to retry",
                    jid,
                ),
            )
            record("Job " + status, detail)
        finally:
            if os.name == "nt":
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            self.kick.set()
