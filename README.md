# Standalone Pixel Display

For Synology DS1522 deployment, Codex login, and DeepSeek balance setup, follow [the Chinese GUI-only NAS guide](docs/SYNOLOGY.md). All NAS steps use File Station and Container Manager; SSH is not required or assumed.

A Python-based framework for displaying dynamic information (Weather, NS Disruptions, Rain Forecast, Chinese Calendar) on an AWTRIX 3 / Pixel Display.

## Features

- **Dynamic App Loading**: Automatically loads and cycles through scripts in the `apps/` directory.
- **Weather Integration**: Fetches real-time weather and temperature from OpenWeatherMap.
- **NS Disruptions**: Displays train disruption counts from the Dutch Railways (NS) API.
- **Rain Forecast**: Shows the first forecast rain time and intensity using Buienradar, or `DRY` if no rain is forecast.
- **Chinese Calendar**: Displays the lunar date as `MM-DD` (e.g. `08-25`) with icon `74462`.
- **Codex Quotas**: Displays remaining 5-hour and weekly account quotas with icon `52649` (`85% 5H`, `90% WK`).
- **DeepSeek Balance**: Displays the total DeepSeek API balance in CNY with icon `77050` (e.g. `¥110.00`).
- **EUR/CNY Quote**: Displays the latest CNY price of 1 EUR with icon `21150`, rounded to two decimals (e.g. `7.53`).
- **Docker Support**: Easy deployment using Docker and Docker Compose.

## Prerequisites

