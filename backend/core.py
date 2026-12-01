from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import create_engine, event

ROOT = Path(__file__).resolve().parents[1]
if (ROOT / ".env").is_file():
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        k, sep, v = line.partition("=")
        if sep and k.startswith("CLIPENGINE_"):
            os.environ.setdefault(k.strip(), v.strip().strip('"'))
DATA = Path(os.getenv("CLIPENGINE_DATA", str(ROOT / "data"))).resolve()
PORT = int(os.getenv("CLIPENGINE_PORT", "8791"))
ORIGIN = f"http://127.0.0.1:{PORT}"
DIRS = "database sources transcripts analysis temporary clips thumbnails exports analytics logs models configuration".split()
for dirname in DIRS:
    (DATA / dirname).mkdir(parents=True, exist_ok=True)
DBFILE = DATA / "database" / "studio.sqlite3"
engine = create_engine(
    "sqlite:///" + DBFILE.as_posix(), connect_args={"timeout": 30}, pool_pre_ping=True
)


@event.listens_for(engine, "connect")
def _pragmas(conn, record):
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")


log = logging.getLogger("clipengine")
if not log.handlers:
    handler = RotatingFileHandler(
        DATA / "logs" / "studio.log", maxBytes=2_000_000, backupCount=4, encoding="utf8"
    )
    handler.setFormatter(
        logging.Formatter('{"time":"%(asctime)s","level":"%(levelname)s","event":%(message)s}')
    )
    log.addHandler(handler)
    log.setLevel(logging.INFO)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    autopilot: bool = False
    stopped: bool = False
    setup_done: bool = False
    theme: Literal["dark", "light"] = "dark"
    preset: Literal["Low memory", "Balanced", "Maximum quality"] = "Balanced"
    device: Literal["Auto", "CPU", "GPU"] = "Auto"
    vram_mb: int = Field(5000, ge=512, le=32768)
    cpu_threads: int = Field(4, ge=1, le=32)
    cpu_workers: int = Field(1, ge=1, le=3)
    whisper: Literal["tiny", "tiny.en", "base", "small", "medium"] = "small"
    llm: str = Field("qwen2.5:3b", pattern=r"^[a-zA-Z0-9_.:/-]{1,96}$")
    language: str = Field("", pattern=r"^([a-z]{2,3})?$")
    score_min: int = Field(70, ge=0, le=100)
    publish_min: int = Field(80, ge=0, le=100)
    max_clips: int = Field(4, ge=1, le=30)
    min_seconds: int = Field(15, ge=5, le=120)
    max_seconds: int = Field(60, ge=10, le=180)
    sample_seconds: float = Field(1.2, ge=0.35, le=5)
    layout: str = "Automatic"
    crop_x: float = Field(0.5, ge=0, le=1)
    crop_y: float = Field(0.5, ge=0, le=1)
    caption: Literal["Impact", "Studio", "Minimal", "Karaoke", "None"] = "Impact"
    highlight: str = Field("#FFE44F", pattern=r"^#[0-9a-fA-F]{6}$")
    caption_safe: int = Field(320, ge=140, le=780)
    profanity: bool = False
    audience_edit: bool = False
    emoji: bool = False
    hook_text: bool = False
    attribution: bool = False
    branding: str = Field("", max_length=48)
    trim: bool = True
    normalize: bool = True
    denoise: bool = False
    compress: bool = True
    color: bool = True
    sharpen: bool = False
    zoom: bool = False
    fade: bool = True
    fps: Literal[30, 60] = 30
    bitrate: int = Field(9, ge=8, le=12)
    free_gb: float = Field(3, ge=0.1, le=1000)
    retention_days: int = Field(0, ge=0, le=3650)
    prevent_sleep: bool = False
    metadata_template: str = Field(
        "{description}\n\nSource: {creator} {source_url}\n{hashtags}", max_length=1000
    )

    @model_validator(mode="after")
    def bounds(self):
        if self.min_seconds > self.max_seconds:
            raise ValueError("Minimum duration exceeds maximum duration.")
        if self.layout not in LAYOUTS:
            raise ValueError("Unknown layout.")
        return self


