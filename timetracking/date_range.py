"""The one definition of how a custom date range is read on every time page (v6.4.2).

Behavior defined by `/time/current/`: the page uses native date pickers (ISO `yyyy-mm-dd` values), and a bad or
reversed selection is repaired instead of reported:

* From invalid or missing: From = today and the range falls back to "today".
* To invalid or missing: To = From.
* To before From: To = From.

The parser also reads the formats people type or bookmarked: `dd/mmm/yyyy` (English month), `dd-mm-yyyy`,
`dd/mm/yyyy`, `dd.mm.yyyy` and two-digit years (`dd-mm-yy` is 20yy).
"""
import datetime as dt
import re

MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
_NAMED_MONTH_RE = re.compile(r'^(\d{1,2})/([A-Za-z]{3})/(\d{4})$')
_NUMERIC_RE = re.compile(r'^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$')


def parse_date(text):
    """ISO or any format listed in the module docstring; None when invalid."""
    text = (text or '').strip()
    match = _NAMED_MONTH_RE.match(text)
    if match:
        month = match.group(2).capitalize()
        if month not in MONTHS:
            return None
        return _build(int(match.group(3)), MONTHS.index(month) + 1, int(match.group(1)))
    match = _NUMERIC_RE.match(text)
    if match:
        year = int(match.group(3))
        if len(match.group(3)) == 2:
            year += 2000
        return _build(year, int(match.group(2)), int(match.group(1)))
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def _build(year, month, day):
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def format_date(day):
    """`dd/mmm/yyyy`, kept for prompts and settings text (not for the date pickers)."""
    return f'{day.day:02d}/{MONTHS[day.month - 1]}/{day.year}'


def resolve_dates(from_text, to_text, today):
    """-> (date_from, date_to, from_ok). `from_ok` is False when From was invalid (the caller falls back to "today")."""
    date_from = parse_date(from_text)
    from_ok = date_from is not None
    if not from_ok:
        date_from = today
    date_to = parse_date(to_text)
    if date_to is None or date_to < date_from:
        date_to = date_from
    return date_from, date_to, from_ok
