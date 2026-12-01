from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import os
import re
import shutil
import secrets
import time
import sqlite3
import subprocess
import sys
import uuid
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import publishing as pub, vault
from .automation import MonitorConfig, make_scheduler, youtube_feed_url
from .core import (
    CATEGORIES,
    DATA,
    DBFILE,
    LAYOUTS,
    ORIGIN,
    PORT,
    ROOT,
    binary,
    change_settings,
    engine,
    execute,
    has_space,
    init,
    js,
    later,
    local,
    now,
    one,
    quietly_unlink,
    record,
    rel,
    rows,
    settings,
    uid,
)
from .ingest import SourceOptions, add_source, validate_url
from .status import hardware, snapshot
from .worker import Worker


@asynccontextmanager
async def lifespan(app):
    init()
    worker = Worker()
    worker.start()
    scheduler = make_scheduler()
    scheduler.start()
    app.state.worker = worker
    app.state.scheduler = scheduler
    try:
        yield
    finally:
        scheduler.shutdown(wait=True)
        worker.stop()


app = FastAPI(
    title="ClipEngine AI", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"]
)
credential_forms = {}


@app.middleware("http")
async def local_guard(request, call_next):
    if request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        allowed = {
            ORIGIN,
            f"http://localhost:{PORT}",
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        }
        if (
            request.headers.get("sec-fetch-site") == "cross-site"
            and "/oauth/" not in request.url.path
        ):
            return JSONResponse(
                {"detail": "This endpoint is available only in the local studio."}, 403
            )
        if origin and origin not in allowed:
            return JSONResponse({"detail": "Unrecognized browser origin."}, 403)
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and request.headers.get("X-ClipEngine") != "studio"
        ):
            return JSONResponse({"detail": "Open the local studio to make changes."}, 403)
    res = await call_next(request)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    if request.url.path == "/configure/tiktok":
        res.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
    if request.url.path.startswith("/api/") or request.url.path == "/configure/tiktok":
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(ValueError)
async def bad(req, exc):
    if isinstance(exc, ValidationError):
        message = " · ".join(e["msg"] for e in exc.errors())
    else:
        message = str(exc)
    return JSONResponse({"detail": message[:900]}, 400)


@app.exception_handler(pub.NeedsAction)
@app.exception_handler(pub.Later)
async def action_error(req, exc):
    return JSONResponse({"detail": str(exc)}, 409)


def need(table, ident):
    if table not in ("jobs", "clips", "accounts", "posts", "monitors", "sources"):
        raise ValueError("Unknown record type.")
    row = one("SELECT * FROM " + table + " WHERE id=?", (ident,))
    if not row:
        raise HTTPException(404, "This item is no longer in the workspace.")
    return row


@app.get("/api/health")
def health():
    one("SELECT 1")
    return {"app": "ClipEngine AI", "status": "online", "version": "1.1.0"}


@app.get("/api/state")
def state():
    return snapshot()


