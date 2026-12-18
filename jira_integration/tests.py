import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.models import Team
from notifications.models import Notification
from settings_hub.models import AppSetting

from .management.commands.jira_reconcile import DEFAULT_LAST_COUNT, DEFAULT_LOOKBACK_HOURS, Command, WATERMARK_KEY
from .models import JiraEvent, JiraTicket
from .views import _build_summary

SAMPLE_PAYLOAD = {
    'webhookEvent': 'jira:issue_updated',
    'issue': {
        'key': 'PROJ-1',
        'fields': {
            'summary': 'Fix login bug',
            'project': {'key': 'PROJ'},
            'issuetype': {'name': 'Bug'},
            'status': {'name': 'In Progress'},
        },
    },
    'changelog': {
        'items': [
            {'field': 'status', 'fromString': 'Open', 'toString': 'In Progress'},
        ]
    },
}


def _make_signature(secret, body):
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f'sha256={sig}'


TEST_SECRET = 'testsecret'


class WebhookViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.url = reverse('jira-webhook')
        self.body = json.dumps(SAMPLE_PAYLOAD).encode()

    def _signed_post(self, body):
        sig = _make_signature(TEST_SECRET, body)
        with self.settings(JIRA_WEBHOOK_SECRET=TEST_SECRET):
            return self.client.post(
                self.url,
                data=body,
                content_type='application/json',
                HTTP_X_HUB_SIGNATURE=sig,
            )

    def test_rejects_get(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)

    def test_valid_payload_no_secret(self):
        with self.settings(JIRA_WEBHOOK_SECRET=''):
            response = self.client.post(
                self.url, data=self.body, content_type='application/json'
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(JiraTicket.objects.count(), 1)
        self.assertEqual(JiraEvent.objects.count(), 1)

    def test_invalid_signature_rejected(self):
        with self.settings(JIRA_WEBHOOK_SECRET=TEST_SECRET):
            response = self.client.post(
                self.url,
                data=self.body,
                content_type='application/json',
                HTTP_X_HUB_SIGNATURE='sha256=invalidsig',
            )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(JiraTicket.objects.count(), 0)

    def test_valid_signature_accepted(self):
        response = self._signed_post(self.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(JiraTicket.objects.count(), 1)

    def test_second_event_reuses_ticket(self):
        self._signed_post(self.body)
        self._signed_post(self.body)
        self.assertEqual(JiraTicket.objects.count(), 1)
        self.assertEqual(JiraEvent.objects.count(), 2)

    def test_payload_without_issue_returns_200(self):
        body = json.dumps({'webhookEvent': 'jira:issue_updated'}).encode()
        response = self._signed_post(body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(JiraTicket.objects.count(), 0)

    def test_invalid_json_returns_400(self):
        response = self._signed_post(b'not json')
        self.assertEqual(response.status_code, 400)

    def test_received_at_uses_payload_timestamp_when_present(self):
        payload = dict(SAMPLE_PAYLOAD, timestamp=1798758000000)  # 2026-12-31T23:00:00Z
        body = json.dumps(payload).encode()
        self._signed_post(body)
        event = JiraEvent.objects.get()
        self.assertEqual(event.received_at, parse_datetime('2026-12-31T23:00:00+00:00'))


class BuildSummaryTests(TestCase):
    def test_changelog_items(self):
        summary = _build_summary('jira:issue_updated', SAMPLE_PAYLOAD)
        self.assertIn('status', summary)
        self.assertIn('In Progress', summary)

    def test_comment_fallback(self):
        payload = {
            'webhookEvent': 'jira:issue_commented',
            'issue': {},
            'comment': {'author': {'displayName': 'Alice'}},
        }
        summary = _build_summary('jira:issue_commented', payload)
        self.assertIn('Alice', summary)

    def test_event_type_fallback(self):
        payload = {'webhookEvent': 'jira:issue_created', 'issue': {}}
        summary = _build_summary('jira:issue_created', payload)
        self.assertIsInstance(summary, str)
        self.assertTrue(len(summary) > 0)


class TicketListViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('agent', password='pass')
        self.url = reverse('jira-ticket-list')

    def test_redirects_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_returns_200_for_authenticated(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_lists_tickets(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, 'PROJ-1')


class TicketListPaginationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('agent', password='pass')
        self.client.force_login(self.user)
        self.url = reverse('jira-ticket-list')
        JiraTicket.objects.bulk_create([
            JiraTicket(issue_key=f'PROJ-{i}', title=f'Ticket {i}', status='Done' if i % 2 else 'Open', labels=['ops'] if i % 3 == 0 else [])
            for i in range(1, 121)
        ])

    def test_first_page_has_fifty_tickets_and_the_total(self):
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['tickets']), 50)
        self.assertEqual(response.context['total_count'], 120)
        self.assertContains(response, '1&ndash;50 of 120')

    def test_last_page_has_the_remainder(self):
        response = self.client.get(self.url, {'page': 3})
        self.assertEqual(len(response.context['tickets']), 20)
        self.assertNotContains(response, 'page=4')

    def test_bad_or_out_of_range_page_falls_back(self):
        self.assertEqual(self.client.get(self.url, {'page': 'abc'}).status_code, 200)
        self.assertEqual(len(self.client.get(self.url, {'page': 'abc'}).context['tickets']), 50)
        self.assertEqual(len(self.client.get(self.url, {'page': 99}).context['tickets']), 20)

    def test_filters_are_kept_in_the_page_links_and_total(self):
        response = self.client.get(self.url, {'statuses': 'Done'})
        self.assertEqual(response.context['total_count'], 60)
        self.assertContains(response, 'statuses=Done&amp;page=2')

    def test_single_page_has_no_pager(self):
        response = self.client.get(self.url, {'statuses': 'Open', 'labels': 'ops'})
        self.assertLess(response.context['total_count'], 51)
        self.assertNotContains(response, 'Ticket pages')

    def test_status_badge_is_not_beside_the_action_buttons_on_cards(self):
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertNotIn('badge bg-secondary text-nowrap', html)


class TicketDetailViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('agent', password='pass')
        self.ticket = JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        self.url = reverse('jira-ticket-detail', args=['PROJ-1'])

    def test_returns_200(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'PROJ-1')

    def test_unknown_key_returns_404(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('jira-ticket-detail', args=['UNKNOWN-99']))
        self.assertEqual(response.status_code, 404)


class OpenInSandboxViewTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pass', is_staff=True)
        self.regular = User.objects.create_user('user', password='pass', is_staff=False)
        self.ticket = JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        self.event = JiraEvent.objects.create(
            ticket=self.ticket,
            event_type='jira:issue_updated',
            summary='status changed',
            payload=SAMPLE_PAYLOAD,
        )
        self.url = reverse('jira-open-sandbox', args=['PROJ-1', self.event.pk])

    def test_non_staff_gets_403(self):
        self.client.force_login(self.regular)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_staff_sets_session_and_redirects(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('sandbox_payload', self.client.session)


class FakeResponse:
    def __init__(self, json_data, status_code=200, headers=None):
        self._json_data = json_data
        self.status_code = status_code
        self.headers = headers or {}

    def json(self):
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f'HTTP {self.status_code}')


def _changelog_history(history_id, to_status, created):
    return {
        'id': history_id,
        'created': created,
        'items': [{'field': 'status', 'fromString': 'Open', 'toString': to_status}],
    }


def _mock_get(search_response, changelog_response, captured_jql=None,
               issue_response=None, comments_response=None):
    issue_response = issue_response if issue_response is not None else {'fields': {'summary': 'Bug'}}
    comments_response = comments_response if comments_response is not None else {'comments': [], 'total': 0}

    def _get(self, url, params=None, timeout=None):
        if url.endswith('/rest/api/3/search/jql'):
            if captured_jql is not None:
                captured_jql.append(params.get('jql', ''))
            return FakeResponse(search_response)
        if url.endswith('/changelog'):
            return FakeResponse(changelog_response)
        if url.endswith('/comment'):
            return FakeResponse(comments_response)
        return FakeResponse(issue_response)
    return _get


JIRA_SETTINGS = {
    'JIRA_API_BASE_URL': 'https://fake.atlassian.net',
    'JIRA_API_EMAIL': 'bot@example.com',
    'JIRA_API_TOKEN': 'faketoken',
}


class JiraReconcileCommandTests(TestCase):
    def _run(self):
        call_command('jira_reconcile')

    def test_missing_credentials_aborts(self):
        with self.settings(JIRA_API_BASE_URL='', JIRA_API_EMAIL='', JIRA_API_TOKEN=''):
            self._run()
        self.assertEqual(JiraEvent.objects.count(), 0)
        self.assertFalse(AppSetting.objects.filter(key=WATERMARK_KEY).exists())

    def test_backfills_missing_status_event_and_advances_watermark(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(JiraEvent.objects.count(), 1)
        event = JiraEvent.objects.get()
        self.assertEqual(event.payload['changelog']['id'], '9001')
        self.assertEqual(parse_datetime('2026-08-27T10:00:00.000+0000'), event.received_at)

        ticket = JiraTicket.objects.get(issue_key='PROJ-1')
        self.assertEqual(ticket.status, 'In Progress')
        self.assertTrue(AppSetting.objects.filter(key=WATERMARK_KEY).exists())

    def test_rerun_does_not_duplicate_events(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()
            self._run()

        self.assertEqual(JiraEvent.objects.count(), 1)

    def test_unknown_ticket_skipped_without_error(self):
        search_response = {'issues': [{'key': 'PROJ-404'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(JiraEvent.objects.count(), 0)
        self.assertEqual(JiraTicket.objects.count(), 0)

    def test_does_not_roll_back_newer_status(self):
        ticket = JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Done')
        JiraEvent.objects.create(
            ticket=ticket,
            event_type='jira:issue_updated',
            summary='status changed',
            payload={'changelog': {'id': 'live-1', 'items': [{'field': 'status', 'toString': 'Done'}]}},
            received_at=timezone.now(),
        )
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2020-01-01T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        # The older backfilled history is still recorded for the timeline...
        self.assertEqual(JiraEvent.objects.filter(payload__changelog__id='9001').count(), 1)
        # ...but it must not roll back the status the live webhook already set.
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'Done')

    def test_defaults_to_gitin_project_scope_when_unconfigured(self):
        search_response = {'issues': [], 'total': 0}
        captured = []
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, {}, captured)):
            self._run()

        self.assertEqual(len(captured), 1)
        self.assertIn('project in ("GITIN")', captured[0])

    def test_uses_configured_project_scope(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ, OPS')
        search_response = {'issues': [], 'total': 0}
        captured = []
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, {}, captured)):
            self._run()

        self.assertIn('project in ("PROJ", "OPS")', captured[0])

    def test_empty_project_scope_setting_scans_all_projects(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='')
        search_response = {'issues': [], 'total': 0}
        captured = []
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, {}, captured)):
            self._run()

        self.assertNotIn('project in', captured[0])

    def test_refreshes_body_fields_without_touching_status(self):
        ticket = JiraTicket.objects.create(issue_key='PROJ-1', title='Old title', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        issue_response = {
            'fields': {
                'summary': 'New title',
                'project': {'key': 'PROJ'},
                'issuetype': {'name': 'Bug'},
                'assignee': {'displayName': 'Alice', 'accountId': 'acc-1'},
                'labels': ['urgent'],
            }
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(
                    search_response, changelog_response, issue_response=issue_response,
                )):
            self._run()

        ticket.refresh_from_db()
        self.assertEqual(ticket.title, 'New title')
        self.assertEqual(ticket.assignee, 'Alice')
        self.assertEqual(ticket.labels, ['urgent'])
        self.assertEqual(ticket.status, 'Open')

    def test_backfills_comments_and_dedupes_on_rerun(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        comments_response = {
            'comments': [{
                'id': 'c1',
                'created': '2026-08-27T10:00:00.000+0000',
                'author': {'displayName': 'Bob'},
                'body': {'type': 'doc'},
            }],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(
                    search_response, changelog_response, comments_response=comments_response,
                )):
            self._run()
            self._run()

        events = JiraEvent.objects.filter(event_type='jira:issue_commented')
        self.assertEqual(events.count(), 1)
        self.assertEqual(events.get().payload['comment']['id'], 'c1')

    def test_notifies_configured_recipients_on_by_time_completion(self):
        AppSetting.objects.create(key='jira_reconcile_notify_users', value='alice')
        User.objects.create(username='alice')
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        note = Notification.objects.get(source='jira_reconcile')
        self.assertEqual(note.message, 'jira_reconcile by_time: Updated: 1')

    def test_no_notification_when_no_recipients_configured(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(Notification.objects.count(), 0)

    def test_no_notification_when_system_wide_disabled(self):
        AppSetting.objects.create(key='jira_reconcile_notify_users', value='alice')
        AppSetting.objects.create(key='notifications_enabled', value='False')
        User.objects.create(username='alice')
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(Notification.objects.count(), 0)

    def test_notifies_configured_team_members(self):
        team = Team.objects.create(name='Ops')
        u1 = User.objects.create(username='teamuser1')
        u2 = User.objects.create(username='teamuser2')
        team.members.set([u1, u2])
        AppSetting.objects.create(key='jira_reconcile_notify_teams', value=str(team.pk))
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(Notification.objects.filter(user__in=[u1, u2]).count(), 2)

    def test_notifies_members_of_multiple_configured_teams(self):
        team_a = Team.objects.create(name='Ops')
        team_b = Team.objects.create(name='Support')
        u1 = User.objects.create(username='opsuser')
        u2 = User.objects.create(username='supportuser')
        team_a.members.set([u1])
        team_b.members.set([u2])
        AppSetting.objects.create(
            key='jira_reconcile_notify_teams', value=f'{team_a.pk},{team_b.pk}'
        )
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(Notification.objects.filter(user__in=[u1, u2]).count(), 2)

    def test_deduplicates_user_configured_both_individually_and_via_team(self):
        team = Team.objects.create(name='Ops')
        u1 = User.objects.create(username='bothuser')
        team.members.set([u1])
        AppSetting.objects.create(key='jira_reconcile_notify_teams', value=str(team.pk))
        AppSetting.objects.create(key='jira_reconcile_notify_users', value='bothuser')
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            self._run()

        self.assertEqual(Notification.objects.filter(user=u1).count(), 1)


class JiraReconcileLastModeTests(TestCase):
    def test_creates_missing_tickets_for_explicit_range(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ')
        search_response = {'issues': [{'key': 'PROJ-10'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        issue_response = {'fields': {'summary': 'Bug', 'status': {'name': 'Open'}}}
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(
                    search_response, changelog_response, issue_response=issue_response,
                )):
            call_command('jira_reconcile', 'last', '3')

        self.assertEqual(
            set(JiraTicket.objects.values_list('issue_key', flat=True)),
            {'PROJ-8', 'PROJ-9', 'PROJ-10'},
        )
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-10').status, 'Open')

    def test_does_not_advance_by_time_watermark(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ')
        search_response = {'issues': [{'key': 'PROJ-5'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            call_command('jira_reconcile', 'last', '2')

        self.assertFalse(AppSetting.objects.filter(key=WATERMARK_KEY).exists())

    def test_uses_configured_default_count_when_omitted(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ')
        AppSetting.objects.create(key='jira_reconcile_last_count', value='2')
        search_response = {'issues': [{'key': 'PROJ-20'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            call_command('jira_reconcile', 'last')

        self.assertEqual(JiraTicket.objects.count(), 2)

    def test_falls_back_to_constant_default_on_invalid_count_setting(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ')
        AppSetting.objects.create(key='jira_reconcile_last_count', value='not-a-number')
        search_response = {'issues': [{'key': 'PROJ-500'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            call_command('jira_reconcile', 'last')

        self.assertEqual(JiraTicket.objects.count(), DEFAULT_LAST_COUNT)

    def test_explicit_cli_count_overrides_configured_default(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ')
        AppSetting.objects.create(key='jira_reconcile_last_count', value='50')
        search_response = {'issues': [{'key': 'PROJ-20'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            call_command('jira_reconcile', 'last', '3')

        self.assertEqual(JiraTicket.objects.count(), 3)

    def test_notifies_with_last_mode_message_format(self):
        AppSetting.objects.create(key='jira_reconcile_projects', value='PROJ')
        AppSetting.objects.create(key='jira_reconcile_notify_users', value='bob')
        User.objects.create(username='bob')
        search_response = {'issues': [{'key': 'PROJ-10'}], 'total': 1}
        changelog_response = {
            'values': [_changelog_history('9001', 'In Progress', '2026-08-27T10:00:00.000+0000')],
            'total': 1,
        }
        with self.settings(**JIRA_SETTINGS), \
                patch('requests.Session.get', _mock_get(search_response, changelog_response)):
            call_command('jira_reconcile', 'last', '2')

        note = Notification.objects.get(source='jira_reconcile')
        self.assertEqual(note.message, 'jira_reconcile last: Created 2 Updated 2')


class JiraReconcileWatermarkLookbackTests(TestCase):
    def test_uses_configured_lookback_hours(self):
        AppSetting.objects.create(key='jira_reconcile_lookback_hours', value='2')
        watermark = Command()._get_watermark()
        expected = timezone.now() - timedelta(hours=2)
        self.assertAlmostEqual(watermark.timestamp(), expected.timestamp(), delta=5)

    def test_falls_back_to_constant_default_when_unset(self):
        watermark = Command()._get_watermark()
        expected = timezone.now() - timedelta(hours=DEFAULT_LOOKBACK_HOURS)
        self.assertAlmostEqual(watermark.timestamp(), expected.timestamp(), delta=5)

    def test_falls_back_to_constant_default_on_invalid_setting(self):
        AppSetting.objects.create(key='jira_reconcile_lookback_hours', value='oops')
        watermark = Command()._get_watermark()
        expected = timezone.now() - timedelta(hours=DEFAULT_LOOKBACK_HOURS)
        self.assertAlmostEqual(watermark.timestamp(), expected.timestamp(), delta=5)

    def test_falls_back_to_constant_default_on_zero_or_negative_setting(self):
        AppSetting.objects.create(key='jira_reconcile_lookback_hours', value='0')
        watermark = Command()._get_watermark()
        expected = timezone.now() - timedelta(hours=DEFAULT_LOOKBACK_HOURS)
        self.assertAlmostEqual(watermark.timestamp(), expected.timestamp(), delta=5)


RANK_FIELD = 'customfield_10019'


def _rank_payload(rank, timestamp, key='PROJ-1'):
    fields = dict(SAMPLE_PAYLOAD['issue']['fields'])
    if rank is not None:
        fields[RANK_FIELD] = rank
    return {
        'webhookEvent': 'jira:issue_updated', 'timestamp': timestamp,
        'issue': {'key': key, 'fields': fields},
    }


class WebhookRankTests(TestCase):
    """The Jira Rank carried by each event is kept on the ticket (v6.7.0)."""

    def setUp(self):
        self.client = Client()
        self.url = reverse('jira-webhook')

    def _post(self, payload):
        with self.settings(JIRA_WEBHOOK_SECRET=''):
            return self.client.post(self.url, data=json.dumps(payload).encode(), content_type='application/json')

    def test_event_with_a_rank_stores_it_on_the_ticket(self):
        self._post(_rank_payload('0|i0002v:', 1798758000000))
        ticket = JiraTicket.objects.get(issue_key='PROJ-1')
        self.assertEqual(ticket.rank, '0|i0002v:')
        self.assertEqual(ticket.rank_updated_at, parse_datetime('2026-12-31T23:00:00+00:00'))

    def test_event_without_a_rank_keeps_the_stored_one(self):
        self._post(_rank_payload('0|i0002v:', 1798758000000))
        self._post(_rank_payload(None, 1798758060000))
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-1').rank, '0|i0002v:')

    def test_same_rank_does_not_move_the_recorded_time(self):
        self._post(_rank_payload('0|i0002v:', 1798758000000))
        self._post(_rank_payload('0|i0002v:', 1798758600000))
        ticket = JiraTicket.objects.get(issue_key='PROJ-1')
        self.assertEqual(ticket.rank_updated_at, parse_datetime('2026-12-31T23:00:00+00:00'))

    def test_a_new_rank_replaces_the_old_one(self):
        self._post(_rank_payload('0|i0002v:', 1798758000000))
        self._post(_rank_payload('0|i0001a:', 1798758600000))
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-1').rank, '0|i0001a:')

    def test_an_older_event_delivered_late_does_not_roll_the_rank_back(self):
        self._post(_rank_payload('0|i0001a:', 1798758600000))
        self._post(_rank_payload('0|i0002v:', 1798758000000))   # older timestamp, arrives later
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-1').rank, '0|i0001a:')

    def test_the_event_payload_is_stored_untouched(self):
        self._post(_rank_payload('0|i0002v:', 1798758000000))
        self.assertEqual(JiraEvent.objects.get().payload['issue']['fields'][RANK_FIELD], '0|i0002v:')

    def test_a_configured_field_id_is_the_one_read(self):
        AppSetting.objects.update_or_create(key='jira_rank_field', defaults={'value': 'customfield_20001'})
        payload = _rank_payload('0|i0002v:', 1798758000000)
        payload['issue']['fields']['customfield_20001'] = '0|other:'
        self._post(payload)
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-1').rank, '0|other:')


class ReconcileRankTests(TestCase):
    def _run(self, issue_response, *args):
        search_response = {'issues': [{'key': 'PROJ-1'}], 'total': 1}
        changelog_response = {'values': [], 'total': 0}
        with self.settings(**JIRA_SETTINGS), patch('requests.Session.get', _mock_get(
                search_response, changelog_response, issue_response=issue_response)):
            call_command('jira_reconcile', *args)

    def test_a_differing_live_rank_is_stored_effective_now(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open', rank='0|old:')
        self._run({'fields': {'summary': 'Bug', RANK_FIELD: '0|new:'}})
        ticket = JiraTicket.objects.get(issue_key='PROJ-1')
        self.assertEqual(ticket.rank, '0|new:')
        self.assertLess(timezone.now() - ticket.rank_updated_at, timedelta(minutes=1))

    def test_an_equal_rank_is_left_alone(self):
        before = parse_datetime('2026-10-01T10:00:00+00:00')
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open', rank='0|same:', rank_updated_at=before)
        self._run({'fields': {'summary': 'Bug', RANK_FIELD: '0|same:'}})
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-1').rank_updated_at, before)

    def test_a_ticket_created_by_last_mode_gets_its_rank(self):
        AppSetting.objects.update_or_create(key='jira_reconcile_projects', defaults={'value': 'PROJ'})
        self._run({'fields': {'summary': 'Bug', 'status': {'name': 'Open'}, RANK_FIELD: '0|made:'}}, 'last', '1')
        self.assertEqual(JiraTicket.objects.get(issue_key='PROJ-1').rank, '0|made:')

    def test_the_rank_field_is_requested_from_jira(self):
        JiraTicket.objects.create(issue_key='PROJ-1', title='Bug', status='Open')
        seen = []

        def fake_get(self, url, params=None, timeout=None):
            if url.endswith('/search/jql'):
                return FakeResponse({'issues': [{'key': 'PROJ-1'}], 'total': 1})
            if url.endswith('/changelog'):
                return FakeResponse({'values': [], 'total': 0})
            if url.endswith('/comment'):
                return FakeResponse({'comments': [], 'total': 0})
            seen.append(params)
            return FakeResponse({'fields': {'summary': 'Bug'}})

        with self.settings(**JIRA_SETTINGS), patch('requests.Session.get', fake_get):
            call_command('jira_reconcile')
        self.assertIn(RANK_FIELD, seen[0]['fields'])


class RankSettingsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff_test', password='x', is_staff=True)
        self.user = User.objects.create_user('ope_test', password='x')
        self.url = reverse('settings-jira')

    def _post(self, field='customfield_10019', cutover='2026-12-20'):
        return self.client.post(self.url, {
            'rank_settings_form': '1', 'jira_rank_field': field, 'jira_rank_cutover': cutover,
        })

    def test_defaults_and_fallbacks(self):
        from . import rank
        AppSetting.objects.filter(key__in=['jira_rank_field', 'jira_rank_cutover']).delete()
        self.assertEqual(rank.rank_field(), 'customfield_10019')
        self.assertIsNone(rank.cutover_date())
        AppSetting.objects.create(key='jira_rank_field', value='not-a-field')
        AppSetting.objects.create(key='jira_rank_cutover', value='31/12/2026')
        self.assertEqual(rank.rank_field(), 'customfield_10019')
        self.assertIsNone(rank.cutover_date())

    def test_staff_saves_both_settings(self):
        from . import rank
        self.client.force_login(self.staff)
        self._post(field='customfield_20001', cutover='2026-12-20')
        self.assertEqual(rank.rank_field(), 'customfield_20001')
        self.assertEqual(rank.cutover_date().isoformat(), '2026-12-20')

    def test_invalid_values_are_rejected_and_nothing_changes(self):
        from . import rank
        self.client.force_login(self.staff)
        self._post(field='customfield_20001', cutover='2026-12-20')
        self._post(field='customfield_abc', cutover='2026-12-21')
        self._post(field='customfield_30000', cutover='not-a-date')
        self.assertEqual(rank.rank_field(), 'customfield_20001')
        self.assertEqual(rank.cutover_date().isoformat(), '2026-12-20')

    def test_non_staff_cannot_change_them(self):
        from . import rank
        self.client.force_login(self.user)
        self.assertEqual(self._post(field='customfield_20001').status_code, 403)
        self.assertEqual(rank.rank_field(), 'customfield_10019')

    def test_the_page_shows_the_current_values(self):
        self.client.force_login(self.staff)
        self._post(field='customfield_20001', cutover='2026-12-20')
        html = self.client.get(self.url).content.decode()
        self.assertIn('value="customfield_20001"', html)
        self.assertIn('value="2026-12-20"', html)

    def test_the_cutover_migration_keeps_a_value_staff_already_set(self):
        import importlib
        from django.apps import apps
        migration = importlib.import_module('jira_integration.migrations.0004_set_rank_cutover')
        AppSetting.objects.update_or_create(key='jira_rank_cutover', defaults={'value': '2026-11-11'})
        migration.set_cutover(apps, None)
        self.assertEqual(AppSetting.objects.get(key='jira_rank_cutover').value, '2026-11-11')

    def test_the_cutover_migration_sets_today_when_absent(self):
        import datetime
        import importlib
        from django.apps import apps
        migration = importlib.import_module('jira_integration.migrations.0004_set_rank_cutover')
        AppSetting.objects.filter(key='jira_rank_cutover').delete()
        migration.set_cutover(apps, None)
        self.assertEqual(AppSetting.objects.get(key='jira_rank_cutover').value, datetime.date.today().isoformat())
