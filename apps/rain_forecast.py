import os
import requests
import datetime
import logging
from dotenv import load_dotenv

load_dotenv()

LAT = os.getenv("LAT", "52.38475")
LON = os.getenv("LON", "5.27685")
logger = logging.getLogger("AwtrixDispatcher")

def get_rain_data():
    """Fetch rain data from Buienradar."""
    url = f"https://gpsgadget.buienradar.nl/data/raintext?lat={LAT}&lon={LON}"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.text
    except Exception as e:
        logger.error("Error fetching Buienradar data: %s", e)
        return None

def parse_rain_data(data):
    """Parse Buienradar raintext format (PPP|HH:mm)."""
    if not isinstance(data, str) or not data.strip():
        return None

    first_rain = None
    for line in data.strip().splitlines():
        try:
            ppp_str, time_str = line.strip().split("|")
            if len(ppp_str) != 3 or not ppp_str.isascii() or not ppp_str.isdecimal():
                return None
            ppp = int(ppp_str)
            if not 0 <= ppp <= 255 or len(time_str) != 5:
                return None
            datetime.datetime.strptime(time_str, "%H:%M")
        except ValueError:
            return None
        if ppp > 0 and first_rain is None:
            first_rain = (ppp, time_str)
    return first_rain if first_rain is not None else (0, None)

def run():
    """Main entry point for the Rain Forecast app."""
    raw_data = get_rain_data()
    rain_data = parse_rain_data(raw_data)
    if rain_data is None:
        logger.warning("Rain forecast is unavailable or invalid.")
        return {
            "name": "rain_forecast",
            "text": "RAIN ERROR",
            "icon": 65260,
            "color": "#FF0000"
        }
    ppp, rain_time = rain_data
    
    if ppp > 0:
        # Heaviness mapping
        if ppp < 110:
            icon_id = 63076 # Light
        elif ppp < 140:
            icon_id = 63077 # Medium
        else:
            icon_id = 63078 # Heavy
            
        payload = {
            "name": "rain_forecast",
            "text": rain_time,
            "icon": icon_id
        }
    else:
        payload = {
            "name": "rain_forecast",
            "text": "DRY",
            "icon": 65260
        }
        
    return payload

if __name__ == "__main__":
    # Test locally
    print(run())
