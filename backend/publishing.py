from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import ssl
import threading
import time
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, field_validator, model_validator

from . import vault
from .core import (
    DATA,
    ORIGIN,
    engine,
    execute,
    js,
    later,
    local,
    now,
    one,
    record,
    rows,
    settings,
    uid,
)

YT = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
TT = "https://open.tiktokapis.com"
TOKEN = {"YouTube": "https://oauth2.googleapis.com/token", "TikTok": TT + "/v2/oauth/token/"}
SCOPES = {
    "YouTube": [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ],
    "TikTok": ["user.info.basic", "video.upload"],
}
MIB = 1024 * 1024
publish_lock = threading.RLock()


class NeedsAction(Exception):
    pass


class Later(Exception):
    pass


class Schedule(BaseModel):
    timezone: str = "America/New_York"
    slots: list[str] = Field(
        default_factory=lambda: ["09:00", "12:00", "16:00", "18:00", "20:00"],
        min_length=1,
        max_length=48,
    )
    weekdays: list[int] = Field(default_factory=lambda: list(range(7)), min_length=1, max_length=7)
    daily_limit: int = Field(5, ge=1, le=50)
    spacing: int = Field(90, ge=1, le=1440)
    priority: int = Field(5, ge=1, le=10)
    window_start: str = "00:00"
    window_end: str = "23:59"
    paused: bool = False
    automatic: bool = False
    use_reserves: bool = False
    privacy: str = "private"
    made_for_kids: bool = False
    synthetic: bool = False

    @field_validator("timezone")
    @classmethod
    def tz(cls, value):
        try:
            ZoneInfo(value)
        except Exception:
            raise ValueError("Use a valid timezone such as America/New_York.")
        return value

    @model_validator(mode="after")
    def validate_schedule(self):
        if any(
            not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", s)
            for s in [*self.slots, self.window_start, self.window_end]
        ) or any(d not in range(7) for d in self.weekdays):
            raise ValueError("Invalid weekly schedule.")
        if not any(self.within_window(s) for s in self.slots):
            raise ValueError("Include at least one posting time in the time window.")
        if self.privacy not in ("private", "unlisted", "public"):
            raise ValueError("Choose a supported privacy setting.")
        return self

    def within_window(self, clock):
        if self.window_start <= self.window_end:
            return self.window_start <= clock <= self.window_end
        return clock >= self.window_start or clock <= self.window_end


def request(method, url, **kwargs):
    try:
        with httpx.Client(
            timeout=httpx.Timeout(90, connect=12),
            verify=ssl.create_default_context(),
            follow_redirects=False,
        ) as client:
            r = client.request(method, url, **kwargs)
    except httpx.HTTPError:
        raise Later(
            "Network interrupted. The saved upload session will be checked before retrying."
        ) from None
    if r.status_code in (429, 500, 502, 503, 504):
        raise Later("The platform temporarily limited this request.")
    return r


def checked(r):
    try:
        obj = r.json()
    except ValueError:
        obj = {}
    error = obj.get("error", {})
    if isinstance(error, dict):
        code = error.get("code", "ok")
        details = error.get("errors") or []
        reason = details[0].get("reason", "") if details else str(code)
    else:
        code = error
        reason = str(error)
    if r.status_code >= 400 or (error and code != "ok"):
        if any(
            word in reason.lower()
            for word in ("quota", "ratelimit", "rate_limit", "spam_risk_too_many")
        ):
            raise Later("Platform quota or rate limit reached. The queue will retry after backoff.")
        if r.status_code in (401, 403) or code == "invalid_grant":
            raise NeedsAction(
                "Platform authorization or account permission needs attention. Reconnect the account and review this post."
            )
        raise NeedsAction(
            "Platform declined this operation ("
            + re.sub(r"[^a-zA-Z0-9_.-]", "", reason)[:90]
            + "). Review the account and post settings."
        )
    return obj


def set_credentials(provider, payload):
    if provider not in TOKEN:
        raise ValueError("Unknown provider.")
    if provider == "YouTube":
        data = payload.get("installed", {})
        if not data.get("client_id") or not data.get("client_secret"):
            raise ValueError("Choose a Google Desktop app OAuth client JSON file.")
        data = {"client_id": data["client_id"], "client_secret": data["client_secret"]}
    else:
        if not payload.get("client_key") or not payload.get("client_secret"):
            raise ValueError("TikTok credentials require client_key and client_secret.")
        data = {k: payload[k] for k in ("client_key", "client_secret")}
        data.update(
            direct_approved=bool(payload.get("direct_approved")),
            analytics=bool(payload.get("analytics")),
        )
    vault.save("app:" + provider, data)


