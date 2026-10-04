import json
import logging
import math
import os
from pathlib import Path
import time


logger = logging.getLogger("AwtrixDispatcher")
DEFAULT_USAGE_FILE = Path(__file__).resolve().parent.parent / "logs" / "codex_usage.json"


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def make_snapshot(result, now=None):
    """Keep only quota windows from the Codex bucket, without account or auth data."""
    if not isinstance(result, dict):
        raise ValueError("Invalid quota response")
    buckets = result.get("rateLimitsByLimitId")
    bucket = buckets.get("codex") if isinstance(buckets, dict) and buckets else result.get("rateLimits")
    if not isinstance(bucket, dict) or bucket.get("limitId") not in (None, "codex"):
        raise ValueError("Codex quota bucket is unavailable")
    windows = []
    for key in ("primary", "secondary"):
        window = bucket.get(key)
        if isinstance(window, dict):
            windows.append({field: window.get(field) for field in ("usedPercent", "windowDurationMins", "resetsAt")})
    return {"updated_at": time.time() if now is None else now, "windows": windows}


def usage_payload(name, window_minutes, label):
    payload = {"name": name, "icon": 52649, "text": f"N/A {label}", "color": "#FF0000"}
    try:
        path = Path(os.getenv("CODEX_USAGE_FILE", str(DEFAULT_USAGE_FILE)))
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        now = time.time()
        max_age = int(os.getenv("CODEX_USAGE_MAX_AGE", "180"))
        updated_at = snapshot.get("updated_at")
        if not is_number(updated_at) or max_age <= 0 or not -30 <= now - updated_at <= max_age:
            raise ValueError("Quota snapshot is stale")
        windows = snapshot.get("windows")
        if not isinstance(windows, list):
            raise ValueError("Quota windows are missing")
        for window in windows:
            if not isinstance(window, dict) or window.get("windowDurationMins") != window_minutes:
                continue
            used = window.get("usedPercent")
            resets_at = window.get("resetsAt")
            if not is_number(used) or not is_number(resets_at) or resets_at <= now:
                raise ValueError("Quota window is unavailable or has reset")
            remaining = math.floor(max(0, min(100, 100 - used)) + 0.5)
            payload.update(text=f"{remaining}% {label}", color="#FFFFFF")
            return payload
        raise ValueError("Requested quota window is missing")
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        logger.warning("%s unavailable (%s).", name, type(exc).__name__)
        return payload
