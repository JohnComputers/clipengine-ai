from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import urllib.parse
from fractions import Fraction
from pathlib import Path

import httpx
from pydantic import BaseModel, Field, model_validator

from .core import (
    CATEGORIES,
    LAYOUTS,
    DATA,
    binary,
    digest,
    engine,
    js,
    local,
    now,
    one,
    record,
    rel,
    settings,
    uid,
    quietly_unlink,
    has_space,
)


class SourceOptions(BaseModel):
    authorized: bool = False
    permission: str = Field("", max_length=500)
    creator: str = Field("", max_length=160)
    category: str = "Automatic"
    layout: str = "Automatic"
    max_clips: int = Field(4, ge=1, le=30)
    platform_download: bool = False
    media_url: str = Field("", max_length=4096)
    targets: list[str] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def check(self):
        if not self.authorized:
            raise ValueError("Confirm that you are authorized to process and publish this source.")
        if self.category not in CATEGORIES or self.layout not in LAYOUTS:
            raise ValueError("Choose a supported category and layout.")
        if self.media_url:
            validate_url(self.media_url, resolve=False)
            if platform(self.media_url) in ("YouTube", "Twitch"):
                raise ValueError(
                    "The direct media field contains a viewing page. Upload the creator's original file or enter a URL that downloads the video itself."
                )
            self.media_url = validate_url(self.media_url)
        return self


def validate_url(url, resolve=True):
    url = url.strip()
    if len(url) > 4096 or re.search(r"[\x00-\x20\\]", url):
        raise ValueError("Enter a valid HTTPS source URL.")
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except ValueError:
        raise ValueError("Malformed source URL.") from None
    if (
        p.scheme not in ("https", "http")
        or not p.hostname
        or p.username
        or p.password
        or port not in (None, 80, 443)
    ):
        raise ValueError("Use a public HTTP or HTTPS URL without credentials or a custom port.")
    host = p.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local network addresses cannot be imported. Use Local file.")
    if resolve:
        try:
            ips = {r[4][0] for r in socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)}
        except OSError:
            raise ValueError("The source host could not be resolved.") from None
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ValueError("Only public internet media sources are supported.")
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, p.query, ""))


def platform(url):
    host = urllib.parse.urlsplit(url).hostname.lower()
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
        return "YouTube"
    if host in ("twitch.tv", "www.twitch.tv", "clips.twitch.tv"):
        return "Twitch"
    return "Direct URL"


def canonical(url):
    p = urllib.parse.urlsplit(url)
    if platform(url) == "YouTube":
        ident = urllib.parse.parse_qs(p.query).get("v", [""])[0] or (
            p.path.split("/")[-1]
            if p.hostname == "youtu.be" or p.path.startswith(("/live/", "/shorts/", "/embed/"))
            else ""
        )
        if re.fullmatch(r"[\w-]{11}", ident):
            return "youtube:" + ident
    return urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), p.path, p.query, ""))


def fetch_public(url, dest=None, limit=2_000_000):
    # Pin every HTTP hop to its vetted public address. Send the original Host and TLS SNI.
    with httpx.Client(
        timeout=httpx.Timeout(45, connect=12),
        verify=ssl.create_default_context(),
        trust_env=False,
        follow_redirects=False,
    ) as client:
        for _ in range(6):
            url = validate_url(url)
            p = httpx.URL(url)
            ip = socket.getaddrinfo(
                p.host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM
            )[0][4][0]
            if not ipaddress.ip_address(ip).is_global:
                raise ValueError("The source resolved to a private address.")
            with client.stream(
                "GET",
                p.copy_with(host=ip),
                headers={
                    "Host": p.netloc.decode(),
                    "User-Agent": "ClipEngine/1.0",
                    "Accept-Encoding": "identity",
                },
                extensions={"sni_hostname": p.host},
            ) as response:
                if response.is_redirect:
                    url = urllib.parse.urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                total = 0
                body = bytearray()
                file = dest.open("wb") if dest else None
                try:
                    for chunk in response.iter_bytes(256 * 1024):
                        total += len(chunk)
                        if total > limit or (
                            dest and total // (256 * 1024) % 64 == 0 and not has_space()
                        ):
                            raise ValueError(
                                "Download exceeded the storage reserve or allowed size."
                            )
                        if file:
                            file.write(chunk)
                        else:
                            body.extend(chunk)
                finally:
                    if file:
                        file.close()
                return bytes(body)
    raise ValueError("The source redirects too many times.")


