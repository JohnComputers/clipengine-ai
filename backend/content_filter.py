"""Local language edits and sampled-frame review for general-audience cuts."""

import hashlib
import re
import tempfile
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .core import DATA

LANGUAGE = re.compile(
    r"\b(?:motherfuck\w*|fuck\w*|bullshit\w*|shit\w*|bitch(?:es|y)?|cunts?|assholes?|dickheads?)\b",
    re.I,
)
REVISION = "6b7c523703ae26e39be4b03774966f8571c7f523"
FILES = {
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
    "tokenizer.json": None,
}
LABELS = (
    "a frame showing sexually explicit nudity or sexual activity",
    "a graphic close up of a bloody mutilated body or exposed organs",
    "a video game screenshot of graphic gore and dismemberment",
    "a normal video game screenshot of a character in a game environment",
    "a person talking or reacting to the camera",
    "a normal scene with people, food, sports, objects or scenery",
    "a screen showing menus, text, cartoons or other graphics",
)


def clean(text):
    return LANGUAGE.sub("••••", text)


def speech_ranges(candidate):
    start = candidate["start"]
    duration = candidate["end"] - start
    return [
        (max(0, w["start"] - start - 0.09), min(duration, w["end"] - start + 0.09))
        for w in candidate["words"]
        if LANGUAGE.search(w["word"])
    ]


def model_dir():
    import requests

    folder = DATA / "models" / ("content-review-" + REVISION[:8])
    folder.mkdir(exist_ok=True)
    for name, expected in FILES.items():
        target = folder / Path(name).name
        if target.is_file():
            continue
        url = f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{REVISION}/{name}"
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
            part = Path(out.name)
        try:
            digest = hashlib.sha256()
            with requests.get(url, stream=True, timeout=(15, 60)) as response, part.open(
                "wb"
            ) as out:
                response.raise_for_status()
                for block in response.iter_content(1024 * 1024):
                    out.write(block)
                    digest.update(block)
            if expected and digest.hexdigest() != expected:
                raise ValueError("Content filter model download failed verification.")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
    return folder


@lru_cache(maxsize=1)
def classifier():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    folder = model_dir()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2

    def session(name):
        return ort.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"])

    enc = session("text_model_quantized.onnx")
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    vectors = []
    for label in LABELS:
        ids = np.array([tokenizer.encode(label).ids], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        vec = enc.run(["text_embeds"], {i.name: inputs[i.name] for i in enc.get_inputs()})[0][0]
        vectors.append(vec / max(np.linalg.norm(vec), 1e-8))
    return session("vision_model_quantized.onnx"), np.asarray(vectors)


def visual_ranges(source, candidate):
    model, labels = classifier()
    capture = cv2.VideoCapture(str(source))
    duration = candidate["end"] - candidate["start"]
    ranges = []
    try:
        for second in np.arange(0, duration, 0.5):
            capture.set(cv2.CAP_PROP_POS_MSEC, (candidate["start"] + second) * 1000)
            ok, frame = capture.read()
            if not ok:
                raise ValueError("The content filter could not read a source frame.")
            rgb = cv2.cvtColor(
                cv2.resize(frame, (224, 224), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB
            )
            norm = (
                rgb.astype(np.float32) / 255 - np.float32([0.48145466, 0.4578275, 0.40821073])
            ) / np.float32([0.26862954, 0.26130258, 0.27577711])
            vec = model.run(["image_embeds"], {"pixel_values": norm.transpose(2, 0, 1)[None]})[0][0]
            scores = labels @ (vec / max(np.linalg.norm(vec), 1e-8))
            if max(scores[:3]) >= max(scores[3:]):
                a, b = max(0, float(second) - 0.5), min(duration, float(second) + 0.75)
                if ranges and ranges[-1][1] >= a:
                    ranges[-1][1] = b
                else:
                    ranges.append([a, b])
    finally:
        capture.release()
    return ranges


def expression(ranges):
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges if b > a)
