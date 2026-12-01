from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urljoin

from apscheduler.schedulers.background import BackgroundScheduler
from defusedxml import ElementTree
from pydantic import BaseModel, Field, model_validator

from .core import (
    DATA,
    CATEGORIES,
    LAYOUTS,
    engine,
    execute,
    js,
    local,
    now,
    one,
    quietly_unlink,
    record,
    rows,
    settings,
    uid,
)
from .ingest import SourceOptions, add_source, canonical, fetch_public, platform, validate_url
from .publishing import (
    TT,
    checked,
    request,
    token,
    next_slot,
    Schedule,
    publish_one,
    Later,
    NeedsAction,
    publish_lock,
)


class MonitorConfig(BaseModel):
    enabled: bool = True
    minutes: int = Field(60, ge=5, le=10080)
    min_duration: int = Field(15, ge=1, le=86400)
    max_duration: int = Field(14400, ge=2, le=172800)
    options: SourceOptions
    start_existing: bool = False
    initial_limit: int = Field(15, ge=1, le=100)

    @model_validator(mode="after")
    def durations(self):
        if self.min_duration > self.max_duration:
            raise ValueError("Minimum duration is greater than maximum duration.")
        return self


def youtube_metadata(resource, params):
    account = one("SELECT * FROM accounts WHERE platform='YouTube' ORDER BY id LIMIT 1")
    if not account:
        raise ValueError(
            "Connect YouTube to resolve a channel handle, or enter its public RSS feed URL."
        )
    return checked(
        request(
            "GET",
            "https://www.googleapis.com/youtube/v3/" + resource,
            headers={"Authorization": "Bearer " + token(account)},
            params=params,
        )
    ).get("items", [])


def youtube_feed_url(url):
    handle = re.fullmatch(r"https?://(?:www\.)?youtube\.com/(@[\w.%-]+)/?", url)
    if not handle:
        return url
    items = youtube_metadata("channels", {"part": "id", "forHandle": handle[1]})
    if not items or not re.fullmatch(r"UC[\w-]{22}", items[0]["id"]):
        raise ValueError("YouTube could not find this channel handle.")
    return "https://www.youtube.com/feeds/videos.xml?channel_id=" + items[0]["id"]


def read_feed(url):
    try:
        return feed_items(url, fetch_public(url))
    except Exception:
        channel = re.fullmatch(
            r"https://www\.youtube\.com/feeds/videos\.xml\?channel_id=UC([\w-]{22})", url
        )
        if not channel:
            raise
        items = youtube_metadata(
            "playlistItems", {"part": "snippet", "playlistId": "UU" + channel[1], "maxResults": 15}
        )
        return [
            ("https://www.youtube.com/watch?v=" + s["resourceId"]["videoId"], s["title"])
            for item in items
            for s in [item["snippet"]]
            if s.get("resourceId", {}).get("videoId")
        ]


def feed_items(url, raw):
    tree = ElementTree.fromstring(raw)
    entries = []
    for item in tree.iter():
        if item.tag.split("}")[-1] not in ("entry", "item"):
            continue
        link = None
        enclosure = None
        title = ""
        for node in item.iter():
            tag = node.tag.split("}")[-1]
            if tag == "title" and not title:
                title = (node.text or "").strip()
            if tag == "link" and node.attrib.get("rel", "alternate") == "alternate":
                link = node.get("href") or node.text or link
            if (
                tag == "enclosure"
                or (tag == "link" and node.get("rel") == "enclosure")
                or (tag == "content" and node.get("medium") == "video")
            ):
                mime = node.get("type", "")
                if not mime or mime.startswith("video/"):
                    enclosure = node.get("url") or node.get("href")
        media = enclosure or link
        if media:
            entries.append((urljoin(url, media.strip()), title[:240]))
    return entries