def auth_url(provider):
    data = vault.get("app:" + provider)
    if not data:
        raise ValueError("Import the platform's desktop OAuth credentials first.")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(56)
    redirect = ORIGIN + "/api/oauth/" + provider.lower() + "/callback"
    vault.save(
        "auth:" + state,
        {
            "provider": provider,
            "verifier": verifier,
            "expiry": time.time() + 600,
            "redirect": redirect,
        },
    )
    sha = hashlib.sha256(verifier.encode()).digest()
    common = {
        "response_type": "code",
        "redirect_uri": redirect,
        "state": state,
        "code_challenge_method": "S256",
    }
    if provider == "YouTube":
        params = dict(
            common,
            client_id=data["client_id"],
            access_type="offline",
            prompt="consent",
            scope=" ".join(SCOPES[provider]),
            code_challenge=base64.urlsafe_b64encode(sha).decode().rstrip("="),
        )
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)
    scopes = (
        SCOPES[provider]
        + (["video.publish"] if data["direct_approved"] else [])
        + (["video.list"] if data["analytics"] else [])
    )
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(
        dict(
            common, client_key=data["client_key"], scope=",".join(scopes), code_challenge=sha.hex()
        )
    )


def authorize(provider, code, state):
    if not re.fullmatch(r"[\w-]{32,100}", state):
        raise ValueError("Invalid authorization state.")
    saved = vault.get("auth:" + state)
    vault.clear("auth:" + state)
    if not saved or saved["provider"] != provider or saved["expiry"] < time.time():
        raise ValueError("The account connection expired. Connect again.")
    data = vault.get("app:" + provider)
    keys = {k: v for k, v in data.items() if k in ("client_id", "client_key", "client_secret")}
    tok = checked(
        request(
            "POST",
            TOKEN[provider],
            data=dict(
                keys,
                grant_type="authorization_code",
                redirect_uri=saved["redirect"],
                code=code,
                code_verifier=saved["verifier"],
            ),
        )
    )
    tok["expires_at"] = time.time() + tok["expires_in"]
    hdr = {"Authorization": "Bearer " + tok["access_token"]}
    if provider == "YouTube":
        items = checked(
            request(
                "GET", YT + "/channels", headers=hdr, params={"part": "snippet", "mine": "true"}
            )
        ).get("items", [])
        if not items:
            raise ValueError("This account has no YouTube channel.")
        remote = items[0]["id"]
        name = items[0]["snippet"]["title"]
    else:
        user = checked(
            request(
                "GET", TT + "/v2/user/info/", headers=hdr, params={"fields": "open_id,display_name"}
            )
        )["data"]["user"]
        remote = user["open_id"]
        name = user["display_name"]
    existing = one("SELECT id FROM accounts WHERE platform=? AND remote_id=?", (provider, remote))
    aid = existing["id"] if existing else uid()
    old = vault.get("account:" + aid) or {}
    if not tok.get("refresh_token") and old.get("refresh_token"):
        tok["refresh_token"] = old["refresh_token"]
    vault.save("account:" + aid, tok)
    execute(
        "INSERT INTO accounts VALUES(?,?,?,?,?,?,?) ON CONFLICT(platform,remote_id) DO UPDATE SET name=excluded.name,scopes=excluded.scopes",
        (aid, provider, remote, name, tok.get("scope", ""), Schedule().model_dump_json(), now()),
    )
    record("Account connected", provider + " · " + name)
    return aid


def token(account):
    aid = account["id"]
    with vault.lock:
        tok = vault.get("account:" + aid)
        if not tok:
            raise NeedsAction("Reconnect this publishing account.")
        if tok["expires_at"] > time.time() + 120:
            return tok["access_token"]
        if not tok.get("refresh_token"):
            raise NeedsAction("The account needs renewed consent.")
        app = vault.get("app:" + account["platform"])
        keys = {k: v for k, v in app.items() if k in ("client_id", "client_key", "client_secret")}
        fresh = checked(
            request(
                "POST",
                TOKEN[account["platform"]],
                data=dict(keys, grant_type="refresh_token", refresh_token=tok["refresh_token"]),
            )
        )
        tok.update(fresh)
        tok["expires_at"] = time.time() + fresh["expires_in"]
        vault.save("account:" + aid, tok)
        return tok["access_token"]


