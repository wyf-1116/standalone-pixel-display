from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging
import time

import requests


logger = logging.getLogger("AwtrixDispatcher")
QUOTE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/EURCNY=X"


def get_exchange_rate():
    try:
        response = requests.get(
            QUOTE_URL,
            params={"interval": "1m", "range": "1d"},
            headers={"User-Agent": "StandalonePixelDisplay/1.0"},
            timeout=10,
        )
        response.raise_for_status()
        chart = response.json()["chart"]
        if chart.get("error") is not None:
            raise ValueError("Quote provider returned an error")
        meta = chart["result"][0]["meta"]
        if meta.get("symbol") != "EURCNY=X" or meta.get("currency") != "CNY":
            raise ValueError("Unexpected currency pair")
        rate = Decimal(str(meta["regularMarketPrice"]))
        quote_time = meta["regularMarketTime"]
        # FX markets close over weekends; accept the latest quote for up to four days.
        if isinstance(quote_time, bool) or not isinstance(quote_time, (int, float)) or not -300 <= time.time() - quote_time <= 4 * 86400:
            raise ValueError("Quote timestamp is invalid or stale")
        if not rate.is_finite() or rate <= 0:
            raise ValueError("Invalid exchange rate")
        rate = rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if rate <= 0:
            raise ValueError("Exchange rate rounds to zero")
        return rate
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError, InvalidOperation) as exc:
        logger.warning("EUR/CNY quote unavailable (%s).", type(exc).__name__)
        return None


def run():
    payload = {"name": "eur_cny", "icon": 21150}
    rate = get_exchange_rate()
    if rate is None:
        payload.update(text="FX ERROR", color="#FF0000")
    else:
        payload["text"] = format(rate, "f").rstrip("0").rstrip(".")
    return payload