@app.get("/api/events")
async def events(request: Request):
    async def send():
        prev = None
        while not await request.is_disconnected():
            stamp = await asyncio.to_thread(
                one,
                "SELECT (SELECT MAX(seq) FROM events) AS e,(SELECT GROUP_CONCAT(id||status||progress||operation) FROM jobs) AS j,(SELECT MAX(updated) FROM posts) AS p,(SELECT body FROM settings) AS s",
            )
            marker = js(stamp)
            yield "event: " + ("change" if marker != prev else "pulse") + "\ndata: {}\n\n"
            prev = marker
            await asyncio.sleep(3)

    return StreamingResponse(
        send(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@app.patch("/api/settings")
def patch_settings(delta: dict):
    result = change_settings(delta)
    app.state.worker.kick.set()
    if "stopped" in delta:
        record(
            "Emergency stop" if result.stopped else "Worker resumed",
            "Global worker controls updated.",
        )
    return result.model_dump()


@app.get("/api/setup")
def setup_status():
    try:
        resp = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2)
        models = [m["name"] for m in resp.json().get("models", [])]
    except (httpx.HTTPError, ValueError):
        models = []

    def found(name):
        try:
            return bool(binary(name))
        except ValueError:
            return False

    return {
        "models": models,
        "ffmpeg": found("ffmpeg"),
        "ffprobe": found("ffprobe"),
        "data_path": str(DATA),
        "youtube_credentials": vault.path_for("app:YouTube").is_file(),
        "tiktok_credentials": vault.path_for("app:TikTok").is_file(),
        "redirect": ORIGIN + "/api/oauth/tiktok/callback",
        "whisper_local": (
            DATA / "models" / ("faster-whisper-" + settings().whisper) / "model.bin"
        ).exists()
        or bool(os.getenv("CLIPENGINE_WHISPER_MODEL")),
        "backups": sorted(
            [p.name for p in (DATA / "database").glob("backup-*.sqlite3")], reverse=True
        ),
    }


@app.post("/api/sources/urls")
def add_urls(body: dict):
    if settings().stopped:
        raise ValueError("Emergency stop is active. Resume the worker first.")
    urls = body.get("urls", [])
    if not isinstance(urls, list) or not 1 <= len(urls) <= 100:
        raise ValueError("Submit between 1 and 100 URLs per request.")
    opts = SourceOptions.model_validate(body.get("options", {}))
    added = []
    errors = []
    for url in dict.fromkeys(urls):
        try:
            added.append(add_source(url, opts))
        except (ValueError, TypeError) as e:
            errors.append({"url": url, "detail": str(e)})
    app.state.worker.kick.set()
    return {"added": added, "errors": errors}


@app.post("/api/sources/file")
def add_file(file: UploadFile = File(...), options: str = Form(...)):
    if settings().stopped:
        raise ValueError("Emergency stop is active. Resume the worker first.")
    cfg = SourceOptions.model_validate_json(options)
    path = DATA / "temporary" / (uid() + ".upload")
    try:
        with path.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                if not has_space():
                    raise ValueError("Storage reserve reached while importing the file.")
                out.write(chunk)
        jid = add_source("", cfg, path, file.filename or "")
        app.state.worker.kick.set()
        return {"added": [jid], "errors": []}
    finally:
        quietly_unlink(path)
        file.file.close()


@app.patch("/api/sources/{sid}/authorization")
def source_rights(sid, body: dict):
    src = need("sources", sid)
    auth = json.loads(src["permission"])
    permitted = body.get("authorized")
    if not isinstance(permitted, bool):
        raise ValueError("Choose an authorization status.")
    basis = str(body.get("basis", auth.get("basis", ""))).strip()[:500]
    if permitted and not basis:
        raise ValueError("Describe your permission to use this content.")
    auth.update(revoked=not permitted, basis=basis, updated=now())
    if permitted:
        auth["confirmed"] = now()
    execute("UPDATE sources SET permission=? WHERE id=?", (js(auth), sid))
    record("Authorization updated", src["title"] + " · " + ("granted" if permitted else "revoked"))
    return {"ok": True}


@app.post("/api/sources/{sid}/original")
def attach_original(sid, file: UploadFile = File(...)):
    from .core import digest
    from .ingest import probe

    src = need("sources", sid)
    if settings().stopped:
        raise ValueError("Resume the worker before attaching an original.")
    auth = json.loads(src["permission"])
    if not auth.get("confirmed") or auth.get("revoked"):
        raise ValueError("Restore this source's authorization first.")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".mp4", ".mkv", ".mov", ".webm"):
        raise ValueError("Select the original MP4, MOV, MKV or WebM video.")
    temp = DATA / "temporary" / (uid() + ".upload")
    dest = DATA / "sources" / (sid + "-" + uid()[:8] + ext)
    try:
        with temp.open("wb") as out:
            while block := file.file.read(1024 * 1024):
                if not has_space():
                    raise ValueError("Storage reserve reached during import.")
                out.write(block)
        info = probe(temp)
        if not info["audio"]:
            raise ValueError("The original needs a readable audio track.")
        content_hash = digest(temp)
        info["original_hash"] = content_hash
        with engine.begin() as db:
            db.exec_driver_sql("BEGIN IMMEDIATE")
            if db.exec_driver_sql(
                "SELECT 1 FROM jobs WHERE source_id=? AND status IN ('running','pending','retry')",
                (sid,),
            ).first():
                raise ValueError("A job for this source is already active.")
            job = db.exec_driver_sql(
                "SELECT id FROM jobs WHERE source_id=? AND stage<=1 AND status IN ('failed','awaiting_original') ORDER BY created DESC LIMIT 1",
                (sid,),
            ).first()
            if not job:
                raise ValueError("This source has no failed acquisition to repair.")
            if db.exec_driver_sql(
                "SELECT 1 FROM sources WHERE id!=? AND (fingerprint=? OR json_extract(info,'$.original_hash')=?)",
                (sid, "file:" + content_hash, content_hash),
            ).first():
                raise ValueError("This original is already in the source library.")
            fresh = (
                db.exec_driver_sql("SELECT permission,options FROM sources WHERE id=?", (sid,))
                .mappings()
                .one()
            )
            auth = json.loads(fresh["permission"])
            opts = json.loads(fresh["options"])
            if not auth.get("confirmed") or auth.get("revoked"):
                raise ValueError("Restore this source's authorization first.")
            stamp = now()
            auth["original_attached"] = stamp
            opts["media_url"] = ""
            temp.replace(dest)
            db.exec_driver_sql(
                "UPDATE sources SET path=?,info=?,permission=?,options=? WHERE id=?",
                (rel(dest), js(info), js(auth), js(opts), sid),
            )
            db.exec_driver_sql(
                "UPDATE jobs SET stage=1,status='pending',progress=0,operation='Authorized original attached',attempts=0,due=?,updated=?,error=NULL,finished=NULL WHERE id=?",
                (stamp, stamp, job[0]),
            )
        record("Original attached", src["title"])
        app.state.worker.kick.set()
        return {"id": job[0]}
    except Exception:
        if not one("SELECT id FROM sources WHERE path=?", (rel(dest),)):
            quietly_unlink(dest)
        raise
    finally:
        quietly_unlink(temp)
        file.file.close()