- [AWTRIX 3](https://blueforcer.github.io/awtrix3/) device or compatible.
- Python 3.9+
- API Keys:
  - [OpenWeatherMap](https://openweathermap.org/api) (for weather data)
  - [NS API Portal](https://apiportal.ns.nl/) (for train disruptions)
  - [DeepSeek Platform](https://platform.deepseek.com/) (for account balance)

## setup

### 1. Clone the repository
```bash
git clone git@github.com:wyf-1116/standalone-pixel-display.git
cd standalone-pixel-display
```

### 2. Configuration
Create a `.env` file in the root directory and add your configuration (see `.env.example` for reference).

#### Environment Variables Reference

| Variable | Description | Default |
| :--- | :--- | :--- |
| `AWTRIX_IP` | The IP address of your AWTRIX 3 device. | - |
| `TZ` | Container timezone, used for local calendar dates. | `Europe/Amsterdam` |
| `WEATHER_API_KEY` | Your OpenWeatherMap API key. | - |
| `CITY` | City name for weather data. | `London` |
| `COUNTRY_CODE` | ISO 3166-1 alpha-2 country code. | `GB` |
| `APP_SWITCH_INTERVAL` | Seconds to wait between app data pushes; does not control screen display duration. | `10` |
| `UPDATE_INTERVAL` | Additional seconds to wait after a full refresh cycle. | `300` |
| `NS_API_KEY` | Your NS Railway (Dutch Railways) API key. | - |
| `NS_STATION_CODE` | The station code for disruption monitoring (e.g., `ALMB`). | `ALMB` |
| `LAT` | Latitude for Buienradar rain forecast. | `52.38` |
| `LON` | Longitude for Buienradar rain forecast. | `5.27` |
| `CODEX_USAGE_FILE` | Credential-free quota snapshot path. Compose sets this to the shared volume. | `/app/codex-usage/codex_usage.json` in Compose; project `logs/codex_usage.json` for direct Python runs |
| `CODEX_USAGE_MAX_AGE` | Maximum age in seconds before a quota snapshot displays `N/A`. | `180` |
| `DEEPSEEK_BALANCE_FILE` | Credential-free balance snapshot path. Compose sets this to the shared volume. | `/app/deepseek-balance/deepseek_balance.json` in Compose; project `logs/deepseek_balance.json` for direct Python runs |
| `DEEPSEEK_BALANCE_MAX_AGE` | Maximum age in seconds before a balance snapshot displays `DS N/A`. | `600` |

Apps are loaded once at startup in filename order. Restart the service after adding or editing a module. AWTRIX manages screen rotation and display duration.

The DeepSeek API key is not stored in `.env`, because that file is passed to the main display container. Copy `.env.deepseek.example` to `.env.deepseek` and set `DEEPSEEK_API_KEY` there instead; only the `deepseek-balance` service reads that file.

With eight apps and the default intervals, each app refreshes approximately every `8 * 10 + 300 = 380` seconds, plus network request time. Requests use a 10-second timeout. Unavailable or invalid rain/NS data displays a red `RAIN ERROR`/`NS ERROR` message instead of a clear-weather or no-disruption message.

### 3. Running with Python
```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run the app
python main.py
```

### 4. Running with Docker

The same image runs three services: `pixel-display` fetches display data and sends it to AWTRIX; `codex-usage` refreshes account quotas every 60 seconds using the official Linux Codex CLI; `deepseek-balance` refreshes the DeepSeek balance every 300 seconds. All run on the NAS independently of any Mac or desktop app.

To build a `linux/amd64` image on a local or generic Docker host:

For Synology, use the [GUI-only NAS guide](docs/SYNOLOGY.md) instead of running the Docker commands in this README. The commands below are for local or generic Docker hosts; do not enable SSH on the NAS to use them.

```bash
docker buildx build --platform linux/amd64 --load -t standalone-pixel-display:nas-deepseek .
```

Before the first start, complete the one-time Codex login and create `.env.deepseek` as described below. Then start all three services:

```bash
docker compose up -d
```

To transfer a prebuilt image to another generic Docker host, export it here and load it there; also place this project's `docker-compose.yml`, `.env`, `.env.deepseek` and `apps/` in that project's directory:

```bash
# On the build computer
docker save -o standalone-pixel-display-nas-amd64.tar standalone-pixel-display:nas-deepseek

# On the other Docker host
docker load -i standalone-pixel-display-nas-amd64.tar
```

### 5. Codex login with Docker

The quota apps require the same ChatGPT account whose Codex limits you want to display. An OpenAI API key does not provide the subscription's 5-hour and weekly limits.

For Synology, open the `codex-usage` container's browser terminal in Container Manager as described in the [GUI-only NAS guide](docs/SYNOLOGY.md). On a generic Docker host, enable device code login in your ChatGPT security settings and run:

```bash
docker compose run --rm codex-usage codex login --device-auth
```

Open the link shown by Codex on your computer or phone and enter the one-time code. Credentials are saved to the persistent `codex-auth` volume, which is mounted only in the quota service. Codex manages token refresh. Do not delete this volume when recreating containers. If authentication is revoked or expires, repeat this login command. This uses the official [headless device authorization flow](https://developers.openai.com/codex/auth/#login-on-headless-devices).

The exporter calls the official [`account/rateLimits/read` App Server method](https://developers.openai.com/codex/app-server/) without creating a conversation or requesting a model response. It writes only quota percentages, window durations and reset timestamps to the `codex-usage` volume. The display service mounts this volume read-only and cannot read the login credentials. No credentials are baked into the image.

Quota display updates on the normal app cycle. It uses the `codex` bucket and identifies the 300-minute and 10080-minute windows by duration, not calendar dates. Before login, after a failed refresh, or when a quota window has expired, missing/stale data displays red `N/A 5H` / `N/A WK`. The refresher retries every minute without stopping the other apps.

On a generic Docker host, check login, refresh logs, and display logs with:

```bash
docker compose run --rm codex-usage codex login status
docker compose logs --tail 30 codex-usage
docker compose logs --tail 30 pixel-display
```

For direct Python runs outside Docker, install and sign in to Codex CLI, then run `python scripts/codex_usage_exporter.py --watch` alongside `python main.py`.

### 6. DeepSeek balance with Docker

The DeepSeek app uses the official [`GET /user/balance`](https://api-docs.deepseek.com/api/get-user-balance/) endpoint. Create an API key on [DeepSeek Platform](https://platform.deepseek.com/), copy `.env.deepseek.example` to `.env.deepseek` in the project directory, and replace the placeholder. On Synology, create and edit `.env.deepseek` with File Station as described in the [GUI-only NAS guide](docs/SYNOLOGY.md):

```dotenv
DEEPSEEK_API_KEY=sk-...
```

Keep this key out of `.env`: `pixel-display` loads `.env`, while `.env.deepseek` is passed only to the `deepseek-balance` container. That service queries the account, removes account and credential fields, and writes only `is_available`, the CNY `total_balance`, and an update timestamp to the `deepseek-balance` volume. The display container mounts that volume read-only and cannot read the API key.

The display shows the CNY `total_balance` returned by the API, rounded to two decimals and prefixed with `¥` (`¥110.00`). It does not convert currencies and ignores balance entries in other currencies. The separate EUR/CNY quote app and the Codex quota apps are unchanged. A balance the API marks unavailable is shown in red; missing, invalid, or stale data displays red `DS N/A`. On a generic Docker host, check the exporter and display logs with:

```bash
docker compose logs --tail 30 deepseek-balance
docker compose logs --tail 30 pixel-display
```

For direct Python runs outside Docker, set `DEEPSEEK_API_KEY` in the environment of the exporter only and run it alongside `main.py`:

```bash
DEEPSEEK_API_KEY=sk-... python scripts/deepseek_balance_exporter.py --watch --interval 300
python main.py
```

### 7. Exchange-rate data

The EUR/CNY app retrieves the latest `EURCNY=X` market quote from [Yahoo Finance](https://finance.yahoo.com/quote/EURCNY=X/) on each app cycle, without an API key. This is a market quote rather than a bank's retail conversion rate. Provider delays may apply. On weekends and market closures it displays the most recent quote; quotes older than four days and request failures display red `FX ERROR`. It rounds to two decimal places and omits trailing zeroes (`7.50` becomes `7.5`).

## Project Structure

- `main.py`: The main dispatcher that manages the app cycle and communication with AWTRIX.
- `apps/`: Directory containing individual display applications.
  - `weather.py`: Weather and temperature data.
  - `ns_disruptions.py`: Train disruption alerts.
  - `rain_forecast.py`: Local rain predictions.
  - `chinese_calendar.py`: Chinese calendar information.
  - `codex_5h.py`: Codex 5-hour remaining quota.
  - `codex_weekly.py`: Codex weekly remaining quota.
  - `deepseek_balance.py`: DeepSeek total account balance.
  - `__deepseek_balance.py`: DeepSeek snapshot validation, persistence format, and display payload.
  - `eur_cny.py`: Latest EUR/CNY market quote.
- `scripts/codex_usage_exporter.py`: Container quota reader with automatic retry and periodic refresh.
- `scripts/deepseek_balance_exporter.py`: DeepSeek balance reader with atomic snapshot publishing and periodic refresh.
- `.env`: (Ignored by git) Local configuration and API keys.
- `.env.deepseek`: (Ignored by git) DeepSeek API key, read only by the `deepseek-balance` service.
- `.env.deepseek.example`: Template for creating `.env.deepseek`.

## Tests

Run the offline regression tests without contacting external APIs or the display:

```bash
python -m unittest discover -s tests -v
```

## License

MIT