LAYOUTS = [
    "Automatic",
    "Speaker portrait",
    "Two speakers",
    "Gameplay above",
    "Facecam above",
    "Blurred backdrop",
    "Solid backdrop",
    "Dynamic speaker",
    "Manual crop",
]
CATEGORIES = [
    "Automatic",
    "Gaming",
    "Streamer reactions",
    "Podcasts",
    "Interviews",
    "Comedy",
    "Educational",
    "Technology",
    "Discussions",
    "Storytelling",
    "Sports commentary",
    "General entertainment",
]
STAGES = [
    "Pending",
    "Acquiring source",
    "Transcribing",
    "Analyzing",
    "Selecting highlights",
    "Reframing",
    "Captioning",
    "Rendering",
    "Quality checking",
    "Ready",
]
DDL = """
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitors(id TEXT PRIMARY KEY,name TEXT NOT NULL,url TEXT NOT NULL UNIQUE,config TEXT NOT NULL,last_check TEXT,detail TEXT);
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,fingerprint TEXT UNIQUE NOT NULL,url TEXT,title TEXT NOT NULL,creator TEXT NOT NULL DEFAULT '',kind TEXT NOT NULL,permission TEXT NOT NULL,options TEXT NOT NULL,path TEXT,info TEXT,created TEXT NOT NULL,monitor_id TEXT REFERENCES monitors(id) ON DELETE SET NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,source_id TEXT NOT NULL REFERENCES sources(id),stage INTEGER DEFAULT 0,status TEXT NOT NULL DEFAULT 'pending',progress REAL DEFAULT 0,operation TEXT NOT NULL DEFAULT 'Waiting for worker',attempts INTEGER DEFAULT 0,due TEXT NOT NULL,error TEXT,created TEXT NOT NULL,updated TEXT NOT NULL,started TEXT,finished TEXT);
CREATE INDEX IF NOT EXISTS job_due ON jobs(status,due);
CREATE TABLE IF NOT EXISTS clips(id TEXT PRIMARY KEY,job_id TEXT NOT NULL REFERENCES jobs(id),source_id TEXT NOT NULL REFERENCES sources(id),ordinal INTEGER NOT NULL,title TEXT NOT NULL,start REAL NOT NULL,end REAL NOT NULL,score REAL NOT NULL,category TEXT,layout TEXT,caption TEXT,meta TEXT NOT NULL,qa TEXT NOT NULL,path TEXT NOT NULL,thumb TEXT,hash TEXT NOT NULL,phash TEXT,embedding TEXT,created TEXT NOT NULL,UNIQUE(job_id,ordinal));
CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY,platform TEXT NOT NULL,remote_id TEXT NOT NULL,name TEXT NOT NULL,scopes TEXT NOT NULL,config TEXT NOT NULL,created TEXT NOT NULL,UNIQUE(platform,remote_id));
CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY,clip_id TEXT NOT NULL REFERENCES clips(id) ON DELETE CASCADE,platform TEXT NOT NULL,account_id TEXT NOT NULL DEFAULT '',state TEXT NOT NULL,due TEXT,remote_id TEXT,session TEXT,attempts INTEGER DEFAULT 0,detail TEXT,options TEXT NOT NULL,updated TEXT NOT NULL,UNIQUE(clip_id,platform,account_id));
CREATE INDEX IF NOT EXISTS posts_due ON posts(state,due);
CREATE TABLE IF NOT EXISTS metrics(post_id TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,day TEXT NOT NULL,body TEXT NOT NULL,origin TEXT NOT NULL,PRIMARY KEY(post_id,day,origin));
CREATE TABLE IF NOT EXISTS outcomes(clip_id TEXT PRIMARY KEY REFERENCES clips(id) ON DELETE CASCADE, rating REAL NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,created TEXT NOT NULL,kind TEXT NOT NULL,message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS api_usage(account_id TEXT NOT NULL,day TEXT NOT NULL,operation TEXT NOT NULL,calls INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(account_id,day,operation));
CREATE TABLE IF NOT EXISTS retention(post_id TEXT PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,checked TEXT NOT NULL,body TEXT NOT NULL);
"""


def init():
    with sqlite3.connect(DBFILE, timeout=30) as c:
        c.executescript(DDL)
        columns = {r[1] for r in c.execute("PRAGMA table_info(posts)")}
        if "next_attempt" not in columns:
            c.execute("ALTER TABLE posts ADD COLUMN next_attempt TEXT")
        columns = {r[1] for r in c.execute("PRAGMA table_info(metrics)")}
        if "verified" not in columns:
            c.execute("ALTER TABLE metrics ADD COLUMN verified TEXT")
            c.execute("UPDATE metrics SET verified=?", (now(),))
        c.execute("INSERT OR IGNORE INTO settings VALUES(1,?)", (Settings().model_dump_json(),))


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def later(seconds):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=seconds)).isoformat(
        timespec="seconds"
    )


def uid():
    return uuid.uuid4().hex


def js(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def rows(sql, args=()):
    with engine.connect() as c:
        return [dict(r) for r in c.exec_driver_sql(sql, tuple(args)).mappings()]


def one(sql, args=()):
    result = rows(sql, args)
    return result[0] if result else None


def execute(sql, args=()):
    with engine.begin() as c:
        return c.exec_driver_sql(sql, tuple(args)).rowcount


settings_lock = threading.RLock()


def settings():
    return Settings.model_validate_json(one("SELECT body FROM settings WHERE id=1")["body"])


def change_settings(delta):
    with settings_lock:
        s = Settings.model_validate({**settings().model_dump(), **delta})
        execute("UPDATE settings SET body=? WHERE id=1", (s.model_dump_json(),))
        return s


def record(kind, message):
    execute(
        "INSERT INTO events(created,kind,message) VALUES(?,?,?)", (now(), kind, str(message)[:1200])
    )
    log.info(js({"kind": kind, "message": str(message)[:1200]}))


def local(rel):
    path = (DATA / rel).resolve()
    if not path.is_relative_to(DATA):
        raise ValueError("Invalid workspace file.")
    return path


def rel(path):
    return str(path.resolve().relative_to(DATA).as_posix())


def write_json(path, obj):
    tmp = path.with_suffix(".writing")
    tmp.write_text(js(obj), encoding="utf8")
    tmp.replace(path)


def load_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def binary(name):
    configured = os.getenv("CLIPENGINE_" + name.upper())
    if configured and Path(configured).is_file():
        return configured
    found = shutil.which(name)
    if found:
        return found
    base = Path(os.environ.get("LOCALAPPDATA", ".")) / "Microsoft/WinGet/Packages"
    for p in sorted(base.glob(f"Gyan.FFmpeg*/ffmpeg*/bin/{name}.exe"), reverse=True):
        return str(p)
    raise ValueError(f"{name} is missing. Run install.bat to install FFmpeg.")


def has_space():
    return shutil.disk_usage(DATA).free >= settings().free_gb * 1024**3


def quietly_unlink(path):
    with contextlib.suppress(OSError):
        path.unlink()