@app.post("/api/jobs/{jid}/{action}")
def job_action(jid, action):
    j = need("jobs", jid)
    if action == "retry":
        if j["status"] not in ("failed", "retry"):
            raise ValueError("Only failed or retrying jobs can be retried.")
        execute(
            "UPDATE jobs SET status='pending',error=NULL,attempts=0,due=?,updated=?,operation='Retry requested' WHERE id=?",
            (now(), now(), jid),
        )
    elif action == "reprocess":
        if j["status"] not in ("failed", "ready"):
            raise ValueError("Finish the current job first.")
        if one(
            "SELECT id FROM jobs WHERE source_id=? AND status IN ('pending','running','retry')",
            (j["source_id"],),
        ):
            raise ValueError("A job for this source is already active.")
        new = uid()
        stamp = now()
        execute(
            "INSERT INTO jobs(id,source_id,due,created,updated) VALUES(?,?,?,?,?)",
            (new, j["source_id"], stamp, stamp, stamp),
        )
    else:
        raise HTTPException(404)
    app.state.worker.kick.set()
    return {"ok": True}


@app.post("/api/monitors")
def add_monitor(body: dict):
    name = str(body.get("name", "")).strip()[:150]
    if not name:
        raise ValueError("Name this creator or feed.")
    url = validate_url(str(body.get("url", "")))
    url = youtube_feed_url(url)
    match = re.fullmatch(r"https?://(?:www\.)?youtube\.com/channel/(UC[\w-]{22})/?", url)
    if match:
        url = "https://www.youtube.com/feeds/videos.xml?channel_id=" + match[1]
    cfg = MonitorConfig.model_validate(body.get("config", {}))
    mid = body.get("id") or uid()
    if one("SELECT id FROM monitors WHERE url=? AND id!=?", (url, mid)):
        raise ValueError("This feed already exists.")
    execute(
        "INSERT INTO monitors(id,name,url,config,detail) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,url=excluded.url,config=excluded.config,detail=excluded.detail",
        (mid, name, url, cfg.model_dump_json(), "Waiting for next Autopilot check"),
    )
    return {"id": mid}


