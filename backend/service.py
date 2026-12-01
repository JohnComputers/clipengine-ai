import contextlib
import os
import threading
import time

import uvicorn

from .core import DATA, PORT, load_json, quietly_unlink, uid, write_json


def main():
    state = DATA / "configuration" / "server.json"
    stop = DATA / "configuration" / "stop.json"
    ident = uid()
    server = uvicorn.Server(
        uvicorn.Config(
            "backend.app:app",
            host="127.0.0.1",
            port=PORT,
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=10,
        )
    )

    def watch():
        while not server.started and not server.should_exit:
            time.sleep(0.25)
        if server.should_exit:
            return
        write_json(state, {"pid": os.getpid(), "instance": ident, "port": PORT})
        while not server.should_exit:
            try:
                if stop.is_file() and load_json(stop).get("instance") == ident:
                    quietly_unlink(stop)
                    server.should_exit = True
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.4)

    threading.Thread(target=watch, daemon=True).start()
    try:
        server.run()
    finally:
        with contextlib.suppress(OSError, ValueError):
            if state.is_file() and load_json(state).get("instance") == ident:
                quietly_unlink(state)


if __name__ == "__main__":
    main()
