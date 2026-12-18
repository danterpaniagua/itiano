import datetime as dt
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserProfile
from jira_integration.models import JiraEvent, JiraTicket
from timetracking.models import WorkSchedule

UTC = dt.timezone.utc
ACCOUNT_ID = 'acc-1'


def at(day, hhmmss, month=10):
    parts = [int(p) for p in hhmmss.split(':')]
    while len(parts) < 3:
        parts.append(0)
    return dt.datetime(2026, month, day, *parts, tzinfo=UTC)


def sep(day, hhmmss):
    return at(day, hhmmss, month=9)


class ExclusiveTimeReportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('agent', password='pass')
        UserProfile.objects.update_or_create(user=self.user, defaults={'jira_account_id': ACCOUNT_ID})
        WorkSchedule.objects.update_or_create(user=self.user, defaults={'timezone': 'UTC'})
        self.client.force_login(self.user)
        self.url = reverse('timetracking-current')

    def ticket(self, key, transitions, status, parent=''):
        """transitions: [(received_at, from_status, to_status), ...]"""
        ticket = JiraTicket.objects.create(
            issue_key=key, title=key, status=status, parent_key=parent,
            assignee='Agent', assignee_account_id=ACCOUNT_ID,
        )
        for received_at, from_status, to_status in transitions:
            JiraEvent.objects.create(
                ticket=ticket, event_type='jira:issue_updated', received_at=received_at,
                payload={'changelog': {'items': [
                    {'field': 'status', 'fromString': from_status, 'toString': to_status},
                ]}},
            )
        return ticket

    def report(self, now, time=None, **params):
        params.setdefault('range', 'custom')
        params.setdefault('date_from', '2026-10-01')
        params.setdefault('date_to', '2026-10-01')
        if time:
            params['time'] = time
        with mock.patch('django.utils.timezone.now', return_value=now):
            response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response

    def ip_display(self, response):
        """{issue_key: 'In Progress' cell duration} from the status pivot."""
        index = response.context['all_statuses'].index('In Progress')
        return {
            row['ticket'].issue_key: row['cells'][index]['duration']
            for row in response.context['pivot_rows']
        }

    def real_day_tickets(self):
        # GITIN-2107 / 2116 / 2132 on 2026-10-01 (2116 is a child of 2107).
        self.ticket('GITIN-2107', [
            (sep(30, '18:13:32'), 'Bloqueado', 'In Progress'),
            (at(1, '09:31:14'), 'In Progress', 'Bloqueado'),
            (at(1, '13:55:00'), 'Bloqueado', 'In Progress'),
        ], 'In Progress')
        self.ticket('GITIN-2116', [
            (sep(30, '18:13:29'), 'Bloqueado', 'Testing'),
            (at(1, '09:31:16'), 'Testing', 'Bloqueado'),
            (at(1, '13:55:02'), 'Bloqueado', 'In Progress'),
        ], 'In Progress', parent='GITIN-2107')
        self.ticket('GITIN-2132', [
            (at(1, '10:07:37'), 'Selected for Development', 'In Progress'),
        ], 'In Progress')

    def test_default_matches_exclusive(self):
        self.real_day_tickets()
        end = at(2, '00:00')
        response = self.report(end)
        self.assertEqual(response.context['time_mode'], 'exclusive')
        self.assertEqual(self.ip_display(response), self.ip_display(self.report(end, time='exclusive')))
        self.assertNotEqual(self.ip_display(response), self.ip_display(self.report(end, time='overlap')))

    def test_overlap_is_opt_in_and_carried_by_links(self):
        response = self.report(at(2, '00:00'), time='overlap')
        self.assertEqual(response.context['time_mode'], 'overlap')
        self.assertContains(response, '<input type="hidden" name="time" value="overlap">')
        self.assertNotContains(self.report(at(2, '00:00')), '<input type="hidden" name="time"')

    def test_overlap_counts_every_task(self):
        self.real_day_tickets()
        shown = self.ip_display(self.report(at(2, '00:00'), time='overlap'))
        self.assertEqual(shown['GITIN-2132'], '13h 52m')
        self.assertEqual(shown['GITIN-2116'], '10h 4m')

    def test_exclusive_real_data_example(self):
        self.real_day_tickets()
        shown = self.ip_display(self.report(at(2, '00:00'), time='exclusive'))
        # 2107's morning IP segment was entered on Sep 30, before the range: since v5.18.3 the
        # part inside the range counts, but a stay carried over from the previous day only counts
        # from the schedule's first working hour (09:00 here): 09:00-09:31:14 plus 13:55:00-02.
        self.assertEqual(shown['GITIN-2107'], '31m')
        self.assertEqual(shown['GITIN-2116'], '10h 4m')
        self.assertEqual(shown['GITIN-2132'], '3h 47m')

    def test_stack_resume_and_parent_yields_to_preempted_child(self):
        # P (parent) 09:00-13:00; C1 (child of P) 09:01-12:00; X (unrelated) 10:00-11:00.
        self.ticket('P-1', [
            (at(1, '09:00'), 'Backlog', 'In Progress'),
            (at(1, '13:00'), 'In Progress', 'Bloqueado'),
        ], 'Bloqueado')
        self.ticket('C-1', [
            (at(1, '09:01'), 'Backlog', 'In Progress'),
            (at(1, '12:00'), 'In Progress', 'Bloqueado'),
        ], 'Bloqueado', parent='P-1')
        self.ticket('X-1', [
            (at(1, '10:00'), 'Backlog', 'In Progress'),
            (at(1, '11:00'), 'In Progress', 'Bloqueado'),
        ], 'Bloqueado')
        shown = self.ip_display(self.report(at(2, '00:00'), time='exclusive'))
        # P: 09:00-09:01 + 12:00-13:00; C1: 09:01-10:00 + 11:00-12:00; X: 10:00-11:00.
        self.assertEqual(shown['P-1'], '1h 1m')
        self.assertEqual(shown['C-1'], '1h 59m')
        self.assertEqual(shown['X-1'], '1h 0m')

    def test_child_outside_in_progress_does_not_suppress_parent(self):
        self.ticket('P-1', [(at(1, '09:00'), 'Backlog', 'In Progress')], 'In Progress')
        self.ticket('C-1', [
            (at(1, '08:00'), 'Backlog', 'Testing'),
        ], 'Testing', parent='P-1')
        shown = self.ip_display(self.report(at(1, '12:00'), time='exclusive', range='today'))
        self.assertEqual(shown['P-1'], '3h 0m')

    def test_preempting_segment_from_before_the_range_still_preempts(self):
        # A is IP since the day before and still ongoing; B entered IP even earlier-than-range
        # but later than A, and leaves at 02:00 inside the range.
        self.ticket('A-1', [(sep(30, '22:00'), 'Backlog', 'In Progress')], 'In Progress')
        self.ticket('B-1', [
            (sep(30, '23:00'), 'Backlog', 'In Progress'),
            (at(1, '02:00'), 'In Progress', 'Bloqueado'),
        ], 'Bloqueado')
        end = at(2, '00:00')
        # A was entered the day before, so it counts from the first working hour (09:00).
        self.assertEqual(self.ip_display(self.report(end, time='overlap'))['A-1'], '14h 59m')
        self.assertEqual(self.ip_display(self.report(end, time='exclusive'))['A-1'], '14h 59m')

    def test_exclusive_total_never_exceeds_elapsed(self):
        self.real_day_tickets()
        response = self.report(at(2, '00:00'), time='exclusive')
        secs = sum(t['secs'] for t in response.context['status_totals'] if t['status'] == 'In Progress')
        # 31:16 (2107, carried over: counts from 09:00) + 10:04:57 (2116) + 3:47:23 (2132).
        self.assertEqual(secs, 51816)
        self.assertLessEqual(secs, 24 * 3600)

    def test_today_panel_marks_preempted_ticket_paused(self):
        self.real_day_tickets()
        response = self.report(at(1, '15:00'), time='exclusive', range='today')
        rows = {r['ticket'].issue_key: r for r in response.context['today_rows']}
        self.assertEqual(rows['GITIN-2132']['jira_ongoing'], 'paused')
        self.assertNotEqual(rows['GITIN-2116']['jira_ongoing'], 'paused')
        # Envelope = 2116's time + 2107's exclusive time (09:00-09:31 carried over, plus 2 s).
        self.assertEqual(rows['GITIN-2116']['parent_row']['jira_today'], '1h 36m')
        self.assertEqual(rows['GITIN-2132']['jira_today'], '3h 47m')

    def test_focus_map_matches_the_exclusive_report(self):
        # Parity: the map's owned time per ticket equals the report's Exclusive In Progress time.
        from collections import defaultdict
        self.real_day_tickets()
        end = at(2, '00:00')
        report = self.report(end, time='exclusive')
        report_secs = sum(t['secs'] for t in report.context['status_totals'] if t['status'] == 'In Progress')
        with mock.patch('django.utils.timezone.now', return_value=end):
            page = self.client.get(reverse('timetracking-map'), {
                'range': 'custom', 'date_from': '2026-10-01', 'date_to': '2026-10-01',
            })
        self.assertEqual(page.status_code, 200)
        per_ticket = defaultdict(int)
        for day in page.context['focus_days']:
            for card in day['cards']:
                per_ticket[card['key']] += card['secs']
        self.assertEqual(sum(per_ticket.values()), report_secs)
        shown = self.ip_display(report)
        for key, secs in per_ticket.items():
            expected = f'{secs // 3600}h {secs % 3600 // 60}m' if secs >= 3600 else f'{secs // 60}m'
            self.assertEqual(shown[key], expected, key)

    def tag(self, key, name):
        ticket = Ticket.objects.create(
            title='x', description='x', type='incident', external_id=key, requester=self.user,
        )
        TicketTag.objects.create(ticket=ticket, tag=Tag.objects.get_or_create(name=name)[0])

    def tag_totals(self, response):
        return {row['tag']: row for row in response.context['tag_totals']}

    def test_stay_from_before_range_ended_inside_counts_in_range_part(self):
        # Carried over from the previous day: counts from 09:00 (first working hour) to 12:00.
        self.ticket('A-1', [
            (sep(30, '22:00'), 'Backlog', 'In Progress'),
            (at(1, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        for mode in ('overlap', 'exclusive'):
            with self.subTest(mode=mode):
                shown = self.ip_display(self.report(at(2, '00:00'), time=mode))
                self.assertEqual(shown['A-1'], '3h 0m')

    def test_stay_ended_before_range_counts_zero(self):
        self.ticket('A-1', [
            (sep(29, '10:00'), 'Backlog', 'In Progress'),
            (sep(29, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        for mode in ('overlap', 'exclusive'):
            with self.subTest(mode=mode):
                response = self.report(at(2, '00:00'), time=mode)
                self.assertNotIn('A-1', [r['ticket'].issue_key for r in response.context['pivot_rows']])

    def test_tag_totals_count_ongoing_and_straddling_stays_exclusive(self):
        # A (newer) owns 00:00-12:00, then B (ongoing since Sep 30 20:00) owns the rest. Both are
        # carried over, so neither counts before 09:00: A 09-12 (3h) + B 12:00-23:59:59.
        self.ticket('A-1', [
            (sep(30, '22:00'), 'Backlog', 'In Progress'),
            (at(1, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        self.ticket('B-1', [(sep(30, '20:00'), 'Backlog', 'In Progress')], 'In Progress')
        self.tag('A-1', 'SmartPedidos')
        self.tag('B-1', 'SmartPedidos')
        row = self.tag_totals(self.report(at(2, '00:00'), time='exclusive'))['SmartPedidos']
        # The custom one-day range ends at 23:59:59.
        self.assertEqual(row['secs'], 15 * 3600 - 1)
        # Labor 09:00-18:00 on a Thursday: A 09-12 plus B 12-18.
        self.assertEqual(row['labor_secs'], 9 * 3600)

    def test_tag_totals_overlap_counts_each_ticket_wall_clock(self):
        self.ticket('A-1', [
            (sep(30, '22:00'), 'Backlog', 'In Progress'),
            (at(1, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        self.ticket('B-1', [(sep(30, '20:00'), 'Backlog', 'In Progress')], 'In Progress')
        self.tag('A-1', 'SmartPedidos')
        self.tag('B-1', 'SmartPedidos')
        row = self.tag_totals(self.report(at(2, '00:00'), time='overlap'))['SmartPedidos']
        # A 09:00-12:00 (3h) + B 09:00-23:59:59, both carried over from the previous day.
        self.assertEqual(row['secs'], 18 * 3600 - 1)

    def test_carried_over_stay_does_not_count_before_first_working_hour(self):
        # Forgotten In Progress overnight: 00:00-09:00 does not count, same-day entries do.
        self.ticket('A-1', [(sep(30, '22:00'), 'Backlog', 'In Progress')], 'In Progress')
        self.ticket('B-1', [(at(1, '07:00'), 'Backlog', 'In Progress')], 'In Progress')
        for mode in ('overlap',):
            shown = self.ip_display(self.report(at(2, '00:00'), time=mode))
            self.assertEqual(shown['A-1'], '14h 59m')
            self.assertEqual(shown['B-1'], '16h 59m')

    def test_carried_over_stay_counts_nothing_on_a_non_working_day(self):
        # Oct 3 2026 is a Saturday.
        self.ticket('A-1', [
            (at(2, '20:00'), 'Backlog', 'In Progress'),
            (at(3, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        for mode in ('overlap', 'exclusive'):
            with self.subTest(mode=mode):
                response = self.report(at(4, '00:00'), time=mode, date_from='2026-10-03', date_to='2026-10-03')
                # The ticket may still show up (its Done status entered inside the range), but it
                # has no In Progress time.
                ip_secs = sum(t['secs'] for t in response.context['status_totals'] if t['status'] == 'In Progress')
                self.assertEqual(ip_secs, 0)

    def test_tag_totals_overlap_counts_parent_and_child_once(self):
        # P (parent) 08:00-12:00 and its subtask C 09:00-11:00 carry the same tag.
        self.ticket('P-1', [
            (at(1, '08:00'), 'Backlog', 'In Progress'),
            (at(1, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        self.ticket('C-1', [
            (at(1, '09:00'), 'Backlog', 'In Progress'),
            (at(1, '11:00'), 'In Progress', 'Done'),
        ], 'Done', parent='P-1')
        self.tag('P-1', 'SmartPedidos')
        self.tag('C-1', 'SmartPedidos')
        for mode in ('overlap', 'exclusive'):
            with self.subTest(mode=mode):
                row = self.tag_totals(self.report(at(2, '00:00'), time=mode))['SmartPedidos']
                # C 2h + P only while C was not IP (08-09, 11-12) = 4h, not 6h.
                self.assertEqual(row['secs'], 4 * 3600)
                # Labor 09:00-18:00: C 2h + P 11:00-12:00 = 3h.
                self.assertEqual(row['labor_secs'], 3 * 3600)

    def test_tag_total_matches_pivot_for_same_ticket(self):
        self.ticket('A-1', [
            (sep(30, '22:00'), 'Backlog', 'In Progress'),
            (at(1, '12:00'), 'In Progress', 'Done'),
        ], 'Done')
        self.tag('A-1', 'Concentrador')
        response = self.report(at(2, '00:00'), time='exclusive')
        self.assertEqual(self.tag_totals(response)['Concentrador']['display'], '3h 0m')
        self.assertEqual(self.ip_display(response)['A-1'], '3h 0m')


# ---------------------------------------------------------------------------
# In Progress map (v5.18.0)
# ---------------------------------------------------------------------------

import zoneinfo
from collections import namedtuple

from itsm.models import Tag, Ticket, TicketTag
from settings_hub.models import AppSetting, JiraStatusConfig
from timetracking import ip_map

FakeTicket = namedtuple('FakeTicket', 'issue_key title parent_key labels')
IP_CATEGORIES = {
    'in progress': 'in_progress', 'en curso': 'in_progress', 'bloqueado': 'blocked',
    'testing': 'testing', 'done': 'done', 'descartado': 'done',
    'backlog': 'backlog', 'selected for development': 'other',
}


def ft(key, parent='', labels=None):
    return FakeTicket(key, f'Title {key}', parent, labels or [])


def tr(when, from_status, to_status):
    return {'at': when, 'from_status': from_status, 'to_status': to_status}


def build(tickets, transitions, start=None, end=None, tz=UTC, visible=None, working_seconds=None):
    start = start or at(1, '00:00')
    end = end or at(31, '23:59')
    return ip_map.build_ip_map(
        tickets, transitions, IP_CATEGORIES, start, end, tz, visible_keys=visible,
        working_seconds=working_seconds,
    )


class IpMapEntryTests(TestCase):
    def test_first_entry_is_created_and_destination_done(self):
        t = ft('G-1')
        data = build([t], {'G-1': [
            tr(at(5, '10:00'), 'Backlog', 'In Progress'),
            tr(at(5, '12:00'), 'In Progress', 'Done'),
        ]})
        card = data['days'][0]['cards'][0]
        self.assertEqual((card['origin'], card['dest']), ('created', 'done'))
        self.assertEqual(data['summary']['entries'], 1)

    def test_en_curso_duplicate_is_same_stay(self):
        t = ft('G-1')
        data = build([t], {'G-1': [
            tr(at(5, '10:00'), 'Backlog', 'In Progress'),
            tr(at(5, '10:01'), 'In Progress', 'En curso'),
            tr(at(5, '12:00'), 'En curso', 'Bloqueado'),
        ]})
        self.assertEqual(data['summary']['entries'], 1)
        self.assertEqual(data['days'][0]['cards'][0]['dest'], 'blocked')

    def test_still_in_progress(self):
        data = build([ft('G-1')], {'G-1': [tr(at(5, '10:00'), 'Backlog', 'In Progress')]})
        self.assertEqual(data['days'][0]['cards'][0]['dest'], 'ip')

    def test_origins_blocked_testing_queue_done(self):
        t = ft('G-1')
        history = [
            tr(at(5, '09:00'), 'Backlog', 'In Progress'),
            tr(at(5, '10:00'), 'In Progress', 'Bloqueado'),
            tr(at(5, '11:00'), 'Bloqueado', 'In Progress'),
            tr(at(5, '12:00'), 'In Progress', 'Testing'),
            tr(at(5, '13:00'), 'Testing', 'In Progress'),
            tr(at(5, '14:00'), 'In Progress', 'Selected for Development'),
            tr(at(5, '15:00'), 'Selected for Development', 'In Progress'),
            tr(at(5, '16:00'), 'In Progress', 'Done'),
            tr(at(6, '09:00'), 'Done', 'In Progress'),
        ]
        entries = ip_map.collect_entries([t], {'G-1': history}, IP_CATEGORIES, at(31, '00:00'))
        self.assertEqual(
            [e['origin'] for e in entries], ['created', 'blocked', 'testing', 'queue', 'done'],
        )
        self.assertEqual(
            [e['dest'] for e in entries], ['blocked', 'testing', 'queue', 'done', 'ip'],
        )

    def test_created_even_when_first_entry_is_before_range(self):
        t = ft('G-1')
        history = [
            tr(at(1, '09:00'), 'Backlog', 'In Progress'),
            tr(at(1, '10:00'), 'In Progress', 'Bloqueado'),
            tr(at(8, '09:00'), 'Bloqueado', 'In Progress'),
        ]
        data = build([t], {'G-1': history}, start=at(8, '00:00'))
        self.assertEqual(data['summary']['entries'], 1)
        self.assertEqual(data['days'][0]['cards'][0]['origin'], 'blocked')

    def test_entries_outside_range_are_excluded(self):
        t = ft('G-1')
        data = build([t], {'G-1': [tr(at(5, '10:00'), 'Backlog', 'In Progress')]}, start=at(6, '00:00'))
        self.assertEqual(data['days'], [])
        self.assertEqual(data['summary']['entries'], 0)


class IpMapParentCollapseTests(TestCase):
    def setUp(self):
        self.parent = ft('G-P')
        self.child = ft('G-C', parent='G-P')

    def test_parent_dropped_when_child_enters_within_window_either_order(self):
        for parent_at, child_at in [(at(5, '10:00:00'), at(5, '10:00:30')),
                                    (at(5, '10:00:30'), at(5, '10:00:00'))]:
            data = build([self.parent, self.child], {
                'G-P': [tr(parent_at, 'Backlog', 'In Progress')],
                'G-C': [tr(child_at, 'Backlog', 'In Progress')],
            })
            keys = [c['key'] for c in data['days'][0]['cards']]
            self.assertEqual(keys, ['G-C'])

    def test_parent_kept_outside_window(self):
        data = build([self.parent, self.child], {
            'G-P': [tr(at(5, '10:00:00'), 'Backlog', 'In Progress')],
            'G-C': [tr(at(5, '10:05:00'), 'Backlog', 'In Progress')],
        })
        self.assertEqual([c['key'] for c in data['days'][0]['cards']], ['G-P', 'G-C'])

    def test_parent_without_child_entry_kept(self):
        data = build([self.parent, self.child], {
            'G-P': [tr(at(5, '10:00:00'), 'Backlog', 'In Progress')],
            'G-C': [],
        })
        self.assertEqual([c['key'] for c in data['days'][0]['cards']], ['G-P'])


class IpMapGroupingTests(TestCase):
    def test_consecutive_reentries_collapse_with_repeat(self):
        t = ft('G-1')
        data = build([t], {'G-1': [
            tr(at(5, '09:00'), 'Backlog', 'In Progress'),
            tr(at(5, '10:00'), 'In Progress', 'Selected for Development'),
            tr(at(5, '11:00'), 'Selected for Development', 'In Progress'),
            tr(at(5, '12:00'), 'In Progress', 'Done'),
        ]})
        cards = data['days'][0]['cards']
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]['repeat'], 2)
        self.assertEqual((cards[0]['origin'], cards[0]['dest']), ('created', 'done'))
        self.assertEqual(data['days'][0]['count'], 2)

    def test_returning_after_other_ticket_gets_own_card(self):
        a, b = ft('G-A'), ft('G-B')
        data = build([a, b], {
            'G-A': [tr(at(5, '09:00'), 'Backlog', 'In Progress'),
                    tr(at(5, '09:30'), 'In Progress', 'Bloqueado'),
                    tr(at(5, '11:00'), 'Bloqueado', 'In Progress')],
            'G-B': [tr(at(5, '10:00'), 'Backlog', 'In Progress')],
        })
        self.assertEqual([c['key'] for c in data['days'][0]['cards']], ['G-A', 'G-B', 'G-A'])

    def test_days_use_viewer_timezone_around_midnight(self):
        cordoba = zoneinfo.ZoneInfo('America/Argentina/Cordoba')  # UTC-3
        t = ft('G-1')
        data = build([t], {'G-1': [tr(at(6, '01:30'), 'Backlog', 'In Progress')]}, tz=cordoba)
        self.assertEqual(data['days'][0]['date'], dt.date(2026, 10, 5))

    def test_days_newest_first_chain_oldest_first(self):
        a, b, c = ft('G-A'), ft('G-B'), ft('G-C')
        data = build([a, b, c], {
            'G-A': [tr(at(5, '09:00'), 'Backlog', 'In Progress')],
            'G-B': [tr(at(6, '09:00'), 'Backlog', 'In Progress')],
            'G-C': [tr(at(6, '10:00'), 'Backlog', 'In Progress')],
        })
        self.assertEqual([d['date'] for d in data['days']], [dt.date(2026, 10, 6), dt.date(2026, 10, 5)])
        self.assertEqual([c['key'] for c in data['days'][0]['cards']], ['G-B', 'G-C'])
        self.assertLess(data['mermaid'].index('G-B'), data['mermaid'].index('G-A'))

    def test_visible_keys_restricts_cards_but_not_collapse(self):
        a, b = ft('G-A'), ft('G-B')
        data = build([a, b], {
            'G-A': [tr(at(5, '09:00'), 'Backlog', 'In Progress')],
            'G-B': [tr(at(5, '10:00'), 'Backlog', 'In Progress')],
        }, visible={'G-B'})
        self.assertEqual([c['key'] for c in data['days'][0]['cards']], ['G-B'])
        self.assertEqual(data['summary']['entries'], 1)

    def test_mermaid_text(self):
        a, b = ft('G-A'), ft('G-B')
        data = build([a, b], {
            'G-A': [tr(at(5, '09:00'), 'Backlog', 'In Progress'), tr(at(5, '09:30'), 'In Progress', 'Done')],
            'G-B': [tr(at(5, '10:00'), 'Backlog', 'In Progress')],
        })
        text = data['mermaid']
        self.assertIn('flowchart LR', text)
        self.assertIn('n0["G-A ✚→✔"]', text)
        self.assertIn('n1["G-B ✚→▶"]', text)
        self.assertIn('n0 --> n1', text)

    def test_mermaid_sanitises_keys(self):
        t = ft('G-1"]; x["')
        data = build([t], {t.issue_key: [tr(at(5, '09:00'), 'Backlog', 'In Progress')]})
        self.assertNotIn('"]; x', data['mermaid'])


class IpMapCardTimeTests(TestCase):
    @staticmethod
    def half(start, end):
        # Fake schedule clipper: counts half of the stay.
        return int((end - start).total_seconds()) // 2

    def test_total_and_working_time_per_card(self):
        t = ft('G-1')
        data = build([t], {'G-1': [
            tr(at(5, '09:00'), 'Backlog', 'In Progress'),
            tr(at(5, '11:00'), 'In Progress', 'Done'),
        ]}, working_seconds=self.half)
        card = data['days'][0]['cards'][0]
        self.assertEqual((card['total_secs'], card['wh_secs']), (7200, 3600))
        self.assertEqual((card['total_label'], card['wh_label']), ('2h 0m', '1h 0m'))
        self.assertTrue(data['has_wh'])

    def test_merged_card_sums_both_times(self):
        t = ft('G-1')
        data = build([t], {'G-1': [
            tr(at(5, '09:00'), 'Backlog', 'In Progress'),
            tr(at(5, '10:00'), 'In Progress', 'Selected for Development'),
            tr(at(5, '11:00'), 'Selected for Development', 'In Progress'),
            tr(at(5, '12:00'), 'In Progress', 'Done'),
        ]}, working_seconds=self.half)
        card = data['days'][0]['cards'][0]
        self.assertEqual(card['repeat'], 2)
        self.assertEqual((card['total_secs'], card['wh_secs']), (7200, 3600))

    def test_still_in_progress_counts_up_to_end(self):
        t = ft('G-1')
        data = build([t], {'G-1': [tr(at(5, '09:00'), 'Backlog', 'In Progress')]},
                     end=at(5, '09:40'), working_seconds=self.half)
        card = data['days'][0]['cards'][0]
        self.assertEqual((card['dest'], card['total_label']), ('ip', '40m'))

    def test_no_clipper_means_no_working_time(self):
        t = ft('G-1')
        data = build([t], {'G-1': [tr(at(5, '09:00'), 'Backlog', 'In Progress')]})
        card = data['days'][0]['cards'][0]
        self.assertIsNone(card['wh_secs'])
        self.assertEqual(card['wh_label'], '—')
        self.assertFalse(data['has_wh'])


class MapPageMixin:
    """Shared setup for the /time/map/ page tests."""

    def setUp(self):
        self.user = User.objects.create_user('agent', password='pass')
        UserProfile.objects.update_or_create(user=self.user, defaults={'jira_account_id': ACCOUNT_ID})
        WorkSchedule.objects.update_or_create(user=self.user, defaults={'timezone': 'UTC'})
        for name, cat in [('In Progress', 'in_progress'), ('Done', 'done'), ('Bloqueado', 'blocked')]:
            JiraStatusConfig.objects.update_or_create(status_name=name, defaults={'category': cat})
        self.client.force_login(self.user)
        self.url = reverse('timetracking-map')

    def ticket(self, key, transitions, status, labels=None, parent=''):
        ticket = JiraTicket.objects.create(
            issue_key=key, title=f'Title {key}', status=status, labels=labels or [], parent_key=parent,
            assignee='Agent', assignee_account_id=ACCOUNT_ID,
        )
        for received_at, from_status, to_status in transitions:
            JiraEvent.objects.create(
                ticket=ticket, event_type='jira:issue_updated', received_at=received_at,
                payload={'changelog': {'items': [
                    {'field': 'status', 'fromString': from_status, 'toString': to_status},
                ]}},
            )
        return ticket

    def page(self, **params):
        params.setdefault('range', 'custom')
        params.setdefault('date_from', '01/Oct/2026')
        params.setdefault('date_to', '01/Oct/2026')
        with mock.patch('django.utils.timezone.now', return_value=at(2, '12:00')):
            response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response

    def seed(self):
        self.ticket('GITIN-1', [
            (at(1, '09:00'), 'Backlog', 'In Progress'),
            (at(1, '11:00'), 'In Progress', 'Done'),
        ], 'Done', labels=['INFRADEVOPS', 'SRE', 'A', 'B'])
        self.ticket('GITIN-2', [(at(1, '10:00'), 'Backlog', 'In Progress')], 'In Progress')


class IpMapViewTests(MapPageMixin, TestCase):
    """The entries map (Overlap view of /time/map/)."""

    def page(self, **params):
        params.setdefault('time', 'overlap')
        return super().page(**params)

    def test_context_and_card_rendered(self):
        self.seed()
        response = self.page()
        days = response.context['ip_map_days']
        self.assertEqual([c['key'] for c in days[0]['cards']], ['GITIN-1', 'GITIN-2'])
        self.assertEqual(response.context['ip_map_summary']['entries'], 2)
        self.assertContains(response, 'In Progress map')
        self.assertContains(response, reverse('timetracking-ticket-timeline', args=['GITIN-1']))
        self.assertContains(response, 'Copy as Mermaid')

    def test_card_time_total_and_working_hours(self):
        self.ticket('GITIN-1', [
            (at(1, '08:00'), 'Backlog', 'In Progress'),
            (at(1, '10:00'), 'In Progress', 'Done'),
        ], 'Done')
        WorkSchedule.objects.filter(user=self.user).update(
            start_time=dt.time(9, 0), end_time=dt.time(18, 0), thu=True,
        )
        response = self.page()
        card = response.context['ip_map_days'][0]['cards'][0]
        self.assertEqual((card['total_label'], card['wh_label']), ('2h 0m', '1h 0m'))
        self.assertTrue(response.context['ip_map_has_wh'])
        self.assertNotContains(response, 'No working schedule set')

    def test_jira_link_only_with_base_url(self):
        self.seed()
        self.assertNotContains(self.page(), '/browse/GITIN-1')
        AppSetting.objects.create(key='jira_base_url', value='https://x.atlassian.net/')
        self.assertContains(self.page(), 'https://x.atlassian.net/browse/GITIN-1')

    def test_empty_range_shows_empty_state(self):
        response = self.page(date_from='01/Sep/2026', date_to='01/Sep/2026')
        self.assertContains(response, 'No tickets were put into In Progress in this range.')
        self.assertNotContains(response, 'Copy as Mermaid')

    def test_tag_filter_uses_labels(self):
        self.seed()
        filtered = self.page(tags='INFRADEVOPS').context['ip_map_summary']
        self.assertEqual(filtered['tickets'], 1)
        self.assertEqual(self.page().context['ip_map_summary']['tickets'], 2)

    def test_more_than_four_cards_renders_mobile_collapse(self):
        for i in range(6):
            self.ticket(f'GITIN-{10 + i}', [(at(1, f'0{i + 1}:00'), 'Backlog', 'In Progress')], 'In Progress')
        response = self.page()
        self.assertContains(response, 'ipm-more')
        self.assertContains(response, 'Show 2 more')


# ---------------------------------------------------------------------------
# In Progress map: Exclusive chain page (v5.18.4)
# ---------------------------------------------------------------------------

from timetracking import focus_map
from timetracking import date_range
from timetracking.map_views import format_map_date, parse_map_date


def focus(tickets, transitions, start=None, end=None, now=None, visible=None, parent_titles=None,
          subs_total=None, tz=UTC, schedule=None):
    schedule = schedule or WorkSchedule(start_time=dt.time(9, 0), end_time=dt.time(18, 0))
    return focus_map.build_focus_map(
        tickets, transitions, IP_CATEGORIES, schedule, tz,
        start or at(1, '00:00'), end or at(1, '23:59:59'), now or at(2, '00:00'),
        visible_keys=visible, parent_titles=parent_titles, subs_total=subs_total,
    )


class FocusMapChainTests(TestCase):
    def test_chain_follows_the_focus_and_resumes_the_previous_ticket(self):
        a, b = ft('G-A'), ft('G-B')
        data = focus([a, b], {
            'G-A': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '12:00'), 'In Progress', 'Done')],
            'G-B': [tr(at(1, '10:00'), 'Backlog', 'In Progress'), tr(at(1, '11:00'), 'In Progress', 'Done')],
        })
        cards = data['days'][0]['cards']
        self.assertEqual([c['key'] for c in cards], ['G-A', 'G-B', 'G-A'])
        self.assertEqual([c['n'] for c in cards], [1, 2, 3])
        self.assertEqual([c['resumed'] for c in cards], [False, False, True])
        self.assertEqual([c['paused'] for c in cards], [True, False, False])
        self.assertEqual([c['dest'] for c in cards], ['ip', 'done', 'done'])

    def test_short_return_is_folded_into_the_ticket_card(self):
        a, b, d = ft('G-A'), ft('G-B'), ft('G-D')
        data = focus([a, b, d], {
            'G-A': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '12:00'), 'In Progress', 'Done')],
            'G-B': [tr(at(1, '10:00'), 'Backlog', 'In Progress'), tr(at(1, '10:30'), 'In Progress', 'Done')],
            'G-D': [tr(at(1, '10:30:20'), 'Backlog', 'In Progress'), tr(at(1, '10:45'), 'In Progress', 'Done')],
        })
        cards = data['days'][0]['cards']
        self.assertEqual([c['key'] for c in cards], ['G-A', 'G-B', 'G-D', 'G-A'])
        self.assertEqual(cards[0]['secs'], 3600 + 20)
        self.assertEqual(cards[0]['folded'], '1 short return (20 s) folded')

    def test_parent_yields_to_its_active_child(self):
        p, c = ft('G-P'), ft('G-C', parent='G-P')
        data = focus([p, c], {
            'G-P': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '11:00'), 'In Progress', 'Done')],
            'G-C': [tr(at(1, '09:01'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done')],
        })
        cards = data['days'][0]['cards']
        self.assertEqual([c['key'] for c in cards], ['G-P', 'G-C', 'G-P'])
        self.assertEqual(cards[0]['secs'], 60)
        self.assertEqual(cards[1]['secs'], 59 * 60)

    def test_total_and_working_hours_labels(self):
        t = ft('G-1')
        data = focus([t], {'G-1': [
            tr(at(1, '08:00'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done'),
        ]})
        card = data['days'][0]['cards'][0]
        self.assertEqual((card['total_label'], card['wh_label']), ('2h 0m', '1h 0m'))
        self.assertEqual((card['start'], card['end']), ('08:00', '10:00'))

    def test_days_newest_first(self):
        a, b = ft('G-A'), ft('G-B')
        data = focus([a, b], {
            'G-A': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done')],
            'G-B': [tr(at(2, '09:00'), 'Backlog', 'In Progress'), tr(at(2, '10:00'), 'In Progress', 'Done')],
        }, end=at(2, '23:59:59'), now=at(3, '00:00'))
        self.assertEqual([d['date'] for d in data['days']], [dt.date(2026, 10, 2), dt.date(2026, 10, 1)])

    def test_tag_filter_hides_cards_without_changing_owned_time(self):
        a, b = ft('G-A'), ft('G-B')
        transitions = {
            'G-A': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '12:00'), 'In Progress', 'Done')],
            'G-B': [tr(at(1, '10:00'), 'Backlog', 'In Progress'), tr(at(1, '11:00'), 'In Progress', 'Done')],
        }
        everything = focus([a, b], transitions)['days'][0]['cards']
        only_a = focus([a, b], transitions, visible={'G-A'})['days'][0]['cards']
        self.assertEqual([c['key'] for c in only_a], ['G-A', 'G-A'])
        self.assertEqual(
            sum(c['secs'] for c in only_a),
            sum(c['secs'] for c in everything if c['key'] == 'G-A'),
        )


class FocusMapCarryOverTests(TestCase):
    def test_carried_over_ticket_restarts_at_the_first_working_hour(self):
        a = ft('G-A')
        data = focus([a], {'G-A': [tr(sep(30, '22:00'), 'Backlog', 'In Progress')]})
        card = data['days'][0]['cards'][0]
        self.assertEqual(card['start'], '09:00')
        self.assertEqual(card['since'], 'Wed 30/09 22:00')
        self.assertTrue(card['running'])
        self.assertEqual(card['secs'], 15 * 3600 - 1)

    def test_same_day_entry_before_the_first_working_hour_counts_from_entry(self):
        b = ft('G-B')
        data = focus([b], {'G-B': [tr(at(1, '07:00'), 'Backlog', 'In Progress')]})
        card = data['days'][0]['cards'][0]
        self.assertEqual((card['start'], card['since']), ('07:00', ''))

    def test_carried_over_ticket_shows_nothing_on_a_non_working_day(self):
        a = ft('G-A')
        # Oct 3 2026 is a Saturday.
        data = focus([a], {'G-A': [tr(at(2, '20:00'), 'Backlog', 'In Progress')]},
                     start=at(3, '00:00'), end=at(3, '23:59:59'), now=at(4, '00:00'))
        self.assertEqual(data['days'], [])
        self.assertEqual(data['summary']['stays'], 0)


class FocusMapParentTests(TestCase):
    def test_subtask_with_parent_in_progress_goes_in_an_envelope(self):
        p, c = ft('G-P'), ft('G-C', parent='G-P')
        data = focus([p, c], {
            'G-P': [tr(at(1, '08:00'), 'Backlog', 'In Progress'), tr(at(1, '18:00'), 'In Progress', 'Done')],
            'G-C': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done')],
        }, subs_total={'G-P': 3})
        runs = data['days'][0]['runs']
        self.assertEqual([r['family'] for r in runs], [None, 'G-P', None])
        self.assertEqual([c['key'] for c in runs[1]['cards']], ['G-C'])
        self.assertTrue(runs[1]['cards'][0]['parent_ip'])
        self.assertEqual((runs[1]['sub_active'], runs[1]['sub_total']), (1, 3))
        self.assertIsNone(data['alert'])

    def test_envelope_comes_back_marked_continued(self):
        p = ft('G-P')
        c1, c2 = ft('G-C1', parent='G-P'), ft('G-C2', parent='G-P')
        data = focus([p, c1, c2], {
            'G-P': [tr(at(1, '08:00'), 'Backlog', 'In Progress'), tr(at(1, '18:00'), 'In Progress', 'Done')],
            'G-C1': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done')],
            'G-C2': [tr(at(1, '11:00'), 'Backlog', 'In Progress'), tr(at(1, '12:00'), 'In Progress', 'Done')],
        }, subs_total={'G-P': 3})
        envelopes = [r for r in data['days'][0]['runs'] if r['family']]
        self.assertEqual([r['continued'] for r in envelopes], [False, True])
        self.assertEqual([r['sub_active'] for r in envelopes], [2, 2])

    def test_subtask_while_parent_not_in_progress_warns(self):
        p, c = ft('G-P'), ft('G-C', parent='G-P')
        data = focus([p, c], {
            'G-P': [tr(at(1, '08:00'), 'Backlog', 'Bloqueado')],
            'G-C': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done')],
        })
        card = data['days'][0]['cards'][0]
        self.assertTrue(card['parent_mine'])
        self.assertFalse(card['parent_ip'])
        self.assertEqual([r['family'] for r in data['days'][0]['runs']], [None])
        self.assertEqual(data['alert']['stays'], 1)
        self.assertEqual(data['alert']['items'], [{'id': 'G-C', 'parent': 'G-P', 'count': 1, 'secs': 3600}])
        # Time is unchanged: the subtask owns it as usual.
        self.assertEqual(card['secs'], 3600)

    def test_parent_that_is_not_the_viewers_gets_no_warning(self):
        c = ft('G-C', parent='X-9')
        data = focus([c], {'G-C': [tr(at(1, '09:00'), 'Backlog', 'In Progress'), tr(at(1, '10:00'), 'In Progress', 'Done')]},
                     parent_titles={'X-9': 'Outside parent'})
        card = data['days'][0]['cards'][0]
        self.assertEqual(card['parent'], {'id': 'X-9', 'title': 'Outside parent'})
        self.assertFalse(card['parent_mine'])
        self.assertIsNone(data['alert'])

    def test_fmt_secs(self):
        self.assertEqual([focus_map.fmt_secs(s) for s in (20, 60, 3661)], ['20 s', '1m', '1h 1m'])


class MapDateTests(TestCase):
    def test_parse_and_format(self):
        self.assertEqual(parse_map_date('23/Oct/2026'), dt.date(2026, 10, 23))
        self.assertEqual(parse_map_date('3/oct/2026'), dt.date(2026, 10, 3))
        self.assertEqual(parse_map_date('2026-10-23'), dt.date(2026, 10, 23))
        for bad in ('', '31/Feb/2026', '23/Xyz/2026', '2026/10/23', 'nope'):
            self.assertIsNone(parse_map_date(bad))
        self.assertEqual(format_map_date(dt.date(2026, 10, 3)), '03/Oct/2026')


class DateRangeTests(TestCase):
    """v6.4.2: the one definition of a custom date range for every time page (OpenSpec change v6-4-2)."""

    def test_accepted_formats(self):
        expected = dt.date(2026, 11, 1)
        for text in ('2026-11-01', '01/Nov/2026', '1/nov/2026', '01-11-2026', '01/11/2026', '01.11.2026', '01-11-26', ' 01-11-26 '):
            with self.subTest(text=text):
                self.assertEqual(date_range.parse_date(text), expected)

    def test_day_comes_before_month(self):
        self.assertEqual(date_range.parse_date('03-04-26'), dt.date(2026, 4, 3))

    def test_invalid_dates(self):
        for text in ('', None, '31/02/2026', '32-01-26', '00-01-26', '01-13-26', '23/Xyz/2026', '1-1', 'abc'):
            with self.subTest(text=text):
                self.assertIsNone(date_range.parse_date(text))

    def test_repair_rules(self):
        today = dt.date(2026, 10, 2)
        self.assertEqual(date_range.resolve_dates('2026-10-01', '2026-10-05', today), (dt.date(2026, 10, 1), dt.date(2026, 10, 5), True))
        self.assertEqual(date_range.resolve_dates('2026-10-01', '', today), (dt.date(2026, 10, 1), dt.date(2026, 10, 1), True))
        self.assertEqual(date_range.resolve_dates('2026-10-05', '2026-10-01', today), (dt.date(2026, 10, 5), dt.date(2026, 10, 5), True))
        self.assertEqual(date_range.resolve_dates('nope', '2026-10-05', today), (today, dt.date(2026, 10, 5), False))
        self.assertEqual(date_range.resolve_dates('', '', today), (today, today, False))


class FocusMapViewTests(MapPageMixin, TestCase):
    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_default_view_is_the_exclusive_chain(self):
        self.seed()
        response = self.page()
        self.assertEqual(response.context['view_mode'], 'exclusive')
        self.assertEqual([c['key'] for c in response.context['focus_days'][0]['cards']], ['GITIN-1', 'GITIN-2'])
        self.assertContains(response, 'Exclusive chain')
        self.assertNotContains(response, 'Copy as Mermaid')

    def test_alert_renders_for_a_subtask_under_a_parent_not_in_progress(self):
        self.ticket('GITIN-P', [(at(1, '08:00'), 'Backlog', 'Bloqueado')], 'Bloqueado')
        self.ticket('GITIN-C', [(at(1, '09:00'), 'Backlog', 'In Progress')], 'In Progress', parent='GITIN-P')
        response = self.page()
        self.assertContains(response, 'ran under a parent that was not In Progress')
        self.assertContains(response, 'parent not In Progress')

    def test_range_params(self):
        self.seed()
        response = self.page(range='today')
        self.assertEqual(response.context['range_param'], 'today')
        response = self.page(range='custom', date_from='01/Oct/2026', date_to='02/Oct/2026')   # old bookmark format still read
        self.assertEqual((response.context['custom_date_from'], response.context['custom_date_to']), ('2026-10-01', '2026-10-02'))
        self.assertNotIn('range_error', response.context)

    def test_custom_range_uses_native_date_pickers_with_iso_values(self):
        response = self.page(range='custom', date_from='01-10-26', date_to='02-10-26')
        self.assertContains(response, 'type="date" name="date_from" value="2026-10-01"')
        self.assertContains(response, 'type="date" name="date_to" value="2026-10-02"')
        self.assertNotContains(response, 'dd/mmm/yyyy')

    def test_typed_numeric_format_in_the_url(self):
        response = self.page(range='custom', date_from='01-10-26', date_to='02-10-26')
        self.assertEqual(response.context['range_param'], 'custom')
        self.assertEqual((response.context['custom_date_from'], response.context['custom_date_to']), ('2026-10-01', '2026-10-02'))

    def test_bad_from_is_repaired_to_today_without_an_error(self):
        response = self.page(date_from='nope', date_to='01/Oct/2026')
        self.assertEqual(response.context['range_param'], 'today')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Enter a valid range')

    def test_reversed_range_is_repaired_to_the_from_day(self):
        response = self.page(date_from='05/Oct/2026', date_to='01/Oct/2026')
        self.assertEqual(response.context['range_param'], 'custom')
        self.assertEqual((response.context['custom_date_from'], response.context['custom_date_to']), ('2026-10-05', '2026-10-05'))

    def test_overlap_view_is_the_entries_map(self):
        self.seed()
        response = self.page(time='overlap')
        self.assertEqual(response.context['view_mode'], 'overlap')
        self.assertContains(response, 'Copy as Mermaid')

    def test_tag_filter_hides_other_tickets(self):
        self.seed()
        response = self.page(tags='INFRADEVOPS')
        self.assertEqual({c['key'] for d in response.context['focus_days'] for c in d['cards']}, {'GITIN-1'})

    def test_report_links_to_the_map_and_no_longer_renders_it(self):
        self.seed()
        with mock.patch('django.utils.timezone.now', return_value=at(2, '12:00')):
            response = self.client.get(reverse('timetracking-current'), {'range': 'week'})
        self.assertContains(response, reverse('timetracking-map'))
        self.assertNotContains(response, 'ip-map-card')
        self.assertNotIn('ip_map_days', response.context)


class TimeCurrentRouteTests(TestCase):
    """v5.20.0: /time/report/ became /time/current/ (the old redirects were removed in v5.21.0)."""
    def setUp(self):
        self.user = User.objects.create_user('agent_test', password='pass')
        UserProfile.objects.update_or_create(user=self.user, defaults={'jira_account_id': ACCOUNT_ID})
        WorkSchedule.objects.create(user=self.user, start_time=dt.time(9), end_time=dt.time(18))
        JiraTicket.objects.create(issue_key='GITIN-1', title='T', assignee_account_id=ACCOUNT_ID)
        self.client.force_login(self.user)

    def test_new_paths(self):
        self.assertEqual(reverse('timetracking-current'), '/time/current/')
        self.assertEqual(reverse('timetracking-ticket-timeline', args=['GITIN-1']), '/time/current/ticket/GITIN-1/')
        self.assertEqual(self.client.get('/time/current/').status_code, 200)
        self.assertEqual(self.client.get('/time/current/ticket/GITIN-1/').status_code, 200)

    def test_ticket_timeline_reads_its_dates_like_the_other_time_pages(self):
        url = '/time/current/ticket/GITIN-1/'
        response = self.client.get(url, {'date_from': '01-10-26', 'date_to': '03/Oct/2026'})
        self.assertEqual((response.context['date_from'], response.context['date_to']), ('2026-10-01', '2026-10-03'))
        missing_to = self.client.get(url, {'date_from': '2026-10-01'})
        self.assertEqual((missing_to.context['date_from'], missing_to.context['date_to']), ('2026-10-01', '2026-10-01'))
        reversed_range = self.client.get(url, {'date_from': '2026-10-05', 'date_to': '2026-10-01'})
        self.assertEqual(reversed_range.context['date_to'], '2026-10-05')
        self.assertEqual(self.client.get(url, {'date_from': 'bad', 'date_to': 'bad'}).status_code, 200)

    def test_links_point_to_the_new_path(self):
        for url in (reverse('timetracking-list'), reverse('timetracking-map'), reverse('dashboard')):
            self.assertContains(self.client.get(url), '/time/current/', msg_prefix=url)


class NewUserWithoutScheduleTests(TestCase):
    """v5.20.1: the first visit of a user with no WorkSchedule row used to crash (default time was a string)."""
    def setUp(self):
        self.user = User.objects.create_user('fresh_user', password='pass')
        UserProfile.objects.update_or_create(user=self.user, defaults={'jira_account_id': ACCOUNT_ID})
        self.client.force_login(self.user)
        self.assertFalse(WorkSchedule.objects.filter(user=self.user).exists())

    def test_a_new_schedule_has_real_time_values(self):
        schedule, created = WorkSchedule.objects.get_or_create(user=self.user)
        self.assertTrue(created)
        self.assertEqual((schedule.start_time, schedule.end_time), (dt.time(9, 0), dt.time(18, 0)))

    def test_current_report_loads_for_a_user_without_a_schedule(self):
        self.assertEqual(self.client.get(reverse('timetracking-current')).status_code, 200)
        self.assertEqual(WorkSchedule.objects.filter(user=self.user).count(), 1)

    def test_map_loads_for_a_user_without_a_schedule(self):
        self.assertEqual(self.client.get(reverse('timetracking-map')).status_code, 200)

    def test_entry_list_and_user_settings_load_for_a_user_without_a_schedule(self):
        self.assertEqual(self.client.get(reverse('timetracking-list')).status_code, 200)
        self.assertRedirects(self.client.get(reverse('timetracking-schedule')), reverse('settings-user'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('settings-user')).status_code, 200)


# ── Tag time report (v5.21.0) ────────────────────────────────────────────────

from notes import system_prompts  # noqa: E402
from notes.models import Note  # noqa: E402
from settings_hub.models import AppSetting, JiraStatusConfig  # noqa: E402

from . import focus_map, tag_report  # noqa: E402

WIKI = 'h2. Qué pasó\n\n* Customer asked for the export\n* Waiting for their access\n\nh2. Notas\nignored text'


class TagReportBase(TestCase):
    """Thursday 2026-10-01 (UTC, working hours 09:00-18:00).
    A: IP 09:00, Blocked 12:00, IP 14:00, Done 15:00. B: IP 10:00-11:00 (takes the focus from A).
    Exclusive: A owns 09-10 and 11-12 and 14-15 (3h), is Overlapped 10-11 (1h), Blocked 12-14 (2h)."""
    def setUp(self):
        for name, category in (('In Progress', 'in_progress'), ('Bloqueado', 'blocked'), ('Done', 'done')):
            JiraStatusConfig.objects.update_or_create(status_name=name, defaults={'category': category})
        self.user = User.objects.create_user('agent_test', password='pass')
        UserProfile.objects.update_or_create(user=self.user, defaults={'jira_account_id': ACCOUNT_ID})
        WorkSchedule.objects.create(user=self.user, timezone='UTC', start_time=dt.time(9), end_time=dt.time(18))
        self.client.force_login(self.user)
        self.url = reverse('timetracking-report')
        self.now = at(2, '12:00')

    def ticket(self, key, labels, hops, description='', created=''):
        ticket = JiraTicket.objects.create(
            issue_key=key, title=f'Title {key}', status='Done', labels=labels, assignee_account_id=ACCOUNT_ID,
        )
        if description or created:
            fields = {}
            if description:
                fields['description'] = description
            if created:
                fields['created'] = created
            JiraEvent.objects.create(
                ticket=ticket, event_type='jira:issue_updated', received_at=at(1, '08:00'),
                payload={'issue': {'fields': fields}},
            )
        for received_at, from_status, to_status in hops:
            JiraEvent.objects.create(
                ticket=ticket, event_type='jira:issue_updated', received_at=received_at,
                payload={'changelog': {'items': [{'field': 'status', 'fromString': from_status, 'toString': to_status}]}},
            )
        return ticket

    def scenario(self):
        self.ticket('GITIN-A', ['SmartPedidos', 'Other'], [
            (at(1, '09:00'), 'Open', 'In Progress'), (at(1, '12:00'), 'In Progress', 'Bloqueado'),
            (at(1, '14:00'), 'Bloqueado', 'In Progress'), (at(1, '15:00'), 'In Progress', 'Done'),
        ], description=WIKI, created='2026-09-20T09:30:00.000+0000')
        self.ticket('GITIN-B', ['SmartLoyalty'], [
            (at(1, '10:00'), 'Open', 'In Progress'), (at(1, '11:00'), 'In Progress', 'Done'),
        ])
        self.ticket('GITIN-C', ['SmartPedidos', 'SmartLoyalty'], [])   # no activity in the range

    def get(self, **params):
        params.setdefault('range', 'custom')
        params.setdefault('date_from', '2026-10-01')
        params.setdefault('date_to', '2026-10-01')
        with mock.patch('django.utils.timezone.now', return_value=self.now):
            response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response

    def rows(self, **params):
        response = self.get(**params)
        return {r['key']: r for s in response.context['sections'] for r in s['rows']}, response


class TagReportRulesTests(TagReportBase):
    def test_ip_blocked_overlapped_and_paused_in_working_hours(self):
        self.scenario()
        rows, _ = self.rows()
        a, b = rows['GITIN-A'], rows['GITIN-B']
        self.assertEqual((a['ip_wh'], a['blocked_wh'], a['overlap_wh'], a['paused_wh']), (10800, 7200, 3600, 10800))
        self.assertEqual((b['ip_wh'], b['blocked_wh'], b['overlap_wh'], b['paused_wh']), (3600, 0, 0, 0))
        self.assertEqual((a['ip_label'], a['blocked_label'], a['paused_label']), ('3h 0m', '2h 0m', '3h 0m'))

    def test_paused_is_blocked_plus_overlapped_and_never_smaller_than_blocked(self):
        self.scenario()
        rows, _ = self.rows()
        for row in rows.values():
            self.assertEqual(row['paused_wh'], row['blocked_wh'] + row['overlap_wh'])
            self.assertGreaterEqual(row['paused_wh'], row['blocked_wh'])

    def test_overlapped_period_names_the_ticket_that_took_the_focus(self):
        self.scenario()
        rows, _ = self.rows()
        period = rows['GITIN-A']['overlap_periods'][0]
        self.assertEqual((period['owner'], period['owner_title'], period['wh_secs']), ('GITIN-B', 'Title GITIN-B', 3600))
        self.assertEqual(rows['GITIN-A']['blocked_periods'][0]['status'], 'Bloqueado')

    def test_ip_matches_the_in_progress_map(self):
        self.scenario()
        rows, _ = self.rows()
        tickets = list(JiraTicket.objects.filter(assignee_account_id=ACCOUNT_ID))
        transitions = {t.issue_key: [] for t in tickets}
        for event in JiraEvent.objects.all():
            for item in event.payload.get('changelog', {}).get('items', []):
                transitions[event.ticket.issue_key].append({
                    'from_status': item['fromString'], 'to_status': item['toString'], 'at': event.received_at,
                })
        categories = {'in progress': 'in_progress', 'bloqueado': 'blocked', 'done': 'done'}
        schedule = WorkSchedule.objects.get(user=self.user)
        data = focus_map.build_focus_map(
            tickets, transitions, categories, schedule, dt.timezone.utc,
            at(1, '00:00'), at(1, '23:59', ) + dt.timedelta(seconds=59), self.now,
        )
        per_ticket = {}
        for day in data['days']:
            for card in day['cards']:
                per_ticket[card['key']] = per_ticket.get(card['key'], 0) + card['wh_secs']
        for key, secs in per_ticket.items():
            self.assertEqual(rows[key]['ip_wh'], secs, key)

    def test_created_comes_from_the_jira_payload_and_finished_from_the_last_done_transition(self):
        self.scenario()
        rows, _ = self.rows()
        self.assertEqual(rows['GITIN-A']['created'], dt.date(2026, 9, 20))
        self.assertEqual(rows['GITIN-A']['finished'], dt.date(2026, 10, 1))
        self.assertEqual(rows['GITIN-B']['finished'], dt.date(2026, 10, 1))

    def test_a_reopened_ticket_has_no_finished_date(self):
        self.ticket('GITIN-R', ['SmartPedidos'], [
            (at(1, '09:00'), 'Open', 'In Progress'), (at(1, '10:00'), 'In Progress', 'Done'),
            (at(1, '11:00'), 'Done', 'In Progress'),
        ])
        rows, _ = self.rows()
        self.assertIsNone(rows['GITIN-R']['finished'])

    def test_tickets_without_activity_in_the_range_are_not_listed(self):
        self.scenario()
        rows, _ = self.rows()
        self.assertNotIn('GITIN-C', rows)
        rows, _ = self.rows(date_from='2026-10-05', date_to='2026-10-05')
        self.assertEqual(rows, {})

    def test_a_blocked_weekend_has_no_working_hours(self):
        self.now = at(6, '12:00')   # the range (Sat-Sun) must be in the past
        self.ticket('GITIN-W', ['SmartPedidos'], [
            (at(3, '10:00'), 'Open', 'Bloqueado'), (at(4, '10:00'), 'Bloqueado', 'In Progress'),
        ])
        rows, _ = self.rows(date_from='2026-10-03', date_to='2026-10-04')
        self.assertEqual(rows['GITIN-W']['blocked_wh'], 0)


class TagReportViewTests(TagReportBase):
    def test_default_view_lists_the_main_projects_in_order(self):
        self.scenario()
        response = self.get()
        self.assertEqual([s['tag'] for s in response.context['sections']],
                         ['SmartPedidos', 'SmartLoyalty', 'Operaciones', 'SmartCloud'])
        self.assertEqual([r['key'] for r in response.context['sections'][0]['rows']], ['GITIN-A'])
        self.assertEqual([r['key'] for r in response.context['sections'][1]['rows']], ['GITIN-B'])
        self.assertContains(response, 'No tickets with activity in this range.')

    def test_selected_tags_replace_the_default(self):
        self.scenario()
        response = self.get(tags='SmartLoyalty')
        self.assertEqual([s['tag'] for s in response.context['sections']], ['SmartLoyalty'])
        self.assertEqual(response.context['selected_tags'], ['SmartLoyalty'])

    def test_a_ticket_with_two_tags_is_in_both_sections_but_counted_once(self):
        self.ticket('GITIN-X', ['SmartPedidos', 'SmartLoyalty'], [
            (at(1, '16:00'), 'Open', 'In Progress'), (at(1, '17:00'), 'In Progress', 'Done'),
        ])
        self.scenario()
        response = self.get()
        sections = {s['tag']: s for s in response.context['sections']}
        self.assertIn('GITIN-X', [r['key'] for r in sections['SmartPedidos']['rows']])
        self.assertIn('GITIN-X', [r['key'] for r in sections['SmartLoyalty']['rows']])
        self.assertEqual(response.context['totals']['tickets'], 3)   # A, B, X once each
        self.assertEqual(sum(s['totals']['tickets'] for s in response.context['sections']), 4)
        self.assertEqual(response.context['totals']['ip_wh'], 10800 + 3600 + 3600)

    def test_paused_is_a_grouped_column_with_blocked_overlapped_and_total(self):
        self.scenario()
        html = self.get().content.decode()
        self.assertIn('colspan="3" class="text-center border-bottom-0" title="Paused = Blocked + Overlapped, in working hours">Paused (WH)</th>', html)
        for header in ('>Blocked</th>', '>Overlapped</th>', '>Total</th>'):
            self.assertIn(header, html)

    def test_overlapped_totals_per_row_section_and_grand_total(self):
        self.scenario()
        response = self.get()
        row = response.context['sections'][0]['rows'][0]
        self.assertEqual((row['overlap_wh'], row['overlap_label']), (3600, '1h 0m'))
        pedidos = response.context['sections'][0]['totals']
        self.assertEqual((pedidos['blocked_wh'], pedidos['overlap_wh'], pedidos['paused_wh']), (7200, 3600, 10800))
        self.assertEqual(pedidos['overlap_label'], '1h 0m')
        self.assertEqual(response.context['totals']['overlap_wh'], 3600)
        self.assertContains(response, 'WH: IP 3h 0m · Paused 3h 0m')
        self.assertContains(response, '(Blocked 2h 0m + Overlapped 1h 0m)')

    def test_the_summary_lines_only_carry_tickets_and_ip(self):
        import re
        self.scenario()
        html = re.sub(r'\s+', ' ', self.get().content.decode())
        self.assertIn('1 ticket · IP (WH) 3h 0m', html)
        self.assertNotIn('1 ticket · IP (WH) 3h 0m ·', html)
        self.assertIn('IP (WH) 4h 0m', html)                  # grand total card (mobile)
        self.assertNotIn('IP (WH) 4h 0m ·', html)
        self.assertNotIn('WH: IP 3h 0m · Paused 3h 0m (Blocked 2h 0m + Overlapped 1h 0m) ·', html)

    def test_totals_are_rows_under_the_same_columns_with_a_parallel_wait_hint(self):
        self.scenario()
        html = self.get().content.decode()
        self.assertIn('<tfoot', html)
        self.assertIn('Total (each ticket once) · 2 tickets', html)
        self.assertIn('tickets are blocked in parallel', html)
        self.assertEqual(html.count('<colgroup>'), 3)   # SmartPedidos + SmartLoyalty tables (the empty sections have none) + the grand total

    def test_the_id_links_to_jira_when_the_base_url_is_set(self):
        self.scenario()
        AppSetting.objects.create(key='jira_base_url', value='https://x.atlassian.net/')
        self.assertContains(self.get(), 'https://x.atlassian.net/browse/GITIN-A')

    def test_without_a_jira_base_url_the_id_is_plain_text(self):
        self.scenario()
        self.assertNotContains(self.get(), '/browse/GITIN-A')

    def test_the_range_filter_is_the_same_as_the_other_pages(self):
        self.scenario()
        response = self.get(range='custom', date_from='01/Oct/2026', date_to='01/Oct/2026')
        self.assertEqual(response.context['range_param'], 'custom')
        self.assertEqual(response.context['custom_date_from'], '2026-10-01')
        self.assertEqual(self.get(range='month').context['range_param'], 'month')
        self.assertEqual(self.get(range='nonsense').context['range_param'], 'week')
        self.assertContains(response, 'type="date" name="date_from" value="2026-10-01"')
        self.assertNotContains(response, 'dd/mmm/yyyy')

    def test_typed_numeric_dates_and_repairs_match_the_current_page(self):
        self.scenario()
        response = self.get(range='custom', date_from='01-10-26', date_to='01-10-26')
        self.assertEqual((response.context['range_param'], response.context['custom_date_from']), ('custom', '2026-10-01'))
        repaired = self.get(range='custom', date_from='bad', date_to='bad')
        self.assertEqual(repaired.status_code, 200)
        self.assertEqual(repaired.context['range_param'], 'today')
        self.assertNotContains(repaired, 'Enter a valid range')

    def test_login_and_jira_link_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        user = User.objects.create_user('nojira', password='x')
        self.client.force_login(user)
        self.assertContains(self.client.get(self.url), 'Link your')

    def test_the_old_redirects_are_gone(self):
        self.assertEqual(self.client.get('/time/report/').status_code, 200)
        self.assertEqual(self.client.get('/time/report/ticket/GITIN-A/').status_code, 404)

    def test_pages_are_named_and_linked(self):
        self.assertContains(self.client.get(reverse('timetracking-current')), '<i class="bi bi-bar-chart"></i> Current')
        self.assertContains(self.client.get(reverse('timetracking-current')), reverse('timetracking-report'))
        self.assertContains(self.client.get(reverse('timetracking-map')), reverse('timetracking-report'))
        self.assertContains(self.get(), reverse('timetracking-current'))

    def test_mobile_cards_and_responsive_table(self):
        self.scenario()
        html = self.get().content.decode()
        self.assertIn('table-responsive', html)
        self.assertIn('d-md-none', html)


class QuePasoTests(TestCase):
    def test_the_section_stops_at_the_next_heading(self):
        text = tag_report.extract_que_paso(WIKI)
        self.assertIn('Customer asked for the export', text)
        self.assertNotIn('ignored text', text)

    def test_heading_matching_ignores_accents_case_and_level(self):
        self.assertIn('x', tag_report.extract_que_paso('h3. QUE PASO\nx'))
        self.assertIn('x', tag_report.extract_que_paso('intro\nh1.  Qué   pasó \nx\n'))

    def test_no_section_or_not_a_string(self):
        self.assertEqual(tag_report.extract_que_paso('h2. Other\nx'), '')
        self.assertEqual(tag_report.extract_que_paso({'type': 'doc'}), '')
        self.assertEqual(tag_report.extract_que_paso(None), '')

    def test_context_falls_back_to_the_description(self):
        self.assertIn('(no such section)', tag_report.ticket_context('just text'))
        self.assertIn('(no description stored)', tag_report.ticket_context(''))
        self.assertTrue(tag_report.ticket_context('h2. Qué pasó\n' + 'x' * 5000).endswith('…'))

    def test_parse_tags(self):
        self.assertEqual(tag_report.parse_tags(' A, B\nC,, A '), ['A', 'B', 'C'])


class TagReportPromptTests(TagReportBase):
    def prompt(self, **params):
        params.setdefault('range', 'custom')
        params.setdefault('date_from', '2026-10-01')
        params.setdefault('date_to', '2026-10-01')
        with mock.patch('django.utils.timezone.now', return_value=self.now):
            response = self.client.get(reverse('timetracking-report-prompt'), params)
        self.assertEqual(response.status_code, 200)
        return response.json()['prompt']

    def test_the_prompt_is_registered_as_a_system_prompt(self):
        spec = system_prompts.PROMPTS['prompt_time_report']
        self.assertEqual((spec['project'], spec['title']), ('itiano', 'Time report prompt'))
        self.assertEqual(system_prompts.get_prompt('prompt_time_report'), tag_report.PROMPT_DEFAULT)

    def test_default_prompt_has_the_tickets_periods_and_que_paso(self):
        self.scenario()
        text = self.prompt()
        self.assertIn('SmartPedidos, SmartLoyalty, Operaciones, SmartCloud', text)
        self.assertIn('01/Oct/2026 - 01/Oct/2026', text)
        self.assertIn('### GITIN-A · Title GITIN-A', text)
        self.assertIn('IP 3h 0m · Blocked 2h 0m · Paused 3h 0m (Blocked 2h 0m + Overlapped 1h 0m)', text)
        self.assertIn('Transition map:', text)
        self.assertIn('Every ticket has a "Transition map"', text)
        self.assertIn('''```text
01/Oct 09:00  Open -> In Progress
01/Oct 10:00    || paused: GITIN-B "Title GITIN-B" took the focus   [1h 0m WH]
01/Oct 11:00    || resumed
01/Oct 12:00  In Progress -> Bloqueado
01/Oct 14:00  Bloqueado -> In Progress   [Blocked 2h 0m WH]
01/Oct 15:00  In Progress -> Done
(range end)    Done
```''', text)
        self.assertNotIn('Blocked periods:', text)
        self.assertIn('Customer asked for the export', text)
        self.assertNotIn('ignored text', text)
        self.assertIn('Created: 20/Sep/2026 | Finished: 01/Oct/2026', text)
        self.assertNotIn('{tickets}', text)
        self.assertNotIn('{tag}', text)

    def test_the_map_starts_with_the_status_the_ticket_had_when_the_range_began(self):
        self.ticket('GITIN-S', ['SmartPedidos'], [
            (sep(30, '16:00'), 'Open', 'In Progress'), (at(1, '10:00'), 'In Progress', 'Done'),
        ])
        text = self.prompt()
        self.assertIn('(range start)  In Progress\n01/Oct 10:00  In Progress -> Done\n(range end)    Done', text)

    def test_the_map_shows_the_focus_passing_between_tickets(self):
        self.ticket('GITIN-A', ['SmartPedidos'], [(at(1, '09:00'), 'Open', 'In Progress'), (at(1, '13:00'), 'In Progress', 'Done')])
        self.ticket('GITIN-B', ['SmartLoyalty'], [(at(1, '10:00'), 'Open', 'In Progress'), (at(1, '12:00'), 'In Progress', 'Done')])
        self.ticket('GITIN-C', ['SmartLoyalty'], [(at(1, '10:30'), 'Open', 'In Progress'), (at(1, '11:00'), 'In Progress', 'Done')])
        text = self.prompt()
        a_block = text[text.index('### GITIN-A'):text.index('### GITIN-B')]
        self.assertIn('01/Oct 10:00    || paused: GITIN-B "Title GITIN-B" took the focus   [30m WH]', a_block)
        self.assertIn('01/Oct 10:30    || focus passed to GITIN-C "Title GITIN-C"   [30m WH]', a_block)
        self.assertIn('01/Oct 11:00    || focus passed to GITIN-B "Title GITIN-B"   [1h 0m WH]', a_block)
        self.assertIn('01/Oct 12:00    || resumed', a_block)

    def test_short_handoffs_are_left_out_of_the_map(self):
        self.ticket('GITIN-A', ['SmartPedidos'], [(at(1, '09:00'), 'Open', 'In Progress'), (at(1, '12:00'), 'In Progress', 'Done')])
        self.ticket('GITIN-B', ['SmartLoyalty'], [
            (at(1, '10:00'), 'Open', 'In Progress'), (at(1, '10:00') + dt.timedelta(seconds=30), 'In Progress', 'Done'),
        ])
        text = self.prompt()
        self.assertNotIn('||', text[text.index('### GITIN-A'):text.index('### GITIN-B')])

    def test_a_ticket_in_two_tags_is_listed_once(self):
        self.ticket('GITIN-X', ['SmartPedidos', 'SmartLoyalty'], [
            (at(1, '16:00'), 'Open', 'In Progress'), (at(1, '17:00'), 'In Progress', 'Done'),
        ])
        self.assertEqual(self.prompt().count('### GITIN-X'), 1)

    def test_selected_tags_drive_the_prompt(self):
        self.scenario()
        text = self.prompt(tags='SmartLoyalty')
        self.assertIn('tags SmartLoyalty,', text)
        self.assertIn('### GITIN-B', text)
        self.assertNotIn('### GITIN-A', text)

    def test_an_admin_edit_of_the_system_prompt_changes_the_text(self):
        self.scenario()
        admin = User.objects.create_user('admin_t', password='x', is_staff=True)
        note = system_prompts.ensure_prompt('prompt_time_report', admin)
        note.body = 'Custom for {tag} {"json": "braces"}\n{tickets}\nEND'
        note.save()
        text = self.prompt()
        self.assertTrue(text.startswith('Custom for SmartPedidos'))
        self.assertIn('{"json": "braces"}', text)
        self.assertIn('### GITIN-A', text)
        self.assertTrue(text.rstrip().endswith('END'))

    def test_a_template_without_tickets_gets_the_block_appended(self):
        self.scenario()
        admin = User.objects.create_user('admin_t', password='x', is_staff=True)
        note = system_prompts.ensure_prompt('prompt_time_report', admin)
        note.body = 'Only a header'
        note.save()
        text = self.prompt()
        self.assertTrue(text.startswith('Only a header'))
        self.assertIn('### GITIN-A', text)

    def test_an_empty_note_falls_back_to_the_default(self):
        admin = User.objects.create_user('admin_t', password='x', is_staff=True)
        note = system_prompts.ensure_prompt('prompt_time_report', admin)
        Note.objects.filter(pk=note.pk).update(body='  ')
        self.assertIn('You are helping me summarise Jira work', self.prompt())

    def test_no_activity_says_so(self):
        self.assertIn('(no tickets with activity in this range)', self.prompt())

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('timetracking-report-prompt')).status_code, 302)

    def test_the_page_has_the_copy_button_and_the_box(self):
        response = self.get()
        self.assertContains(response, 'id="prompt-btn"')
        self.assertContains(response, 'id="prompt-box"')
        self.assertContains(response, reverse('timetracking-report-prompt'))


class DefaultTagsSettingTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff_t', password='x', is_staff=True)
        self.user = User.objects.create_user('agent_t', password='x')
        self.url = reverse('settings-time-report')

    def test_default_value(self):
        self.assertEqual(tag_report.default_tags(), ['SmartPedidos', 'SmartLoyalty', 'Operaciones', 'SmartCloud'])
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.url), 'SmartPedidos, SmartLoyalty, Operaciones, SmartCloud')

    def test_staff_saves_the_list_and_the_report_uses_it(self):
        self.client.force_login(self.staff)
        self.client.post(self.url, {'action': 'set_default_tags', 'time_report_default_tags': 'Alpha,  Beta\nAlpha'})
        self.assertEqual(tag_report.default_tags(), ['Alpha', 'Beta'])
        self.assertEqual(AppSetting.objects.get(key='time_report_default_tags').value, 'Alpha, Beta')

    def test_an_empty_list_is_rejected(self):
        self.client.force_login(self.staff)
        self.client.post(self.url, {'action': 'set_default_tags', 'time_report_default_tags': ' , '})
        self.assertFalse(AppSetting.objects.filter(key='time_report_default_tags').exists())

    def test_non_staff_cannot_change_it(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url, {'action': 'set_default_tags', 'time_report_default_tags': 'X'}).status_code, 403)


# ── Auto personal reports (v5.22.0) ──────────────────────────────────────────

from io import StringIO  # noqa: E402

from django.core.management import call_command  # noqa: E402
from django.core.management.base import CommandError  # noqa: E402

from notes.models import Notebook  # noqa: E402

from . import auto_reports  # noqa: E402
from .models import GeneratedTimeReport  # noqa: E402

D = dt.date


class AutoReportPeriodTests(TestCase):
    def test_closed_months(self):
        self.assertEqual([(p['id'], p['start'], p['end']) for p in auto_reports.closed_months(D(2026, 11, 3), 2)],
                         [('2026-10', D(2026, 10, 1), D(2026, 10, 31)), ('2026-09', D(2026, 9, 1), D(2026, 9, 30))])
        self.assertEqual(auto_reports.closed_months(D(2026, 1, 15))[0]['id'], '2025-12')

    def test_a_month_is_closed_only_after_its_last_day(self):
        self.assertEqual(auto_reports.closed_months(D(2026, 10, 31))[0]['id'], '2026-09')
        self.assertEqual(auto_reports.closed_months(D(2026, 11, 1))[0]['id'], '2026-10')

    def test_closed_weeks_use_iso_numbers_and_the_month_of_the_monday(self):
        week = auto_reports.closed_weeks(D(2026, 11, 3))[0]           # Tuesday
        self.assertEqual((week['id'], week['start'], week['end']), ('2026-10_W44', D(2026, 10, 26), D(2026, 11, 1)))
        self.assertEqual(auto_reports.closed_weeks(D(2026, 11, 2))[0]['id'], '2026-10_W44')   # Monday: Sunday has passed
        self.assertEqual(auto_reports.closed_weeks(D(2026, 11, 1))[0]['id'], '2026-10_W43')   # Sunday: not closed yet
        self.assertEqual(auto_reports.closed_weeks(D(2027, 1, 5))[0]['id'], '2026-12_W53')    # week across the year end
        self.assertEqual([p['id'] for p in auto_reports.closed_weeks(D(2026, 11, 3), 2)], ['2026-10_W44', '2026-10_W43'])

    def test_closed_blocks_count_from_the_anchor(self):
        anchor = D(2026, 10, 1)
        self.assertEqual(auto_reports.closed_blocks(D(2026, 10, 10), anchor, 10), [])
        block = auto_reports.closed_blocks(D(2026, 10, 11), anchor, 10)[0]
        self.assertEqual((block['id'], block['start'], block['end']), ('2026-10-01_10D', D(2026, 10, 1), D(2026, 10, 10)))
        latest = auto_reports.closed_blocks(D(2026, 11, 3), anchor, 10, 2)
        self.assertEqual([(p['id'], p['end']) for p in latest], [('2026-10-21_10D', D(2026, 10, 30)), ('2026-10-11_10D', D(2026, 10, 20))])
        self.assertEqual(auto_reports.closed_blocks(D(2026, 11, 3), None, 10), [])

    def test_periods_follow_the_settings(self):
        base = {'weekly': False, 'monthly': False, 'other': False, 'other_days': 10, 'other_anchor': D(2026, 10, 1)}
        self.assertEqual(auto_reports.periods_for(base, D(2026, 11, 3)), [])
        self.assertEqual([p['kind'] for p in auto_reports.periods_for({**base, 'weekly': True, 'monthly': True, 'other': True}, D(2026, 11, 3))],
                         ['weekly', 'monthly', 'other'])
        self.assertEqual([p['id'] for p in auto_reports.periods_for({**base, 'monthly': True}, D(2026, 11, 3))], ['2026-10'])

    def test_settings_defaults_and_bad_values(self):
        defaults = auto_reports.load_settings()
        self.assertEqual((defaults['weekly'], defaults['monthly'], defaults['other'], defaults['other_days'], defaults['other_anchor']),
                         (True, True, False, 14, None))
        AppSetting.objects.create(key='time_report_auto_other_days', value='abc')
        AppSetting.objects.create(key='time_report_auto_other_anchor', value='not a date')
        bad = auto_reports.load_settings()
        self.assertEqual((bad['other_days'], bad['other_anchor']), (14, None))
        AppSetting.objects.filter(key='time_report_auto_other_days').update(value='9999')
        self.assertEqual(auto_reports.load_settings()['other_days'], 366)

    def test_year_and_month_folders_repeat_across_years_without_clashing(self):
        user = User.objects.create_user('u1', password='x')
        november_2026 = auto_reports.ensure_folder(user, D(2026, 11, 1))
        november_2027 = auto_reports.ensure_folder(user, D(2027, 11, 1))
        self.assertNotEqual(november_2026.pk, november_2027.pk)
        self.assertEqual((november_2026.name, november_2026.parent.name, november_2026.parent.parent.name, november_2026.parent.parent.parent.name),
                         ('11', '2026', 'Jira Time Report', 'Personal'))
        self.assertEqual(auto_reports.ensure_folder(user, D(2026, 11, 20)).pk, november_2026.pk)   # reused

    def test_an_existing_top_level_personal_notebook_is_reused(self):
        user = User.objects.create_user('u2', password='x')
        mine = Notebook.objects.create(name='Personal', owner=user)
        self.assertEqual(auto_reports.ensure_folder(user, D(2026, 10, 1)).parent.parent.parent.pk, mine.pk)


class TimeReportCloseTests(TagReportBase):
    """now = Tue 2026-11-03; closed month 2026-10; closed week 2026-10_W44 (Oct 26 - Nov 1)."""
    def setUp(self):
        super().setUp()
        self.now = dt.datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    def run_command(self, *args):
        out = StringIO()
        with mock.patch('django.utils.timezone.now', return_value=self.now):
            call_command('time_report_close', *args, stdout=out)
        return out.getvalue()

    def reports(self, user=None):
        return Note.objects.filter(owner=user or self.user).exclude(file_id='').order_by('file_id')

    def october_activity(self):
        self.scenario()      # Oct 1

    def week_activity(self):
        self.ticket('GITIN-W44', ['SmartPedidos'], [
            (at(27, '09:00'), 'Open', 'In Progress'), (at(27, '11:00'), 'In Progress', 'Done'),
        ])

    def test_the_closed_month_becomes_a_private_note_in_the_year_month_folder(self):
        self.october_activity()
        output = self.run_command()
        note = self.reports().get()
        self.assertEqual((note.file_id, note.title, note.owner), ('2026-10', 'Jira Time Report 2026-10', self.user))
        self.assertEqual(note.notebook.name, '10')
        self.assertEqual(note.notebook.parent.name, '2026')
        self.assertEqual(note.notebook.parent.parent.name, 'Jira Time Report')
        self.assertEqual(note.notebook.parent.parent.parent.name, 'Personal')
        self.assertIn('01/Oct/2026 - 31/Oct/2026', note.body)
        self.assertIn('### GITIN-A · Title GITIN-A', note.body)
        self.assertIn('```text', note.body)
        self.assertIn('Created 1 note(s)', output)

    def test_the_closed_week_is_created_with_the_iso_id(self):
        self.october_activity()
        self.week_activity()
        self.run_command()
        self.assertEqual([n.file_id for n in self.reports()], ['2026-10', '2026-10_W44'])
        week = self.reports().get(file_id='2026-10_W44')
        self.assertIn('26/Oct/2026 - 01/Nov/2026', week.body)
        self.assertIn('GITIN-W44', week.body)
        self.assertEqual(week.notebook.pk, self.reports().get(file_id='2026-10').notebook.pk)   # same YYYY/MM folder

    def test_running_it_again_changes_nothing(self):
        self.october_activity()
        self.run_command()
        note = self.reports().get()
        body = note.body
        Note.objects.filter(pk=note.pk).update(body='my own edit')
        output = self.run_command()
        self.assertEqual(self.reports().count(), 1)
        self.assertEqual(self.reports().get().body, 'my own edit')
        self.assertIn('Created 0 note(s)', output)
        self.assertEqual(GeneratedTimeReport.objects.filter(user=self.user, file_id='2026-10').count(), 1)
        self.assertNotEqual(body, 'my own edit')

    def test_a_deleted_note_is_not_recreated(self):
        self.october_activity()
        self.run_command()
        self.reports().get().delete()
        self.run_command()
        self.assertEqual(self.reports().count(), 0)

    def test_a_period_without_activity_is_recorded_but_has_no_note(self):
        self.run_command()
        self.assertEqual(self.reports().count(), 0)
        self.assertEqual(set(GeneratedTimeReport.objects.filter(user=self.user).values_list('file_id', 'empty')),
                         {('2026-10', True), ('2026-10_W44', True)})

    def test_the_note_is_private_to_its_owner(self):
        self.october_activity()
        self.run_command()
        note = self.reports().get()
        staff = User.objects.create_user('staff_x', password='x', is_staff=True)
        other = User.objects.create_user('other_x', password='x')
        for viewer in (staff, other):
            self.client.force_login(viewer)
            self.assertEqual(self.client.get(reverse('note-edit', args=[note.pk])).status_code, 403, viewer.username)
            self.assertNotContains(self.client.get(reverse('notes-list')), 'Jira Time Report')
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('note-edit', args=[note.pk])).status_code, 200)
        self.assertEqual(note.shares.count(), 0)

    def test_settings_choose_the_periods(self):
        self.october_activity()
        self.week_activity()
        AppSetting.objects.create(key='time_report_auto_weekly', value='0')
        self.run_command()
        self.assertEqual([n.file_id for n in self.reports()], ['2026-10'])
        AppSetting.objects.update_or_create(key='time_report_auto_monthly', defaults={'value': '0'})
        AppSetting.objects.filter(key='time_report_auto_weekly').update(value='0')
        self.assertIn('off in Settings', self.run_command())

    def test_other_n_day_blocks(self):
        self.october_activity()
        for key, value in (('weekly', '0'), ('monthly', '0'), ('other', '1')):
            AppSetting.objects.create(key=f'time_report_auto_{key}', value=value)
        AppSetting.objects.create(key='time_report_auto_other_days', value='10')
        AppSetting.objects.create(key='time_report_auto_other_anchor', value='2026-09-25')
        self.run_command('--backfill', '3')
        ids = [n.file_id for n in self.reports()]
        self.assertEqual(ids, ['2026-09-25_10D'])   # Sep 25 - Oct 4 holds Oct 1; the other closed blocks are empty
        self.assertEqual(self.reports().get().notebook.name, '09')

    def test_backfill_creates_older_periods(self):
        self.october_activity()
        self.run_command('--backfill', '6')
        self.assertIn('2026-09_W40', [n.file_id for n in self.reports()])   # Sep 28 - Oct 4 holds Oct 1
        self.assertEqual(self.reports().get(file_id='2026-09_W40').notebook.name, '09')

    def test_dry_run_writes_nothing(self):
        self.october_activity()
        output = self.run_command('--dry-run')
        self.assertIn('would handle 2026-10', output)
        self.assertEqual(self.reports().count(), 0)
        self.assertFalse(GeneratedTimeReport.objects.exists())
        self.assertFalse(AppSetting.objects.filter(key='time_report_auto_last_run').exists())

    def test_users_without_a_jira_link_are_skipped_and_the_last_run_is_stored(self):
        self.october_activity()
        User.objects.create_user('nolink', password='x')
        self.run_command()
        self.assertEqual(GeneratedTimeReport.objects.exclude(user=self.user).count(), 0)
        self.assertTrue(AppSetting.objects.get(key='time_report_auto_last_run').value.startswith('2026-11-03T12:00:00'))

    def test_only_one_user_with_the_user_option(self):
        self.october_activity()
        self.run_command('--user', 'someone_else')
        self.assertEqual(self.reports().count(), 0)
        self.run_command('--user', self.user.username)
        self.assertEqual(self.reports().count(), 1)

    def test_the_notes_page_lists_the_folder_tree_and_orders_the_files(self):
        self.october_activity()
        self.week_activity()
        self.run_command()
        month = self.reports().get(file_id='2026-10').notebook
        response = self.client.get(reverse('notes-notebook', args=[month.pk]))
        self.assertEqual([n.file_id for n in response.context['notes']], ['2026-10', '2026-10_W44'])
        self.assertEqual([r.name for r in response.context['notebook_tree']], ['Personal'])
        html = response.content.decode()
        for name in ('Personal', 'Jira Time Report', '2026'):
            self.assertIn(name, html)


class AutoReportSettingsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff_t', password='x', is_staff=True)
        self.url = reverse('settings-time-report')
        self.client.force_login(self.staff)

    def post(self, **fields):
        return self.client.post(self.url, {'action': 'set_auto_reports', **fields})

    def test_the_section_shows_defaults_the_cron_line_and_the_last_run(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Auto report creation')
        self.assertContains(response, 'docker compose exec -T app python manage.py time_report_close')
        self.assertContains(response, 'Last run: never')
        AppSetting.objects.create(key='time_report_auto_last_run', value='2026-11-03T12:00:00+00:00')
        self.assertContains(self.client.get(self.url), '03/Nov/2026')

    def test_save_weekly_and_monthly_only(self):
        self.post(weekly='on', other_days='14')
        settings = auto_reports.load_settings()
        self.assertEqual((settings['weekly'], settings['monthly'], settings['other']), (True, False, False))

    def test_save_other_with_days_and_start_date(self):
        self.post(other='on', other_days='10', other_anchor='03/Nov/2026')
        settings = auto_reports.load_settings()
        self.assertEqual((settings['other'], settings['other_days'], settings['other_anchor']), (True, 10, D(2026, 11, 3)))
        self.assertContains(self.client.get(self.url), '03/Nov/2026')

    def test_other_without_a_start_date_starts_today(self):
        self.post(other='on', other_days='7')
        self.assertEqual(auto_reports.load_settings()['other_anchor'], timezone.localdate())

    def test_invalid_days_or_date_are_rejected_and_nothing_changes(self):
        for fields in ({'other': 'on', 'other_days': '1'}, {'other': 'on', 'other_days': '999'}, {'other': 'on', 'other_days': 'x'},
                       {'other': 'on', 'other_days': '10', 'other_anchor': '31/Feb/2026'}):
            self.post(weekly='on', **fields)
        self.assertFalse(AppSetting.objects.filter(key='time_report_auto_weekly').exists())

    def test_non_staff_cannot_change_it(self):
        self.client.force_login(User.objects.create_user('agent_t', password='x'))
        self.assertEqual(self.post(weekly='on').status_code, 403)


# ---------------------------------------------------------------------------
# Argentina holidays (v6.1.0)
# ---------------------------------------------------------------------------

import requests  # noqa: E402

from . import holidays, working_rules  # noqa: E402
from .models import Holiday  # noqa: E402


def sched(**flags):
    return WorkSchedule(start_time=dt.time(9, 0), end_time=dt.time(18, 0), **flags)


def make_holiday(day, name='Feriado', kind='inamovible'):
    return Holiday.objects.create(date=day, name=name, kind=kind)


class WorkingRulesHolidayTests(TestCase):
    # Oct 3 2026 is a Saturday, Oct 5 a Monday.
    def test_the_weekday_flags_still_decide_without_holidays(self):
        self.assertTrue(working_rules.is_working_day(sched(), D(2026, 10, 5)))
        self.assertFalse(working_rules.is_working_day(sched(), D(2026, 10, 3)))

    def test_a_holiday_is_never_a_working_day(self):
        make_holiday(D(2026, 10, 5))
        self.assertFalse(working_rules.is_working_day(sched(), D(2026, 10, 5)))
        self.assertTrue(working_rules.is_working_day(sched(), D(2026, 10, 6)))

    def test_a_holiday_wins_over_a_working_saturday(self):
        make_holiday(D(2026, 10, 3))
        self.assertFalse(working_rules.is_working_day(sched(sat=True), D(2026, 10, 3)))
        self.assertTrue(working_rules.is_working_day(sched(sat=True), D(2026, 10, 10)))

    def test_all_kinds_count_as_holidays(self):
        for day, kind in ((5, 'inamovible'), (6, 'trasladable'), (7, 'puente')):
            make_holiday(D(2026, 10, day), kind=kind)
        schedule = sched()
        self.assertEqual([working_rules.is_working_day(schedule, D(2026, 10, d)) for d in (5, 6, 7, 8)],
                         [False, False, False, True])

    def test_holidays_are_read_once_per_schedule_object(self):
        make_holiday(D(2026, 10, 5))
        schedule = sched()
        with self.assertNumQueries(1):
            for day in range(1, 29):
                working_rules.is_working_day(schedule, D(2026, 10, day))

    def test_working_seconds_skips_a_holiday(self):
        start, end = at(5, '00:00'), at(6, '23:59:59')
        self.assertEqual(focus_map.working_seconds(sched(), UTC, start, end), 18 * 3600)
        make_holiday(D(2026, 10, 5))
        self.assertEqual(focus_map.working_seconds(sched(), UTC, start, end), 9 * 3600)

    def test_a_stay_carried_over_a_holiday_shows_nothing_that_day(self):
        a = ft('G-A')
        transitions = {'G-A': [tr(at(2, '20:00'), 'Backlog', 'In Progress')]}   # Friday evening
        args = dict(start=at(5, '00:00'), end=at(5, '23:59:59'), now=at(6, '00:00'))
        self.assertEqual(len(focus([a], transitions, **args)['days']), 1)
        make_holiday(D(2026, 10, 5))
        self.assertEqual(focus([a], transitions, **args)['days'], [])


class HolidaySyncTests(TestCase):
    @staticmethod
    def fetcher(data):
        def fetch(year):
            value = data[year]
            if isinstance(value, Exception):
                raise value
            return value
        return fetch

    def test_creates_then_is_idempotent(self):
        data = {2026: [(D(2026, 1, 1), 'inamovible', 'Año nuevo'), (D(2026, 3, 23), 'puente', 'Puente')]}
        report = holidays.sync_years([2026], fetch=self.fetcher(data))
        self.assertEqual((report[2026]['created'], report[2026]['unchanged']), (2, 0))
        self.assertEqual(Holiday.objects.count(), 2)
        report = holidays.sync_years([2026], fetch=self.fetcher(data))
        self.assertEqual((report[2026]['created'], report[2026]['updated'], report[2026]['removed'], report[2026]['unchanged']),
                         (0, 0, 0, 2))

    def test_updates_a_changed_name_and_removes_a_day_the_api_moved(self):
        make_holiday(D(2026, 8, 17), 'Paso a la Inmortalidad', 'trasladable')
        make_holiday(D(2026, 12, 8), 'Inmaculada Concepción', 'inamovible')
        data = {2026: [(D(2026, 8, 14), 'trasladable', 'Paso a la Inmortalidad'), (D(2026, 12, 8), 'inamovible', 'Inmaculada')]}
        report = holidays.sync_years([2026], fetch=self.fetcher(data))[2026]
        self.assertEqual((report['created'], report['updated'], report['removed']), (1, 1, 1))
        self.assertEqual(sorted(Holiday.objects.values_list('date', flat=True)), [D(2026, 8, 14), D(2026, 12, 8)])
        self.assertEqual(Holiday.objects.get(date=D(2026, 12, 8)).name, 'Inmaculada')

    def test_other_years_are_not_touched(self):
        make_holiday(D(2025, 5, 1), 'Trabajo')
        holidays.sync_years([2026], fetch=self.fetcher({2026: [(D(2026, 5, 1), 'inamovible', 'Trabajo')]}))
        self.assertTrue(Holiday.objects.filter(date=D(2025, 5, 1)).exists())

    def test_a_failed_year_keeps_what_was_stored(self):
        make_holiday(D(2026, 1, 1), 'Año nuevo')
        report = holidays.sync_years([2026], fetch=self.fetcher({2026: holidays.HolidayApiError('down')}))
        self.assertEqual(report[2026]['error'], 'down')
        self.assertEqual(Holiday.objects.count(), 1)
        self.assertIsNone(holidays.last_sync())

    def test_an_empty_answer_removes_nothing(self):
        make_holiday(D(2026, 1, 1), 'Año nuevo')
        holidays.sync_years([2026], fetch=self.fetcher({2026: []}))
        self.assertEqual(Holiday.objects.count(), 1)

    def test_dry_run_writes_nothing(self):
        data = {2026: [(D(2026, 1, 1), 'inamovible', 'Año nuevo')]}
        report = holidays.sync_years([2026], dry_run=True, fetch=self.fetcher(data))
        self.assertEqual(report[2026]['created'], 1)
        self.assertEqual(Holiday.objects.count(), 0)
        self.assertIsNone(holidays.last_sync())

    def test_the_last_sync_is_recorded_when_a_year_succeeds(self):
        data = {2026: [(D(2026, 1, 1), 'inamovible', 'Año nuevo')], 2027: holidays.HolidayApiError('x')}
        holidays.sync_years([2026, 2027], fetch=self.fetcher(data))
        self.assertIsNotNone(holidays.last_sync())

    def test_default_years_are_the_first_event_year_to_next_year(self):
        today = D(2026, 11, 17)
        self.assertEqual(holidays.default_years(today), [2026, 2027])
        ticket = JiraTicket.objects.create(issue_key='G-1', title='t', status='Open')
        JiraEvent.objects.create(ticket=ticket, payload={}, received_at=dt.datetime(2025, 3, 1, tzinfo=UTC))
        self.assertEqual(holidays.default_years(today), [2025, 2026, 2027])


class HolidayApiTests(TestCase):
    @staticmethod
    def response(payload):
        reply = mock.Mock()
        reply.json.return_value = payload
        reply.raise_for_status.return_value = None
        return reply

    def test_parses_the_api_list(self):
        payload = [{'fecha': '2026-01-01', 'tipo': 'inamovible', 'nombre': 'Año nuevo'},
                   {'fecha': '2026-03-23', 'tipo': 'puente', 'nombre': 'Puente turístico no laborable'}]
        with mock.patch('timetracking.holidays.requests.get', return_value=self.response(payload)) as get:
            items = holidays.fetch_year(2026)
        self.assertEqual(items, [(D(2026, 1, 1), 'inamovible', 'Año nuevo'),
                                 (D(2026, 3, 23), 'puente', 'Puente turístico no laborable')])
        self.assertEqual(get.call_args.args[0], 'https://api.argentinadatos.com/v1/feriados/2026')
        self.assertEqual(get.call_args.kwargs['timeout'], holidays.TIMEOUT_SECONDS)

    def test_dates_of_another_year_are_ignored(self):
        payload = [{'fecha': '2027-01-01', 'tipo': 'inamovible', 'nombre': 'x'}]
        with mock.patch('timetracking.holidays.requests.get', return_value=self.response(payload)):
            self.assertEqual(holidays.fetch_year(2026), [])

    def test_network_errors_and_bad_payloads_raise_the_api_error(self):
        with mock.patch('timetracking.holidays.requests.get', side_effect=requests.ConnectionError('down')):
            with self.assertRaises(holidays.HolidayApiError):
                holidays.fetch_year(2026)
        for payload in ({'error': 'x'}, [{'tipo': 'puente'}], [{'fecha': 'not-a-date'}]):
            with mock.patch('timetracking.holidays.requests.get', return_value=self.response(payload)):
                with self.assertRaises(holidays.HolidayApiError):
                    holidays.fetch_year(2026)


class SyncHolidaysCommandTests(TestCase):
    def run_command(self, *args):
        out, err = StringIO(), StringIO()
        call_command('sync_holidays', *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_syncs_the_requested_years(self):
        payload = [(D(2026, 1, 1), 'inamovible', 'Año nuevo')]
        with mock.patch('timetracking.holidays.fetch_year', return_value=payload):
            out, _ = self.run_command('--years', '2026')
        self.assertIn('2026: created 1', out)
        self.assertEqual(Holiday.objects.count(), 1)

    def test_dry_run_reports_without_writing(self):
        with mock.patch('timetracking.holidays.fetch_year', return_value=[(D(2026, 1, 1), 'inamovible', 'x')]):
            out, _ = self.run_command('--years', '2026', '--dry-run')
        self.assertIn('Dry run', out)
        self.assertEqual(Holiday.objects.count(), 0)

    def test_a_failed_year_exits_with_an_error_and_keeps_the_data(self):
        make_holiday(D(2026, 1, 1))
        with mock.patch('timetracking.holidays.fetch_year', side_effect=holidays.HolidayApiError('down')):
            with self.assertRaises(CommandError):
                self.run_command('--years', '2026')
        self.assertEqual(Holiday.objects.count(), 1)

    def test_countries_can_be_chosen(self):
        with mock.patch('timetracking.holidays.fetch_year', return_value=[(D(2026, 1, 1), 'public', 'x')]):
            out, _ = self.run_command('--years', '2026', '--countries', 'py')
        self.assertIn('PY (Paraguay) 2026: created 1', out)
        self.assertEqual(list(Holiday.objects.values_list('country', flat=True)), ['PY'])


class HolidayCountryRuleTests(TestCase):
    # Oct 5 2026 is a Monday.
    def test_only_the_holidays_of_the_schedules_country_count(self):
        make_holiday(D(2026, 10, 5))
        Holiday.objects.create(country='PY', date=D(2026, 10, 6), name='Feriado PY', kind='public')
        self.assertFalse(working_rules.is_working_day(sched(country='AR'), D(2026, 10, 5)))
        self.assertTrue(working_rules.is_working_day(sched(country='AR'), D(2026, 10, 6)))
        self.assertTrue(working_rules.is_working_day(sched(country='PY'), D(2026, 10, 5)))
        self.assertFalse(working_rules.is_working_day(sched(country='PY'), D(2026, 10, 6)))

    def test_no_country_means_only_the_weekly_schedule(self):
        make_holiday(D(2026, 10, 5))
        self.assertTrue(working_rules.is_working_day(sched(country=''), D(2026, 10, 5)))
        self.assertFalse(working_rules.is_working_day(sched(country=''), D(2026, 10, 3)))   # Saturday

    def test_a_country_without_stored_holidays_falls_back_to_the_weekly_schedule(self):
        make_holiday(D(2026, 10, 5))   # Argentina only
        self.assertTrue(working_rules.is_working_day(sched(country='UY'), D(2026, 10, 5)))
        self.assertFalse(working_rules.is_working_day(sched(country='UY'), D(2026, 10, 4)))   # Sunday
        self.assertTrue(working_rules.is_working_day(sched(country='UY', sun=True), D(2026, 10, 4)))

    def test_working_seconds_follow_the_country(self):
        Holiday.objects.create(country='PY', date=D(2026, 10, 5), name='Feriado PY', kind='public')
        start, end = at(5, '00:00'), at(5, '23:59:59')
        self.assertEqual(focus_map.working_seconds(sched(country='PY'), UTC, start, end), 0)
        self.assertEqual(focus_map.working_seconds(sched(country='AR'), UTC, start, end), 9 * 3600)


class HolidayCountrySyncTests(TestCase):
    NAGER = [
        {'date': '2026-01-01', 'localName': 'Año Nuevo', 'name': "New Year's Day", 'global': True, 'types': ['Public']},
        {'date': '2026-05-02', 'localName': 'Regional', 'name': 'Regional', 'global': False, 'types': ['Public']},
        {'date': '2026-05-14', 'localName': 'Banco', 'name': 'Bank', 'global': True, 'types': ['Bank']},
        {'date': '2027-01-01', 'localName': 'Otro año', 'name': 'Other year', 'global': True, 'types': ['Public']},
    ]

    def test_nager_keeps_national_public_holidays_of_the_year_only(self):
        reply = mock.Mock()
        reply.json.return_value = self.NAGER
        reply.raise_for_status.return_value = None
        with mock.patch('timetracking.holidays.requests.get', return_value=reply) as get:
            items = holidays.fetch_year(2026, 'PY')
        self.assertEqual(items, [(D(2026, 1, 1), 'public', 'Año Nuevo')])
        self.assertEqual(get.call_args.args[0], 'https://date.nager.at/api/v3/PublicHolidays/2026/PY')

    def test_argentina_still_uses_argentinadatos(self):
        reply = mock.Mock()
        reply.json.return_value = [{'fecha': '2026-01-01', 'tipo': 'inamovible', 'nombre': 'Año nuevo'}]
        reply.raise_for_status.return_value = None
        with mock.patch('timetracking.holidays.requests.get', return_value=reply) as get:
            holidays.fetch_year(2026, 'AR')
        self.assertIn('argentinadatos', get.call_args.args[0])

    def test_active_countries_are_argentina_plus_the_selected_ones(self):
        self.assertEqual(holidays.active_countries(), ['AR'])
        for number, country in enumerate(['PY', 'PY', 'UY', '']):
            WorkSchedule.objects.create(user=User.objects.create_user(f'u{number}', password='x'), country=country)
        self.assertEqual(holidays.active_countries(), ['AR', 'PY', 'UY'])

    def test_sync_all_stores_each_country_separately(self):
        def fake(year, country):
            return [(D(year, 1, 1), 'public', f'Holiday {country}')]
        WorkSchedule.objects.create(user=User.objects.create_user('py', password='x'), country='PY')
        with mock.patch('timetracking.holidays.fetch_year', side_effect=fake):
            report = holidays.sync_all(years=[2026])
        self.assertEqual(sorted(report), ['AR', 'PY'])
        self.assertEqual(sorted(Holiday.objects.values_list('country', 'name')), [('AR', 'Holiday AR'), ('PY', 'Holiday PY')])

    def test_the_same_date_can_exist_in_two_countries(self):
        make_holiday(D(2026, 1, 1))
        Holiday.objects.create(country='PY', date=D(2026, 1, 1), name='Año Nuevo', kind='public')
        self.assertEqual(Holiday.objects.count(), 2)

    def test_ensure_country_fetches_only_when_nothing_is_stored_and_never_raises(self):
        with mock.patch('timetracking.holidays.fetch_year', return_value=[(D(2026, 1, 1), 'public', 'x')]) as fetch:
            holidays.ensure_country('PY')
            self.assertTrue(fetch.called)
            fetch.reset_mock()
            holidays.ensure_country('PY')   # now stored
            holidays.ensure_country('')
            self.assertFalse(fetch.called)
        with mock.patch('timetracking.holidays.sync_years', side_effect=RuntimeError('boom')):
            holidays.ensure_country('UY')   # swallowed


class HolidaySettingsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff_h', password='x', is_staff=True)
        self.url = reverse('settings-holidays')
        self.client.force_login(self.staff)

    def test_the_hub_links_to_the_holidays_page_and_time_report_no_longer_has_it(self):
        self.assertContains(self.client.get(reverse('settings-app')), reverse('settings-holidays'))
        self.assertNotContains(self.client.get(reverse('settings-time-report')), 'Argentina holidays')

    def test_the_page_has_a_section_per_active_country_with_its_holidays(self):
        make_holiday(D(2026, 3, 23), 'Puente turístico no laborable', 'puente')
        WorkSchedule.objects.create(user=self.staff, country='PY')
        AppSetting.objects.create(key=holidays.LAST_SYNC_KEY, value='2026-11-03T12:00:00+00:00')
        response = self.client.get(self.url)
        self.assertContains(response, 'Argentina')
        self.assertContains(response, 'Paraguay')
        self.assertContains(response, 'Puente turístico no laborable')
        self.assertContains(response, 'No holidays stored for this country yet')   # PY has none
        self.assertContains(response, 'Last sync: 03/Nov/2026')
        self.assertContains(response, 'manage.py sync_holidays')

    def test_sync_now_runs_the_sync_and_confirms(self):
        report = {'AR': {2026: {'created': 20, 'updated': 0, 'removed': 0, 'unchanged': 0, 'error': ''}}}
        with mock.patch('timetracking.holidays.sync_all', return_value=report) as sync:
            response = self.client.post(self.url, {'action': 'sync_holidays'}, follow=True)
        self.assertTrue(sync.called)
        self.assertContains(response, 'Holidays synced (20 changes)')

    def test_sync_now_reports_a_failed_country_year(self):
        report = {'PY': {2026: {'created': 0, 'updated': 0, 'removed': 0, 'unchanged': 0, 'error': 'down'}}}
        with mock.patch('timetracking.holidays.sync_all', return_value=report):
            response = self.client.post(self.url, {'action': 'sync_holidays'}, follow=True)
        self.assertContains(response, 'Could not fetch: PY 2026')

    def test_non_staff_cannot_open_or_sync(self):
        self.client.force_login(User.objects.create_user('agent_h', password='x'))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'action': 'sync_holidays'}).status_code, 403)


class UserCountrySettingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('agent_c', password='x')
        self.client.force_login(self.user)
        self.url = reverse('settings-user')

    def save(self, **extra):
        data = {'section': 'schedule', 'mon': 'on', 'tue': 'on', 'start_time': '09:00', 'end_time': '18:00',
                'timezone': 'America/Asuncion', **extra}
        return self.client.post(self.url, data)

    def test_the_form_offers_the_countries_and_defaults_to_argentina(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Country (holidays)')
        self.assertContains(response, '<option value="AR" selected>Argentina</option>', html=True)
        self.assertContains(response, 'Paraguay')

    def test_saving_a_country_stores_it_and_fetches_its_holidays_once(self):
        with mock.patch('settings_hub.views.holidays.ensure_country') as ensure:
            self.save(country='PY')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).country, 'PY')
        ensure.assert_called_once_with('PY')

    def test_none_is_allowed(self):
        self.save(country='')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).country, '')

    def test_an_unknown_country_is_rejected_and_nothing_changes(self):
        WorkSchedule.objects.create(user=self.user, country='AR')
        response = self.save(country='ZZ')
        self.assertContains(response, 'Choose a country from the list.')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).country, 'AR')


class CustomHolidayRuleTests(TestCase):
    # Nov 10 2026 is a Tuesday.
    def cordoba(self):
        return Holiday.objects.create(country='AR', region='Córdoba', date=D(2026, 11, 10),
                                      name='Visita del papa León XIV (Córdoba)', kind='custom', custom=True)

    def test_a_regional_holiday_only_affects_users_of_that_region(self):
        self.cordoba()
        self.assertFalse(working_rules.is_working_day(sched(country='AR', region='Córdoba'), D(2026, 11, 10)))
        self.assertTrue(working_rules.is_working_day(sched(country='AR', region='Mendoza'), D(2026, 11, 10)))
        self.assertTrue(working_rules.is_working_day(sched(country='AR'), D(2026, 11, 10)))

    def test_region_matching_ignores_case_accents_and_spaces(self):
        self.cordoba()
        for region in ('cordoba', 'CÓRDOBA', ' Cordoba '):
            self.assertFalse(working_rules.is_working_day(sched(country='AR', region=region), D(2026, 11, 10)), region)

    def test_a_regional_holiday_of_another_country_does_not_apply(self):
        self.cordoba()
        self.assertTrue(working_rules.is_working_day(sched(country='PY', region='Córdoba'), D(2026, 11, 10)))

    def test_a_custom_holiday_without_region_applies_to_the_whole_country(self):
        Holiday.objects.create(country='AR', region='', date=D(2026, 11, 11), name='Todos', kind='custom', custom=True)
        self.assertFalse(working_rules.is_working_day(sched(country='AR'), D(2026, 11, 11)))
        self.assertFalse(working_rules.is_working_day(sched(country='AR', region='Mendoza'), D(2026, 11, 11)))

    def test_working_seconds_drop_the_regional_holiday_for_that_region_only(self):
        self.cordoba()
        start, end = dt.datetime(2026, 11, 10, 0, 0, tzinfo=UTC), dt.datetime(2026, 11, 10, 23, 59, 59, tzinfo=UTC)
        self.assertEqual(focus_map.working_seconds(sched(country='AR', region='Córdoba'), UTC, start, end), 0)
        self.assertEqual(focus_map.working_seconds(sched(country='AR', region='Salta'), UTC, start, end), 9 * 3600)

    def test_the_same_date_may_have_different_regions_but_not_duplicates(self):
        from django.db import IntegrityError
        self.cordoba()
        Holiday.objects.create(country='AR', region='Salta', date=D(2026, 11, 10), name='Salta', kind='custom', custom=True)
        with self.assertRaises(IntegrityError):
            Holiday.objects.create(country='AR', region='Salta', date=D(2026, 11, 10), name='Again', kind='custom', custom=True)

    def test_the_sync_never_touches_custom_holidays(self):
        custom = self.cordoba()
        make_holiday(D(2026, 1, 1), 'Año nuevo')
        data = {2026: [(D(2026, 1, 1), 'inamovible', 'Año nuevo')]}
        report = holidays.sync_years([2026], fetch=HolidaySyncTests.fetcher(data))[2026]
        self.assertEqual(report['removed'], 0)
        self.assertTrue(Holiday.objects.filter(pk=custom.pk).exists())

    def test_a_custom_whole_country_holiday_wins_over_the_api_on_the_same_date(self):
        Holiday.objects.create(country='AR', region='', date=D(2026, 11, 9), name='Mine', kind='custom', custom=True)
        data = {2026: [(D(2026, 11, 9), 'inamovible', 'Visita del papa León XIV')]}
        report = holidays.sync_years([2026], fetch=HolidaySyncTests.fetcher(data))[2026]
        self.assertEqual((report['created'], report['unchanged']), (0, 1))
        holiday = Holiday.objects.get(country='AR', region='', date=D(2026, 11, 9))
        self.assertEqual((holiday.name, holiday.custom), ('Mine', True))


class CustomHolidaySettingsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff_ch', password='x', is_staff=True)
        self.url = reverse('settings-holidays')
        self.client.force_login(self.staff)

    def add(self, **fields):
        data = {'action': 'add_custom', 'country': 'AR', 'region': 'Córdoba', 'date': '2026-11-10',
                'name': 'Visita del papa León XIV (Córdoba)', **fields}
        return self.client.post(self.url, data, follow=True)

    def test_staff_adds_a_regional_custom_holiday(self):
        response = self.add()
        self.assertContains(response, 'Added')
        holiday = Holiday.objects.get()
        self.assertEqual((holiday.country, holiday.region, holiday.date, holiday.custom, holiday.kind),
                         ('AR', 'Córdoba', D(2026, 11, 10), True, 'custom'))
        self.assertContains(response, 'Visita del papa León XIV (Córdoba)')

    def test_the_region_is_stored_with_its_canonical_spelling(self):
        self.add(region='cordoba')
        self.assertEqual(Holiday.objects.get().region, 'Córdoba')

    def test_the_form_offers_the_regions_as_a_dropdown(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('<select name="region" id="custom-region"', html)
        self.assertIn('<option value="Córdoba">Córdoba</option>', html)
        self.assertNotIn('list="holiday-regions"', html)

    def test_a_holiday_without_region_is_for_the_whole_country(self):
        self.add(region='')
        self.assertEqual(Holiday.objects.get().region, '')
        self.assertContains(self.client.get(self.url), 'whole country')

    def test_invalid_input_is_rejected(self):
        for fields in ({'date': 'nope'}, {'date': ''}, {'country': 'ZZ'}, {'name': '  '}, {'region': 'Atlantis'},
                       {'country': 'PY', 'region': 'Córdoba'}):   # a region must belong to the country
            self.add(**fields)
        self.assertEqual(Holiday.objects.count(), 0)

    def test_a_duplicate_country_region_and_date_is_rejected(self):
        self.add()
        response = self.add(region='cordoba', name='Again')   # same region, accents / case ignored
        self.assertContains(response, 'already a holiday')
        self.assertEqual(Holiday.objects.count(), 1)

    def test_delete_only_removes_custom_holidays(self):
        api = make_holiday(D(2026, 1, 1), 'Año nuevo')
        self.add()
        custom = Holiday.objects.get(custom=True)
        self.client.post(self.url, {'action': 'delete_custom', 'holiday_id': str(api.pk)})
        self.assertTrue(Holiday.objects.filter(pk=api.pk).exists())
        self.client.post(self.url, {'action': 'delete_custom', 'holiday_id': str(custom.pk)})
        self.assertFalse(Holiday.objects.filter(pk=custom.pk).exists())

    def test_custom_holidays_do_not_appear_in_the_country_sections_twice(self):
        self.add(name='Feriado provincial de prueba')
        html = self.client.get(self.url).content.decode()
        self.assertEqual(html.count('Feriado provincial de prueba'), 2)   # desktop table + mobile card, once each

    def test_non_staff_cannot_add_or_delete(self):
        self.client.force_login(User.objects.create_user('agent_ch', password='x'))
        self.assertEqual(self.add().status_code, 403)
        self.assertEqual(Holiday.objects.count(), 0)


class RegionListTests(TestCase):
    def test_canonical_region_maps_spellings_and_rejects_unknown_ones(self):
        from timetracking.countries import canonical_region
        self.assertEqual(canonical_region('AR', 'cordoba'), 'Córdoba')
        self.assertEqual(canonical_region('AR', ' CÓRDOBA '), 'Córdoba')
        self.assertEqual(canonical_region('AR', 'Tucuman'), 'Tucumán')
        self.assertEqual(canonical_region('AR', ''), '')
        self.assertIsNone(canonical_region('AR', 'Atlantis'))
        self.assertIsNone(canonical_region('PY', 'Córdoba'))   # PY has no region list

    def test_argentina_lists_its_23_provinces_and_the_autonomous_city(self):
        from timetracking.countries import regions_for
        self.assertEqual(len(regions_for('AR')), 24)


class UserRegionSettingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('agent_r', password='x')
        self.client.force_login(self.user)
        self.url = reverse('settings-user')

    def save(self, **extra):
        data = {'section': 'schedule', 'mon': 'on', 'start_time': '09:00', 'end_time': '18:00',
                'timezone': 'America/Argentina/Cordoba', 'country': 'AR', **extra}
        return self.client.post(self.url, data)

    def test_the_form_has_a_region_dropdown_grouped_by_country(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('<select name="region" id="schedule-region"', html)
        self.assertIn('<optgroup label="Argentina" data-country="AR">', html)
        self.assertIn('<option value="Córdoba" >Córdoba</option>', html)
        self.assertNotIn('list="region-options"', html)

    def test_the_saved_region_is_preselected(self):
        WorkSchedule.objects.create(user=self.user, region='Córdoba')
        self.assertIn('<option value="Córdoba" selected>Córdoba</option>', self.client.get(self.url).content.decode())

    def test_saving_a_region_and_clearing_it(self):
        self.save(region='Córdoba')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).region, 'Córdoba')
        self.save(region='')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).region, '')

    def test_a_typed_variant_is_stored_with_the_canonical_spelling(self):
        self.save(region='cordoba')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).region, 'Córdoba')

    def test_an_unknown_region_or_one_of_another_country_is_rejected(self):
        WorkSchedule.objects.create(user=self.user, region='Salta')
        for fields in ({'region': 'Atlantis'}, {'country': 'PY', 'region': 'Córdoba'}, {'country': '', 'region': 'Córdoba'}):
            response = self.save(**fields)
            self.assertContains(response, 'Choose a region from the list')
        self.assertEqual(WorkSchedule.objects.get(user=self.user).region, 'Salta')


