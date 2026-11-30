from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Action


class ActionListViewTests(TestCase):
    """/automations/ redirects to the action list; it used to crash because the view passed the manager, not a queryset."""

    def setUp(self):
        self.staff = User.objects.create_user('agent_test', password='x', is_staff=True)
        self.client.force_login(self.staff)

    def _action(self, name='Jira to ticket'):
        return Action.objects.create(
            name=name, action_type=Action.ACTION_CREATE_TICKET,
            field_mappings={'key': '$.issue.key', 'title': '$.issue.fields.summary'},
            system_user=self.staff,
        )

    def test_index_redirects_to_the_action_list(self):
        response = self.client.get(reverse('automations-index'))
        self.assertRedirects(response, reverse('automations-action-list'))

    def test_empty_list_renders(self):
        response = self.client.get(reverse('automations-action-list'))
        self.assertEqual(response.status_code, 200)

    def test_list_shows_actions_with_their_trigger_count(self):
        self._action('Jira to ticket')
        self._action('Second action')
        response = self.client.get(reverse('automations-action-list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Jira to ticket')
        self.assertContains(response, 'Second action')
        self.assertContains(response, '0 trigger')

    def test_non_staff_is_forbidden(self):
        user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('automations-action-list')).status_code, 403)