def check_monitors():
    if not settings().autopilot or settings().stopped:
        return
    for m in rows("SELECT * FROM monitors"):
        cfg = MonitorConfig.model_validate_json(m["config"])
        if not cfg.enabled:
            continue
        stamp = dt.datetime.now(dt.timezone.utc)
        if (
            m["last_check"]
            and (stamp - dt.datetime.fromisoformat(m["last_check"])).total_seconds()
            < cfg.minutes * 60
        ):
            continue
        detail = "No new eligible videos"
        try:
            items = read_feed(m["url"])
            if cfg.min_duration > 180:
                items = [
                    (u, t) for u, t in items if not (platform(u) == "YouTube" and "/shorts/" in u)
                ]
            first_scan = not one(
                "SELECT 1 AS seen FROM feed_seen WHERE monitor=? LIMIT 1", (m["id"],)
            )
            count = 0
            for url, title in reversed(items):
                if settings().stopped:
                    return
                key = canonical(validate_url(url))
                if one(
                    "SELECT 1 AS seen FROM feed_seen WHERE monitor=? AND fingerprint=?",
                    (m["id"], key),
                ):
                    continue
                if first_scan and (
                    not cfg.start_existing or (url, title) not in items[: cfg.initial_limit]
                ):
                    execute("INSERT OR IGNORE INTO feed_seen VALUES(?,?)", (m["id"], key))
                    continue
                exists = one("SELECT id FROM sources WHERE fingerprint=?", (key,))
                if not exists:
                    opts = cfg.options.model_copy(
                        update={"creator": cfg.options.creator or m["name"]}
                    )
                    jid = add_source(url, opts, monitor_id=m["id"])
                    count += 1
                    if title:
                        execute(
                            "UPDATE sources SET title=? WHERE id=(SELECT source_id FROM jobs WHERE id=?)",
                            (title, jid),
                        )
                execute("INSERT OR IGNORE INTO feed_seen VALUES(?,?)", (m["id"], key))
            detail = f"Checked {len(items)} entries · {count} queued"
        except Exception as e:
            detail = (
                str(e)[:200]
                if isinstance(e, ValueError)
                else "Feed could not be read. Check the public RSS or Atom URL and source permissions."
            )
        execute("UPDATE monitors SET last_check=?,detail=? WHERE id=?", (now(), detail, m["id"]))


def schedule_backlog():
    cfg = settings()
    if not cfg.autopilot or cfg.stopped:
        return
    with publish_lock:
        for account in rows("SELECT * FROM accounts WHERE platform='YouTube'"):
            rule = Schedule.model_validate_json(account["config"])
            if rule.paused or not rule.automatic:
                continue
            floor = min(cfg.score_min, cfg.publish_min) if rule.use_reserves else cfg.publish_min
            eligible = rows(
                """SELECT c.id,c.source_id,c.score,s.options FROM clips c
                JOIN sources s ON s.id=c.source_id JOIN jobs j ON j.id=c.job_id
                WHERE c.score>=? AND (c.score>=? OR j.status='ready')
                AND json_extract(c.qa,'$.passed')=1
                AND json_extract(s.permission,'$.confirmed') IS NOT NULL
                AND COALESCE(json_extract(s.permission,'$.revoked'),0)=0
                AND NOT EXISTS(SELECT 1 FROM posts p WHERE p.clip_id=c.id AND p.account_id=? AND p.platform='YouTube')
                ORDER BY c.score DESC,c.created,c.id""",
                (floor, cfg.publish_min, account["id"]),
            )
            last = one(
                "SELECT c.source_id FROM posts p JOIN clips c ON c.id=p.clip_id WHERE p.account_id=? ORDER BY p.due DESC LIMIT 1",
                (account["id"],),
            )
            def priority(clip):
                reserve = clip["score"] < cfg.publish_min
                repeat_creator = last and clip["source_id"] == last["source_id"]
                diversity_penalty = 3 if repeat_creator and not reserve else 0
                return reserve, -clip["score"] + diversity_penalty

            eligible.sort(key=priority)
            zone = ZoneInfo(rule.timezone)
            reserve_end = dt.datetime.now(zone).date() + dt.timedelta(days=2)
            for c in eligible:
                allowed = json.loads(c["options"]).get("targets") or []
                if allowed and account["id"] not in allowed:
                    continue
                due = next_slot(account)
                reserve = c["score"] < cfg.publish_min
                if reserve and dt.datetime.fromisoformat(due).astimezone(zone).date() > reserve_end:
                    break
                opt = {
                    "automatic": True,
                    "reserve": reserve,
                    "privacy": rule.privacy,
                    "made_for_kids": rule.made_for_kids,
                    "synthetic": rule.synthetic,
                }
                advance = None
                if rule.privacy == "public":
                    opt["publish_at"] = due
                    earliest = dt.datetime.fromisoformat(due) - dt.timedelta(days=2)
                    advance = max(dt.datetime.now(dt.timezone.utc), earliest).isoformat(
                        timespec="seconds"
                    )
                with engine.begin() as db:
                    db.exec_driver_sql(
                        "INSERT OR IGNORE INTO posts(id,clip_id,platform,account_id,state,due,options,detail,updated,next_attempt) VALUES(?,?,'YouTube',?,'scheduled',?,?,?,?,?)",
                        (
                            uid(),
                            c["id"],
                            account["id"],
                            due,
                            js(opt),
                            "Quality-checked reserve · score "+str(c["score"]) if reserve else "Authorized account schedule",
                            now(),
                            advance,
                        ),
                    )
                    db.exec_driver_sql(
                        "DELETE FROM posts WHERE clip_id=? AND platform='YouTube' AND account_id='' AND state='ready'",
                        (c["id"],),
                    )