class DateRangePartialCommentTests(TestCase):
    def test_the_partial_prints_no_template_comment_text(self):
        """A multi-line brace-hash comment is not a Django comment: its text (and a stray form tag) showed on the page."""
        from django.template.loader import render_to_string
        html = render_to_string('timetracking/_date_range_inputs.html', {
            'range_param': 'custom', 'custom_date_from': '2026-12-01', 'custom_date_to': '2026-12-15',
        })
        self.assertNotIn('{#', html)
        self.assertNotIn('The one custom date-range control', html)
        self.assertNotIn('sits inside', html)
        self.assertIn('name="date_from"', html)


# ---------------------------------------------------------------------------
# Jira Rank decides who owns the In Progress time (v6.7.0)
# ---------------------------------------------------------------------------

RANK_FIELD = 'customfield_10019'


class RankOrderUnitTests(TestCase):
    """The pure engine: rank timelines and owner choice."""

    def setUp(self):
        from timetracking import rank_order
        self.rank_order = rank_order
        self.cutover = at(1, '00:00', month=9)

    def candidates(self, *specs):
        """[(start, end, key, id)] from (key, start) pairs; all end at 18:00."""
        return [(start, at(1, '18:00'), key, number) for number, (key, start) in enumerate(specs)]

    def order(self, timelines, cutover='default'):
        cutover = self.cutover if cutover == 'default' else cutover
        return self.rank_order.RankOrder(timelines, cutover)

    def test_lowest_rank_wins_after_the_cutover(self):
        order = self.order({'A': [(at(1, '08:00'), '0|b:')], 'B': [(at(1, '08:00'), '0|a:')]})
        owner = order.pick(self.candidates(('A', at(1, '09:00')), ('B', at(1, '10:00'))), at(1, '11:00'))
        self.assertEqual(owner[2], 'B')

    def test_the_latest_entry_wins_before_the_cutover(self):
        order = self.order({'A': [(at(1, '08:00'), '0|a:')], 'B': [(at(1, '08:00'), '0|b:')]}, cutover=at(2, '00:00'))
        owner = order.pick(self.candidates(('A', at(1, '09:00')), ('B', at(1, '10:00'))), at(1, '11:00'))
        self.assertEqual(owner[2], 'B')

    def test_no_cutover_means_the_old_rule(self):
        order = self.rank_order.RankOrder({'A': [(at(1, '08:00'), '0|a:')]}, None)
        self.assertFalse(order.active)
        owner = order.pick(self.candidates(('A', at(1, '09:00')), ('B', at(1, '10:00'))), at(1, '11:00'))
        self.assertEqual(owner[2], 'B')

    def test_a_ranked_ticket_beats_an_unranked_one_even_if_older(self):
        order = self.order({'A': [(at(1, '08:00'), '0|z:')]})
        owner = order.pick(self.candidates(('A', at(1, '09:00')), ('B', at(1, '10:00'))), at(1, '11:00'))
        self.assertEqual(owner[2], 'A')

    def test_unranked_tickets_use_the_old_tie_break(self):
        order = self.order({})
        owner = order.pick(self.candidates(('A', at(1, '09:00')), ('B', at(1, '10:00'))), at(1, '11:00'))
        self.assertEqual(owner[2], 'B')

    def test_equal_ranks_fall_back_to_the_old_tie_break(self):
        order = self.order({'A': [(at(1, '08:00'), '0|a:')], 'B': [(at(1, '08:00'), '0|a:')]})
        owner = order.pick(self.candidates(('A', at(1, '09:00')), ('B', at(1, '10:00'))), at(1, '11:00'))
        self.assertEqual(owner[2], 'B')

    def test_the_rank_in_force_is_the_latest_one_at_or_before_the_instant(self):
        order = self.order({'A': [(at(1, '08:00'), '0|b:'), (at(1, '11:00'), '0|a:')]})
        self.assertEqual(order.rank_at('A', at(1, '07:00')), '')
        self.assertEqual(order.rank_at('A', at(1, '10:59')), '0|b:')
        self.assertEqual(order.rank_at('A', at(1, '11:00')), '0|a:')

    def test_change_instants_only_cover_the_window_the_keys_and_the_cutover(self):
        order = self.order({
            'A': [(at(1, '08:00'), '0|b:'), (at(1, '11:00'), '0|a:'), (at(1, '15:00'), '0|c:')],
            'B': [(at(1, '12:00'), '0|d:')],
        })
        self.assertEqual(order.change_instants({'A'}, at(1, '09:00'), at(1, '14:00')), {at(1, '11:00')})
        self.assertEqual(order.change_instants({'A', 'B'}, at(1, '09:00'), at(1, '14:00')), {at(1, '11:00'), at(1, '12:00')})
        late = self.order({'A': [(at(1, '11:00'), '0|a:')]}, cutover=at(2, '00:00'))
        self.assertEqual(late.change_instants({'A'}, at(1, '00:00'), at(3, '00:00')), set())

    def event(self, ticket_id, received_at, **fields):
        from types import SimpleNamespace
        return SimpleNamespace(ticket_id=ticket_id, received_at=received_at, payload={'issue': {'fields': fields}})

    def test_timelines_keep_only_changes_and_carry_over_events_without_a_rank(self):
        events = [
            self.event(1, at(1, '08:00'), **{RANK_FIELD: '0|b:'}),
            self.event(1, at(1, '09:00')),                              # no rank in this event
            self.event(1, at(1, '10:00'), **{RANK_FIELD: '0|b:'}),      # unchanged
            self.event(1, at(1, '11:00'), **{RANK_FIELD: '0|a:'}),
        ]
        timelines = self.rank_order.build_timelines(events, {1: 'A'}, [])
        self.assertEqual(timelines, {'A': [(at(1, '08:00'), '0|b:'), (at(1, '11:00'), '0|a:')]})

    def test_the_stored_rank_adds_a_last_point_only_when_newer_and_different(self):
        from types import SimpleNamespace
        events = [self.event(1, at(1, '08:00'), **{RANK_FIELD: '0|b:'})]
        newer = SimpleNamespace(issue_key='A', rank='0|a:', rank_updated_at=at(1, '12:00'))
        older = SimpleNamespace(issue_key='A', rank='0|a:', rank_updated_at=at(1, '07:00'))
        same = SimpleNamespace(issue_key='A', rank='0|b:', rank_updated_at=at(1, '12:00'))
        self.assertEqual(self.rank_order.build_timelines(events, {1: 'A'}, [newer])['A'][-1], (at(1, '12:00'), '0|a:'))
        self.assertEqual(len(self.rank_order.build_timelines(events, {1: 'A'}, [older])['A']), 1)
        self.assertEqual(len(self.rank_order.build_timelines(events, {1: 'A'}, [same])['A']), 1)

    def test_a_ticket_with_only_a_stored_rank_gets_a_timeline(self):
        from types import SimpleNamespace
        ticket = SimpleNamespace(issue_key='A', rank='0|a:', rank_updated_at=at(1, '12:00'))
        self.assertEqual(self.rank_order.build_timelines([], {}, [ticket]), {'A': [(at(1, '12:00'), '0|a:')]})


