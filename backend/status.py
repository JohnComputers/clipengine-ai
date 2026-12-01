import datetime as dt
import json
import shutil
import subprocess
import threading
import time
from zoneinfo import ZoneInfo

import psutil
from .core import CATEGORIES, DATA, LAYOUTS, STAGES, now, one, rows, settings

_telemetry = {}
_stats_lock = threading.Lock()


def hardware():
    with _stats_lock:
        if time.monotonic() - _telemetry.get("_at", -999) < 8:
            return _telemetry["data"]
        gpu = None
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode == 0:
                name, pct, used, total = [
                    v.strip() for v in res.stdout.strip().splitlines()[0].split(",")
                ]
                gpu = {"name": name, "percent": float(pct), "used": int(used), "total": int(total)}
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            pass
        disk = shutil.disk_usage(DATA)
        ram = psutil.virtual_memory()
        data = {
            "gpu": gpu,
            "cpu": psutil.cpu_percent(interval=0.12),
            "ram_used": ram.used,
            "ram_total": ram.total,
            "disk_free": disk.free,
            "disk_total": disk.total,
        }
        _telemetry.update(_at=time.monotonic(), data=data)
        return data


def snapshot():
    sources = rows(
        "SELECT id,title,creator,kind,url,info,permission,options,created,path IS NOT NULL AS retained FROM sources ORDER BY created DESC"
    )
    for s in sources:
        for k in ("info", "permission", "options"):
            s[k] = json.loads(s[k] or "{}")
    jobs = rows(
        "SELECT j.*,s.title,s.creator,s.kind FROM jobs j JOIN sources s ON s.id=j.source_id ORDER BY j.created DESC,j.id"
    )
    clips = rows(
        "SELECT c.id,c.job_id,c.source_id,c.ordinal,c.title,c.start,c.end,c.score,c.category,c.layout,c.caption,c.meta,c.qa,c.created,s.title AS source_title,s.creator,s.url FROM clips c JOIN sources s ON s.id=c.source_id ORDER BY c.created DESC,c.ordinal"
    )
    for c in clips:
        c["meta"] = json.loads(c["meta"])
        c["qa"] = json.loads(c["qa"])
        c["media"] = "/api/clips/" + c["id"] + "/video"
        c["thumbnail"] = "/api/clips/" + c["id"] + "/thumbnail"
    posts = rows(
        "SELECT p.id,p.clip_id,p.platform,p.account_id,p.state,p.due,p.detail,p.updated,p.remote_id,p.options,c.title,a.name AS account FROM posts p JOIN clips c ON c.id=p.clip_id LEFT JOIN accounts a ON a.id=p.account_id ORDER BY p.due,p.updated DESC"
    )
    for p in posts:
        p["options"] = json.loads(p["options"])
    accounts = rows("SELECT * FROM accounts ORDER BY name")
    for a in accounts:
        a["config"] = json.loads(a["config"])
        day = str(dt.datetime.now(ZoneInfo("America/Los_Angeles")).date())
        usage = one(
            "SELECT SUM(calls) AS calls FROM api_usage WHERE account_id=? AND day=?", (a["id"], day)
        )
        a["upload_calls_today"] = (usage or {}).get("calls") or 0
    monitors = rows("SELECT * FROM monitors ORDER BY name")
    for m in monitors:
        m["config"] = json.loads(m["config"])
    metrics = rows(
        """SELECT m.*,c.id AS clip_id,c.title,c.score,c.category,c.caption,c.end-c.start AS length,s.creator,p.platform,p.due AS published_at FROM metrics m JOIN posts p ON p.id=m.post_id JOIN clips c ON c.id=p.clip_id JOIN sources s ON s.id=c.source_id ORDER BY m.day"""
    )
    for m in metrics:
        m["body"] = json.loads(m["body"])
    reference = ZoneInfo("America/New_York")
    today = dt.datetime.now(reference).date()
    # TikTok's reports are cumulative snapshots. Count each post's newest totals once.
    cumulative = {
        m["post_id"]: m["body"].get("views", 0)
        for m in metrics
        if m["origin"] == "TikTok cumulative"
    }
    total_views = sum(
        m["body"].get("views", 0) for m in metrics if m["origin"] != "TikTok cumulative"
    ) + sum(cumulative.values())
    stats = {
        "today": sum(
            dt.datetime.fromisoformat(c["created"]).astimezone(reference).date() == today
            for c in clips
        ),
        "total": len(clips),
        "awaiting": len(
            {
                p["clip_id"]
                for p in posts
                if p["state"]
                in ("ready", "scheduled", "needs_action", "uploading", "verifying", "draft")
            }
        ),
        "published": len({p["clip_id"] for p in posts if p["state"] == "published"}),
        "failed": sum(j["status"] == "failed" for j in jobs),
        "views": total_views if metrics else None,
        "score": round(sum(c["score"] for c in clips) / len(clips), 1) if clips else None,
    }
    return {
        "settings": settings().model_dump(),
        "stats": stats,
        "hardware": hardware(),
        "jobs": jobs,
        "clips": clips,
        "posts": posts,
        "accounts": accounts,
        "monitors": monitors,
        "sources": sources,
        "metrics": metrics,
        "events": rows("SELECT * FROM events ORDER BY seq DESC LIMIT 60"),
        "stages": STAGES,
        "categories": CATEGORIES,
        "layouts": LAYOUTS,
        "server_time": now(),
    }
