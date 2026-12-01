import datetime as dt
import json
import os
import shutil
import socket
import subprocess
from pathlib import Path

import httpx
import numpy as np
import pytest
from pydantic import ValidationError

from backend import analysis, publishing as pub, vault, video
from backend.automation import MonitorConfig, feed_items
from backend.core import (
    DATA,
    ROOT,
    Settings,
    binary,
    change_settings,
    execute,
    js,
    now,
    one,
    settings,
    uid,
)
from backend.ingest import SourceOptions, add_source, canonical, probe, validate_url
from backend.stages import duplicate
from backend.worker import Worker


@pytest.mark.parametrize(
    "bad",
    [
        "file:///C:/secret.mp4",
        "http://localhost/video",
        "https://example.com:81/a",
        "https://user:password@example.com/a",
        "http://127.0.0.1/video",
        "http://169.254.169.254/meta",
        "http://[::1]/file",
        "https://evil.test/\\path",
    ],
)
def test_rejects_untrusted_urls(bad):
    with pytest.raises(ValueError):
        validate_url(bad)


def test_public_url_and_dedup(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *args, **kwargs: [(2, 1, 6, "", ("8.8.8.8", 443))]
    )
    assert validate_url("https://example.org/movie.mp4#chapter") == "https://example.org/movie.mp4"
    assert canonical("https://youtu.be/abcdefghijk?t=2") == canonical(
        "https://www.youtube.com/watch?v=abcdefghijk"
    )


def test_direct_media_rejects_platform_viewing_page():
    with pytest.raises(ValidationError, match="viewing page"):
        SourceOptions(authorized=True, media_url="https://www.youtube.com/watch?v=abcdefghijk")


def test_attach_authorized_original_recovers_failed_acquisition(monkeypatch, tmp_path):
    from threading import Event
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from backend.app import app
    from backend.ingest import acquire

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("8.8.8.8", 443))])
    wake = Event()
    monkeypatch.setattr(app.state, "worker", SimpleNamespace(kick=wake), raising=False)
    options = SourceOptions(
        authorized=True,
        permission="Original with creator permission",
        creator="Test Creator",
        platform_download=True,
    )
    url = "https://www.youtube.com/watch?v=abcdefghijk"
    jid = add_source(url, options)
    sid = one("SELECT source_id FROM jobs WHERE id=?", (jid,))["source_id"]
    execute(
        "UPDATE jobs SET status='failed',stage=1,error='Download unavailable' WHERE id=?", (jid,)
    )
    original = ROOT / "examples/Light in Transit.mp4"
    api_path = f"/api/sources/{sid}/original"
    headers = {"X-ClipEngine": "studio"}
    client = TestClient(app)
    try:
        response = client.post(
            api_path, headers=headers, files={"file": ("invalid.txt", b"invalid", "text/plain")}
        )
        assert response.status_code == 400
        assert one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "failed"
        with original.open("rb") as media:
            response = client.post(
                api_path, headers=headers, files={"file": ("original.mp4", media, "video/mp4")}
            )
        assert response.status_code == 200, response.text
        assert response.json() == {"id": jid} and wake.is_set()
        job = one("SELECT * FROM jobs WHERE id=?", (jid,))
        src = one("SELECT * FROM sources WHERE id=?", (sid,))
        assert job["status"] == "pending" and job["stage"] == 1 and job["error"] is None
        assert src["url"] == url and src["creator"] == "Test Creator"
        assert json.loads(src["permission"])["basis"] == options.permission
        assert json.loads(src["options"])["media_url"] == ""
        info = acquire(src, tmp_path)
        assert info["original_hash"] == json.loads(src["info"])["original_hash"]
        assert info["audio"] and info["duration"] > 100
        copy = tmp_path / "duplicate.mp4"
        shutil.copyfile(original, copy)
        with pytest.raises(ValueError, match="already"):
            add_source("", options, copy, "duplicate.mp4")
    finally:
        client.close()
        retained = one("SELECT path FROM sources WHERE id=?", (sid,))["path"]
        if retained:
            (DATA / retained).unlink(missing_ok=True)
        execute("DELETE FROM jobs WHERE id=?", (jid,))
        execute("DELETE FROM sources WHERE id=?", (sid,))


