"""Where things live. Config ships with the code; data and caches go to folders set by the run (never committed here)."""
import json
import os
from pathlib import Path

CONFIG = Path(__file__).parent / "config"
DATA = Path(os.environ.get("ONISE_DATA", "data"))      # built sponsor lists and run outputs
CACHE = Path(os.environ.get("ONISE_CACHE", "cache"))   # downloads and lookups, kept between runs by the workflow cache
for _d in (DATA, CACHE):
    _d.mkdir(parents=True, exist_ok=True)  # a fresh runner has neither


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _finite(o):
    """NaN and Infinity aren't valid JSON for browsers; store them as null."""
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_finite(v) for v in o]
    return o


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_finite(obj), indent=1, ensure_ascii=False, allow_nan=False) + "\n")
