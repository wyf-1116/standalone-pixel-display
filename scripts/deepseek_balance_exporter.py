"""Fetch the DeepSeek account balance and publish a credential-free shared snapshot."""

import argparse
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import time

import requests


PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))
from apps.__deepseek_balance import BALANCE_URL, DEFAULT_BALANCE_FILE, make_snapshot


logger = logging.getLogger("DeepSeekBalanceExporter")


def fetch_balance(api_key):
    response = requests.get(
        BALANCE_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=10,
    )
    response.raise_for_status()
    return make_snapshot(response.json())


def export_balance(api_key, output):
    snapshot = fetch_balance(api_key)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(snapshot, temporary, allow_nan=False)
            temporary.write("\n")
        # The snapshot contains only availability, total balances and an update timestamp.
        temporary_path.chmod(0o644)
        temporary_path.replace(output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    logger.info("Updated DeepSeek balance snapshot.")
    return snapshot


def watch_balance(api_key, output, interval):
    """Retry after network/API failures while the consumer rejects stale snapshots."""
    while True:
        started = time.monotonic()
        try:
            export_balance(api_key, output)
        except (OSError, ValueError, RuntimeError, requests.RequestException) as exc:
            logger.warning("DeepSeek balance refresh failed (%s). Check DEEPSEEK_API_KEY and network access.", type(exc).__name__)
        time.sleep(max(0, interval - (time.monotonic() - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="Continuously refresh the balance snapshot")
    parser.add_argument("--interval", type=int, default=300, help="Refresh interval in seconds")
    parser.add_argument("--output", type=Path, default=DEFAULT_BALANCE_FILE)
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("--interval must be positive")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key or api_key == "your_deepseek_api_key_here":
        logger.error("DEEPSEEK_API_KEY is not configured for the deepseek-balance service.")
        return 1

    try:
        if args.watch:
            watch_balance(api_key, args.output, args.interval)
        else:
            export_balance(api_key, args.output)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError, requests.RequestException) as exc:
        logger.error("DeepSeek balance refresh failed (%s).", type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
