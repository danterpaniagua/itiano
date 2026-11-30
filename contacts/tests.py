import json

from django.contrib.auth.models import User
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .models import Contact, ContactChannel
from .templatetags.contact_filters import to_json


class ToJsonFilterTests(SimpleTestCase):
    def test_returns_valid_json(self):
        self.assertEqual(json.loads(to_json({'X-Token': 'a"b'})), {'X-Token': 'a"b'})

    def test_empty_values_become_empty_object(self):
        self.assertEqual(to_json(None), '{}')
        self.assertEqual(to_json({}), '{}')

    def test_attribute_cannot_be_broken_out_of(self):
        html = Template('{% load contact_filters %}<a data-h="{{ h|to_json }}">').render(Context({'h': {'k': '"><script>alert(1)</script>'}}))
        self.assertNotIn('<script>', html)
        self.assertNotIn('"><', html)


class ContactDetailHeadersTests(TestCase):
    def test_post_channel_headers_render_as_escaped_json(self):
        user = User.objects.create_user('agent_test', password='x', is_staff=True)
        self.client.force_login(user)
        contact = Contact.objects.create(first_name='Ana', last_name='Test')
        ContactChannel.objects.create(
            contact=contact, type=ContactChannel.TYPE_POST, label='hook', url='https://x.test/h',
            headers={'X-Evil': '"><script>alert(1)</script>'},
        )
        response = self.client.get(reverse('contact-detail', args=[contact.pk]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn('<script>alert(1)</script>', content)
        self.assertIn('data-headers="{&quot;X-Evil&quot;', content)