@app.delete("/api/monitors/{mid}")
def remove_monitor(mid):
    need("monitors", mid)
    execute("DELETE FROM monitors WHERE id=?", (mid,))
    return {"ok": True}


@app.get("/api/clips/{cid}/video")
def media(cid, download: bool = False):
    c = need("clips", cid)
    return FileResponse(
        local(c["path"]),
        media_type="video/mp4",
        filename=f'{c["title"][:80]}.mp4' if download else None,
    )


@app.get("/api/clips/{cid}/thumbnail")
def thumbnail(cid):
    return FileResponse(local(need("clips", cid)["thumb"]), media_type="image/jpeg")


@app.get("/api/sources/{sid}/thumbnail")
def source_thumbnail(sid):
    src = need("sources", sid)
    path = DATA / "thumbnails" / ("source-" + src["id"] + ".jpg")
    if not path.is_file():
        raise HTTPException(404, "Source thumbnail is unavailable.")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/clips/{cid}/export")
def export(cid):
    c = need("clips", cid)
    meta = json.loads(c["meta"])
    dest = DATA / "exports" / (cid + ".zip")
    temp = dest.with_suffix("." + uid() + ".tmp")
    with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as out:
        out.write(local(c["path"]), "clip.mp4")
        out.write(local(c["thumb"]), "thumbnail.jpg")
        out.writestr("publishing.json", json.dumps(meta, indent=2, ensure_ascii=False))
        out.writestr("caption.txt", meta.get("tiktok_caption", c["title"]))
        out.writestr(
            "source-and-quality.json",
            js(
                {
                    "source": meta.get("source_url"),
                    "creator": meta.get("source_creator"),
                    "start": c["start"],
                    "end": c["end"],
                    "qa": json.loads(c["qa"]),
                }
            ),
        )
    temp.replace(dest)
    return FileResponse(
        dest, media_type="application/zip", filename="ClipEngine-" + cid[-8:] + ".zip"
    )


@app.patch("/api/clips/{cid}")
def edit_clip(cid, body: dict):
    c = need("clips", cid)
    meta = json.loads(c["meta"])
    title = str(body.get("title", c["title"])).strip()
    if not title or len(title) > 100:
        raise ValueError("Use a title between 1 and 100 characters.")
    meta.update(
        title=title,
        description=str(body.get("description", meta["description"]))[:4900],
        tiktok_caption=str(body.get("tiktok_caption", meta.get("tiktok_caption", "")))[:2100],
    )
    execute("UPDATE clips SET title=?,meta=? WHERE id=?", (title, js(meta), cid))
    return {"ok": True}


@app.post("/api/clips/{cid}/outcome")
def outcome(cid, body: dict):
    need("clips", cid)
    rating = float(body["rating"])
    if not 0 <= rating <= 100:
        raise ValueError("The independent outcome rating must be 0–100.")
    execute("INSERT OR REPLACE INTO outcomes VALUES(?,?,?)", (cid, rating, now()))
    return {"ok": True}


