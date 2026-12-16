"""Calendar dates for the lab. Persistence timestamps remain UTC."""
import datetime as dt

LAB_ZONE = dt.timezone(dt.timedelta(hours=8))


def lab_today():
    return dt.datetime.now(LAB_ZONE).date()
