import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from apps import __codex_usage as usage
from apps import codex_5h, codex_weekly, eur_cny
from scripts import codex_usage_exporter as exporter


NOW = 1791064800


def limits_result():
    return {"rateLimitsByLimitId": {"codex": {
        "limitId": "codex",
        "primary": {"usedPercent": 15, "windowDurationMins": 300, "resetsAt": NOW + 18000},
        "secondary": {"usedPercent": 10, "windowDurationMins": 10080, "resetsAt": NOW + 604800},
    }}, "accountId": "private-account", "other": "private-data"}


class CodexUsageTests(unittest.TestCase):
    def payloads(self, snapshot):
        with patch.object(usage.Path, "read_text", return_value=json.dumps(snapshot)), patch.object(usage.time, "time", return_value=NOW), patch.dict(os.environ, {"CODEX_USAGE_MAX_AGE": "180"}):
            return codex_5h.run(), codex_weekly.run()

    def test_requested_icons_labels_and_remaining_percent(self):
        five_hour, weekly = self.payloads(usage.make_snapshot(limits_result(), now=NOW))
        self.assertEqual(five_hour, {"name": "codex_5h", "icon": 52649, "text": "85% 5H", "color": "#FFFFFF"})
        self.assertEqual(weekly, {"name": "codex_weekly", "icon": 52649, "text": "90% WK", "color": "#FFFFFF"})

    def test_snapshot_excludes_private_fields_and_prefers_codex_bucket(self):
        data = limits_result()
        data["rateLimits"] = {"primary": {"usedPercent": 99}}
        data["rateLimitsByLimitId"]["other"] = {"primary": {"usedPercent": 100}}
        snapshot = usage.make_snapshot(data, now=NOW)
        self.assertEqual(set(snapshot), {"updated_at", "windows"})
        self.assertEqual(snapshot["windows"][0]["usedPercent"], 15)
        self.assertNotIn("private", json.dumps(snapshot))
        self.assertEqual(set(snapshot["windows"][0]), {"usedPercent", "windowDurationMins", "resetsAt"})

    def test_legacy_response_and_missing_codex_bucket(self):
        bucket = limits_result()["rateLimitsByLimitId"]["codex"]
        self.assertEqual(len(usage.make_snapshot({"rateLimits": bucket})["windows"]), 2)
        with self.assertRaises(ValueError):
            usage.make_snapshot({"rateLimitsByLimitId": {"other": bucket}, "rateLimits": bucket})

    def test_window_length_identifies_weekly_not_field_position(self):
        snapshot = usage.make_snapshot(limits_result(), now=NOW)
        snapshot["windows"].reverse()
        five_hour, weekly = self.payloads(snapshot)
        self.assertEqual(five_hour["text"], "85% 5H")
        self.assertEqual(weekly["text"], "90% WK")

    def test_stale_future_and_missing_snapshots_are_unavailable(self):
        for updated in (NOW - 181, NOW + 31, None, True):
            snapshot = usage.make_snapshot(limits_result(), now=NOW)
            snapshot["updated_at"] = updated
            with self.subTest(updated=updated), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                five_hour, weekly = self.payloads(snapshot)
            self.assertEqual(five_hour["text"], "N/A 5H")
            self.assertEqual(weekly["text"], "N/A WK")
        for error in (FileNotFoundError(), PermissionError()):
            with patch.object(usage.Path, "read_text", side_effect=error), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                self.assertEqual(codex_5h.run()["text"], "N/A 5H")

    def test_invalid_used_percent_never_becomes_full_quota(self):
        for value in (None, True, "15", float("nan"), float("inf")):
            snapshot = usage.make_snapshot(limits_result(), now=NOW)
            snapshot["windows"][0]["usedPercent"] = value
            with self.subTest(value=value), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                five_hour, weekly = self.payloads(snapshot)
            self.assertEqual(five_hour["text"], "N/A 5H")
            self.assertEqual(weekly["text"], "90% WK")

    def test_reset_or_missing_windows_are_unavailable(self):
        snapshot = usage.make_snapshot(limits_result(), now=NOW)
        snapshot["windows"][0]["resetsAt"] = NOW
        snapshot["windows"][1]["windowDurationMins"] = 60
        with self.assertLogs("AwtrixDispatcher", level="WARNING"):
            five_hour, weekly = self.payloads(snapshot)
        self.assertEqual(five_hour["text"], "N/A 5H")
        self.assertEqual(weekly["text"], "N/A WK")

    def test_clamping_zero_and_full_remaining_quota(self):
        for used, text in ((0, "100% 5H"), (100, "0% 5H"), (101, "0% 5H"), (-1, "100% 5H")):
            snapshot = usage.make_snapshot(limits_result(), now=NOW)
            snapshot["windows"][0]["usedPercent"] = used
            with self.subTest(used=used):
                self.assertEqual(self.payloads(snapshot)[0]["text"], text)