@app.post("/api/clips/{cid}/regenerate")
def regenerate(cid):
    from .stages import work_paths
    from .core import load_json, write_json

    c = need("clips", cid)
    original = need("jobs", c["job_id"])
    source = need("sources", c["source_id"])
    if not source["path"] or not local(source["path"]).is_file():
        raise ValueError("The original source is required to regenerate this clip.")
    if settings().stopped:
        raise ValueError("Resume the worker before regenerating.")
    if one(
        "SELECT id FROM posts WHERE clip_id=? AND state NOT IN ('ready','failed','needs_action')",
        (cid,),
    ):
        raise ValueError("This clip already has a transfer or scheduled post.")
    if one(
        "SELECT id FROM jobs WHERE source_id=? AND status IN ('pending','running','retry')",
        (c["source_id"],),
    ):
        raise ValueError("Another job for this source is active.")
    jid = uid()
    temp, transcript, signals = work_paths(jid)
    oldtemp, oldtranscript, oldsignals = work_paths(original["id"])
    shutil.copyfile(oldsignals, signals)
    shutil.copyfile(oldtranscript, transcript)
    picks = load_json(DATA / "analysis" / (original["id"] + "-highlights.json"))
    write_json(DATA / "analysis" / (jid + "-highlights.json"), [picks[c["ordinal"]]])
    (temp / "replace.txt").write_text(cid)
    stamp = now()
    execute(
        "INSERT INTO jobs(id,source_id,stage,progress,due,created,updated,operation) VALUES(?,?,5,50,?,?,?,'Regeneration queued')",
        (jid, c["source_id"], stamp, stamp, stamp),
    )
    app.state.worker.kick.set()
    return {"id": jid}


@app.delete("/api/clips/{cid}")
def delete_clip(cid):
    c = need("clips", cid)
    if one(
        "SELECT id FROM posts WHERE clip_id=? AND state IN ('scheduled','uploading','verifying')",
        (cid,),
    ):
        raise ValueError(
            "Cancel scheduled publication or reconcile active transfers before deleting."
        )
    execute("DELETE FROM clips WHERE id=?", (cid,))
    for path in (local(c["path"]), local(c["thumb"]), DATA / "exports" / (cid + ".zip")):
        quietly_unlink(path)
    return {"ok": True}


@app.post("/api/accounts/{provider}/credentials")
def credentials(provider, file: UploadFile = File(...)):
    raw = file.file.read(64001)
    if len(raw) > 64000:
        raise ValueError("Choose the small OAuth client JSON file.")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ValueError("Choose a valid OAuth credentials JSON file.") from None
    pub.set_credentials(provider, payload)
    return {"ok": True}