def disconnect(aid):
    account = one("SELECT * FROM accounts WHERE id=?", (aid,))
    if not account:
        raise ValueError("Account not found.")
    tok = vault.get("account:" + aid) or {}
    revoked = False
    try:
        if account["platform"] == "YouTube":
            r = request(
                "POST",
                "https://oauth2.googleapis.com/revoke",
                data={"token": tok.get("refresh_token", tok.get("access_token", ""))},
            )
        else:
            app = vault.get("app:TikTok")
            r = request(
                "POST",
                TT + "/v2/oauth/revoke/",
                data={
                    "client_key": app["client_key"],
                    "client_secret": app["client_secret"],
                    "token": tok.get("access_token", ""),
                },
            )
        checked(r)
        revoked = True
    except (Later, NeedsAction):
        pass
    with engine.begin() as db:
        db.exec_driver_sql(
            "DELETE FROM metrics WHERE post_id IN (SELECT id FROM posts WHERE account_id=?)", (aid,)
        )
        db.exec_driver_sql(
            "DELETE FROM retention WHERE post_id IN (SELECT id FROM posts WHERE account_id=?)",
            (aid,),
        )
        db.exec_driver_sql("DELETE FROM api_usage WHERE account_id=?", (aid,))
        for pid, cid in db.exec_driver_sql(
            "SELECT id,clip_id FROM posts WHERE account_id=?", (aid,)
        ):
            vault.clear("upload:" + pid)
            vault.clear("receipt:" + aid + ":" + cid)
        db.exec_driver_sql(
            "UPDATE posts SET state='needs_action',session=NULL,detail='Account disconnected',updated=? WHERE account_id=? AND state NOT IN ('published','uploaded','draft')",
            (now(), aid),
        )
        db.exec_driver_sql("DELETE FROM accounts WHERE id=?", (aid,))
    vault.clear("account:" + aid)
    return {
        "revoked": revoked,
        "message": (
            "Account disconnected."
            if revoked
            else "Locally disconnected. Remove access in your platform account settings to finish revocation."
        ),
    }


def next_slot(account, current=None, existing=None):
    rule = Schedule.model_validate_json(account["config"])
    zone = ZoneInfo(rule.timezone)
    current = (current or dt.datetime.now(dt.timezone.utc)).astimezone(zone)
    if existing is None:
        existing = [
            dt.datetime.fromisoformat(r["due"])
            for r in rows(
                "SELECT due FROM posts WHERE account_id=? AND due IS NOT NULL AND state NOT IN ('failed','ready','needs_action')",
                (account["id"],),
            )
        ]
    times = [t.astimezone(zone) for t in existing]
    for day in range(366):
        date = current.date() + dt.timedelta(days=day)
        if (
            date.weekday() not in rule.weekdays
            or sum(t.date() == date for t in times) >= rule.daily_limit
        ):
            continue
        for slot in sorted(set(rule.slots)):
            if not rule.within_window(slot):
                continue
            t = dt.datetime.combine(date, dt.time.fromisoformat(slot), zone)
            if t > current and all(
                abs((t.astimezone(dt.timezone.utc) - v.astimezone(dt.timezone.utc)).total_seconds())
                >= rule.spacing * 60
                for v in times
            ):
                return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
    raise ValueError("No publishing slot is available within the next year.")


def validate_slot(account, stamp, exclude=""):
    cfg = Schedule.model_validate_json(account["config"])
    zone = ZoneInfo(cfg.timezone)
    t = dt.datetime.fromisoformat(stamp).astimezone(zone)
    if t.weekday() not in cfg.weekdays or not cfg.within_window(t.strftime("%H:%M")):
        raise ValueError("Choose a time inside this account's weekly posting window.")
    dates = [
        dt.datetime.fromisoformat(r["due"]).astimezone(zone)
        for r in rows(
            "SELECT due FROM posts WHERE account_id=? AND id!=? AND due IS NOT NULL AND state NOT IN ('failed','ready','needs_action')",
            (account["id"], exclude),
        )
    ]
    if sum(d.date() == t.date() for d in dates) >= cfg.daily_limit:
        raise ValueError("This account's daily posting limit is already reached.")
    if any(
        abs((t.astimezone(dt.timezone.utc) - d.astimezone(dt.timezone.utc)).total_seconds())
        < cfg.spacing * 60
        for d in dates
    ):
        raise ValueError("This time is too close to another post for this account.")


