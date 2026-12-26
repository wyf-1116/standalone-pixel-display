import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from apps import __deepseek_balance as balance
from apps import deepseek_balance
from scripts import deepseek_balance_exporter as exporter


NOW = 1791064800


def balance_result(entries=None, available=True):
    if entries is None:
        entries = [
            {
                "currency": "CNY",
                "total_balance": "110.00",
                "granted_balance": "10.00",
                "topped_up_balance": "100.00",
            },
            {
                "currency": "USD",
                "total_balance": "12.50",
                "granted_balance": "0.00",
                "topped_up_balance": "12.50",
            },
        ]
    return {"is_available": available, "balance_infos": entries}


class DeepSeekSnapshotTests(unittest.TestCase):
    def test_snapshot_keeps_only_displayable_balance_fields(self):
        data = balance_result()
        data["private_account"] = "secret"
        data["balance_infos"][0]["private_detail"] = "secret"

        snapshot = balance.make_snapshot(data, now=NOW)

        self.assertEqual(
            snapshot,
            {
                "updated_at": NOW,
                "is_available": True,
                "currency": "CNY",
                "total_balance": "110.00",
            },
        )
        self.assertNotIn("secret", json.dumps(snapshot))

    def test_invalid_responses_are_rejected(self):
        cases = [
            None,
            {},
            {"is_available": True},
            {"is_available": True, "balance_infos": []},
            {"is_available": "true", "balance_infos": balance_result()["balance_infos"]},
            {"is_available": True, "balance_infos": "bad"},
            {"is_available": True, "balance_infos": [None]},
            {"is_available": True, "balance_infos": [{"currency": "EUR", "total_balance": "1.00"}]},
            {"is_available": True, "balance_infos": [{"currency": "CNY"}]},
            {"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "1.00"}, {"currency": "CNY", "total_balance": "2.00"}]},
            {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "12.50"}]},
        ]
        invalid_amounts = ("-1.00", "NaN", "Infinity", "not a number", 1.0, None, True)
        cases.extend(
            {"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": value}]}
            for value in invalid_amounts
        )

        for data in cases:
            with self.subTest(data=data), self.assertRaises(ValueError):
                balance.make_snapshot(data, now=NOW)


class DeepSeekDisplayTests(unittest.TestCase):
    def payload(self, snapshot=None, raw=None, max_age="600", missing=False):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "deepseek_balance.json"
            if raw is not None:
                path.write_text(raw, encoding="utf-8")
            elif snapshot is not None:
                path.write_text(json.dumps(snapshot), encoding="utf-8")
            with patch.dict(
                os.environ,
                {"DEEPSEEK_BALANCE_FILE": str(path), "DEEPSEEK_BALANCE_MAX_AGE": max_age},
            ), patch.object(balance.time, "time", return_value=NOW):
                if missing:
                    path.unlink(missing_ok=True)
                return deepseek_balance.run()

    def test_payload_formats_cny_total_as_two_decimals(self):
        snapshot = balance.make_snapshot(balance_result(), now=NOW)

        self.assertEqual(
            self.payload(snapshot),
            {"name": "deepseek_balance", "icon": 77050, "text": "¥110.00", "color": "#FFFFFF"},
        )

    def test_insufficient_account_balance_is_red_but_still_visible(self):
        snapshot = balance.make_snapshot(balance_result(available=False), now=NOW)
        payload = self.payload(snapshot)
        self.assertEqual(payload["text"], "¥110.00")
        self.assertEqual(payload["color"], "#FF0000")

    def test_missing_stale_future_and_invalid_snapshots_show_error(self):
        stale = balance.make_snapshot(balance_result(), now=NOW)
        stale["updated_at"] = NOW - 601
        cases = [
            ("stale", {"snapshot": stale}),
            ("future", {"snapshot": balance.make_snapshot(balance_result(), now=NOW + 31)}),
            ("zero_max_age", {"snapshot": balance.make_snapshot(balance_result(), now=NOW), "max_age": "0"}),
            ("bad_json", {"raw": "{"}),
            ("missing_currency", {"snapshot": {"updated_at": NOW, "is_available": True, "total_balance": "110.00"}}),
            ("wrong_currency", {"snapshot": {"updated_at": NOW, "is_available": True, "currency": "USD", "total_balance": "12.50"}}),
            ("legacy_shape", {"snapshot": {"updated_at": NOW, "is_available": True, "balances": {"CNY": "110.00"}}}),
            ("bad_amount", {"snapshot": {"updated_at": NOW, "is_available": True, "currency": "CNY", "total_balance": "NaN"}}),
            ("missing", {"missing": True}),
        ]
        for name, arguments in cases:
            with self.subTest(case=name), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                payload = self.payload(**arguments)
            self.assertEqual(
                payload,
                {"name": "deepseek_balance", "icon": 77050, "text": "DS N/A", "color": "#FF0000"},
            )


class DeepSeekExporterTests(unittest.TestCase):
    def test_fetch_uses_bearer_auth_timeout_and_atomically_writes_snapshot(self):
        response = Mock()
        response.json.return_value = balance_result()
        with tempfile.TemporaryDirectory() as folder, patch.object(
            exporter.requests, "get", return_value=response
        ) as get, patch.object(balance.time, "time", return_value=NOW):
            output = Path(folder) / "deepseek_balance.json"
            snapshot = exporter.export_balance("sk-test-secret", output)
            written = output.read_text(encoding="utf-8")
            files = list(output.parent.iterdir())

        get.assert_called_once_with(
            "https://api.deepseek.com/user/balance",
            headers={"Authorization": "Bearer sk-test-secret"},
            timeout=10,
        )
        response.raise_for_status.assert_called_once()
        self.assertEqual(json.loads(written), snapshot)
        self.assertEqual(snapshot["updated_at"], NOW)
        self.assertEqual(files, [output])

    def test_failed_refresh_preserves_previous_snapshot(self):
        snapshot = balance.make_snapshot(balance_result(), now=NOW)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "deepseek_balance.json"
            with patch.object(exporter, "fetch_balance", return_value=snapshot):
                exporter.export_balance("sk-test-secret", output)
            previous = output.read_text(encoding="utf-8")
            with patch.object(exporter, "fetch_balance", side_effect=requests.Timeout("sk-test-secret")):
                with self.assertRaises(requests.Timeout):
                    exporter.export_balance("sk-test-secret", output)
            self.assertEqual(output.read_text(encoding="utf-8"), previous)
            self.assertEqual(list(Path(folder).iterdir()), [output])

    def test_refresh_loop_retries_without_logging_the_key(self):
        with patch.object(
            exporter, "export_balance", side_effect=[requests.Timeout("sk-test-secret"), {"total_balance": "1.00"}]
        ) as export, patch.object(exporter.time, "monotonic", side_effect=[0, 5, 300, 301]), patch.object(
            exporter.time, "sleep", side_effect=[None, KeyboardInterrupt]
        ) as sleep, self.assertLogs("DeepSeekBalanceExporter", level="WARNING") as logs:
            with self.assertRaises(KeyboardInterrupt):
                exporter.watch_balance("sk-test-secret", "/data/deepseek_balance.json", 300)

        self.assertEqual(export.call_count, 2)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [295, 299])
        self.assertNotIn("sk-test-secret", " ".join(logs.output))


if __name__ == "__main__":
    unittest.main()
