from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import logging
import math
import os
from pathlib import Path
import time


logger = logging.getLogger("AwtrixDispatcher")
DEFAULT_BALANCE_FILE = Path(__file__).resolve().parent.parent / "logs" / "deepseek_balance.json"
BALANCE_URL = "https://api.deepseek.com/user/balance"
ICON_ID = 77050
CURRENCY = "CNY"
CURRENCY_SYMBOL = "¥"


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_amount(value):
    if not isinstance(value, str):
        raise ValueError("Invalid balance amount")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid balance amount") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid balance amount")
    return amount


def make_snapshot(result, now=None):
    """Keep only displayable DeepSeek balance fields, without account or auth data."""
    if not isinstance(result, dict):
        raise ValueError("Invalid balance response")
    is_available = result.get("is_available")
    if not isinstance(is_available, bool):
        raise ValueError("Balance availability is missing")

    infos = result.get("balance_infos")
    if not isinstance(infos, list):
        raise ValueError("Balance infos are missing")

    total_balance = None
    for info in infos:
        if not isinstance(info, dict):
            raise ValueError("Invalid balance entry")
        if info.get("currency") != CURRENCY:
            continue
        if total_balance is not None:
            raise ValueError("Duplicate CNY balance")
        total_balance = parse_amount(info.get("total_balance"))

    if total_balance is None:
        raise ValueError("CNY balance is missing")
    return {
        "updated_at": time.time() if now is None else now,
        "is_available": is_available,
        "currency": CURRENCY,
        "total_balance": format(total_balance, "f"),
    }


def format_balance(amount):
    rounded = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{CURRENCY_SYMBOL}{rounded:.2f}"


def balance_payload():
    payload = {"name": "deepseek_balance", "icon": ICON_ID, "text": "DS N/A", "color": "#FF0000"}
    try:
        path = Path(os.getenv("DEEPSEEK_BALANCE_FILE", str(DEFAULT_BALANCE_FILE)))
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        now = time.time()
        max_age = int(os.getenv("DEEPSEEK_BALANCE_MAX_AGE", "600"))
        updated_at = snapshot.get("updated_at")
        if not is_number(updated_at) or max_age <= 0 or not -30 <= now - updated_at <= max_age:
            raise ValueError("Balance snapshot is stale")

        is_available = snapshot.get("is_available")
        if (
            not isinstance(is_available, bool)
            or snapshot.get("currency") != CURRENCY
            or "total_balance" not in snapshot
        ):
            raise ValueError("Balance snapshot is invalid")

        amount = parse_amount(snapshot.get("total_balance"))
        payload.update(
            text=format_balance(amount),
            color="#FFFFFF" if is_available else "#FF0000",
        )
        return payload
    except (OSError, ValueError, TypeError, AttributeError, InvalidOperation) as exc:
        logger.warning("deepseek_balance unavailable (%s).", type(exc).__name__)
        return payload
