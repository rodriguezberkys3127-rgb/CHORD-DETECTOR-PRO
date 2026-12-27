"""Arranque: servidor local + ventana propia de Edge o Chrome (modo aplicación)."""
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from chordpro import config
from chordpro.server import State, make_server


def find_browser():
    if sys.platform == "win32":
        roots = [os.environ.get(v) for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
        for tail in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for root in roots:
                if root and (Path(root) / tail).is_file():
                    return str(Path(root) / tail)
    for name in ("google-chrome", "chromium", "chromium-browser", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def window_args(win):
    w, h = max(600, min(win.get("w") or 900, 7680)), max(420, min(win.get("h") or 550, 4320))
    args = [f"--window-size={w},{h}"]
    x, y = win.get("x"), win.get("y")
    if isinstance(x, int) and isinstance(y, int) and -10000 < x < 10000 and -100 < y < 10000:
        args.append(f"--window-position={x},{y}")
    return args


def main():
    logging.basicConfig(filename=config.data_dir() / "app.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    state = State()
    server = make_server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/#t={state.token}"
    if "--print-url" in sys.argv:
        print(url, flush=True)
    browser = None if "--no-window" in sys.argv else find_browser()
    try:
        if browser:
            started = time.time()
            subprocess.run([browser, f"--app={url}", f"--user-data-dir={config.data_dir() / 'ventana'}",
                            "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
                            *window_args(config.load()["window"])])
            if time.time() - started > 8:
                return
        elif "--no-window" not in sys.argv:
            webbrowser.open(url)
        # sin proceso propio que vigilar: salir cuando la página deje de responder
        state.last_seen = time.time()
        while time.time() - state.last_seen < 180:
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        state.close()


if __name__ == "__main__":
    main()
