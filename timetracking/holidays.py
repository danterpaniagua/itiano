"""Holidays by country: API clients and sync (v6.1.0).

Sources (the only outgoing requests, public GETs; no user or ticket data is sent):
- Argentina: https://api.argentinadatos.com/v1/feriados/<year> -> [{"fecha", "tipo": "inamovible" | "trasladable" |
  "puente", "nombre"}] (includes the bridge days).
- Every other country: Nager.Date https://date.nager.at/api/v3/PublicHolidays/<year>/<CC>, NATIONAL holidays only
  (`global` true and type `Public`); regional ones are ignored.
"""
import datetime as dt
import logging

import requests
from django.db.models import Min
from django.utils import timezone

from jira_integration.models import JiraEvent
from settings_hub.models import AppSetting, get_app_setting

from .countries import DEFAULT_COUNTRY
from .models import Holiday, WorkSchedule

logger = logging.getLogger(__name__)

AR_API_URL = 'https://api.argentinadatos.com/v1/feriados/{year}'
NAGER_API_URL = 'https://date.nager.at/api/v3/PublicHolidays/{year}/{country}'
LAST_SYNC_KEY = 'holidays_last_sync'
TIMEOUT_SECONDS = 15


class HolidayApiError(Exception):
    pass


def _get_json(url):
    try:
        response = requests.get(url, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise HolidayApiError(f'{type(exc).__name__}: {exc}') from exc
    if not isinstance(data, list):
        raise HolidayApiError('Unexpected response (not a list).')
    return data


def _parse_date(value, row):
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise HolidayApiError(f'Bad item in the response: {row!r}') from exc


def fetch_ar(year):
    """Argentina from argentinadatos: [(date, kind, name)]."""
    items = []
    for row in _get_json(AR_API_URL.format(year=year)):
        day = _parse_date(row.get('fecha') if isinstance(row, dict) else None, row)
        if day.year != year:
            continue
        items.append((day, str(row.get('tipo') or '')[:20], str(row.get('nombre') or '')[:200]))
    return items


def fetch_nager(year, country):
    """National public holidays of `country` from Nager.Date: [(date, kind, name)]. Regional ones are skipped."""
    items = []
    for row in _get_json(NAGER_API_URL.format(year=year, country=country)):
        day = _parse_date(row.get('date') if isinstance(row, dict) else None, row)
        if day.year != year or not row.get('global', True) or 'Public' not in (row.get('types') or ['Public']):
            continue
        items.append((day, 'public', str(row.get('localName') or row.get('name') or '')[:200]))
    return items


def fetch_year(year, country=DEFAULT_COUNTRY):
    """The holidays of `country` for `year` from its source. Raises HolidayApiError on any problem."""
    return fetch_ar(year) if country == 'AR' else fetch_nager(year, country)


def default_years(today=None):
    """The current year, the next one and every year since the first Jira event."""
    today = today or timezone.localdate()
    first = JiraEvent.objects.order_by().aggregate(first=Min('received_at'))['first']
    start = first.year if first else today.year
    return list(range(min(start, today.year), today.year + 2))


def active_countries():
    """Argentina plus every country some user has selected (sorted)."""
    selected = {c for c in WorkSchedule.objects.order_by().values_list('country', flat=True) if c}
    return sorted(selected | {DEFAULT_COUNTRY})


def sync_years(years, country=DEFAULT_COUNTRY, dry_run=False, fetch=None):
    """Upsert the holidays of `country` for each year.

    Returns {year: {'created', 'updated', 'removed', 'unchanged', 'error'}}. A year that fails keeps its stored rows
    untouched. For a year that succeeds, rows no longer in the answer are removed (governments move days), but only
    when the answer has at least one item. `fetch(year)` is injectable for tests.
    """
    fetch = fetch or (lambda year: fetch_year(year, country))
    report = {}
    for year in years:
        stats = {'created': 0, 'updated': 0, 'removed': 0, 'unchanged': 0, 'error': ''}
        report[year] = stats
        try:
            items = fetch(year)
        except HolidayApiError as exc:
            stats['error'] = str(exc)
            logger.warning('holidays_sync_failed | country=%s year=%s error=%s', country, year, exc)
            continue
        in_year = Holiday.objects.filter(country=country, date__gte=dt.date(year, 1, 1), date__lte=dt.date(year, 12, 31))
        existing = {h.date: h for h in in_year.filter(custom=False, region='')}   # staff's custom rows are never touched
        custom_national = {h.date for h in in_year.filter(custom=True, region='')}
        seen = set()
        for day, kind, name in items:
            seen.add(day)
            if day in custom_national:   # a custom whole-country holiday on that date wins
                stats['unchanged'] += 1
                continue
            current = existing.get(day)
            if current is None:
                stats['created'] += 1
                if not dry_run:
                    Holiday.objects.create(country=country, date=day, kind=kind, name=name)
            elif (current.kind, current.name) != (kind, name):
                stats['updated'] += 1
                if not dry_run:
                    current.kind, current.name = kind, name
                    current.save()
            else:
                stats['unchanged'] += 1
        if items:
            stale = [h for d, h in existing.items() if d not in seen]
            stats['removed'] = len(stale)
            if stale and not dry_run:
                Holiday.objects.filter(pk__in=[h.pk for h in stale]).delete()
        logger.info('holidays_sync_year | country=%s year=%s dry_run=%s %s', country, year, dry_run,
                    ' '.join(f'{k}={v}' for k, v in stats.items() if k != 'error'))
    if not dry_run and any(not s['error'] for s in report.values()):
        AppSetting.objects.update_or_create(key=LAST_SYNC_KEY, defaults={'value': timezone.now().isoformat()})
    return report


def sync_all(years=None, countries=None, dry_run=False):
    """{country: {year: stats}} for the given (default: active) countries."""
    years = years or default_years()
    return {c: sync_years(years, country=c, dry_run=dry_run) for c in (countries or active_countries())}


def ensure_country(country):
    """Best effort: when a user picks a country with no stored holidays, fetch them now. Never raises."""
    if not country or Holiday.objects.filter(country=country).exists():
        return
    try:
        sync_years(default_years(), country=country)
    except Exception:   # an optional convenience; the cron / Sync now covers it later
        logger.exception('holidays_ensure_country_failed | country=%s', country)


def last_sync():
    try:
        return dt.datetime.fromisoformat(get_app_setting(LAST_SYNC_KEY, ''))
    except ValueError:
        return None