class RankOrderConsumersTests(TestCase):
    """The same scenario through the time page, the map and the tag report (Thursday 2026-10-01, UTC, 09:00-18:00).

    A enters In Progress at 09:00 and B at 10:00; A is on top of the Jira board (lower Rank) from 08:00.
    Old rule: B owns 10:00 onwards. Rank rule: A owns everything, B is paused."""

    def setUp(self):
        from settings_hub.models import AppSetting, JiraStatusConfig
        self.AppSetting = AppSetting
        for name, category in (('In Progress', 'in_progress'), ('Bloqueado', 'blocked'), ('Done', 'done')):
            JiraStatusConfig.objects.update_or_create(status_name=name, defaults={'category': category})
        self.user = User.objects.create_user('agent_rank', password='pass')
        UserProfile.objects.update_or_create(user=self.user, defaults={'jira_account_id': ACCOUNT_ID})
        WorkSchedule.objects.update_or_create(
            user=self.user, defaults={'timezone': 'UTC', 'start_time': dt.time(9), 'end_time': dt.time(18)},
        )
        self.client.force_login(self.user)
        self.set_cutover('2026-09-01')
        self.now = at(1, '12:00')

    def set_cutover(self, value):
        if value is None:
            self.AppSetting.objects.filter(key='jira_rank_cutover').delete()
        else:
            self.AppSetting.objects.update_or_create(key='jira_rank_cutover', defaults={'value': value})

    def ticket(self, key, entered, rank, parent='', labels=('Smart',)):
        ticket = JiraTicket.objects.create(
            issue_key=key, title=key, status='In Progress', parent_key=parent, labels=list(labels),
            assignee='Agent', assignee_account_id=ACCOUNT_ID,
        )
        JiraEvent.objects.create(
            ticket=ticket, event_type='jira:issue_updated', received_at=entered,
            payload={'changelog': {'items': [{'field': 'status', 'fromString': 'Open', 'toString': 'In Progress'}]}},
        )
        self.rerank(ticket, at(1, '08:00'), rank)
        return ticket

    def rerank(self, ticket, when, rank):
        JiraEvent.objects.create(
            ticket=ticket, event_type='jira:issue_updated', received_at=when,
            payload={'issue': {'fields': {RANK_FIELD: rank}}},
        )

    def scenario(self):
        self.a = self.ticket('GITIN-A', at(1, '09:00'), '0|aaaaaa:')
        self.b = self.ticket('GITIN-B', at(1, '10:00'), '0|bbbbbb:')

    def page_ip(self, **params):
        params.setdefault('range', 'custom')
        params.setdefault('date_from', '2026-10-01')
        params.setdefault('date_to', '2026-10-01')
        with mock.patch('django.utils.timezone.now', return_value=self.now):
            response = self.client.get(reverse('timetracking-current'), params)
        self.assertEqual(response.status_code, 200)
        index = response.context['all_statuses'].index('In Progress')
        shown = {row['ticket'].issue_key: row['cells'][index]['duration'] for row in response.context['pivot_rows']}
        return response, shown

    def map_secs(self):
        from collections import defaultdict
        with mock.patch('django.utils.timezone.now', return_value=self.now):
            page = self.client.get(reverse('timetracking-map'), {
                'range': 'custom', 'date_from': '2026-10-01', 'date_to': '2026-10-01',
            })
        self.assertEqual(page.status_code, 200)
        secs = defaultdict(int)
        for day in page.context['focus_days']:
            for card in day['cards']:
                secs[card['key']] += card['secs']
        return dict(secs)

    def tag_rows(self):
        with mock.patch('django.utils.timezone.now', return_value=self.now):
            response = self.client.get(reverse('timetracking-report'), {
                'range': 'custom', 'date_from': '2026-10-01', 'date_to': '2026-10-01', 'tags': ['Smart'],
            })
        self.assertEqual(response.status_code, 200)
        return {r['key']: r for s in response.context['sections'] for r in s['rows']}

    def test_the_lowest_rank_owns_the_time_on_every_consumer(self):
        self.scenario()
        _, shown = self.page_ip()
        self.assertEqual(shown['GITIN-A'], '3h 0m')
        self.assertNotEqual(shown.get('GITIN-B'), '2h 0m')
        self.assertEqual(self.map_secs().get('GITIN-A'), 3 * 3600)
        self.assertNotIn('GITIN-B', self.map_secs())
        rows = self.tag_rows()
        self.assertEqual(rows['GITIN-A']['ip_wh'], 3 * 3600)
        self.assertEqual(rows['GITIN-B']['ip_wh'], 0)
        self.assertEqual(rows['GITIN-B']['overlap_wh'], 2 * 3600)

    def test_before_the_cutover_the_latest_entry_still_wins_everywhere(self):
        self.scenario()
        self.set_cutover('2026-10-02')
        _, shown = self.page_ip()
        self.assertEqual(shown['GITIN-A'], '1h 0m')
        self.assertEqual(shown['GITIN-B'], '2h 0m')
        self.assertEqual(self.map_secs(), {'GITIN-A': 3600, 'GITIN-B': 7200})
        rows = self.tag_rows()
        self.assertEqual((rows['GITIN-A']['ip_wh'], rows['GITIN-B']['ip_wh']), (3600, 7200))

    def test_no_cutover_setting_means_the_old_rule(self):
        self.scenario()
        self.set_cutover(None)
        _, shown = self.page_ip()
        self.assertEqual((shown['GITIN-A'], shown['GITIN-B']), ('1h 0m', '2h 0m'))

    def test_no_rank_at_all_gives_the_old_result(self):
        self.a = JiraTicket.objects.create(issue_key='GITIN-A', title='A', status='In Progress', assignee_account_id=ACCOUNT_ID)
        self.b = JiraTicket.objects.create(issue_key='GITIN-B', title='B', status='In Progress', assignee_account_id=ACCOUNT_ID)
        for ticket, entered in ((self.a, at(1, '09:00')), (self.b, at(1, '10:00'))):
            JiraEvent.objects.create(
                ticket=ticket, event_type='jira:issue_updated', received_at=entered,
                payload={'changelog': {'items': [{'field': 'status', 'fromString': 'Open', 'toString': 'In Progress'}]}},
            )
        _, shown = self.page_ip()
        self.assertEqual((shown['GITIN-A'], shown['GITIN-B']), ('1h 0m', '2h 0m'))

    def test_a_rerank_during_the_day_hands_the_time_over_at_that_instant(self):
        self.scenario()
        self.rerank(self.b, at(1, '11:00'), '0|000000:')   # B dragged above A at 11:00
        _, shown = self.page_ip()
        self.assertEqual(shown['GITIN-A'], '2h 0m')
        self.assertEqual(shown['GITIN-B'], '1h 0m')
        self.assertEqual(self.map_secs(), {'GITIN-A': 7200, 'GITIN-B': 3600})
        rows = self.tag_rows()
        self.assertEqual((rows['GITIN-A']['ip_wh'], rows['GITIN-B']['ip_wh']), (7200, 3600))

    def test_a_stored_rank_without_events_is_used(self):
        self.scenario()
        # Jira rebalanced and reconcile recorded B on top from 11:00, with no event.
        JiraTicket.objects.filter(pk=self.b.pk).update(rank='0|000000:', rank_updated_at=at(1, '11:00'))
        _, shown = self.page_ip()
        self.assertEqual((shown['GITIN-A'], shown['GITIN-B']), ('2h 0m', '1h 0m'))

    def test_a_parent_still_yields_to_its_active_subtask(self):
        self.a = self.ticket('GITIN-A', at(1, '09:00'), '0|aaaaaa:')                       # parent, top of the board
        self.c = self.ticket('GITIN-C', at(1, '10:00'), '0|cccccc:', parent='GITIN-A')    # its subtask
        self.b = self.ticket('GITIN-B', at(1, '10:30'), '0|bbbbbb:')
        self.now = at(1, '11:00')
        _, shown = self.page_ip()
        self.assertEqual(shown['GITIN-A'], '1h 0m')    # 09:00-10:00, then it yields to its subtask
        self.assertEqual(shown['GITIN-C'], '30m')      # 10:00-10:30, then B ranks above it
        self.assertEqual(shown['GITIN-B'], '30m')

    def test_overlap_mode_is_unchanged(self):
        self.scenario()
        _, shown = self.page_ip(time='overlap')
        self.assertEqual(shown['GITIN-A'], '3h 0m')
        self.assertEqual(shown['GITIN-B'], '2h 0m')

    def test_the_time_page_totals_agree_with_the_map(self):
        self.scenario()
        response, shown = self.page_ip()
        report_secs = sum(t['secs'] for t in response.context['status_totals'] if t['status'] == 'In Progress')
        self.assertEqual(sum(self.map_secs().values()), report_secs)
