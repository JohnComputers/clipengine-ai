import argparse
import contextlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

import psutil

from .core import (
    DATA,
    ORIGIN,
    PORT,
    ROOT,
    binary,
    init,
    load_json,
    one,
    quietly_unlink,
    settings,
    write_json,
)

STATE = DATA / "configuration" / "server.json"


def online():
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            ORIGIN + "/api/health", timeout=2
        ) as r:
            return json.load(r).get("app") == "ClipEngine AI"
    except Exception:
        return False


def start(browser=True):
    if not (ROOT / "dist" / "index.html").is_file():
        raise RuntimeError("Dashboard files are missing. Run install.bat.")
    if not online():
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", PORT))
            except OSError:
                raise RuntimeError(
                    f"Port {PORT} is in use. Choose another CLIPENGINE_PORT in .env."
                ) from None
        logfile = DATA / "logs" / "launcher.log"
        if logfile.exists() and logfile.stat().st_size > 2_000_000:
            logfile.replace(logfile.with_suffix(".previous.log"))
        with logfile.open("ab") as log:
            subprocess.Popen(
                [sys.executable, "-m", "backend.service"],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                close_fds=True,
                start_new_session=os.name != "nt",
            )
        for _ in range(120):
            if online():
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(
                "The local service did not start. Run diagnose.bat and inspect data/logs/launcher.log."
            )
    print("ClipEngine AI is running at " + ORIGIN, flush=True)
    if browser:
        wizard = not settings().setup_done and not one("SELECT id FROM sources LIMIT 1")
        webbrowser.open(ORIGIN + ("/#settings?setup=1" if wizard else ""))


def stop():
    if not online():
        print("ClipEngine is already stopped.")
        return
    if not STATE.is_file():
        raise RuntimeError(
            "This service was started outside the ClipEngine launcher. Stop it from its original console."
        )
    st = load_json(STATE)
    if not psutil.pid_exists(st["pid"]):
        raise RuntimeError("The saved service process is no longer running.")
    write_json(DATA / "configuration" / "stop.json", {"instance": st["instance"]})
    for _ in range(100):
        if not psutil.pid_exists(st["pid"]):
            print("ClipEngine stopped. Your queue is saved.")
            return
        time.sleep(0.5)
    raise RuntimeError(
        "Shutdown is still draining local work. Check the service log before restarting."
    )


def diagnose():
    from .status import hardware
    import importlib.metadata as md

    init()
    print("ClipEngine AI diagnostics")
    print("Python", sys.version.split()[0], "· data folder", DATA)
    print(
        "Database", one("PRAGMA integrity_check"), "· service", "online" if online() else "stopped"
    )
    for package in (
        "fastapi",
        "uvicorn",
        "sqlalchemy",
        "apscheduler",
        "faster-whisper",
        "onnxruntime",
        "yt-dlp",
        "psutil",
    ):
        try:
            print(package, md.version(package))
        except md.PackageNotFoundError:
            print(package, "MISSING")
    for name in ("ffmpeg", "ffprobe"):
        try:
            print(name, binary(name))
        except ValueError as e:
            print(e)
    print(json.dumps(hardware(), indent=2))
    print("Speech model", settings().whisper, "· local language model", settings().llm)
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            print("Ollama models:", ", ".join(m["name"] for m in json.load(r)["models"]))
    except OSError:
        print("Ollama is offline. Open Ollama to use language-model evaluations.")
    print("Application logs:", DATA / "logs")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("start", "stop", "diagnose"))
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    try:
        if a.action == "start":
            start(not a.no_browser)
        elif a.action == "stop":
            stop()
        else:
            diagnose()
    except (OSError, RuntimeError, ValueError) as e:
        print(str(e))
        sys.exit(1)