def creator_info(account):
    return checked(
        request(
            "POST",
            TT + "/v2/post/publish/creator_info/query/",
            headers={"Authorization": "Bearer " + token(account)},
            json={},
        )
    )["data"]


def change_post(pid, state, detail, **kwargs):
    fields = {"state": state, "detail": detail, "updated": now(), **kwargs}
    execute(
        "UPDATE posts SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
        (*fields.values(), pid),
    )


def yt_step(post, clip, account):
    secret = vault.get("upload:" + post["id"]) or {}
    auth = {"Authorization": "Bearer " + token(account)}
    if post["remote_id"]:
        items = checked(
            request(
                "GET",
                YT + "/videos",
                headers=auth,
                params={"part": "status,processingDetails", "id": post["remote_id"]},
            )
        ).get("items", [])
        if not items:
            raise Later("Awaiting YouTube processing status.")
        status = items[0]["status"]
        if status.get("uploadStatus") in ("failed", "rejected", "deleted"):
            raise NeedsAction("YouTube rejected or removed the upload.")
        if status.get("uploadStatus") != "processed":
            raise Later("YouTube is processing the upload.")
        privacy = status.get("privacyStatus")
        if privacy == "private" and status.get("publishAt"):
            change_post(
                post["id"],
                "platform_scheduled",
                "YouTube confirmed the scheduled release",
                next_attempt=max(
                    dt.datetime.fromisoformat(later(120)), dt.datetime.fromisoformat(post["due"])
                )
                .astimezone(dt.timezone.utc)
                .isoformat(timespec="seconds"),
            )
            return
        change_post(
            post["id"],
            "published" if privacy == "public" else "uploaded",
            "YouTube verified · " + str(privacy),
            next_attempt=None,
        )
        vault.clear("upload:" + post["id"])
        return
    file = local(clip["path"])
    size = file.stat().st_size
    meta = json.loads(clip["meta"])
    options = json.loads(post["options"])
    session = secret.get("url")
    if not session:
        status = {
            "privacyStatus": options.get("privacy", "private"),
            "selfDeclaredMadeForKids": bool(options.get("made_for_kids")),
            "containsSyntheticMedia": bool(options.get("synthetic")),
        }
        if options.get("publish_at") and dt.datetime.fromisoformat(
            options["publish_at"]
        ) > dt.datetime.now(dt.timezone.utc):
            status.update(privacyStatus="private", publishAt=options["publish_at"])
        payload = {
            "snippet": {
                "title": clip["title"][:100],
                "description": meta["description"][:4900],
                "tags": meta.get("keywords", [])[:12],
                "categoryId": "22",
            },
            "status": status,
        }
        day = str(dt.datetime.now(ZoneInfo("America/Los_Angeles")).date())
        execute(
            "INSERT INTO api_usage VALUES(?,?,'videos.insert',1) ON CONFLICT(account_id,day,operation) DO UPDATE SET calls=calls+1",
            (account["id"], day),
        )
        r = request(
            "POST",
            UPLOAD,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                **auth,
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(size),
            },
            json=payload,
        )
        checked(r)
        session = r.headers.get("Location", "")
        if urlsplit(session).scheme != "https" or not (urlsplit(session).hostname or "").endswith(
            ".googleapis.com"
        ):
            raise NeedsAction("YouTube returned an invalid resumable upload URL.")
        vault.save("upload:" + post["id"], {"url": session})
        start = 0
        change_post(post["id"], "uploading", "Resumable session saved.")
    else:
        r = request(
            "PUT",
            session,
            headers={**auth, "Content-Length": "0", "Content-Range": f"bytes */{size}"},
            content=b"",
        )
        if r.status_code in (404, 410):
            raise NeedsAction(
                "Upload session expired. Check YouTube Studio before retrying to prevent a duplicate."
            )
        if r.status_code in (200, 201):
            finish_youtube(post, checked(r))
            return
        if r.status_code != 308:
            checked(r)
            raise NeedsAction("Unexpected upload reconciliation response.")
        start = int(r.headers["Range"].rsplit("-", 1)[1]) + 1 if r.headers.get("Range") else 0
    with file.open("rb") as stream:
        stream.seek(start)
        data = stream.read(8 * MIB)
    if not data:
        raise Later("Awaiting final YouTube confirmation.")
    end = start + len(data) - 1
    r = request(
        "PUT",
        session,
        headers={
            **auth,
            "Content-Type": "video/mp4",
            "Content-Length": str(len(data)),
            "Content-Range": f"bytes {start}-{end}/{size}",
        },
        content=data,
    )
    if r.status_code == 308:
        change_post(
            post["id"],
            "uploading",
            f"Uploading · {round((end+1)*100/size)}%",
            next_attempt=now(),
            attempts=0,
        )
    elif r.status_code in (200, 201):
        finish_youtube(post, checked(r))
    else:
        checked(r)
        raise NeedsAction("YouTube could not verify this upload.")


