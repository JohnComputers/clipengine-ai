"""One crash-isolated processing stage. Stage results are committed before advancing."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .core import (
    DATA,
    STAGES,
    Settings,
    digest,
    engine,
    execute,
    js,
    load_json,
    local,
    now,
    one,
    record,
    rel,
    rows,
    settings,
    write_json,
    quietly_unlink,
)
from .ingest import acquire
from .speech import transcribe


def work_paths(jid):
    temp = DATA / "temporary" / jid
    temp.mkdir(exist_ok=True)
    return temp, DATA / "transcripts" / (jid + ".json"), DATA / "analysis" / (jid + ".json")


def progress(jid, stage, frac, message):
    execute(
        "UPDATE jobs SET progress=?,operation=?,updated=? WHERE id=?",
        (round(100 * (stage - 1 + frac) / 8, 1), message, now(), jid),
    )


def duplicate(c, srcid, filehash, phash, exclude=None):
    import numpy as np

    for old in rows("SELECT id,source_id,start,end,hash,phash,embedding FROM clips"):
        if old["id"] == exclude:
            continue
        if old["hash"] == filehash:
            return old["id"]
        length = max(0.1, min(old["end"] - old["start"], c["end"] - c["start"]))
        over = max(0, min(old["end"], c["end"]) - max(old["start"], c["start"])) / length
        if old["source_id"] == srcid and over > 0.66:
            return old["id"]
        if old["embedding"] and old["phash"] and len(old["phash"]) == len(phash):
            dist = (int(old["phash"], 16) ^ int(phash, 16)).bit_count()
            if dist < 22 and np.dot(json.loads(old["embedding"]), c["embedding"]) > 0.93:
                return old["id"]
    return None


def run_stage(jid, stage):
    if stage in (3, 4):
        from . import analysis
    elif stage >= 5:
        from . import video
    job = one("SELECT * FROM jobs WHERE id=?", (jid,))
    src = one("SELECT * FROM sources WHERE id=?", (job["source_id"],))
    if json.loads(src["permission"]).get("revoked"):
        raise ValueError("Source authorization was revoked.")
    temp, transcript, analysis_file = work_paths(jid)
    config_file = temp / "settings.json"
    if not config_file.exists():
        write_json(config_file, settings().model_dump())
    cfg = Settings.model_validate(load_json(config_file))
    opts = json.loads(src["options"])
    info = json.loads(src["info"] or "{}")
    source = local(src["path"]) if src["path"] else None
    picksfile = DATA / "analysis" / (jid + "-highlights.json")
    if stage == 1:
        acquire(src, temp)
    elif stage == 2:
        if not transcript.is_file():
            device = cfg.device if cfg.vram_mb >= 1600 and cfg.preset != "Low memory" else "CPU"
            transcribe(
                source,
                transcript,
                cfg.whisper,
                device,
                cfg.language,
                cfg.cpu_threads,
                temp / "speech.progress",
            )
    elif stage == 3:
        if not analysis_file.is_file():
            write_json(
                analysis_file, analysis.analyze_media(source, info["duration"], cfg.sample_seconds,temp)
            )
    elif stage == 4:
        if not picksfile.exists():
            picks = analysis.highlights(load_json(transcript), load_json(analysis_file), opts, cfg)
            write_json(picksfile, picks)
        if not load_json(picksfile):
            raise ValueError(
                "No distinct, sentence-complete highlights met the minimum score and duration. Adjust clip settings and reprocess."
            )
    else:
        picks = load_json(picksfile)
        signals = load_json(analysis_file) if stage == 5 else None
        rejected = []
        for i, c in enumerate(picks):
            progress(jid, stage, i / len(picks), f"{STAGES[stage]} · clip {i+1} of {len(picks)}")
            frame_path = temp / f"frame-{i}.json"
            ass = temp / f"captions-{i}.ass"
            rendered = temp / f"render-{i}.mp4"
            cid = jid + "-" + str(i + 1)
            dest = DATA / "clips" / (cid + ".mp4")
            thumb = DATA / "thumbnails" / (cid + ".jpg")
            if cfg.audience_edit:
                from .content_filter import visual_ranges

                review = temp / f"visual-review-{i}.json"
                if not review.exists():
                    write_json(review, visual_ranges(source, c))
                c["omit"] = load_json(review)
                removed = sum(b - a for a, b in c["omit"])
                if (
                    removed > (c["end"] - c["start"]) * 0.25
                    or video.effective_length(c, cfg) < cfg.min_seconds
                ):
                    rejected.append("Too little usable footage after general-audience editing")
                    if stage == 8:
                        record("Content review skipped a clip", c["meta"]["title"])
                    continue
            if stage == 5:
                requested = opts["layout"] if opts["layout"] != "Automatic" else cfg.layout
                write_json(frame_path, video.framing(c, signals, info, requested))
            elif stage == 6:
                video.captions(c, ass, cfg, src["creator"])
            elif stage == 7:
                if not rendered.exists() and not dest.exists():
                    encoder = video.render(
                        source, info, c, load_json(frame_path), ass, rendered, cfg
                    )
                    (temp / f"encoder-{i}.txt").write_text(encoder)
            elif stage == 8:
                if one("SELECT id FROM clips WHERE id=?", (cid,)):
                    continue
                out = dest if dest.exists() else rendered
                frame = load_json(frame_path)
                try:
                    try:
                        qa, phash = video.quality(out, c, src["permission"], ass, cfg, thumb)
                    except ValueError:
                        video.render(source, info, c, frame, ass, out, cfg, True)
                        qa, phash = video.quality(out, c, src["permission"], ass, cfg, thumb)
                        frame["layout"] = "Blurred backdrop"
                    filehash = digest(out)
                    target = (
                        (temp / "replace.txt").read_text()
                        if (temp / "replace.txt").is_file()
                        else None
                    )
                    dupe = duplicate(c, src["id"], filehash, phash, target)
                    if dupe:
                        record(
                            "Duplicate skipped",
                            f'{c["meta"]["title"]} already exists in the library.',
                        )
                        rejected.append("Duplicate of an existing clip")
                        quietly_unlink(out)
                        quietly_unlink(thumb)
                        continue
                    if out != dest:
                        out.replace(dest)
                    meta = c["meta"]
                    from .content_filter import clean, speech_ranges

                    if cfg.profanity or cfg.audience_edit:
                        for key in ("title", "thumbnail_text", "tiktok_caption", "description"):
                            if key in meta:
                                meta[key] = clean(meta[key])
                        for key in ("hashtags", "keywords"):
                            meta[key] = [v for v in meta.get(key, []) if clean(v) == v]
                        qa["muted_words"] = len(speech_ranges(c))
                    if cfg.audience_edit:
                        qa["visual_seconds_removed"] = round(sum(b - a for a, b in c["omit"]), 2)
                        qa["checks"].append("Sampled visual review and language edit")
                    credit = src["creator"] or src["title"]
                    fields = {
                        "description": meta["description"],
                        "creator": credit,
                        "source_url": src["url"] or src["title"],
                        "hashtags": " ".join(meta["hashtags"]),
                        "title": meta["title"],
                    }
                    description = cfg.metadata_template
                    for key, value in fields.items():
                        description = description.replace("{" + key + "}", value)
                    meta.update(
                        description=description[:4900],
                        source_url=src["url"],
                        source_creator=credit,
                        encoder=(
                            (temp / f"encoder-{i}.txt").read_text()
                            if (temp / f"encoder-{i}.txt").exists()
                            else "H.264"
                        ),
                    )
                    stamp = now()
                    if target:
                        old = one("SELECT * FROM clips WHERE id=?", (target,))
                        if not old:
                            raise ValueError("The original clip no longer exists.")
                        oldmeta = json.loads(old["meta"])
                        meta.update(
                            {
                                key: oldmeta[key]
                                for key in ("title", "description", "tiktok_caption")
                                if key in oldmeta
                            }
                        )
                        title = (
                            clean(old["title"])
                            if cfg.audience_edit or cfg.profanity
                            else old["title"]
                        )
                        if cfg.audience_edit or cfg.profanity:
                            for key in ("title", "description", "tiktok_caption"):
                                if key in meta:
                                    meta[key] = clean(meta[key])
                        execute(
                            "UPDATE clips SET title=?,layout=?,caption=?,meta=?,qa=?,path=?,thumb=?,hash=?,phash=? WHERE id=?",
                            (
                                title,
                                frame["layout"],
                                cfg.caption,
                                js(meta),
                                js(qa),
                                rel(dest),
                                rel(thumb),
                                filehash,
                                phash,
                                target,
                            ),
                        )
                        for previous in (old["path"], old["thumb"]):
                            if previous not in (rel(dest), rel(thumb)):
                                quietly_unlink(local(previous))
                        record("Clip regenerated", old["title"])
                        continue
                    with engine.begin() as db:
                        db.exec_driver_sql(
                            "INSERT INTO clips VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                cid,
                                jid,
                                src["id"],
                                i,
                                meta["title"],
                                c["start"],
                                c["end"],
                                c["score"],
                                meta["category"],
                                frame["layout"],
                                cfg.caption,
                                js(meta),
                                js(qa),
                                rel(dest),
                                rel(thumb),
                                filehash,
                                phash,
                                js(c["embedding"]),
                                stamp,
                            ),
                        )
                        for provider in ("YouTube", "TikTok"):
                            db.exec_driver_sql(
                                "INSERT INTO posts(id,clip_id,platform,state,options,detail,updated) VALUES(?,?,?,?,?,?,?)",
                                (
                                    cid + "-" + provider,
                                    cid,
                                    provider,
                                    "ready",
                                    "{}",
                                    (
                                        "Ready for account selection"
                                        if provider == "YouTube"
                                        else "TikTok-ready export. Posting requires creator action."
                                    ),
                                    stamp,
                                ),
                            )
                    record("Clip ready", meta["title"])
                except ValueError as e:
                    rejected.append(str(e))
                    quietly_unlink(thumb)
                    record("QA rejected", f'{c["meta"]["title"]} · {e}')
        if stage == 8 and rejected and not one("SELECT id FROM clips WHERE job_id=?", (jid,)):
            raise ValueError("No new clips were added. " + " ".join(dict.fromkeys(rejected)))
    progress(jid, stage, 1, STAGES[stage] + " complete")


if __name__ == "__main__":
    try:
        run_stage(sys.argv[1], int(sys.argv[2]))
    except Exception as e:
        # User-facing failures never include tokens, complete response bodies or request headers.
        import traceback

        message = str(e)
        if "http://" in message or "https://" in message:
            message = "The remote source or model request failed. Check the source and try again."
        temp, *_ = work_paths(sys.argv[1])
        (temp / "stage-error.txt").write_text((message or type(e).__name__)[:950], encoding="utf8")
        sys.exit(2)
