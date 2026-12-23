import datetime as dt
from zoneinfo import ZoneInfo

from .config import get_settings


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def today() -> dt.date:
    return dt.datetime.now(ZoneInfo(get_settings().business_timezone)).date()