def probe(path):
    cmd = [
        binary("ffprobe"),
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        "mov,matroska,webm",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=90)
    if result.returncode:
        raise ValueError("This file is not a readable MP4, MKV, MOV or WebM video.")
    info = json.loads(result.stdout)
    video = next(
        (
            s
            for s in info["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if not video:
        raise ValueError("The source does not contain a video stream.")
    duration = float(info["format"].get("duration") or video.get("duration") or 0)
    if duration <= 0:
        raise ValueError("The source has no measurable duration.")
    rate = video.get("avg_frame_rate", "0/1").split("/")
    coded_w, coded_h = video["width"], video["height"]
    angle = next(
        (x["rotation"] for x in video.get("side_data_list", []) if "rotation" in x),
        video.get("tags", {}).get("rotate", 0),
    )
    rotation = (round(float(angle) / 90) * 90) % 360
    try:
        sar = Fraction(video.get("sample_aspect_ratio", "1:1").replace(":", "/"))
    except (ValueError, ZeroDivisionError):
        sar = Fraction(1)
    if not 0.1 <= sar <= 10:
        sar = Fraction(1)
    w = max(2, 2 * round(coded_w * float(sar) / 2))
    h = coded_h
    if rotation in (90, 270):
        w, h = h, w
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    return {
        "width": w,
        "height": h,
        "coded_width": coded_w,
        "coded_height": coded_h,
        "rotation": rotation,
        "sample_aspect_ratio": str(sar),
        "duration": duration,
        "fps": round(float(rate[0]) / max(1, float(rate[-1])), 3),
        "audio": bool(audio),
        "audio_codec": audio["codec_name"] if audio else None,
        "pixel_format": video.get("pix_fmt"),
        "codec": video["codec_name"],
        "tags": {
            k: str(v)[:400]
            for k, v in info["format"].get("tags", {}).items()
            if k.lower() in ("title", "artist", "author", "comment", "creation_time")
        },
    }


def add_source(url, opts: SourceOptions, path=None, filename="", monitor_id=None):
    awaiting_original = False
    if not has_space():
        raise ValueError("Storage reserve reached. Free space or adjust Storage settings.")
    if path:
        if Path(filename).suffix.lower() not in {".mp4", ".mkv", ".mov", ".webm"}:
            raise ValueError("Select an MP4, MOV, MKV or WebM file.")
        info = probe(path)
        fingerprint = "file:" + digest(path)
        kind = "Local file"
        title = info["tags"].get("title") or Path(filename).stem
    else:
        url = validate_url(url)
        kind = platform(url)
        awaiting_original = (
            kind in ("YouTube", "Twitch") and not opts.media_url and not opts.platform_download
        )
        if awaiting_original and not monitor_id:
            raise ValueError(
                f"{kind} viewing links need an authorized downloadable original. Supply a direct media URL, upload the original, or confirm explicit platform download permission."
            )
        fingerprint = canonical(url)
        title = (
            urllib.parse.unquote(urllib.parse.urlsplit(url).path.split("/")[-1]) or kind + " source"
        )
        info = None
    sid, jid = uid(), uid()
    stamp = now()
    with engine.begin() as c:
        c.exec_driver_sql("BEGIN IMMEDIATE")
        if path:
            existing = c.exec_driver_sql(
                "SELECT id FROM sources WHERE fingerprint=? OR json_extract(info,'$.original_hash')=?",
                (fingerprint, fingerprint.removeprefix("file:")),
            ).first()
        else:
            existing = c.exec_driver_sql(
                "SELECT id FROM sources WHERE fingerprint=?", (fingerprint,)
            ).first()
        if existing:
            raise ValueError(
                "This source is already in your workspace. Use Reprocess in the queue to run it again."
            )
        dest = None
        if path:
            dest = DATA / "sources" / (sid + Path(filename).suffix.lower())
            path.replace(dest)
        try:
            c.exec_driver_sql(
                "INSERT INTO sources(id,fingerprint,url,title,creator,kind,permission,options,path,info,created,monitor_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    sid,
                    fingerprint,
                    url,
                    title[:240],
                    opts.creator or (info or {}).get("tags", {}).get("artist", ""),
                    kind,
                    js(
                        {
                            "confirmed": stamp,
                            "basis": opts.permission
                            or "Creator confirmed processing and publishing rights",
                            "platform_download": opts.platform_download,
                        }
                    ),
                    opts.model_dump_json(),
                    rel(dest) if dest else None,
                    js(info) if info else None,
                    stamp,
                    monitor_id,
                ),
            )
            c.exec_driver_sql(
                "INSERT INTO jobs(id,source_id,due,created,updated,status,operation) VALUES(?,?,?,?,?,?,?)",
                (
                    jid,
                    sid,
                    stamp,
                    stamp,
                    stamp,
                    "awaiting_original" if awaiting_original else "pending",
                    (
                        "Attach the creator’s original video"
                        if awaiting_original
                        else "Waiting for worker"
                    ),
                ),
            )
        except Exception:
            if dest:
                quietly_unlink(dest)
            raise
    record("Source added", title)
    return jid


def acquire(src, jobdir):
    options = json.loads(src["options"])
    title, creator = src["title"], src["creator"]
    if src["path"] and local(src["path"]).is_file():
        path = local(src["path"])
    else:
        if src["kind"] == "Local file":
            raise ValueError("The retained source file is missing. Import the original again.")
        if not has_space():
            raise ValueError("Storage reserve reached.")
        dest = DATA / "sources" / (src["id"] + ".mp4")
        if options.get("media_url") or src["kind"] == "Direct URL":
            part = jobdir / "source.part"
            if options.get("media_url") and platform(options["media_url"]) in ("YouTube", "Twitch"):
                raise ValueError(
                    "The supplied download link is a viewing page. Attach the authorized original file in the processing queue."
                )
            fetch_public(
                options.get("media_url") or src["url"],
                part,
                limit=max(
                    0,
                    __import__("shutil").disk_usage(DATA).free - int(settings().free_gb * 1024**3),
                ),
            )
            info = probe(part)
            part.replace(dest)
        else:
            if not options.get("platform_download"):
                raise ValueError("Source platform download permission is required.")
            import yt_dlp

            opts = {
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "restrictfilenames": True,
                "enable_file_urls": False,
                "cachedir": False,
                "noprogress": True,
                "socket_timeout": 25,
                "retries": 2,
                "extractor_retries": 1,
                "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
                "ffmpeg_location": str(Path(binary("ffmpeg")).parent),
                "merge_output_format": "mp4",
                "outtmpl": str(jobdir / "download.%(ext)s"),
                "allowed_extractors": ["youtube", "twitch:vod", "twitch:clips"],
            }
            try:
                with yt_dlp.YoutubeDL(opts) as dl:
                    result = dl.extract_info(validate_url(src["url"]), download=True)
                    title = str(result.get("title") or title)[:240]
                    creator = (
                        creator or str(result.get("uploader") or result.get("channel") or "")[:160]
                    )
                downloaded = next(
                    p
                    for p in jobdir.glob("download.*")
                    if p.suffix in (".mp4", ".mkv", ".webm", ".mov")
                )
                probe(downloaded)
                downloaded.replace(dest)
            except Exception:
                raise ValueError(
                    "The platform did not provide downloadable media. Import the authorized original or supply its direct media URL."
                ) from None
        path = dest
    info = probe(path)
    saved_info = json.loads(src["info"] or "{}")
    if saved_info.get("original_hash"):
        info["original_hash"] = saved_info["original_hash"]
    if not info["audio"]:
        raise ValueError("The source has no audio track to transcribe.")
    if src["monitor_id"]:
        m = one("SELECT config FROM monitors WHERE id=?", (src["monitor_id"],))
        if m:
            conf = json.loads(m["config"])
            if not conf["min_duration"] <= info["duration"] <= conf["max_duration"]:
                raise ValueError("Source duration falls outside this monitor's configured limits.")
    title = info["tags"].get("title", title)
    creator = creator or info["tags"].get("artist", "")
    thumb = DATA / "thumbnails" / ("source-" + src["id"] + ".jpg")
    result = subprocess.run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-ss",
            str(min(4.0, info["duration"] * 0.12)),
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(path),
            "-an",
            "-frames:v",
            "1",
            "-vf",
            "scale=360:-2",
            "-q:v",
            "4",
            str(thumb),
        ],
        capture_output=True,
        timeout=90,
    )
    if result.returncode == 0 and thumb.is_file():
        info["thumbnail"] = "/api/sources/" + src["id"] + "/thumbnail"
    from .core import execute

    execute(
        "UPDATE sources SET title=?,creator=?,path=?,info=? WHERE id=?",
        (title, creator, rel(path), js(info), src["id"]),
    )
    return info