def test_rights_and_bounds():
    with pytest.raises(ValidationError):
        SourceOptions(authorized=False)
    with pytest.raises(ValidationError):
        Settings(min_seconds=90, max_seconds=60)
    with pytest.raises(ValidationError):
        MonitorConfig(options=SourceOptions(authorized=True), min_duration=300, max_duration=60)


def test_feed_enclosures_only():
    xml = b"<rss><channel><item><title>Original</title><enclosure type='video/mp4' url='original.mp4'/></item></channel></rss>"
    assert feed_items("https://media.example/feed.xml", xml) == [
        ("https://media.example/original.mp4", "Original")
    ]


def test_upload_file_probe_and_duplicate(tmp_path):
    source = ROOT / "examples" / "Light in Transit.mp4"
    info = probe(source)
    assert info["audio"] and info["width"] > info["height"] and 100 < info["duration"] < 106
    opts = SourceOptions(authorized=True, creator="Unit test")
    first = tmp_path / "first.mp4"
    shutil.copyfile(source, first)
    jid = add_source("", opts, first, "Original.mp4")
    assert one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "pending"
    second = tmp_path / "second.mp4"
    shutil.copyfile(source, second)
    with pytest.raises(ValueError, match="already"):
        add_source("", opts, second, "Original.mp4")
    # Release this unit-test row so the integration test imports the same fixture through HTTP.
    s = one("SELECT source_id FROM jobs WHERE id=?", (jid,))
    execute("DELETE FROM jobs WHERE id=?", (jid,))
    execute("DELETE FROM sources WHERE id=?", (s["source_id"],))


def test_rejects_invalid_media(tmp_path):
    p = tmp_path / "bad.mp4"
    p.write_bytes(b"not media")
    with pytest.raises(ValueError, match="readable"):
        probe(p)


def sample_candidate():
    phrases = [
        "Have you noticed the sky?",
        "Sunlight travels through space.",
        "Its journey takes time.",
        "Every star shows the past.",
        "Light carries its history.",
        "What we see has changed.",
    ]
    words = []
    for i, s in enumerate(phrases):
        for j, t in enumerate(s.split()):
            words.append({"word": t, "start": i * 4 + j * 0.48, "end": i * 4 + j * 0.48 + 0.43})
    return {
        "start": 0.0,
        "end": 24.0,
        "words": words,
        "text": " ".join(phrases),
        "meta": {"title": "Light takes time", "category": "Educational"},
    }


def test_candidates_and_score():
    c = sample_candidate()
    transcript = {"duration": 24.0, "segments": [{"words": c["words"]}]}
    cfg = Settings(min_seconds=10)
    rows = analysis.candidate_windows(transcript, {"visual": [], "energy": [0.1, 0.22] * 25}, cfg)
    assert len(rows) > 2 and all(
        0 <= r["score"] <= 100 and 10 <= r["end"] - r["start"] <= 24 for r in rows
    )
    assert all(r["words"][-1]["word"].endswith((".", "?")) for r in rows)
    assert abs(sum(analysis.WEIGHTS) - 1) < 1e-8
    assert analysis.overlap(rows[0], rows[0]) == 1


def test_structured_output_quotes_and_timestamps():
    c = sample_candidate()
    v = {
        "start": 0,
        "end": 24,
        "category": "Educational",
        "hook_quote": "Sunlight travels through space.",
        "title": "Light travels",
        "alternate_titles": [],
        "description": "Sunlight travels through space.",
        "narrative": "A journey through space.",
        "appeal": "Astronomy",
        "editing_style": "Blurred backdrop",
        "concerns": [],
        "confidence": 0.8,
        "context_complete": True,
        "hashtags": ["#Space"],
        "keywords": ["sky"],
    }
    assert analysis.validate_verdict(v, c).start == 0
    for change in (
        {"end": 26},
        {"hook_quote": "Nobody spoke these words."},
        {"confidence": 3},
        {"description": "A trip of 9000 years."},
    ):
        with pytest.raises(ValueError):
            analysis.validate_verdict({**v, **change}, c)