def finish_youtube(post, obj):
    vid = obj.get("id")
    if not vid:
        raise NeedsAction("Upload response lacks a video ID. Reconcile with YouTube Studio.")
    if post.get("account_id") and post.get("clip_id"):
        vault.save("receipt:" + post["account_id"] + ":" + post["clip_id"], {"remote_id": vid})
    change_post(
        post["id"],
        "verifying",
        "Uploaded · awaiting platform verification",
        remote_id=vid,
        next_attempt=later(20),
        attempts=0,
    )


def tiktok_chunks(size):
    chunk = min(size, 16 * MIB)
    return chunk, max(1, size // chunk)


def tt_step(post, clip, account):
    options = json.loads(post["options"])
    if not options.get("consent"):
        raise NeedsAction("Preview the clip and confirm per-post TikTok consent.")
    auth = {"Authorization": "Bearer " + token(account)}
    pid = post["id"]
    secret = vault.get("upload:" + pid) or {}
    file = local(clip["path"])
    size = file.stat().st_size
    chunk, count = tiktok_chunks(size)
    if not secret.get("publish_id"):
        direct = options["mode"] == "direct"
        data = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": chunk,
                "total_chunk_count": count,
            }
        }
        if direct:
            app = vault.get("app:TikTok")
            if not app.get("direct_approved") or "video.publish" not in account["scopes"]:
                raise NeedsAction("This account has draft or manual publishing access.")
            info = creator_info(account)
            if options["privacy"] not in info["privacy_level_options"]:
                raise NeedsAction("Review the creator's current privacy choices.")
            if clip["end"] - clip["start"] > info.get("max_video_post_duration_sec", 600):
                raise NeedsAction("Clip exceeds the account's allowed video duration.")
            data["post_info"] = {
                "title": options["caption"][:2100],
                "privacy_level": options["privacy"],
                "disable_comment": info.get("comment_disabled", True)
                or not options.get("allow_comments"),
                "disable_duet": info.get("duet_disabled", True) or not options.get("allow_duet"),
                "disable_stitch": info.get("stitch_disabled", True)
                or not options.get("allow_stitch"),
                "brand_content_toggle": bool(options.get("branded")),
                "brand_organic_toggle": bool(options.get("own_brand")),
                "is_aigc": bool(options.get("synthetic")),
            }
        endpoint = (
            "/v2/post/publish/video/init/" if direct else "/v2/post/publish/inbox/video/init/"
        )
        response = checked(request("POST", TT + endpoint, headers=auth, json=data))["data"]
        uploadurl = response["upload_url"]
        if urlsplit(uploadurl).scheme != "https":
            raise NeedsAction("Invalid secure upload URL from TikTok.")
        secret = {"publish_id": response["publish_id"], "url": uploadurl, "offset": 0}
        vault.save("upload:" + pid, secret)
        change_post(pid, "uploading", "TikTok upload session saved.")
    else:
        status = checked(
            request(
                "POST",
                TT + "/v2/post/publish/status/fetch/",
                headers=auth,
                json={"publish_id": secret["publish_id"]},
            )
        )["data"]
        state = status["status"]
        if state == "FAILED":
            raise NeedsAction(
                "TikTok rejected the transfer: "
                + str(status.get("fail_reason", "review account"))[:80]
            )
        if state == "SEND_TO_USER_INBOX":
            change_post(
                pid,
                "draft",
                "Delivered to the creator inbox. Finish posting in TikTok.",
                next_attempt=later(21600),
                attempts=0,
            )
            return
        if state == "PUBLISH_COMPLETE":
            ids = status.get("publicaly_available_post_id") or []
            change_post(
                pid,
                "published" if ids else "uploaded",
                "Public post verified" if ids else "Post processed · public visibility unconfirmed",
                remote_id=str(ids[0]) if ids else None,
            )
            return
        if "uploaded_bytes" in status:
            secret["offset"] = int(status["uploaded_bytes"])
        elif secret.get("uncertain"):
            raise NeedsAction("Transfer position is uncertain. Review the existing TikTok upload.")
        if secret["offset"] >= size:
            raise Later("Waiting for the TikTok status update.")
    start = secret["offset"]
    extent = chunk if start // chunk < count - 1 else size - start
    with file.open("rb") as stream:
        stream.seek(start)
        data = stream.read(extent)
    secret["uncertain"] = True
    vault.save("upload:" + pid, secret)
    end = start + len(data) - 1
    r = request(
        "PUT",
        secret["url"],
        headers={
            "Content-Type": "video/mp4",
            "Content-Length": str(len(data)),
            "Content-Range": f"bytes {start}-{end}/{size}",
        },
        content=data,
    )
    if r.status_code not in (201, 206):
        raise NeedsAction(
            "TikTok upload URL expired or transfer was rejected. Review the existing session."
        )
    secret.update(offset=end + 1, uncertain=False)
    vault.save("upload:" + pid, secret)
    change_post(
        pid,
        "verifying" if end + 1 == size else "uploading",
        "Transfer saved · awaiting confirmation",
        next_attempt=later(10) if end + 1 == size else now(),
        attempts=0,
    )


