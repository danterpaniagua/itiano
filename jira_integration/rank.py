"""Jira Rank settings and extraction (v6.7.0).

The Rank is a LexoRank string in a custom field (default `customfield_10019`); every webhook event carries it inside
`issue.fields`. The order of In Progress tickets follows it from a staff-set cut-over date (see timetracking/rank_order.py).
"""
import datetime as dt
import re

from settings_hub.models import AppSetting, get_app_setting

RANK_FIELD_KEY = 'jira_rank_field'
CUTOVER_KEY = 'jira_rank_cutover'
DEFAULT_RANK_FIELD = 'customfield_10019'
_FIELD_RE = re.compile(r'^customfield_\d+$')


def valid_field_id(value):
    return bool(_FIELD_RE.match((value or '').strip()))


def rank_field():
    """The Jira field id holding the Rank; an invalid stored value falls back to the default."""
    value = (get_app_setting(RANK_FIELD_KEY, DEFAULT_RANK_FIELD) or '').strip()
    return value if valid_field_id(value) else DEFAULT_RANK_FIELD


def parse_date(value):
    try:
        return dt.date.fromisoformat((value or '').strip())
    except ValueError:
        return None


def cutover_date():
    """The cut-over date, or None when unset or invalid (then the rank order does not apply)."""
    return parse_date(get_app_setting(CUTOVER_KEY, ''))


def save_settings(field_id, cutover):
    AppSetting.objects.update_or_create(key=RANK_FIELD_KEY, defaults={'value': field_id})
    AppSetting.objects.update_or_create(key=CUTOVER_KEY, defaults={'value': cutover.isoformat()})


def rank_from_fields(fields, field_id=None):
    """The Rank string in an issue's `fields`, or '' when absent."""
    value = (fields or {}).get(field_id or rank_field())
    return value if isinstance(value, str) else ''