def test_tracking_layouts_and_smoothing():
    c = sample_candidate()
    a = [0.22, 0.4, 0.18, 0.22, 0.42]
    b = [0.74, 0.42, 0.18, 0.22, 0.1]
    signals = {"visual": [{"t": i, "faces": [a, b], "motion": 0.1, "cut": False} for i in range(8)]}
    shape = {"width": 1280, "height": 720}
    frame = video.framing(c, signals, shape, "Automatic")
    assert frame["layout"] == "Two speakers" and frame["left"][0] < frame["right"][0]
    frame = video.framing(c, {"visual": []}, shape, "Speaker portrait")
    assert frame["layout"] == "Blurred backdrop"
    assert "clip" in video.track_expr([[0, 0.21, 0.4], [3, 0.48, 0.4], [7, 0.44, 0.4]])
    assert "vstack" in video.filters(
        {**frame, "layout": "Two speakers"}, shape, Settings(), "cap.ass"
    )


def test_subtitles_and_pause_timing(tmp_path):
    c = sample_candidate()
    c["words"] = [
        {"word": "hello", "start": 1.0, "end": 1.5},
        {"word": "second?", "start": 6.0, "end": 7.0},
    ]
    p = tmp_path / "a.ass"
    cfg = Settings(min_seconds=10, caption="Impact")
    video.captions(c, p, cfg, "Creator")
    body = p.read_text(encoding="utf-8-sig")
    assert "0:00:01.00,0:00:01.50" in body and "0:00:01.90,0:00:02.90" in body
    assert "\\1c" in body and "320,1" in body
    assert video.effective_length(c, cfg) == pytest.approx(19.9)
    assert "｛" in video.escape_ass("{\\pos(0,0)}")


def test_schedule_daily_limit_spacing_and_timezone():
    a = {
        "id": "A",
        "config": pub.Schedule(
            timezone="America/New_York", daily_limit=1, slots=["12:00", "16:00", "20:00"]
        ).model_dump_json(),
    }
    start = dt.datetime(2026, 11, 23, 14, tzinfo=dt.timezone.utc)
    assert pub.next_slot(a, start, []) == "2026-11-23T17:00:00+00:00"
    assert (
        pub.next_slot(a, start, [dt.datetime(2026, 11, 23, 17, tzinfo=dt.timezone.utc)])
        == "2026-11-24T17:00:00+00:00"
    )
    with pytest.raises(ValidationError):
        pub.Schedule(slots=["37:00"])


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI")
def test_encrypted_tokens_and_oauth_state():
    key = "test:" + uid()
    vault.save(key, {"refresh_token": "unit-test-secret"})
    assert b"unit-test-secret" not in vault.path_for(key).read_bytes()
    assert vault.get(key)["refresh_token"] == "unit-test-secret"
    vault.clear(key)
    assert vault.get(key) is None
    pub.set_credentials(
        "YouTube", {"installed": {"client_id": "unit-client", "client_secret": "unit-secret"}}
    )
    url = pub.auth_url("YouTube")
    assert "code_challenge_method=S256" in url and "unit-secret" not in url
    with pytest.raises(ValueError):
        pub.authorize("YouTube", "any", "x" * 30)


def test_ambiguous_youtube_retry_resumes_same_session(monkeypatch, tmp_path):
    f = DATA / "clips" / "transport-test.mp4"
    f.write_bytes(b"x" * 100)
    seen = []

    def fake(method, url, **kw):
        seen.append((method, url, kw["headers"].get("Content-Range")))
        return (
            httpx.Response(308, headers={"Range": "bytes=0-39"})
            if len(seen) == 1
            else httpx.Response(201, json={"id": "video-from-service"})
        )

    monkeypatch.setattr(pub, "request", fake)
    monkeypatch.setattr(pub, "token", lambda a: "unit")
    monkeypatch.setattr(
        vault, "get", lambda k: {"url": "https://www.googleapis.com/upload/test-session"}
    )
    changes = []
    monkeypatch.setattr(pub, "change_post", lambda *args, **kw: changes.append((args, kw)))
    p = {"id": "P", "remote_id": None, "options": "{}"}
    pub.yt_step(p, {"path": "clips/" + f.name, "meta": "{}"}, {"id": "A"})
    assert seen == [
        ("PUT", "https://www.googleapis.com/upload/test-session", "bytes */100"),
        ("PUT", "https://www.googleapis.com/upload/test-session", "bytes 40-99/100"),
    ]
    assert changes[-1][0][1] == "verifying" and changes[-1][1]["remote_id"] == "video-from-service"