def publish_one():
    if not publish_lock.acquire(blocking=False):
        return
    try:
        cfg = settings()
        if cfg.stopped:
            return
        posts = rows(
            "SELECT p.* FROM posts p JOIN accounts a ON a.id=p.account_id WHERE p.state IN ('scheduled','uploading','verifying','platform_scheduled','draft') AND julianday(COALESCE(p.next_attempt,p.due))<=julianday(?) ORDER BY CAST(json_extract(a.config,'$.priority') AS INTEGER) DESC,julianday(p.due) LIMIT 40",
            (now(),),
        )
        for post in posts:
            account = one("SELECT * FROM accounts WHERE id=?", (post["account_id"],))
            rule = json.loads(account["config"])
            if rule.get("paused") or (
                json.loads(post["options"]).get("automatic") and not cfg.autopilot
            ):
                continue
            clip = one("SELECT * FROM clips WHERE id=?", (post["clip_id"],))
            if not json.loads(clip["qa"])["passed"]:
                continue
            src = one("SELECT permission FROM sources WHERE id=?", (clip["source_id"],))
            if json.loads(src["permission"]).get("revoked"):
                change_post(post["id"], "needs_action", "Source authorization was revoked.")
                continue
            try:
                receipt = vault.get("receipt:" + account["id"] + ":" + clip["id"])
                if receipt and not post["remote_id"] and account["platform"] == "YouTube":
                    change_post(
                        post["id"],
                        "verifying",
                        "Reconciling a previously confirmed upload",
                        remote_id=receipt["remote_id"],
                        next_attempt=now(),
                    )
                    break
                options = json.loads(post["options"])
                if (
                    options.get("automatic")
                    and post["state"] == "scheduled"
                    and not post["remote_id"]
                ):
                    if not rule.get("automatic"):
                        continue
                    zone = ZoneInfo(rule["timezone"])
                    if dt.datetime.fromisoformat(post["due"]).astimezone(
                        zone
                    ).date() < dt.datetime.now(zone).date() and not vault.get(
                        "upload:" + post["id"]
                    ):
                        due = next_slot(account)
                        if options.get("privacy") == "public":
                            options["publish_at"] = due
                        execute(
                            "UPDATE posts SET due=?,options=?,next_attempt=?,updated=?,detail=? WHERE id=?",
                            (
                                due,
                                js(options),
                                (
                                    due
                                    if not options.get("publish_at")
                                    else max(
                                        dt.datetime.now(dt.timezone.utc),
                                        dt.datetime.fromisoformat(due) - dt.timedelta(days=2),
                                    ).isoformat(timespec="seconds")
                                ),
                                now(),
                                "Missed day · reserved a new posting time",
                                post["id"],
                            ),
                        )
                        continue
                (yt_step if account["platform"] == "YouTube" else tt_step)(post, clip, account)
            except NeedsAction as e:
                change_post(post["id"], "needs_action", str(e))
            except Later as e:
                tries = post["attempts"] + 1
                delay = min(7200, 15 * 2 ** min(tries, 9))
                if "quota" in str(e).lower():
                    delay = max(3600, delay)
                change_post(
                    post["id"], post["state"], str(e), next_attempt=later(delay), attempts=tries
                )
            except (OSError, KeyError, ValueError):
                change_post(
                    post["id"],
                    "needs_action",
                    "Review the existing upload session and account settings.",
                )
            break
    finally:
        publish_lock.release()
