"""Isolated speech process. Exiting releases the CUDA context before analysis."""

import argparse
import gc
import os
from pathlib import Path

from .core import DATA, write_json


def transcribe(path, output, model, device, language, threads, progress):
    from .hardware import load_nvidia_libraries
    from .core import settings

    load_nvidia_libraries()
    from faster_whisper import WhisperModel

    preferred = os.getenv("CLIPENGINE_WHISPER_MODEL")
    disk = DATA / "models" / ("faster-whisper-" + model)
    name = preferred or (str(disk) if (disk / "model.bin").is_file() else model)
    config = settings()
    required = {"tiny": 512, "tiny.en": 512, "base": 750, "small": 1400, "medium": 2800}.get(
        model, 1800
    )
    devices = ["cpu"] if device == "CPU" or config.vram_mb < required else ["cuda", "cpu"]
    last = None
    for target in devices:
        try:
            speech = WhisperModel(
                name,
                device=target,
                compute_type="int8_float32" if target == "cuda" else "int8",
                cpu_threads=threads,
                num_workers=1,
                download_root=str(DATA / "models"),
            )
            parts, info = speech.transcribe(
                str(path),
                language=language or None,
                beam_size=5 if config.preset == "Maximum quality" else 3,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 450},
                condition_on_previous_text=False,
            )
            segments = []
            for s in parts:
                words = [
                    {
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "word": w.word.strip(),
                        "prob": round(w.probability, 3),
                    }
                    for w in s.words or []
                    if w.end > w.start and w.word.strip()
                ]
                if words:
                    segments.append(
                        {
                            "start": words[0]["start"],
                            "end": words[-1]["end"],
                            "text": s.text.strip(),
                            "words": words,
                        }
                    )
                    if progress:
                        progress.write_text(
                            str(round(100 * s.end / max(1, info.duration), 1)), encoding="ascii"
                        )
            if not segments:
                raise ValueError("No intelligible speech was detected in this source.")
            write_json(
                output,
                {
                    "language": info.language,
                    "device": target,
                    "model": model,
                    "duration": info.duration,
                    "segments": segments,
                },
            )
            return
        except ValueError as e:
            if "intelligible" in str(e):
                raise
            last = e
        except (RuntimeError, OSError, ImportError) as e:
            last = e
        if "speech" in locals():
            del speech
        gc.collect()
    raise RuntimeError(
        "Local transcription could not load the model or decode audio: " + str(last)[:350]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("source", "output", "model", "device", "language", "threads", "progress"):
        p.add_argument(key)
    a = p.parse_args()
    transcribe(
        Path(a.source),
        Path(a.output),
        a.model,
        a.device,
        a.language,
        int(a.threads),
        Path(a.progress),
    )
