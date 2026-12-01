"""Actual media tests for the vertical output contract. Run with --vertical."""

import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend import video
from backend.core import Settings, binary
from backend.ingest import probe

pytestmark = pytest.mark.vertical


def ffmpeg(args, cwd=None):
    subprocess.run(
        [binary("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
        cwd=cwd,
        check=True,
        timeout=240,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    folder = tmp_path_factory.mktemp("vertical-inputs")
    samples = {}
    for name, (w, h, sar) in {
        "wide": (640, 360, "1"),
        "square": (384, 384, "1"),
        "portrait": (270, 480, "1"),
        "anamorphic": (384, 288, "4/3"),
        "tall": (240, 520, "1"),
    }.items():
        path = folder / (name + ".mp4")
        ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                f"testsrc2=size={w}x{h}:rate=15:duration=6.3",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=410:duration=6.3",
                "-vf",
                "setsar=" + sar,
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(path),
            ]
        )
        samples[name] = path
    rotated = folder / "phone.mp4"
    ffmpeg(["-display_rotation", "90", "-i", str(samples["wide"]), "-c", "copy", str(rotated)])
    samples["phone"] = rotated
    assert (
        probe(rotated)["rotation"] in (90, 270)
        and probe(rotated)["width"] < probe(rotated)["height"]
    )
    return samples


def candidate():
    words = ["Where", "does", "the", "light", "go?", "Watch", "that", "edge."]
    return {
        "start": 0.0,
        "end": 6.0,
        "words": [
            {"word": w, "start": 0.1 + i * 0.65, "end": 0.6 + i * 0.65} for i, w in enumerate(words)
        ],
        "meta": {"title": "Follow the subject", "category": "Interviews"},
    }


def test_general_audience_render_removes_interval_and_mutes_word(sources, tmp_path):
    c = candidate()
    c["omit"] = [[0.6, 1.1]]
    c["words"][4]["word"] = "shit!"
    cfg = Settings(
        audience_edit=True, device="CPU", min_seconds=5, trim=False, compress=False, normalize=False
    )
    src = sources["wide"]
    frame = video.framing(c, {"visual": []}, probe(src), "Solid backdrop")
    ass = tmp_path / "filtered.ass"
    out = tmp_path / "filtered.mp4"
    video.captions(c, ass, cfg, "")
    assert "shit" not in ass.read_text(encoding="utf-8-sig").lower()
    video.render(src, probe(src), c, frame, ass, out, cfg)
    assert probe(out)["duration"] == pytest.approx(5.5, abs=0.12)
    pcm = subprocess.check_output(
        [
            binary("ffmpeg"),
            "-v",
            "error",
            "-i",
            str(out),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "8000",
            "-f",
            "s16le",
            "pipe:1",
        ]
    )
    audio = np.frombuffer(pcm, "<i2")
    assert np.max(np.abs(audio[int(2.3 * 8000) : int(2.5 * 8000)])) < 30
    assert np.max(np.abs(audio[int(3.1 * 8000) : int(3.2 * 8000)])) > 300


@pytest.mark.parametrize(
    "source,layout,fps",
    [
        ("wide", "Speaker portrait", 30),
        ("wide", "Dynamic speaker", 30),
        ("wide", "Two speakers", 30),
        ("wide", "Gameplay above", 30),
        ("wide", "Facecam above", 30),
        ("wide", "Manual crop", 60),
        ("wide", "Blurred backdrop", 30),
        ("wide", "Solid backdrop", 30),
        ("square", "Speaker portrait", 30),
        ("portrait", "Blurred backdrop", 30),
        ("phone", "Manual crop", 30),
        ("anamorphic", "Speaker portrait", 30),
        ("tall", "Dynamic speaker", 30),
    ],
)
def test_actual_vertical_outputs(sources, source, layout, fps, tmp_path):
    path = sources[source]
    info = probe(path)
    c = candidate()
    cfg = Settings(
        min_seconds=5,
        max_seconds=10,
        fps=fps,
        device="CPU" if source == "square" else "Auto",
        cpu_threads=3,
    )
    samples = {
        "visual": [
            {
                "t": float(i),
                "faces": [[0.25 + i * 0.02, 0.32, 0.1, 0.15, 0.5], [0.75, 0.35, 0.1, 0.15, 0.1]],
                "cut": False,
            }
            for i in range(7)
        ]
    }
    frame = video.framing(c, samples, info, layout)
    assert frame["layout"] == layout
    ass = tmp_path / "captions.ass"
    out = tmp_path / "finished.mp4"
    thumb = tmp_path / "preview.jpg"
    video.captions(c, ass, cfg, "")
    video.render(path, info, c, frame, ass, out, cfg)
    qa, _ = video.quality(out, c, True, ass, cfg, thumb)
    actual = probe(out)
    assert qa["passed"] and (actual["coded_width"], actual["coded_height"]) == (1080, 1920)
    assert actual["rotation"] == 0 and actual["sample_aspect_ratio"] == "1" and actual["fps"] == fps
    assert (
        actual["pixel_format"] == "yuv420p"
        and actual["codec"] == "h264"
        and actual["audio_codec"] == "aac"
    )
    assert cv2.imread(str(thumb)).shape[:2] == (480, 270)


def test_long_caption_glyphs_fit_inside_portrait_safe_area(tmp_path):
    c = candidate()
    c["words"] = [{"word": "WWWInterplanetaryCommunicationsNetworkWWW?", "start": 0.0, "end": 1.2}]
    cfg = Settings(min_seconds=5, max_seconds=10)
    path = tmp_path / "limits.ass"
    video.captions(c, path, cfg, "")
    video.validate_captions(path, 6, cfg)
    sample = tmp_path / "glyphs.png"
    ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=1080x1920:r=30:d=1",
            "-vf",
            "ass=filename=limits.ass",
            "-frames:v",
            "1",
            str(sample),
        ],
        cwd=tmp_path,
    )
    frame = cv2.imread(str(sample))
    ys, xs = np.where(np.max(frame, axis=2) > 100)
    assert xs.size > 300
    assert min(xs) >= 110 and max(xs) <= 970
    assert min(ys) > 140 and max(ys) < 1920 - cfg.caption_safe + 5


def test_oversized_face_switches_to_full_source_fit():
    c = candidate()
    signals = {
        "visual": [
            {"t": i, "cut": False, "faces": [[0.38, 0.4, 0.54, 0.63, 0.2]]} for i in range(6)
        ]
    }
    frame = video.framing(c, signals, {"width": 1920, "height": 1080}, "Automatic")
    assert frame["layout"] == "Blurred backdrop"