def collect_originals():
    if settings().stopped or not settings().autopilot:
        return
    from fastapi import UploadFile
    from .app import attach_original

    inbox = DATA / "originals-inbox"
    inbox.mkdir(exist_ok=True)
    pending = rows(
        "SELECT s.id,s.fingerprint,s.permission FROM sources s JOIN jobs j ON j.source_id=s.id WHERE j.status='awaiting_original'"
    )
    for src in pending:
        key = src["fingerprint"].removeprefix("youtube:")
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", key) or json.loads(src["permission"]).get(
            "revoked"
        ):
            continue
        for extension in (".mp4", ".mov", ".mkv", ".webm"):
            path = inbox / (key + extension)
            if not path.is_file() or path.is_symlink() or path.resolve().parent != inbox.resolve():
                continue
            # Sync clients can also write to a .part name, then rename the completed file.
            if dt.datetime.now().timestamp() - path.stat().st_mtime < 90:
                continue
            try:
                with path.open("rb") as stream:
                    attach_original(src["id"], UploadFile(file=stream, filename=path.name))
            except (OSError, ValueError) as exc:
                message = str(exc)[:240]
                execute(
                    "UPDATE jobs SET error=? WHERE source_id=? AND status='awaiting_original'",
                    (message, src["id"]),
                )
            break