def test_tiktok_chunk_remainder_and_rate_limit():
    assert pub.tiktok_chunks(3_000_000) == (3_000_000, 1)
    assert pub.tiktok_chunks(39 * pub.MIB) == (16 * pub.MIB, 2)
    with pytest.raises(pub.Later):
        pub.checked(
            httpx.Response(
                403, json={"error": {"code": 403, "errors": [{"reason": "quotaExceeded"}]}}
            )
        )


def test_restart_resumes_committed_stage():
    sid, jid = uid(), uid()
    stamp = now()
    change_settings({"stopped": True})
    execute(
        "INSERT INTO sources(id,fingerprint,title,kind,permission,options,created) VALUES(?,?,?,?,?,?,?)",
        (sid, sid, "Restart fixture", "Local file", "{}", "{}", stamp),
    )
    execute(
        "INSERT INTO jobs(id,source_id,stage,status,progress,due,created,updated) VALUES(?,?,5,'running',50,?,?,?)",
        (jid, sid, stamp, stamp, stamp),
    )
    w = Worker()
    w.start()
    try:
        r = one("SELECT * FROM jobs WHERE id=?", (jid,))
        assert r["stage"] == 5 and r["status"] == "pending" and r["progress"] == 50
    finally:
        w.stop()
        execute("DELETE FROM jobs WHERE id=?", (jid,))
        execute("DELETE FROM sources WHERE id=?", (sid,))
        change_settings({"stopped": False})


@pytest.mark.pipeline
def test_real_pipeline_via_local_http():
    import time
    from fastapi.testclient import TestClient
    from backend.app import app

    registry = (
        Path(os.getenv("OLLAMA_MODELS", str(Path.home() / ".ollama/models")))
        / "manifests/registry.ollama.ai/library"
    )
    names = {p.parent.name + ":" + p.name for p in registry.glob("*/*") if p.is_file()}
    if not names:
        with httpx.Client(trust_env=False, timeout=120) as local_client:
            names = {
                m["name"]
                for m in local_client.get("http://127.0.0.1:11434/api/tags").json()["models"]
            }
    model = next(
        (m for m in ("qwen2.5:3b", "llama3.2:latest", "qwen3:4b-instruct") if m in names), None
    )
    assert model, "Install a local language model before running integration tests."
    change_settings({"llm": model, "free_gb": 0.15})
    with TestClient(app) as client:
        opts = SourceOptions(
            authorized=True,
            creator="ClipEngine Studio",
            permission="Original test source",
            category="Educational",
            max_clips=3,
        )
        with (ROOT / "examples/Light in Transit.mp4").open("rb") as f:
            r = client.post(
                "/api/sources/file",
                headers={"X-ClipEngine": "studio"},
                files={"file": ("Light in Transit.mp4", f, "video/mp4")},
                data={"options": opts.model_dump_json()},
            )
        assert r.status_code == 200, r.text
        jid = r.json()["added"][0]
        deadline = time.time() + 3600
        while time.time() < deadline:
            job = one("SELECT * FROM jobs WHERE id=?", (jid,))
            if job["status"] in ("ready", "failed"):
                break
            time.sleep(2)
        assert job["status"] == "ready", job.get("error")
        state = client.get("/api/state").json()
        clips = [c for c in state["clips"] if c["job_id"] == jid]
        assert len(clips) >= 2 and len({c["title"] for c in clips}) == len(clips)
        assert all(c["qa"]["passed"] and c["qa"]["file_bytes"] > 10000 for c in clips)
        assert all(0 <= c["start"] < c["end"] <= 104 for c in clips)
        transcript = client.get("/api/jobs/" + jid + "/transcript").json()
        words = [w for s in transcript["segments"] for w in s["words"]]
        text = " ".join(w["word"] for w in words).lower()
        assert len(words) > 150 and "light" in text and "moon" in text
        assert all(w["end"] >= w["start"] for w in words)
        assert any(c["meta"]["evaluation"].startswith("Ollama") for c in clips)
        assert len(state["posts"]) >= len(clips) * 2 and all(
            p["state"] == "ready" for p in state["posts"]
        )
        for c in clips:
            assert client.get(c["media"], headers={"Range": "bytes=0-1023"}).status_code == 206
        assert (
            client.get("/api/clips/" + clips[0]["id"] + "/export").headers["content-type"]
            == "application/zip"
        )
        assert not client.post("/api/backup").is_success
