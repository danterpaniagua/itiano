"""In Progress map page (v5.18.4): /time/map/."""
import datetime as dt
from functools import partial

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone
from django.views import View

from jira_integration.event_data import events_for
from jira_integration.models import JiraTicket
from settings_hub.models import get_app_setting, JiraStatusConfig

from . import date_range, focus_map, ip_map, rank_order, working_rules
from .models import WorkSchedule
from .user_context import jira_account_id_of

parse_map_date = date_range.parse_date     # kept names: settings, auto reports and tests import them from here
format_map_date = date_range.format_date
MONTHS = date_range.MONTHS


def resolve_range(params, tz, now):
    """-> (range_param, start_dt, end_dt, from_iso, to_iso). Same windows as the Current page; the custom range follows
    `date_range` (v6.4.2): a bad From falls back to today, a bad or reversed To to From. The ISO texts are only set for a
    custom range (they fill the date pickers)."""
    now_local = now.astimezone(tz)
    range_param = params.get('range', 'week')
    if range_param not in ('today', 'week', 'month', 'custom'):
        range_param = 'week'
    from_iso = to_iso = ''

    def midnight(local_dt):
        return local_dt.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)

    if range_param == 'custom':
        date_from, date_to, from_ok = date_range.resolve_dates(
            params.get('date_from', ''), params.get('date_to', ''), now_local.date())
        from_iso, to_iso = date_from.isoformat(), date_to.isoformat()
        start_dt = dt.datetime(date_from.year, date_from.month, date_from.day, tzinfo=tz).astimezone(dt.timezone.utc)
        end_dt = dt.datetime(date_to.year, date_to.month, date_to.day, 23, 59, 59, tzinfo=tz).astimezone(dt.timezone.utc)
        if not from_ok:
            range_param = 'today'
        return range_param, start_dt, min(end_dt, now), from_iso, to_iso
    if range_param == 'today':
        start_dt = midnight(now_local)
    elif range_param == 'week':
        start_dt = midnight(now_local - dt.timedelta(days=7))
    else:
        start_dt = midnight(now_local - dt.timedelta(days=30))
    return range_param, start_dt, now, from_iso, to_iso


class TimeMapView(LoginRequiredMixin, View):
    def get(self, request):
        schedule, _ = WorkSchedule.objects.get_or_create(user=request.user)
        jira_username = schedule.jira_username.strip() if schedule.jira_username else ''
        jira_account_id = jira_account_id_of(request.user)
        tz = working_rules.schedule_timezone(schedule)

        now = timezone.now()
        range_param, start_dt, end_dt, from_iso, to_iso = resolve_range(request.GET, tz, now)
        view_mode = 'overlap' if request.GET.get('time') == 'overlap' else 'exclusive'
        selected_tags = [t for t in request.GET.getlist('tags') if t]

        configs = list(JiraStatusConfig.objects.all())
        categories = (
            {c.status_name.lower(): c.category for c in configs}
            if configs else {'in progress': 'in_progress', 'done': 'done', 'descartado': 'done'}
        )

        tickets = []
        if jira_account_id or jira_username:
            qs = JiraTicket.objects.filter(is_deleted=False)
            qs = qs.filter(assignee_account_id=jira_account_id) if jira_account_id else qs.filter(assignee__iexact=jira_username)
            tickets = list(qs.order_by('issue_key'))

        transitions = {t.issue_key: [] for t in tickets}
        key_of = {t.pk: t.issue_key for t in tickets}
        events = events_for(key_of, ['changelog__items', rank_order.event_path()])
        for event in events:
            for item in event.payload.get('changelog', {}).get('items', []):
                if item.get('field') == 'status':
                    transitions[key_of[event.ticket_id]].append({
                        'from_status': item.get('fromString', ''),
                        'to_status': item.get('toString', ''),
                        'at': event.received_at,
                    })

        all_tags = sorted({label for t in tickets for label in (t.labels or [])})
        visible_keys = None
        if selected_tags:
            visible_keys = {
                t.issue_key for t in tickets
                if all(tag in (t.labels or []) for tag in selected_tags)
            }

        working = partial(focus_map.working_seconds, schedule, tz)
        context = {
            'jira_account_id': jira_account_id, 'jira_username': jira_username,
            'range_param': range_param, 'custom_date_from': from_iso, 'custom_date_to': to_iso,
            'view_mode': view_mode,
            'selected_tags': selected_tags, 'all_tags': all_tags, 'selected_statuses': [],
            'jira_base_url': get_app_setting('jira_base_url', '').rstrip('/'),
            'range_start': start_dt.astimezone(tz), 'range_end': end_dt.astimezone(tz),
        }
        if view_mode == 'exclusive':
            parent_keys = {t.parent_key for t in tickets if t.parent_key}
            mine = {t.issue_key for t in tickets}
            parent_titles = dict(
                JiraTicket.objects.filter(issue_key__in=parent_keys - mine).values_list('issue_key', 'title')
            ) if parent_keys - mine else {}
            subs_total = {
                row['parent_key']: row['n']
                for row in JiraTicket.objects.filter(parent_key__in=parent_keys, is_deleted=False)
                .values('parent_key').annotate(n=Count('id'))
            } if parent_keys else {}
            data = focus_map.build_focus_map(
                tickets, transitions, categories, schedule, tz, start_dt, end_dt, now,
                visible_keys=visible_keys, parent_titles=parent_titles, subs_total=subs_total,
                rank_order=rank_order.load(events, key_of, tickets, tz),
            )
            context.update({'focus_days': data['days'], 'focus_alert': data['alert'], 'focus_summary': data['summary']})
        else:
            data = ip_map.build_ip_map(
                tickets, transitions, categories, start_dt, end_dt, tz,
                visible_keys=visible_keys,
                working_seconds=working if schedule.start_time and schedule.end_time else None,
            )
            context.update({
                'ip_map_days': data['days'], 'ip_map_summary': data['summary'],
                'ip_map_has_wh': data['has_wh'], 'ip_map_mermaid': data['mermaid'],
            })
        return render(request, 'timetracking/map.html', context)
