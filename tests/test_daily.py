import datetime as dt
import json
from zoneinfo import ZoneInfo

from backend import automation, content_filter, publishing, video
from backend.core import Settings, change_settings, execute, js, now, one, rows, uid
from backend.ingest import SourceOptions


def test_five_daily_releases_and_advance_uploads():
    aid, sid, jid = uid(), uid(), uid()
    stamp = now()
    cfg = publishing.Schedule(automatic=True, privacy="public")
    execute(
        "INSERT INTO accounts VALUES(?,?,?,?,?,?,?)",
        (aid, "YouTube", aid, "Test channel", "", cfg.model_dump_json(), stamp),
    )
    execute(
        "INSERT INTO sources(id,fingerprint,title,kind,permission,options,created) VALUES(?,?,?,?,?,?,?)",
        (sid, sid, "Original", "Local file", js({"confirmed": stamp}), "{}", stamp),
    )
    execute(
        "INSERT INTO jobs(id,source_id,due,created,updated) VALUES(?,?,?,?,?)",
        (jid, sid, stamp, stamp, stamp),
    )
    change_settings({"autopilot": True})
    try:
        for i in range(12):
            execute(
                "INSERT INTO clips(id,job_id,source_id,ordinal,title,start,end,score,meta,qa,path,hash,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    uid(),
                    jid,
                    sid,
                    i,
                    "Source highlight",
                    i * 20,
                    i * 20 + 19,
                    95,
                    "{}",
                    js({"passed": True}),
                    "clips/test.mp4",
                    uid(),
                    stamp,
                ),
            )
        automation.schedule_backlog()
        automation.schedule_backlog()
        posts = rows("SELECT * FROM posts WHERE account_id=?", (aid,))
        assert len(posts) == 12 and len({p["clip_id"] for p in posts}) == 12
        days = {}
        for p in posts:
            due = dt.datetime.fromisoformat(p["due"])
            local = due.astimezone(ZoneInfo(cfg.timezone))
            days.setdefault(local.date(), set()).add(local.strftime("%H:%M"))
            assert json.loads(p["options"])["publish_at"] == p["due"]
            assert dt.datetime.fromisoformat(p["next_attempt"]) < due
        assert all(len(v) <= 5 for v in days.values()) and max(map(len, days.values())) == 5
        execute("DELETE FROM posts WHERE account_id=?", (aid,))
        execute("UPDATE jobs SET status='ready' WHERE id=?",(jid,))
        execute("UPDATE clips SET score=CASE ordinal WHEN 0 THEN 79.7 WHEN 1 THEN 77.0 WHEN 2 THEN 70.0 WHEN 3 THEN 85 ELSE 69 END WHERE job_id=?",(jid,))
        automation.schedule_backlog()
        assert len(rows("SELECT id FROM posts WHERE account_id=?",(aid,)))==1
        cfg.use_reserves=True
        execute("UPDATE accounts SET config=? WHERE id=?",(cfg.model_dump_json(),aid))
        automation.schedule_backlog()
        actual=rows("SELECT c.score,p.options FROM posts p JOIN clips c ON c.id=p.clip_id WHERE p.account_id=? ORDER BY julianday(p.due)",(aid,))
        assert [c["score"] for c in actual]==[85,79.7,77,70]
        assert [json.loads(c["options"])["reserve"] for c in actual]==[False,True,True,True]
    finally:
        change_settings({"autopilot": False})
        execute("DELETE FROM posts WHERE account_id=?", (aid,))
        execute("DELETE FROM clips WHERE source_id=?", (sid,))
        execute("DELETE FROM jobs WHERE id=?", (jid,))
        execute("DELETE FROM sources WHERE id=?", (sid,))
        execute("DELETE FROM accounts WHERE id=?", (aid,))


def test_monitored_channel_waits_for_original(monkeypatch):
    stamp = now()
    mid = uid()
    opts = SourceOptions(authorized=True, creator="Test", permission="Creator authorized clipping")
    rule = automation.MonitorConfig(options=opts, start_existing=True, initial_limit=1)
    execute(
        "CREATE TABLE IF NOT EXISTS feed_seen(monitor TEXT,fingerprint TEXT,PRIMARY KEY(monitor,fingerprint))"
    )
    execute(
        "INSERT INTO monitors(id,name,url,config,detail) VALUES(?,?,?,?,?)",
        (mid, "Test", "https://example.org/feed", rule.model_dump_json(), ""),
    )
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("8.8.8.8", 443))])
    monkeypatch.setattr(
        automation,
        "read_feed",
        lambda url: [
            ("https://www.youtube.com/watch?v=12345678901", "New video"),
            ("https://youtu.be/23456789012", "Old video"),
        ],
    )
    change_settings({"autopilot": True})
    try:
        automation.check_monitors()
        result = one(
            "SELECT j.status,s.id,s.title FROM jobs j JOIN sources s ON s.id=j.source_id WHERE s.monitor_id=?",
            (mid,),
        )
        assert result["status"] == "awaiting_original" and result["title"] == "New video"
        execute("UPDATE monitors SET last_check=NULL WHERE id=?", (mid,))
        automation.check_monitors()
        assert len(rows("SELECT id FROM sources WHERE monitor_id=?", (mid,))) == 1
    finally:
        change_settings({"autopilot": False})
        execute(
            "DELETE FROM jobs WHERE source_id IN (SELECT id FROM sources WHERE monitor_id=?)",
            (mid,),
        )
        execute("DELETE FROM sources WHERE monitor_id=?", (mid,))
        execute("DELETE FROM feed_seen WHERE monitor=?", (mid,))
        execute("DELETE FROM monitors WHERE id=?", (mid,))


def test_audience_word_and_cut_timing():
    c = {
        "start": 10,
        "end": 30,
        "words": [{"start": 12, "end": 12.5, "word": "shit!"}],
        "omit": [[4, 6]],
    }
    assert content_filter.clean("Oh shit!") == "Oh ••••!"
    assert content_filter.clean("A classic game") == "A classic game"
    assert content_filter.expression(content_filter.speech_ranges(c)) == "between(t,1.910,2.590)"
    assert video.effective_length(c, Settings(trim=False, audience_edit=True)) == 18