@app.get("/configure/tiktok", response_class=HTMLResponse)
def tiktok_keys_form():
    for old, expiry in list(credential_forms.items()):
        if expiry < time.time():
            credential_forms.pop(old, None)
    nonce = secrets.token_urlsafe(32)
    credential_forms[nonce] = time.time() + 600
    template = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TikTok credentials · ClipEngine AI</title>
    <style>body{margin:0;background:#0c0f11;color:#f1f3ef;font:16px/1.55 system-ui}main{max-width:500px;margin:8vh auto;padding:25px;background:#151b1d;border:1px solid #323a36;border-radius:12px}h1{font-size:25px;margin:0 0 8px}p{color:#aab4ac}label{display:block;margin:15px 0}input:not([type=checkbox]){display:block;box-sizing:border-box;width:100%;background:#0d1112;color:#fff;border:1px solid #424c42;border-radius:5px;padding:10px;margin-top:5px}button{padding:10px 14px;background:#bced87;color:#172411;border:0;border-radius:5px;font:600 15px system-ui}a{color:#bced87;margin-left:12px}</style>
    <main><h1>Connect your TikTok app</h1><p>Enter the credentials issued in the TikTok developer portal. Windows encrypts them for this user account.</p>
    <form method="post" action="/configure/tiktok" autocomplete="off"><input type="hidden" name="nonce" value="__NONCE__"><label>Client key<input name="client_key" required maxlength="256"></label><label>Client secret<input name="client_secret" type="password" required maxlength="512" autocomplete="new-password"></label>
    <label><input type="checkbox" name="direct"> TikTok approved public Direct Post for this app.</label><label><input type="checkbox" name="analytics"> Request approved video analytics access.</label><button>Save credentials</button><a href="/#settings?tab=accounts">Back to studio</a></form></main></html>"""
    return template.replace("__NONCE__", nonce)


@app.post("/configure/tiktok")
def save_tiktok_keys(
    request: Request,
    nonce: str = Form(...),
    client_key: str = Form(...),
    client_secret: str = Form(...),
    direct: str = Form(""),
    analytics: str = Form(""),
):
    if (
        request.headers.get("origin") not in (ORIGIN, f"http://localhost:{PORT}")
        or credential_forms.pop(nonce, 0) < time.time()
    ):
        raise HTTPException(403, "Reopen the local account setup form.")
    if len(client_key) > 256 or len(client_secret) > 512:
        raise ValueError("The credential values exceed the supported size.")
    pub.set_credentials(
        "TikTok",
        {
            "client_key": client_key.strip(),
            "client_secret": client_secret.strip(),
            "direct_approved": bool(direct),
            "analytics": bool(analytics),
        },
    )
    return RedirectResponse("/#settings?tab=accounts&tiktok=1", status_code=303)


@app.post("/api/accounts/{provider}/connect")
def connect(provider):
    if provider not in pub.TOKEN:
        raise ValueError("Unsupported provider.")
    return {"url": pub.auth_url(provider)}


@app.get("/api/oauth/{name}/callback")
def callback(name: str, code: str = "", state: str = "", error: str = ""):
    provider = {"youtube": "YouTube", "tiktok": "TikTok"}.get(name)
    if not provider:
        raise HTTPException(404)
    if error or not code:
        return RedirectResponse("/#settings?account=cancelled")
    pub.authorize(provider, code, state)
    return RedirectResponse("/#settings?account=connected")


@app.delete("/api/accounts/{aid}")
def disconnect(aid):
    with pub.publish_lock:
        return pub.disconnect(aid)


@app.patch("/api/accounts/{aid}/schedule")
def account_schedule(aid, body: dict):
    a = need("accounts", aid)
    rule = pub.Schedule.model_validate({**json.loads(a["config"]), **body})
    if a["platform"] == "TikTok":
        rule.automatic = False
    execute("UPDATE accounts SET config=? WHERE id=?", (rule.model_dump_json(), aid))
    return {"ok": True}


@app.get("/api/accounts/{aid}/creator")
def creator(aid):
    a = need("accounts", aid)
    if a["platform"] != "TikTok":
        raise ValueError("Choose a TikTok creator account.")
    appcfg = vault.get("app:TikTok") or {}
    eligible = bool(appcfg.get("direct_approved") and "video.publish" in a["scopes"])
    return {
        "direct": eligible,
        "creator": (
            pub.creator_info(a)
            if eligible
            else {"creator_nickname": a["name"], "privacy_level_options": []}
        ),
    }


def future_due(value):
    try:
        t = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("Choose a valid publication date and time.") from None
    if t.tzinfo is None or t < dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=2):
        raise ValueError("Choose a future time with a timezone.")
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


@app.post("/api/publish/{cid}")
def queue_post(cid, body: dict):
    c = need("clips", cid)
    a = need("accounts", body.get("account_id", ""))
    opt = body.get("options", {})
    if not json.loads(c["qa"]).get("passed"):
        raise ValueError("The clip must pass quality checks.")
    if json.loads(need("sources", c["source_id"])["permission"]).get("revoked"):
        raise ValueError("Restore source authorization before publishing.")
    if not opt.get("consent"):
        raise ValueError("Review this clip and confirm publication to the selected account.")
    if settings().stopped:
        raise ValueError("Resume the worker before scheduling.")
    if a["platform"] == "YouTube" and opt.get("privacy") not in ("private", "unlisted", "public"):
        raise ValueError("Choose a YouTube privacy setting.")
    if a["platform"] == "TikTok" and opt.get("mode") not in ("draft", "direct"):
        raise ValueError("Choose draft or direct post.")
    opt["automatic"] = False
    opt.pop("publish_at", None)
    with pub.publish_lock:
        existing = one(
            "SELECT * FROM posts WHERE clip_id=? AND platform=? AND account_id=?",
            (cid, a["platform"], a["id"]),
        )
        if existing and existing["state"] not in ("ready", "scheduled", "needs_action", "failed"):
            raise ValueError("This account already has a transfer or confirmed post for this clip.")
        if existing and (vault.get("upload:" + existing["id"]) or existing["remote_id"]):
            raise ValueError(
                "This clip already has a platform upload session. Reconcile it before creating a new transfer."
            )
        due = future_due(body["due"]) if body.get("due") else pub.next_slot(a)
        pub.validate_slot(a, due, existing["id"] if existing else "")
        native = bool(
            a["platform"] == "YouTube"
            and opt.get("platform_schedule")
            and opt.get("privacy") == "public"
        )
        if native:
            opt["publish_at"] = due
        pid = existing["id"] if existing else uid()
        with engine.begin() as db:
            db.exec_driver_sql(
                "INSERT INTO posts(id,clip_id,platform,account_id,state,due,options,detail,updated) VALUES(?,?,?,?,'scheduled',?,?,?,?) ON CONFLICT(id) DO UPDATE SET state='scheduled',due=excluded.due,options=excluded.options,detail=excluded.detail,updated=excluded.updated",
                (
                    pid,
                    cid,
                    a["platform"],
                    a["id"],
                    due,
                    js(opt),
                    "Creator confirmed this post",
                    now(),
                ),
            )
            db.exec_driver_sql(
                "DELETE FROM posts WHERE clip_id=? AND platform=? AND account_id='' AND state='ready'",
                (cid, a["platform"]),
            )
            db.exec_driver_sql(
                "UPDATE posts SET next_attempt=? WHERE id=?", (now() if native else None, pid)
            )
    return {"id": pid, "due": due}


@app.patch("/api/posts/{pid}")
def update_post(pid, body: dict):
    with pub.publish_lock:
        p = need("posts", pid)
        if body.get("resume") and p["state"] == "needs_action" and p["account_id"]:
            pub.change_post(
                pid,
                "verifying" if p["remote_id"] else "uploading",
                "Checking saved session",
                next_attempt=now(),
                attempts=0,
            )
        elif p["state"] != "scheduled":
            raise ValueError("Only a scheduled post can be moved or cancelled.")
        elif body.get("cancel"):
            pub.change_post(pid, "ready", "Scheduling cancelled", due=None, next_attempt=None)
        else:
            due = future_due(body.get("due"))
            pub.validate_slot(need("accounts", p["account_id"]), due, pid)
            opts = json.loads(p["options"])
            if opts.get("publish_at"):
                opts["publish_at"] = due
            pub.change_post(
                pid,
                "scheduled",
                "Rescheduled by creator",
                due=due,
                next_attempt=now() if opts.get("publish_at") else None,
                options=js(opts),
            )
    return {"ok": True}


@app.post("/api/backup")
def backup():
    dest = (
        DATA
        / "database"
        / ("backup-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uid()[:5] + ".sqlite3")
    )
    with sqlite3.connect(DBFILE) as src, sqlite3.connect(dest) as target:
        src.backup(target)
    return {"filename": dest.name}


@app.post("/api/restore")
def restore(body: dict):
    if not settings().stopped or one("SELECT id FROM jobs WHERE status='running'"):
        raise ValueError(
            "Use Emergency stop and wait for active processing to pause before restoring."
        )
    name = body.get("filename", "")
    if not re.fullmatch(r"backup-[\d-]+-[0-9a-f]{5}\.sqlite3", name):
        raise ValueError("Select a workspace backup.")
    path = DATA / "database" / name
    if not path.is_file():
        raise ValueError("Backup is missing.")
    with pub.publish_lock, sqlite3.connect(path) as src, sqlite3.connect(DBFILE) as dest:
        if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup integrity check failed.")
        src.backup(dest)
    change_settings({"stopped": True})
    record("Database restored", name)
    return {"ok": True}


@app.get("/api/jobs/{jid}/transcript")
def transcript(jid):
    need("jobs", jid)
    path = DATA / "transcripts" / (jid + ".json")
    if not path.is_file():
        raise HTTPException(404, "Transcription has not finished.")
    return FileResponse(path, media_type="application/json", filename="transcript.json")


app.mount("/", StaticFiles(directory=ROOT / "dist", html=True, check_dir=False), name="studio")
