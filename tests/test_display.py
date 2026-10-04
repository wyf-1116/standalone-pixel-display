import logging
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

with patch("logging.handlers.RotatingFileHandler", return_value=logging.NullHandler()):
    import main

from apps import ns_disruptions, rain_forecast, weather


class WeatherTests(unittest.TestCase):
    def test_weather_request_and_payload(self):
        response = Mock()
        response.json.return_value = {
            "main": {"temp": 12.6}, "weather": [{"icon": "10d"}]
        }
        with patch.object(weather, "WEATHER_API_KEY", "test-key"), patch.object(
            weather.requests, "get", return_value=response
        ) as get:
            payload = weather.run()
        self.assertEqual(payload["text"], "13\u00b0C")
        self.assertEqual(payload["icon"], "72")
        self.assertEqual(get.call_args.args[0], "https://api.openweathermap.org/data/2.5/weather")
        self.assertEqual(get.call_args.kwargs["timeout"], 10)
        self.assertEqual(get.call_args.kwargs["params"]["appid"], "test-key")
        response.raise_for_status.assert_called_once()

    def test_request_failures_do_not_expose_key(self):
        for error in (requests.Timeout("url?appid=secret"), requests.HTTPError("appid=secret"), ValueError("invalid JSON")):
            with self.subTest(error=type(error).__name__), patch.object(
                weather.requests, "get", side_effect=error
            ), self.assertLogs("AwtrixDispatcher", level="ERROR") as logs:
                self.assertIsNone(weather.get_weather())
            self.assertNotIn("secret", " ".join(logs.output))


class RainTests(unittest.TestCase):
    def test_first_rain_and_dry_forecasts(self):
        self.assertEqual(rain_forecast.parse_rain_data("000|23:55\r\n120|00:00\r\n150|00:05\r\n"), (120, "00:00"))
        self.assertEqual(rain_forecast.parse_rain_data("000|12:00\n000|12:05"), (0, None))

    def test_missing_or_malformed_forecast_is_an_error(self):
        cases = (None, "", "  ", "<html>error</html>", "oops|12:00", "120|25:00", "120|12:00|extra", "256|12:00", "-10|12:00", "120|1:00", "120|12:00\nbroken", "000|12:00\nbroken")
        for data in cases:
            with self.subTest(data=data), patch.object(
                rain_forecast, "get_rain_data", return_value=data
            ), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                payload = rain_forecast.run()
            self.assertEqual(payload["text"], "RAIN ERROR")
            self.assertEqual(payload["color"], "#FF0000")

    def test_display_intensity_boundaries(self):
        for intensity, icon in ((1, 63076), (109, 63076), (110, 63077), (139, 63077), (140, 63078), (255, 63078)):
            with self.subTest(intensity=intensity), patch.object(
                rain_forecast, "get_rain_data", return_value=f"{intensity:03d}|12:05"
            ):
                payload = rain_forecast.run()
            self.assertEqual(payload["text"], "12:05")
            self.assertEqual(payload["icon"], icon)
        with patch.object(rain_forecast, "get_rain_data", return_value="000|12:00"):
            self.assertEqual(rain_forecast.run()["text"], "DRY")

    def test_network_timeout_displays_error(self):
        with patch.object(rain_forecast.requests, "get", side_effect=requests.Timeout) as get, self.assertLogs("AwtrixDispatcher", level="WARNING"):
            self.assertEqual(rain_forecast.run()["text"], "RAIN ERROR")
        self.assertEqual(get.call_args.kwargs["timeout"], 10)


class NSTests(unittest.TestCase):
    def test_supported_responses(self):
        for data, text in (([], "GOEDE REIS"), ({"disruptions": []}, "GOEDE REIS"), ([{"id": "a"}], "1 DSRP"), ({"disruptions": [{"id": "a"}, {"id": "b"}]}, "2 DSRP")):
            with self.subTest(data=data), patch.object(ns_disruptions, "get_disruptions", return_value=data):
                payload = ns_disruptions.run()
            self.assertEqual(payload["text"], text)
            self.assertEqual(payload["color"], "#00FF00" if text == "GOEDE REIS" else "#FF0000")

    def test_invalid_responses_never_claim_clear_travel(self):
        for data in (None, {}, {"error": "unavailable"}, {"disruptions": None}, {"disruptions": {}}, {"disruptions": "bad"}, "bad", [None]):
            with self.subTest(data=data), patch.object(ns_disruptions, "get_disruptions", return_value=data), self.assertLogs("AwtrixDispatcher", level="WARNING"):
                payload = ns_disruptions.run()
            self.assertEqual(payload["text"], "NS ERROR")
            self.assertEqual(payload["color"], "#FF0000")

    def test_network_timeout_displays_error(self):
        with patch.object(ns_disruptions, "NS_API_KEY", "test-key"), patch.object(ns_disruptions.requests, "get", side_effect=requests.Timeout) as get, self.assertLogs("AwtrixDispatcher", level="WARNING"):
            self.assertEqual(ns_disruptions.run()["text"], "NS ERROR")
        self.assertEqual(get.call_args.kwargs["timeout"], 10)


class DispatcherTests(unittest.TestCase):
    def test_device_request_has_timeout(self):
        payload = {"name": "weather", "text": "13C"}
        with patch.object(main, "AWTRIX_IP", "display.test"), patch.object(main.requests, "post") as post:
            main.send_to_awtrix(payload)
        post.assert_called_once_with("http://display.test/api/custom?name=weather", json=payload, timeout=10)
        post.return_value.raise_for_status.assert_called_once()

    def test_device_timeout_is_handled(self):
        with patch.object(main, "AWTRIX_IP", "display.test"), patch.object(main.requests, "post", side_effect=requests.Timeout), self.assertLogs("AwtrixDispatcher", level="ERROR"):
            main.send_to_awtrix({"name": "weather"})

    def test_modules_load_in_filename_order(self):
        modules = {
            "apps.weather": SimpleNamespace(run=Mock()),
            "apps.rain_forecast": SimpleNamespace(run=Mock()),
            "apps.helper": SimpleNamespace(run=None),
        }
        with patch.object(main.os, "listdir", return_value=["weather.py", "__init__.py", "notes.txt", "rain_forecast.py", "helper.py"]), patch.object(main.importlib, "import_module", side_effect=modules.__getitem__) as load:
            apps = main.load_apps()
        self.assertEqual(apps, [modules["apps.rain_forecast"], modules["apps.weather"]])
        self.assertEqual([call.args[0] for call in load.call_args_list], ["apps.helper", "apps.rain_forecast", "apps.weather"])

    def test_failed_app_does_not_stop_next_app(self):
        payload = {"name": "healthy", "text": "OK"}
        apps = [SimpleNamespace(__name__="broken", run=Mock(side_effect=RuntimeError("failed"))), SimpleNamespace(__name__="healthy", run=Mock(return_value=payload))]
        with patch.object(main, "AWTRIX_IP", "display.test"), patch.object(main, "load_apps", return_value=apps), patch.object(main, "send_to_awtrix") as send, patch.object(main.time, "sleep", side_effect=[None, None, KeyboardInterrupt]) as sleep, self.assertLogs("AwtrixDispatcher", level="ERROR"):
            with self.assertRaises(KeyboardInterrupt):
                main.main()
        send.assert_called_once_with(payload)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [main.APP_SWITCH_INTERVAL, main.APP_SWITCH_INTERVAL, main.UPDATE_INTERVAL])


if __name__ == "__main__":
    unittest.main()