def collect_metrics():
    if settings().stopped:
        return
    today = dt.datetime.now(dt.timezone.utc).date()
    stale = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)).isoformat(timespec="seconds")
    execute("DELETE FROM metrics WHERE verified IS NULL OR verified<?", (stale,))
    execute("DELETE FROM retention WHERE checked<?", (stale,))
    for a in rows("SELECT * FROM accounts"):
        try:
            auth = {"Authorization": "Bearer " + token(a)}
            posts = rows(
                "SELECT * FROM posts WHERE account_id=? AND remote_id IS NOT NULL AND state IN ('published','uploaded')",
                (a["id"],),
            )
            for p in posts:
                samples = []
                if a["platform"] == "YouTube":
                    names = [
                        "views",
                        "likes",
                        "comments",
                        "shares",
                        "estimatedMinutesWatched",
                        "averageViewDuration",
                        "subscribersGained",
                    ]
                    begin = max(
                        dt.datetime.fromisoformat(a["created"]).date(),
                        today - dt.timedelta(days=365),
                    )
                    if begin > today:
                        continue
                    obj = checked(
                        request(
                            "GET",
                            "https://youtubeanalytics.googleapis.com/v2/reports",
                            headers=auth,
                            params={
                                "ids": "channel==MINE",
                                "startDate": str(begin),
                                "endDate": str(today),
                                "dimensions": "day",
                                "metrics": ",".join(names),
                                "filters": "video==" + p["remote_id"],
                            },
                        )
                    )
                    for r in obj.get("rows", []):
                        samples.append((r[0], dict(zip(names, r[1:])), "YouTube Analytics"))
                    try:
                        curve = checked(
                            request(
                                "GET",
                                "https://youtubeanalytics.googleapis.com/v2/reports",
                                headers=auth,
                                params={
                                    "ids": "channel==MINE",
                                    "startDate": str(begin),
                                    "endDate": str(today),
                                    "dimensions": "elapsedVideoTimeRatio",
                                    "metrics": "audienceWatchRatio",
                                    "filters": "video==" + p["remote_id"],
                                },
                            )
                        )
                        points = [
                            {"position": r[0], "watch_ratio": r[1]} for r in curve.get("rows", [])
                        ]
                        if points:
                            execute(
                                "INSERT OR REPLACE INTO retention VALUES(?,?,?)",
                                (p["id"], now(), js(points)),
                            )
                    except (Later, NeedsAction):
                        pass
                elif "video.list" in a["scopes"]:
                    names = ["id", "view_count", "like_count", "comment_count", "share_count"]
                    obj = checked(
                        request(
                            "POST",
                            TT + "/v2/video/query/",
                            headers=auth,
                            params={"fields": ",".join(names)},
                            json={"filters": {"video_ids": [p["remote_id"]]}},
                        )
                    )
                    for v in obj["data"].get("videos", []):
                        samples.append(
                            (
                                str(today),
                                {
                                    "views": v["view_count"],
                                    "likes": v["like_count"],
                                    "comments": v["comment_count"],
                                    "shares": v["share_count"],
                                },
                                "TikTok cumulative",
                            )
                        )
                for day, body, origin in samples:
                    execute(
                        "INSERT OR REPLACE INTO metrics(post_id,day,body,origin,verified) VALUES(?,?,?,?,?)",
                        (p["id"], day, js(body), origin, now()),
                    )
        except (Later, NeedsAction, ValueError, KeyError) as e:
            record(
                "Analytics paused",
                a["name"]
                + " · "
                + (
                    str(e) if isinstance(e, (Later, NeedsAction)) else "Check analytics permission."
                ),
            )


def cleanup():
    cfg = settings()
    if cfg.stopped or not cfg.retention_days:
        return
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=cfg.retention_days)).isoformat()
    for s in rows(
        "SELECT id,path FROM sources WHERE created<? AND path IS NOT NULL AND NOT EXISTS(SELECT 1 FROM jobs WHERE source_id=sources.id AND status!='ready')",
        (cutoff,),
    ):
        quietly_unlink(local(s["path"]))
        execute("UPDATE sources SET path=NULL WHERE id=?", (s["id"],))


def make_scheduler():
    execute(
        "CREATE TABLE IF NOT EXISTS feed_seen(monitor TEXT REFERENCES monitors(id) ON DELETE CASCADE,fingerprint TEXT,PRIMARY KEY(monitor,fingerprint))"
    )
    scheduler = BackgroundScheduler(
        timezone="UTC",
        job_defaults={"max_instances": 1, "coalesce": True, "misfire_grace_time": 300},
    )
    for func, sec in (
        (publish_one, 5),
        (schedule_backlog, 30),
        (check_monitors, 60),
        (collect_originals, 60),
        (collect_metrics, 21600),
        (cleanup, 86400),
    ):
        scheduler.add_job(func, "interval", seconds=sec, id=func.__name__)
    return scheduler
