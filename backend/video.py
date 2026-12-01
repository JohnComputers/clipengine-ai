from __future__ import annotations

import hashlib
import math
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .core import binary, quietly_unlink
from .ingest import probe
from . import content_filter


def framing(c, signals, info, requested):
    frames = [s for s in signals["visual"] if c["start"] - 0.6 <= s["t"] <= c["end"] + 0.5]
    tracked = [f for f in frames if f["faces"]]
    coverage = len(tracked) / max(1, len(frames))
    pairs = sum(len(f["faces"]) >= 2 for f in frames) / max(1, len(frames))
    category = c["meta"]["category"]
    layout = requested
    if requested == "Automatic":
        if coverage < 0.28:
            layout = "Blurred backdrop"
        elif category == "Gaming":
            layout = "Gameplay above"
        elif pairs > 0.52:
            layout = "Two speakers"
        elif pairs > 0.15:
            layout = "Dynamic speaker"
        else:
            layout = "Speaker portrait"
    if not tracked and layout in (
        "Two speakers",
        "Dynamic speaker",
        "Gameplay above",
        "Facecam above",
        "Speaker portrait",
    ):
        layout = "Blurred backdrop"
    primary = []
    last = 0.5
    last_y = 0.5
    crop_w = min(1, (info["height"] * 9 / 16) / info["width"])
    crop_h = min(1, (info["width"] * 16 / 9) / info["height"])
    cannot_fit = False
    for frame in tracked:
        faces = frame["faces"]
        face = max(
            faces, key=lambda f: f[2] * 1.3 + min(0.65, f[4]) * 0.32 - abs(f[0] - last) * 0.16
        )
        alpha = 0.8 if frame["cut"] else 0.36
        last = face[0] if not primary else (1 - alpha) * last + alpha * face[0]
        last_y = face[1] if not primary else (1 - alpha) * last_y + alpha * face[1]
        # A smoothed center must still keep the current subject inside the frame.
        margin_x = (crop_w - face[2] * 1.22) / 2
        margin_y = (crop_h - face[3] * 1.22) / 2
        if min(margin_x, margin_y) < 0:
            cannot_fit = True
        last = float(np.clip(last, face[0] - max(0, margin_x), face[0] + max(0, margin_x)))
        last_y = float(np.clip(last_y, face[1] - max(0, margin_y), face[1] + max(0, margin_y)))
        if (
            not primary
            or abs(last - primary[-1][1]) > 0.016
            or abs(last_y - primary[-1][2]) > 0.016
            or frame["t"] - c["start"] - primary[-1][0] > 3.5
        ):
            primary.append(
                [round(max(0, frame["t"] - c["start"]), 2), round(last, 4), round(last_y, 4)]
            )
    if cannot_fit and layout in ("Speaker portrait", "Dynamic speaker"):
        layout = "Blurred backdrop"
    pair_frames = [
        sorted(f["faces"], key=lambda face: face[0]) for f in tracked if len(f["faces"]) >= 2
    ]

    def meanface(group):
        return np.median(np.array(group), axis=0).tolist() if group else [0.5, 0.4, 0.2, 0.2, 0]

    return {
        "layout": layout,
        "track": primary,
        "face": meanface([max(f["faces"], key=lambda x: x[2]) for f in tracked]),
        "left": meanface([p[0] for p in pair_frames]),
        "right": meanface([p[-1] for p in pair_frames]),
        "coverage": round(coverage, 2),
    }


