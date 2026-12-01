import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REAL_DATA = Path(os.environ.get("CLIPENGINE_DATA", ROOT / "data"))
scratch = tempfile.TemporaryDirectory(prefix="clipengine-test-", ignore_cleanup_errors=True)
os.environ["CLIPENGINE_DATA"] = scratch.name
if (REAL_DATA / "models/faster-whisper-small/model.bin").is_file():
    os.environ.setdefault(
        "CLIPENGINE_WHISPER_MODEL", str(REAL_DATA / "models/faster-whisper-small")
    )
if (REAL_DATA / "models/minilm/tokenizer.json").is_file():
    os.environ.setdefault("CLIPENGINE_MINILM", str(REAL_DATA / "models/minilm"))
from backend.core import init

init()


def pytest_addoption(parser):
    parser.addoption(
        "--pipeline",
        action="store_true",
        help="Run the complete offline speech, language, render and QA pipeline.",
    )
    parser.addoption(
        "--vertical",
        action="store_true",
        help="Render every portrait layout and check caption pixel bounds.",
    )


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "pipeline" in item.keywords and not config.getoption("--pipeline"):
            item.add_marker(
                pytest.mark.skip(reason="Pass --pipeline to run the local model integration test.")
            )
        if "vertical" in item.keywords and not config.getoption("--vertical"):
            item.add_marker(
                pytest.mark.skip(reason="Pass --vertical to render the portrait-layout matrix.")
            )
