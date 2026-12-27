"""Preferencias persistentes y carpetas de datos."""
import json
import os
import sys
from pathlib import Path

DEFAULTS = {
    "window": {"x": None, "y": None, "w": 900, "h": 550},
    "sensitivity": 50,
    "volume": 0.8,
    "last_dir": "",
}


def data_dir() -> Path:
    env = os.environ.get("CHORDPRO_DATA")
    if env:
        base = Path(env)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home())) / "ChordDetectorPro"
    else:
        base = Path.home() / ".chorddetectorpro"
    base.mkdir(parents=True, exist_ok=True)
    return base


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        stored = json.loads((data_dir() / "config.json").read_text("utf-8"))
        for key, value in stored.items():
            if key in cfg and isinstance(value, type(cfg[key])):
                cfg[key] = value
    except (OSError, ValueError, AttributeError):
        pass
    return cfg


def save(cfg: dict) -> None:
    target = data_dir() / "config.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), "utf-8")
    os.replace(tmp, target)
