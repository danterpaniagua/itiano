"""The one rule for "is this a working day for this schedule?" (v6.1.0).

A day counts when the schedule's weekday flag is on AND the date is not a holiday of the schedule's country
(`WorkSchedule.country`, holidays in `Holiday`) or of its region (`WorkSchedule.region`, custom holidays only). A holiday never counts, even for a schedule that works Saturdays or
Sundays. When the country has no stored holidays (empty country, never synced, no data) only the weekday flags decide.

Holiday dates are loaded with one query and kept on the schedule object, so a calculation that walks many days
costs a single query per schedule instance (no process-wide cache: nothing can go stale between requests or tests).
"""
from .countries import normalize_region
from .models import Holiday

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
