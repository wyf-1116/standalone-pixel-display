"""Read Codex quota through app-server and publish a credential-free shared snapshot."""

import argparse
import json
import logging
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import sys
import tempfile
import time


PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))
from apps.__codex_usage import DEFAULT_USAGE_FILE, make_snapshot


logger = logging.getLogger("CodexUsageExporter")


def read_rate_limits(codex_binary):
    with subprocess.Popen(
        [codex_binary, "app-server", "--listen", "stdio://"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        buffer = b""

        def rpc(request):
            nonlocal buffer
            process.stdin.write((json.dumps(request) + "\n").encode())
            process.stdin.flush()
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    message = json.loads(line)
                    if not isinstance(message, dict):
                        raise RuntimeError("Invalid Codex RPC response")
                    if message.get("id") != request["id"]:
                        continue
                    if "error" in message or "result" not in message:
                        raise RuntimeError("Codex quota request was rejected")
                    return message["result"]
                if selector.select(max(0, deadline - time.monotonic())):
                    data = os.read(process.stdout.fileno(), 65536)
                    if not data:
                        raise RuntimeError("Codex app-server exited")
                    buffer += data
            raise TimeoutError("Codex quota request timed out")

        try:
            rpc({"id": 1, "method": "initialize", "params": {
                "clientInfo": {"name": "pixel_display", "title": "Standalone Pixel Display", "version": "1.0"}
            }})
            process.stdin.write(b'{"method":"initialized"}\n')
            process.stdin.flush()
            return rpc({"id": 2, "method": "account/rateLimits/read"})
        finally:
            selector.close()
            process.stdin.close()
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def export_usage(codex_binary, output):
    snapshot = make_snapshot(read_rate_limits(codex_binary))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(snapshot, temporary, allow_nan=False)
            temporary.write("\n")
        # The snapshot contains only usage percentages and reset timestamps.
        temporary_path.chmod(0o644)
        temporary_path.replace(output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    logger.info("Updated quota snapshot with %d windows.", len(snapshot["windows"]))
    return snapshot


def watch_usage(codex_binary, output, interval):
    """Retry after login/network failures while the consumer rejects stale snapshots."""
    while True:
        started = time.monotonic()
        try:
            export_usage(codex_binary, output)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            logger.warning("Quota refresh failed (%s). Check Codex login and network access.", type(exc).__name__)
        time.sleep(max(0, interval - (time.monotonic() - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="Continuously refresh the quota snapshot")
    parser.add_argument("--interval", type=int, default=60, help="Refresh interval in seconds")
    parser.add_argument("--codex", default=shutil.which("codex"))
    parser.add_argument("--output", type=Path, default=DEFAULT_USAGE_FILE)
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("--interval must be positive")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    try:
        if not args.codex:
            raise RuntimeError("Codex CLI was not found")
        elif args.watch:
            watch_usage(args.codex, args.output, args.interval)
        else:
            export_usage(args.codex, args.output)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        logger.error("Quota refresh failed (%s). Check Codex login and CLI availability.", type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