def ass_time(sec):
    cs = max(0, round(sec * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def read_ass_time(stamp):
    h, m, s = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def validate_captions(path, duration, cfg):
    if cfg.caption == "None":
        return
    body = path.read_text(encoding="utf-8-sig")
    lines = [line.split(",", 9) for line in body.splitlines() if line.startswith("Dialogue:")]
    main = [line for line in lines if len(line) == 10 and line[3] == "Main"]
    if not main:
        raise ValueError("The clip has no word-timed captions.")
    style = next((l.split(",") for l in body.splitlines() if l.startswith("Style: Main,")), [])
    if (
        len(style) != 23
        or int(style[19]) < 64
        or int(style[20]) < 64
        or not 140 <= int(style[21]) <= 780
    ):
        raise ValueError("Caption style falls outside the configured safe area.")
    prev = 0
    for line in main:
        start, end = read_ass_time(line[1]), read_ass_time(line[2])
        if start < prev - 0.02 or end <= start or end > duration + 0.15:
            raise ValueError("Caption timing exceeds the rendered clip.")
        prev = end


def escape_ass(value):
    return (
        re.sub(r"[\x00-\x1f]", " ", value).replace("\\", "／").replace("{", "｛").replace("}", "｝")
    )


@lru_cache(maxsize=8)
def caption_font(size):
    from PIL import ImageFont

    for name in (
        str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts/arialbd.ttf"),
        "DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def portrait_caption_lines(words, size):
    # Reserve both side margins plus room for outlining and animated emphasis.
    face = caption_font(size)
    limit = 790
    fitted = []
    breaks = set()
    line = ""
    for i, word in enumerate(words):
        if line and face.getlength(line + " " + word) > limit:
            breaks.add(i)
            line = ""
        pieces = []
        piece = ""
        for char in word:
            if piece and face.getlength(piece + char) > limit:
                pieces.append(piece)
                piece = ""
            piece += char
        pieces.append(piece)
        fitted.append(r"\N".join(pieces))
        line = (line + " " + pieces[-1]).strip() if len(pieces) == 1 else pieces[-1]
    return fitted, breaks


def silent_gaps(c, cfg):
    """Cut long internal pauses while keeping a lead-in, tail and minimum duration."""
    gaps = list(c.get("omit", []))
    left = max(0, c["end"] - c["start"] - cfg.min_seconds - 0.08 - sum(b - a for a, b in gaps))
    if cfg.trim:
        for before, after in zip(c["words"], c["words"][1:]):
            start = before["end"] - c["start"] + 0.18
            end = after["start"] - c["start"] - 0.22
            cut = min(left, end - start)
            if cut > 1 and len(gaps) < 24:
                gaps.append((start, start + cut))
                left -= cut
    merged = []
    for a, b in sorted(gaps):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def effective_length(c, cfg):
    return c["end"] - c["start"] - sum(end - start for start, end in silent_gaps(c, cfg))


def captions(c, path, cfg, creator):
    rgb = cfg.highlight.lstrip("#")
    active = "&H00" + rgb[4:6] + rgb[2:4] + rgb[:2]
    size = {"Impact": 78, "Studio": 68, "Minimal": 61, "Karaoke": 75, "None": 70}[cfg.caption]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Arial,{size},&H00FFFFFF,{active},&H00100D0C,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,116,116,{cfg.caption_safe},1
Style: Top,Arial,47,&H00FFFFFF,&H00FFFFFF,&H00100D0C,&H99000000,-1,0,0,0,100,100,0,0,1,3,1,8,116,116,170,1
Style: Credit,Arial,32,&H00EFEFEF,&H00FFFFFF,&H00100D0C,&H80000000,0,0,0,0,100,100,0,0,1,2,1,7,116,116,126,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    def emit(a, b, style, text):
        if b - a >= 0.01:
            lines.append(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},{style},,0,0,0,,{text}")

    gaps = silent_gaps(c, cfg)

    def mapped(pos):
        return pos - sum(max(0, min(pos, end) - start) for start, end in gaps)

    length = effective_length(c, cfg)
    credit = " · ".join(x for x in [creator if cfg.attribution else "", cfg.branding] if x)
    if credit:
        emit(0, length, "Credit", escape_ass(credit))
    if cfg.hook_text:
        title = c["meta"]["title"]
        emit(
            0,
            min(2.8, length),
            "Top",
            escape_ass(
                content_filter.clean(title) if cfg.profanity or cfg.audience_edit else title
            ),
        )
    groups = []
    group = []
    for w in c["words"]:
        midpoint = (w["start"] + w["end"]) / 2 - c["start"]
        if any(a <= midpoint < b for a, b in c.get("omit", [])):
            continue
        if group and (
            len(group) >= 5
            or w["start"] - group[-1]["end"] > 0.55
            or sum(len(x["word"]) for x in group) + len(w["word"]) > 24
        ):
            groups.append(group)
            group = []
        group.append(w)
    if group:
        groups.append(group)
    if cfg.caption != "None":
        for group in groups:
            displayed = []
            for w in group:
                txt = escape_ass(w["word"])
                if cfg.profanity or cfg.audience_edit:
                    txt = content_filter.clean(txt)
                displayed.append(txt)
            displayed, breaks = portrait_caption_lines(displayed, size)
            for index, w in enumerate(group):
                a = max(0, mapped(w["start"] - c["start"]))
                b = min(
                    length,
                    mapped(
                        (group[index + 1]["start"] if index + 1 < len(group) else w["end"])
                        - c["start"]
                    ),
                )
                word = displayed[index]
                dur = max(1, round(100 * (w["end"] - w["start"])))
                if cfg.caption == "Karaoke":
                    mark = r"{\1c" + active + r"\2c&H00FFFFFF\kf" + str(dur) + "}"
                else:
                    mark = r"{\1c" + active + "}"
                    if cfg.caption == "Impact":
                        mark += r"{\fscx106\fscy106\t(0,100,\fscx100\fscy100)}"
                highlighted = displayed.copy()
                highlighted[index] = mark + word + r"{\rMain}"
                if cfg.emoji and word.endswith("?"):
                    highlighted[index] += " ❓"
                text = "".join(
                    (r"\N" if j in breaks else " " if j else "") + word
                    for j, word in enumerate(highlighted)
                )
                emit(a, b, "Main", text)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def track_expr(points, axis=1):
    if not points:
        return "0.5"
    # Limit expression depth for libavfilter, preserving the interval endpoints.
    step = max(1, math.ceil(len(points) / 24))
    pairs = points[::step]
    if pairs[-1] != points[-1]:
        pairs.append(points[-1])
    expr = f"{pairs[-1][axis]:.4f}"
    for first, last in reversed(list(zip(pairs, pairs[1:]))):
        a, b, x, y = first[0], last[0], first[axis], last[axis]
        if b <= a:
            continue
        expr = f"if(lt(t,{b:.3f}),{x:.4f}+({y-x:.4f})*clip((t-{a:.3f})/{b-a:.3f},0,1),{expr})"
    return expr


def crop_filter(w, h, ratio, x, y):
    cw = max(2, int(min(w, h * ratio)) // 2 * 2)
    ch = max(2, int(min(h, w / ratio)) // 2 * 2)
    return f"crop={cw}:{ch}:x='clip(iw*({x})-ow/2,0,iw-ow)':y='clip(ih*({y})-oh/2,0,ih-oh)'"


def filters(frame, info, cfg, ass_name, fallback=False, gaps=()):
    mode = "Blurred backdrop" if fallback else frame["layout"]
    w, h = info["width"], info["height"]
    top = frame["face"]
    tracks = frame["track"]
    if mode in ("Blurred backdrop", "Solid backdrop"):
        fg = "scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"
        if mode == "Solid backdrop":
            chain = f"[0:v]{fg},pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x10151a[base]"
        else:
            chain = f"[0:v]split=2[back][orig];[back]scale=180:320:force_original_aspect_ratio=increase,crop=180:320,gblur=sigma=11,scale=1080:1920,eq=brightness=-0.11[bg];[orig]{fg}[fore];[bg][fore]overlay=(W-w)/2:(H-h)/2[base]"
    elif mode in ("Two speakers", "Gameplay above", "Facecam above"):
        if mode == "Two speakers":
            a, b = frame["left"], frame["right"]
            agraph = crop_filter(w, h, 1080 / 960, a[0], a[1]) + ",scale=1080:960"
            bgraph = crop_filter(w, h, 1080 / 960, b[0], b[1]) + ",scale=1080:960"
        else:
            desired = max(40, w * top[2] * 2.8, h * top[3] * 2.2 * 1080 / 960)
            facew = max(2, int(min(w, h * 1080 / 960, desired)) // 2 * 2)
            faceh = max(2, int(facew * 960 / 1080) // 2 * 2)
            face = f"crop={facew}:{faceh}:{max(0,min(w-facew,round(top[0]*w-facew/2)))}:{max(0,min(h-faceh,round(top[1]*h-faceh/2)))},scale=1080:960"
            game = "scale=1080:960:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1080:960:(ow-iw)/2:(oh-ih)/2:color=0x111418"
            agraph, bgraph = (game, face) if mode == "Gameplay above" else (face, game)
        chain = f"[0:v]split=2[a][b];[a]{agraph},setsar=1[aa];[b]{bgraph},setsar=1[bb];[aa][bb]vstack=inputs=2[base]"
    else:
        cx = str(cfg.crop_x) if mode == "Manual crop" else track_expr(tracks)
        cy = str(cfg.crop_y) if mode == "Manual crop" else track_expr(tracks, 2)
        chain = "[0:v]" + crop_filter(w, h, 9 / 16, cx, cy) + ",scale=1080:1920,setsar=1[base]"
    enhancements = [f"fps={cfg.fps}", "setsar=1"]
    if gaps:
        expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in gaps)
        enhancements += [f"select='not({expr})'", "setpts=N/FRAME_RATE/TB"]
    if cfg.color:
        enhancements.append("eq=contrast=1.026:saturation=1.035")
    if cfg.sharpen:
        enhancements.append("unsharp=5:5:0.35")
    if cfg.zoom and mode in ("Speaker portrait", "Dynamic speaker"):
        enhancements += ["scale=1100:1956", "crop=1080:1920"]
    enhancements.extend([f"ass=filename='{ass_name}'", "format=yuv420p"])
    if info.get("sample_aspect_ratio", "1") != "1":
        chain = f"[0:v]scale={w}:{h},setsar=1[square];" + chain.replace("[0:v]", "[square]")
    return chain + ";[base]" + ",".join(enhancements) + "[v]"


def render(src, info, c, frame, caption_path, dest, cfg, fallback=False):
    length = c["end"] - c["start"]
    gaps = silent_gaps(c, cfg)
    chain = filters(frame, info, cfg, caption_path.name, fallback, gaps)
    effects = []
    if cfg.profanity or cfg.audience_edit:
        mute = content_filter.expression(content_filter.speech_ranges(c))
        if mute:
            effects.append(f"volume=0:enable='{mute}'")
    if gaps:
        expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in gaps)
        effects += [f"aselect='not({expr})'", "asetpts=N/SR/TB"]
    if cfg.denoise:
        effects.append("afftdn=nf=-25")
    if cfg.compress:
        effects.append("acompressor=threshold=0.18:ratio=2")
    if cfg.normalize:
        effects.append("loudnorm=I=-16:TP=-1.5:LRA=10")
    if cfg.fade:
        effects.append(f"afade=t=out:st={max(0,effective_length(c,cfg)-.13):.3f}:d=0.13")
    tmp = dest.with_suffix(".working.mp4")
    opts = [
        binary("ffmpeg"),
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-ss",
        f'{c["start"]:.3f}',
        "-t",
        f"{length:.3f}",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(src),
        "-filter_complex_threads",
        "2",
        "-filter_complex",
        chain,
        "-map",
        "[v]",
        "-map",
        "0:a:0",
        "-t",
        f"{length:.3f}",
        "-af",
        ",".join(effects) or "anull",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        "-pix_fmt",
        "yuv420p",
        "-b:v",
        f"{cfg.bitrate}M",
    ]
    encoders = [["-c:v", "libx264", "-preset", "veryfast", "-threads", str(cfg.cpu_threads)]]
    if cfg.device != "CPU" and not fallback:
        encoders.insert(0, ["-c:v", "h264_nvenc", "-preset", "p4"])
    reason = ""
    for codec in encoders:
        result = subprocess.run(
            opts + codec + ["-metadata:s:v:0", "rotate=0", str(tmp)],
            cwd=caption_path.parent,
            capture_output=True,
            timeout=max(400, length * 24),
        )
        if result.returncode == 0:
            tmp.replace(dest)
            return codec[1]
        reason = result.stderr.decode(errors="replace")[-650:]
        quietly_unlink(tmp)
    raise ValueError("FFmpeg could not render the clip. " + reason)


def quality(path, c, has_permission, caption_path, cfg, thumb):
    if not has_permission:
        raise ValueError("Authorization record is missing.")
    info = probe(path)
    if (
        (info["width"], info["height"], info["coded_width"], info["coded_height"])
        != (1080, 1920, 1080, 1920)
        or info["sample_aspect_ratio"] != "1"
        or info["rotation"]
        or info["codec"] != "h264"
        or info["pixel_format"] != "yuv420p"
        or info["audio_codec"] != "aac"
    ):
        raise ValueError("Output geometry, H.264 video or audio track failed validation.")
    duration = info["duration"]
    if (
        abs(duration - effective_length(c, cfg)) > 0.55
        or not cfg.min_seconds - 0.15 <= duration <= cfg.max_seconds + 0.25
    ):
        raise ValueError("Rendered duration is outside configured limits.")
    validate_captions(caption_path, duration, cfg)
    test = subprocess.run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-v",
            "info",
            "-xerror",
            "-i",
            str(path),
            "-vf",
            "blackdetect=d=2:pix_th=0.05",
            "-af",
            "silencedetect=n=-50dB:d=1.5",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        timeout=max(180, duration * 6),
    )
    out = test.stderr.decode(errors="replace")
    if test.returncode:
        raise ValueError("Full video/audio decode failed.")
    black = sum(map(float, re.findall(r"black_duration:([\d.]+)", out)))
    silent = sum(map(float, re.findall(r"silence_duration:\s*([\d.]+)", out)))
    if black > max(3, duration * 0.30):
        raise ValueError("Excessive black frames in the rendered clip.")
    if silent > duration * 0.48:
        raise ValueError("Excessive silence in the rendered clip.")
    cap = cv2.VideoCapture(str(path))
    hashes = []
    for f in (0.18, 0.5, 0.8):
        cap.set(cv2.CAP_PROP_POS_MSEC, duration * f * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        if f == 0.5:
            cv2.imwrite(str(thumb), cv2.resize(frame, (270, 480)), [cv2.IMWRITE_JPEG_QUALITY, 85])
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (9, 8))
        hashes.append(np.packbits(gray[:, 1:] > gray[:, :-1]).tobytes().hex())
    cap.release()
    if len(hashes) < 2 or not thumb.is_file():
        raise ValueError("Could not verify sampled frames.")
    return {
        "passed": True,
        "width": info["coded_width"],
        "height": info["coded_height"],
        "display_aspect": "9:16",
        "square_pixels": True,
        "rotation": info["rotation"],
        "fps": info["fps"],
        "caption_side_margin": 116,
        "caption_bottom_margin": cfg.caption_safe,
        "checks": [
            "Video and audio decoded",
            "1080 × 1920 portrait",
            "Duration verified",
            "Caption safe area",
            "Black-frame and silence check",
            "Source rights recorded",
            "Duplicate scan",
        ],
        "duration": round(duration, 3),
        "silence_seconds": round(silent, 2),
        "black_seconds": round(black, 2),
        "file_bytes": path.stat().st_size,
    }, "".join(hashes)