class ExchangeRateTests(unittest.TestCase):
    def quote(self, rate=7.5252, timestamp=NOW, currency="CNY", symbol="EURCNY=X"):
        return {"chart": {"error": None, "result": [{"meta": {
            "symbol": symbol, "currency": currency,
            "regularMarketPrice": rate, "regularMarketTime": timestamp,
        }}]}}

    def run_quote(self, data):
        response = Mock()
        response.json.return_value = data
        with patch.object(eur_cny.requests, "get", return_value=response) as get, patch.object(eur_cny.time, "time", return_value=NOW):
            payload = eur_cny.run()
        self.assertEqual(get.call_args.kwargs["timeout"], 10)
        response.raise_for_status.assert_called_once()
        return payload

    def test_icon_pair_direction_and_decimal_format(self):
        for rate, text in ((7.5252, "7.53"), (7.5, "7.5"), (7.0, "7")):
            with self.subTest(rate=rate):
                self.assertEqual(self.run_quote(self.quote(rate)), {"name": "eur_cny", "icon": 21150, "text": text})

    def test_weekend_quote_is_accepted_but_stale_quote_is_not(self):
        self.assertEqual(self.run_quote(self.quote(timestamp=NOW - 2 * 86400))["text"], "7.53")
        for timestamp in (NOW - 4 * 86400 - 1, NOW + 301, None, True, float("nan")):
            with self.subTest(timestamp=timestamp), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                self.assertEqual(self.run_quote(self.quote(timestamp=timestamp))["text"], "FX ERROR")

    def test_invalid_pair_price_and_response_display_error(self):
        cases = [self.quote(currency="EUR"), self.quote(symbol="CNYEUR=X"), self.quote(rate=0), self.quote(rate=-1), self.quote(rate=0.0001), self.quote(rate="1e100"), self.quote(rate=None), self.quote(rate="NaN"), self.quote(rate="Infinity"), {}, {"chart": {"result": None}}, {"chart": {"error": {"code": "Not Found"}}}]
        for data in cases:
            with self.subTest(data=data), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                payload = self.run_quote(data)
            self.assertEqual(payload["text"], "FX ERROR")
            self.assertEqual(payload["color"], "#FF0000")

    def test_network_and_json_failures_display_error(self):
        for error in (requests.Timeout(), requests.HTTPError(), ValueError("bad JSON")):
            with self.subTest(error=type(error).__name__), patch.object(eur_cny.requests, "get", side_effect=error), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                self.assertEqual(eur_cny.run()["text"], "FX ERROR")


class ExporterTests(unittest.TestCase):
    def test_snapshot_is_atomic_and_last_success_survives_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "quota.json"
            with patch.object(exporter, "read_rate_limits", return_value=limits_result()):
                exporter.export_usage("codex", output)
            previous = output.read_text()
            self.assertEqual(len(json.loads(previous)["windows"]), 2)
            self.assertNotIn("private", previous)
            with patch.object(exporter, "read_rate_limits", side_effect=TimeoutError()), self.assertRaises(TimeoutError):
                exporter.export_usage("codex", output)
            self.assertEqual(output.read_text(), previous)
            self.assertEqual(list(Path(folder).iterdir()), [output])

    def test_rpc_handles_notifications_and_initialization(self):
        fake_server = """import json, sys
for line in sys.stdin:
    request = json.loads(line)
    if request.get('method') == 'initialize':
        result = {'ready': True}
    elif request.get('method') == 'account/rateLimits/read':
        result = {'rateLimits': {'limitId': 'codex', 'primary': None}}
    else:
        continue
    print(json.dumps({'method': 'notification', 'params': {}}), flush=True)
    print(json.dumps({'id': request['id'], 'result': result}), flush=True)
"""
        real_popen = subprocess.Popen
        def start_fake(arguments, **kwargs):
            self.assertEqual(arguments, ["codex-test", "app-server", "--listen", "stdio://"])
            return real_popen([sys.executable, "-u", "-c", fake_server], **kwargs)
        with patch.object(exporter.subprocess, "Popen", side_effect=start_fake):
            result = exporter.read_rate_limits("codex-test")
        self.assertEqual(result["rateLimits"]["limitId"], "codex")

    def test_refresh_loop_recovers_from_failure_and_keeps_interval(self):
        with patch.object(exporter, "export_usage", side_effect=[TimeoutError(), {"windows": []}]) as export, patch.object(exporter.time, "monotonic", side_effect=[0, 5, 60, 61]), patch.object(exporter.time, "sleep", side_effect=[None, KeyboardInterrupt]) as sleep, self.assertLogs("CodexUsageExporter", level="WARNING"):
            with self.assertRaises(KeyboardInterrupt):
                exporter.watch_usage("codex", "/data/quota.json", 60)
        self.assertEqual(export.call_count, 2)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [55, 59])


if __name__ == "__main__":
    unittest.main()
