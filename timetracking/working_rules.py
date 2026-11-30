"""The one rule for "is this a working day for this schedule?" (v6.1.0).

A day counts when the schedule's weekday flag is on AND the date is not a holiday of the schedule's country
(`WorkSchedule.country`, holidays in `Holiday`) or of its region (`WorkSchedule.region`, custom holidays only). A holiday never counts, even for a schedule that works Saturdays or
Sundays. When the country has no stored holidays (empty country, never synced, no data) only the weekday flags decide.

Holiday dates are loaded with one query and kept on the schedule object, so a calculation that walks many days
costs a single query per schedule instance (no process-wide cache: nothing can go stale between requests or tests).
"""
import datetime as dt
import zoneinfo

from .countries import normalize_region
from .models import Holiday

UTC = dt.timezone.utc
WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']


def holiday_dates(schedule):
    cached = getattr(schedule, '_holiday_dates', None)
    if isinstance(cached, frozenset):
        return cached
    country = getattr(schedule, 'country', '')
    region = normalize_region(getattr(schedule, 'region', ''))
    dates = frozenset(
        day for day, holiday_region in Holiday.objects.filter(country=country).values_list('date', 'region')
        if not holiday_region or normalize_region(holiday_region) == region
    ) if country else frozenset()
    try:
        schedule._holiday_dates = dates
    except AttributeError:   # immutable stand-ins (tests): no caching, still correct
        pass
    return dates


def is_working_day(schedule, day):
    """`day` is a local calendar date (datetime.date)."""
    if not getattr(schedule, WEEKDAYS[day.weekday()], False):
        return False
    return day not in holiday_dates(schedule)


def schedule_timezone(schedule):
    """The schedule's tzinfo; UTC when there is no schedule, no timezone, or the name is not a valid zone."""
    name = getattr(schedule, 'timezone', '') if schedule else ''
    if not name:
        return UTC
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return UTC


def working_seconds(schedule, tz, start, end):
    """Seconds of [start, end] that fall inside the schedule (working days and hours)."""
    if not schedule or not schedule.start_time or not schedule.end_time:
        return 0
    total = 0
    day = start.astimezone(tz).date()
    end_day = end.astimezone(tz).date()
    while day <= end_day:
        if is_working_day(schedule, day):
            work_start = dt.datetime.combine(day, schedule.start_time, tzinfo=tz)
            work_end = dt.datetime.combine(day, schedule.end_time, tzinfo=tz)
            lo, hi = max(start, work_start), min(end, work_end)
            if hi > lo:
                total += (hi - lo).total_seconds()
        day += dt.timedelta(days=1)
    return int(total)


def carry_trim(schedule, tz, entered_at, interval):
    """[lo, hi] minus the overnight zones of a stay carried over from a previous day: from each
    local day's 00:00 to the first working hour (the whole day when it is not a working day).
    Returns a list of (lo, hi) pieces."""
    lo, hi = interval
    if not schedule or not schedule.start_time or not schedule.end_time:
        return [(lo, hi)]
    pieces = [(lo, hi)]
    day = lo.astimezone(tz).date()
    end_day = hi.astimezone(tz).date()
    while day <= end_day:
        day_start = dt.datetime.combine(day, dt.time(), tzinfo=tz)
        if entered_at < day_start:
            if is_working_day(schedule, day):
                zone = (day_start, dt.datetime.combine(day, schedule.start_time, tzinfo=tz))
            else:
                zone = (day_start, day_start + dt.timedelta(days=1))
            kept = []
            for a, b in pieces:
                if zone[1] <= a or zone[0] >= b:
                    kept.append((a, b))
                    continue
                if zone[0] > a:
                    kept.append((a, zone[0]))
                if zone[1] < b:
                    kept.append((zone[1], b))
            pieces = kept
        day += dt.timedelta(days=1)
    return pieces
