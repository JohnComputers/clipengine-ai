"""Download open models once. Inference always uses the local files or loopback Ollama."""

import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.core import DATA, change_settings, init, settings
from huggingface_hub import snapshot_download


def ready_models():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except OSError:
        return None


def main():
    init()
    cfg = settings()
    whisper = cfg.whisper
    model = DATA / "models" / ("faster-whisper-" + whisper)
    if not (model / "model.bin").is_file():
        print("Downloading the local speech model. This is a one-time download.", flush=True)
        snapshot_download(
            "Systran/faster-whisper-" + whisper,
            local_dir=str(model),
            allow_patterns=[
                "model.bin",
                "config.json",
                "tokenizer.json",
                "vocabulary.*",
                "preprocessor_config.json",
            ],
        )
    mini = DATA / "models" / "minilm"
    if not (mini / "onnx/model_quint8_avx2.onnx").is_file():
        print("Downloading the local sentence-similarity model.", flush=True)
        snapshot_download(
            "sentence-transformers/all-MiniLM-L6-v2",
            local_dir=str(mini),
            allow_patterns=["tokenizer.json", "onnx/model_quint8_avx2.onnx"],
        )
    models = ready_models()
    exe = shutil.which("ollama") or str(Path.home() / "AppData/Local/Programs/Ollama/ollama.exe")
    if models is None:
        subprocess.Popen(
            [exe, "serve"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for _ in range(45):
            models = ready_models()
            if models is not None:
                break
            time.sleep(1)
    if models is None:
        raise RuntimeError("Ollama could not start. Open Ollama and rerun install.bat.")
    model = next(
        (m for m in [cfg.llm, "qwen2.5:3b", "llama3.2:latest", "qwen3:4b-instruct"] if m in models),
        None,
    )
    if not model:
        model = "qwen2.5:3b"
        subprocess.run([exe, "pull", model], check=True)
    change_settings({"llm": model})
    print("Local models are ready:", whisper, "and", model)


if __name__ == "__main__":
    main()
