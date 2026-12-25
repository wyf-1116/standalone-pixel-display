import datetime
from lunarcalendar import Converter, Solar


def get_lunar_data():
    """Fetches lunar date and returns components."""
    now = datetime.datetime.now()
    solar = Solar(now.year, now.month, now.day)
    return Converter.Solar2Lunar(solar)


def run():
    """Main entry point for the Chinese Calendar app."""
    try:
        lunar = get_lunar_data()
        return {
            "name": "chinese_calendar",
            "text": f"{lunar.month:02d}-{lunar.day:02d}",
            "icon": 74462,
        }
    except Exception as e:
        print(f"Error in Chinese Calendar app: {e}")
        return None


if __name__ == "__main__":
    print(run())
