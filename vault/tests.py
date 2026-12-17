from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Team
from settings_hub.models import AppSetting

from .crypto import encrypt_for_credential
from .models import Container, ContainerAccess, Credential
from .views import clipboard_ttl_seconds

SECRET = 'S3cr3t-Pa55word'
PASSPHRASE = 'Pa55phrase-xyz'
PRIVATE_KEY = '-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkq\n-----END PRIVATE KEY-----'


def make_credential(owner, credential_type=Credential.TYPE_PASSWORD, **fields):
    credential = Credential(owner=owner, credential_type=credential_type, name=fields.pop('name', 'Prod DB'), **fields)
    credential.save()
    return credential


def set_secret(credential, owner, field, plaintext):
    setattr(credential, field, encrypt_for_credential(credential, owner, plaintext))
    credential.save()


class CredentialDetailTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('ope_test', password='x')
        self.outsider = User.objects.create_user('agent_test', password='x')
        self.credential = make_credential(self.owner, url='https://db.example.com', username='admin')
        set_secret(self.credential, self.owner, 'encrypted_password', SECRET)
        self.url = reverse('vault-detail', args=[self.credential.pk])

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response.url)

    def test_owner_sees_metadata_and_copy_buttons(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Prod DB')
        self.assertContains(response, 'https://db.example.com')
        self.assertContains(response, 'admin')
        self.assertContains(response, 'data-copy-secret="key"')
        self.assertContains(response, 'data-copy-target="f-url"')
        self.assertContains(response, 'data-copy-target="f-username"')

    def test_page_never_contains_secret_or_ciphertext(self):
        self.client.force_login(self.owner)
        html = self.client.get(self.url).content.decode()
        self.assertNotIn(SECRET, html)
        self.assertNotIn(self.credential.encrypted_password, html)

    def test_no_access_is_403(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_soft_deleted_is_404(self):
        self.credential.is_deleted = True
        self.credential.save()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_missing_is_404(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('vault-detail', args=['0'*19+'99999'])).status_code, 404)

    def test_legacy_team_member_can_open_but_not_edit(self):
        team = Team.objects.create(name='Ops')
        team.members.add(self.outsider)
        self.credential.visibility = Credential.VIS_TEAM
        self.credential.team = team
        self.credential.save()
        self.client.force_login(self.outsider)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse('vault-edit', args=[self.credential.pk]))

    def test_container_grant_read_and_read_write(self):
        team = Team.objects.create(name='Devs')
        team.members.add(self.outsider)
        parent = Container.objects.create(name='Infra', created_by=self.owner)
        container = Container.objects.create(name='Databases', parent=parent, created_by=self.owner)
        grant = ContainerAccess.objects.create(container=container, team=team, access_level='read')
        credential = make_credential(self.owner, container=container, name='Shared')
        url = reverse('vault-detail', args=[credential.pk])
        edit_url = reverse('vault-edit', args=[credential.pk])
        self.client.force_login(self.outsider)
        response = self.client.get(url)
        self.assertContains(response, 'Infra / Databases')
        self.assertNotContains(response, edit_url)
        grant.access_level = 'read_write'
        grant.save()
        self.assertContains(self.client.get(url), edit_url)

    def test_owner_sees_edit(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.url), reverse('vault-edit', args=[self.credential.pk]))

    def test_secret_row_absent_when_field_empty(self):
        empty = make_credential(self.owner, name='Empty')
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(reverse('vault-detail', args=[empty.pk])), 'data-copy-secret="')

    def test_api_key_has_key_and_secret_buttons(self):
        credential = make_credential(self.owner, Credential.TYPE_API_KEY, name='API')
        set_secret(credential, self.owner, 'encrypted_password', SECRET)
        set_secret(credential, self.owner, 'encrypted_passphrase', PASSPHRASE)
        self.client.force_login(self.owner)
        html = self.client.get(reverse('vault-detail', args=[credential.pk])).content.decode()
        self.assertIn('data-copy-secret="key"', html)
        self.assertIn('data-copy-secret="secret"', html)
        self.assertNotIn(SECRET, html)
        self.assertNotIn(PASSPHRASE, html)

    def test_ssh_key_shows_public_key_but_never_the_private_key(self):
        credential = make_credential(self.owner, Credential.TYPE_SSH_KEY, name='SSH', public_key='ssh-ed25519 AAAAC3Nza user@host')
        set_secret(credential, self.owner, 'encrypted_private_key', PRIVATE_KEY)
        self.client.force_login(self.owner)
        html = self.client.get(reverse('vault-detail', args=[credential.pk])).content.decode()
        self.assertIn('ssh-ed25519 AAAAC3Nza user@host', html)
        self.assertIn('data-copy-secret="key"', html)
        self.assertNotIn('MIIEvQIBADANBgkq', html)
        self.assertNotIn(credential.encrypted_private_key, html)

    def test_certificate_shows_pem_but_never_the_private_key(self):
        credential = make_credential(self.owner, Credential.TYPE_CERTIFICATE, name='Cert', certificate_pem='-----BEGIN CERTIFICATE-----\nAAA\n-----END CERTIFICATE-----')
        set_secret(credential, self.owner, 'encrypted_private_key', PRIVATE_KEY)
        self.client.force_login(self.owner)
        html = self.client.get(reverse('vault-detail', args=[credential.pk])).content.decode()
        self.assertIn('BEGIN CERTIFICATE', html)
        self.assertNotIn('MIIEvQIBADANBgkq', html)

    def test_copy_response_is_no_store_and_returns_the_secret(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('vault-copy', args=[self.credential.pk]), {'field': 'key'})
        self.assertEqual(response.json(), {'secret': SECRET})
        self.assertIn('no-store', response['Cache-Control'])

    def test_ttl_reaches_the_page(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.url), 'const clipboardTtl = 30;')
        AppSetting.objects.create(key='vault_clipboard_ttl_seconds', value='45')
        self.assertContains(self.client.get(self.url), 'const clipboardTtl = 45;')

    def test_ttl_zero_hides_the_notice(self):
        AppSetting.objects.create(key='vault_clipboard_ttl_seconds', value='0')
        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        self.assertContains(response, 'const clipboardTtl = 0;')
        self.assertNotContains(response, 'is cleared from the clipboard')


class VaultListLinkTests(TestCase):
    def test_list_links_to_the_page_and_shares_the_ttl_script(self):
        owner = User.objects.create_user('ope_test', password='x')
        credential = make_credential(owner)
        self.client.force_login(owner)
        response = self.client.get(reverse('vault-list'))
        self.assertContains(response, reverse('vault-detail', args=[credential.pk]))
        self.assertContains(response, 'const clipboardTtl = 30;')
        self.assertContains(response, 'copyToClipboard(data.secret, true)')
        self.assertContains(response, 'armClipboardClear')
        self.assertContains(response, 'Clear now')


class ClipboardTtlSettingTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('admin_t', password='x', is_staff=True)
        self.user = User.objects.create_user('agent_test', password='x')
        self.url = reverse('settings-vault-clipboard-ttl')

    def test_default_is_30(self):
        self.assertEqual(clipboard_ttl_seconds(), 30)

    def test_invalid_stored_value_falls_back_to_default(self):
        AppSetting.objects.create(key='vault_clipboard_ttl_seconds', value='abc')
        self.assertEqual(clipboard_ttl_seconds(), 30)

    def test_staff_saves_one_value_for_every_user(self):
        self.client.force_login(self.staff)
        self.client.post(self.url, {'ttl': '60'})
        self.assertEqual(clipboard_ttl_seconds(), 60)
        self.assertEqual(AppSetting.objects.filter(key='vault_clipboard_ttl_seconds').count(), 1)
        self.client.force_login(self.user)
        owner_cred = make_credential(self.user)
        self.assertContains(self.client.get(reverse('vault-detail', args=[owner_cred.pk])), 'const clipboardTtl = 60;')

    def test_zero_is_accepted(self):
        self.client.force_login(self.staff)
        self.client.post(self.url, {'ttl': '0'})
        self.assertEqual(clipboard_ttl_seconds(), 0)

    def test_invalid_values_are_rejected(self):
        self.client.force_login(self.staff)
        for bad in ('-1', '3601', 'abc', ''):
            self.client.post(self.url, {'ttl': bad})
        self.assertFalse(AppSetting.objects.filter(key='vault_clipboard_ttl_seconds').exists())

    def test_non_staff_cannot_change_it(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'ttl': '5'})
        self.assertIn(response.status_code, (302, 403))
        self.assertFalse(AppSetting.objects.filter(key='vault_clipboard_ttl_seconds').exists())

    def test_settings_page_shows_the_current_value(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse('settings-vault')), 'name="ttl" value="30"')


class ImportSessionTests(TestCase):
    """The parsed import holds plaintext secrets: the session must only carry them encrypted."""

    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)
        def string(key, value):
            return f'<String><Key>{key}</Key><Value>{value}</Value></String>'

        self.xml = (
            '<?xml version="1.0"?><KeePassFile><Root><Group><Entry>'
            + string('Title', 'Prod DB') + string('UserName', 'admin') + string('Password', SECRET)
            + string('URL', 'https://db.example.com') + string('Notes', 'root access note')
            + '</Entry></Group></Root></KeePassFile>'
        ).encode()

    def _upload(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile('export.xml', self.xml)})

    def test_session_never_holds_plaintext_secrets(self):
        response = self._upload()
        self.assertEqual(response.status_code, 200)
        stored = self.client.session.get('vault_import')
        self.assertIsInstance(stored, str)
        self.assertNotIn(SECRET, stored)
        self.assertNotIn('root access note', stored)

    def test_confirm_creates_credential_with_encrypted_notes(self):
        from .crypto import decrypt_for_user
        self._upload()
        response = self.client.post(reverse('vault-import-confirm'))
        self.assertRedirects(response, reverse('vault-list'))
        credential = Credential.objects.get(owner=self.user, name='Prod DB')
        self.assertNotIn('root access note', credential.encrypted_notes)
        self.assertEqual(decrypt_for_user(self.user, credential.encrypted_notes), 'root access note')
        self.assertEqual(decrypt_for_user(self.user, credential.encrypted_password), SECRET)
        self.assertNotIn('vault_import', self.client.session)

    def test_confirm_without_pending_import_redirects(self):
        response = self.client.post(reverse('vault-import-confirm'))
        self.assertRedirects(response, reverse('vault-import'))

    def test_confirm_ignores_tampered_session_value(self):
        session = self.client.session
        session['vault_import'] = 'not-a-valid-token'
        session.save()
        response = self.client.post(reverse('vault-import-confirm'))
        self.assertRedirects(response, reverse('vault-import'))
        self.assertFalse(Credential.objects.filter(owner=self.user).exists())


class SecretFingerprintTests(TestCase):
    def test_equal_secrets_match_and_different_ones_do_not(self):
        from .crypto import secret_fingerprint
        self.assertEqual(secret_fingerprint(SECRET), secret_fingerprint(SECRET))
        self.assertNotEqual(secret_fingerprint(SECRET), secret_fingerprint(SECRET + 'x'))

    def test_empty_secret_has_empty_fingerprint(self):
        from .crypto import secret_fingerprint
        self.assertEqual(secret_fingerprint(''), '')

    def test_fingerprint_never_contains_the_secret(self):
        from .crypto import secret_fingerprint
        value = secret_fingerprint(SECRET)
        self.assertNotIn(SECRET, value)
        self.assertEqual(len(value), 64)


def _xml_string(key, value, protected=False):
    flag = ' Protected="True"' if protected else ''
    return f'<String><Key>{key}</Key><Value{flag}>{value}</Value></String>'


def build_keepass_xml(entries, group='Infra'):
    """KeePass 2 XML export with one root group, one sub-group and the given entries inside the sub-group.

    Each entry is a dict with title, user, password, url, uuid (a uuid.UUID) and optional extra [(key, value, protected)].
    """
    import base64
    body = ''
    for e in entries:
        strings = (
            _xml_string('Title', e['title']) + _xml_string('UserName', e.get('user', ''))
            + _xml_string('Password', e.get('password', ''), protected=True) + _xml_string('URL', e.get('url', ''))
        )
        for key, value, protected in e.get('extra', []):
            strings += _xml_string(key, value, protected)
        body += (
            '<Entry><UUID>' + base64.b64encode(e['uuid'].bytes).decode() + '</UUID>'
            + strings
            + '<Times><CreationTime>2026-08-01T10:00:00Z</CreationTime>'
              '<LastModificationTime>2026-09-02T10:00:00Z</LastModificationTime>'
              '<Expires>False</Expires></Times>'
            + '<History><Entry>' + _xml_string('Title', 'old ' + e['title']) + '</Entry></History></Entry>'
        )
    return (
        '<?xml version="1.0"?><KeePassFile><Root><Group><Name>Database</Name>'
        f'<Group><Name>{group}</Name>{body}</Group></Group></Root></KeePassFile>'
    ).encode()


class ImporterParseTests(TestCase):
    def setUp(self):
        import uuid
        self.uuid = uuid.UUID('11111111-2222-3333-4444-555555555555')
        self.xml = build_keepass_xml([{
            'title': 'prod-db-01', 'user': 'admin', 'password': SECRET, 'url': 'db01.corp', 'uuid': self.uuid,
            'extra': [('Region', 'eu', False), ('Token', 'tok-secret-value', True)],
        }])

    def test_xml_returns_uuid_group_path_times_and_fingerprint(self):
        import io
        from .crypto import secret_fingerprint
        from .importer import parse_xml
        entries = parse_xml(io.BytesIO(self.xml))
        self.assertEqual(len(entries), 1)  # the History snapshot is not an entry
        e = entries[0]
        self.assertEqual(e['uuid'], str(self.uuid))
        self.assertEqual(e['group_path'], 'Infra')
        self.assertEqual(e['created'], '2026-08-01T10:00:00Z')
        self.assertEqual(e['modified'], '2026-09-02T10:00:00Z')
        self.assertEqual(e['fingerprint'], secret_fingerprint(SECRET))

    def test_xml_keeps_only_non_protected_custom_fields(self):
        import io
        from .importer import parse_xml
        e = parse_xml(io.BytesIO(self.xml))[0]
        self.assertEqual(e['extra'], {'Region': 'eu'})

    def test_kdbx_returns_uuid_group_path_and_fingerprint(self):
        import os
        import tempfile
        from pykeepass import create_database
        from .crypto import secret_fingerprint
        from .importer import parse_kdbx
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'db.kdbx')
            kp = create_database(path, password='master')
            group = kp.add_group(kp.root_group, 'Infra')
            entry = kp.add_entry(group, 'prod-db-01', 'admin', SECRET, url='db01.corp')
            entry.set_custom_property('Region', 'eu')
            entry.set_custom_property('Token', 'tok-secret-value', protect=True)
            kp.save()
            entries = parse_kdbx(path, 'master')
        e = entries[0]
        self.assertEqual(e['uuid'], str(entry.uuid))
        self.assertEqual(e['group_path'], 'Infra')
        self.assertEqual(e['fingerprint'], secret_fingerprint(SECRET))
        self.assertEqual(e['extra'], {'Region': 'eu'})


class ImportOriginsTests(TestCase):
    """Source label, file hash, matching and origin records."""

    def setUp(self):
        import uuid
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)
        self.uuid = uuid.UUID('11111111-2222-3333-4444-555555555555')

    def _xml(self, password=SECRET, **fields):
        entry = {'title': 'prod-db-01', 'user': 'admin', 'password': password, 'url': 'db01.corp', 'uuid': self.uuid}
        entry.update(fields)
        return build_keepass_xml([entry])

    def _upload(self, xml, name='export.xml', **data):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile(name, xml), **data})

    def _import(self, xml, name='export.xml', **data):
        response = self._upload(xml, name, **data)
        self.assertEqual(response.status_code, 200, getattr(response, 'content', b'')[:300])
        return self.client.post(reverse('vault-import-confirm'))

    def test_label_defaults_to_file_name(self):
        from .models import ImportSource
        self._import(self._xml(), name='Passwords.xml')
        self.assertEqual(ImportSource.objects.get(user=self.user).label, 'Passwords.xml')

    def test_blank_label_is_rejected_and_nothing_is_parsed(self):
        response = self._upload(self._xml(), label='   ')
        self.assertContains(response, 'Source label is required.')
        self.assertNotIn('vault_import', self.client.session)

    def test_unsupported_file_type(self):
        response = self._upload(b'a,b', name='export.csv', label='Ana')
        self.assertContains(response, 'Unsupported file type. Use .kdbx or .xml.')

    def test_new_entry_gets_credential_and_origin(self):
        from .models import CredentialOrigin
        self._import(self._xml(), label='Ana')
        credential = Credential.objects.get(owner=self.user, name='prod-db-01')
        origin = CredentialOrigin.objects.get(credential=credential)
        self.assertEqual(origin.source.label, 'Ana')
        self.assertEqual(origin.kdbx_uuid, str(self.uuid))
        self.assertEqual(origin.group_path, 'Infra')
        self.assertEqual(origin.verdict, CredentialOrigin.VERDICT_PENDING)

    def test_origin_holds_no_plaintext_or_ciphertext(self):
        from .models import CredentialOrigin
        self._import(self._xml(), label='Ana')
        origin = CredentialOrigin.objects.get()
        blob = ' '.join(str(getattr(origin, f.name)) for f in origin._meta.fields)
        self.assertNotIn(SECRET, blob)
        self.assertNotIn('Protected', blob)

    def test_same_file_twice_adds_nothing(self):
        from .models import CredentialOrigin, ImportSource
        xml = self._xml()
        self._import(xml, label='Ana')
        response = self._upload(xml, label='Ana again')
        self.assertContains(response, 'already imported')
        self.client.post(reverse('vault-import-confirm'))
        self.assertEqual(CredentialOrigin.objects.count(), 1)
        self.assertEqual(ImportSource.objects.count(), 1)
        self.assertEqual(Credential.objects.filter(owner=self.user).count(), 1)

    def test_identical_entry_from_second_source_only_adds_an_origin(self):
        from .models import CredentialOrigin
        self._import(self._xml(), label='Ana')
        self._import(self._xml() + b'<!-- other file -->', label='Luis')
        self.assertEqual(Credential.objects.filter(owner=self.user).count(), 1)
        self.assertEqual(CredentialOrigin.objects.count(), 2)

    def test_uuid_match_with_different_password_goes_to_a_pending_group(self):
        from .models import CredentialOrigin, DuplicateGroup
        self._import(self._xml(), label='Ana')
        self._import(self._xml(password='Other-Pa55'), label='Luis')
        self.assertEqual(Credential.objects.filter(owner=self.user, is_deleted=False).count(), 2)
        group = DuplicateGroup.objects.get(owner=self.user)
        self.assertEqual(group.state, DuplicateGroup.STATE_PENDING)
        self.assertEqual(Credential.objects.filter(duplicate_group=group).count(), 2)
        self.assertEqual(CredentialOrigin.objects.count(), 2)

    def test_fallback_match_on_name_username_url_when_uuid_is_unknown(self):
        import uuid
        self._import(self._xml(), label='Ana')
        response = self._upload(self._xml(password='Other-Pa55', uuid=uuid.uuid4()), label='Luis')
        self.assertContains(response, 'Name + username + URL')
        self.assertContains(response, 'Differs: review')

    def test_preview_shows_match_basis_and_never_marks_skip(self):
        self._import(self._xml(), label='Ana')
        response = self._upload(self._xml(password='Other-Pa55'), label='Luis')
        self.assertContains(response, 'Same UUID')
        self.assertContains(response, 'Differs: review')
        self.assertNotContains(response, 'Skip')

    def test_entry_matching_a_hand_made_credential_is_compared_by_stored_password(self):
        from .crypto import encrypt_for_user
        hand_made = make_credential(self.user, name='prod-db-01', username='admin', url='db01.corp')
        hand_made.encrypted_password = encrypt_for_user(self.user, SECRET)
        hand_made.save()
        response = self._upload(self._xml(), label='Ana')
        self.assertContains(response, 'Identical')
        self.client.post(reverse('vault-import-confirm'))
        self.assertEqual(Credential.objects.filter(owner=self.user).count(), 1)

    def test_origins_survive_a_move(self):
        from .models import CredentialOrigin
        self._import(self._xml(), label='Ana')
        credential = Credential.objects.get(owner=self.user)
        before = list(CredentialOrigin.objects.values_list('group_path', 'kdbx_uuid'))
        container = Container.objects.create(name='Databases', created_by=self.user)
        credential.container = container
        credential.save()
        self.assertEqual(list(CredentialOrigin.objects.values_list('group_path', 'kdbx_uuid')), before)


class DuplicateReviewTests(TestCase):
    """Three sources of one entry: Ana and Dante agree, Luis differs."""

    def setUp(self):
        import uuid
        self.user = User.objects.create_user('ope_test', password='x')
        self.other = User.objects.create_user('agent_test', password='x')
        self.client.force_login(self.user)
        self.uuid = uuid.UUID('11111111-2222-3333-4444-555555555555')
        for label, password in (('Dante', SECRET), ('Ana', SECRET), ('Luis', 'Other-Pa55')):
            self._import(label, password)
        from .models import DuplicateGroup
        self.group = DuplicateGroup.objects.get(owner=self.user)

    def _import(self, label, password, uid=None):
        from django.core.files.uploadedfile import SimpleUploadedFile
        xml = build_keepass_xml([{
            'title': 'prod-db-01', 'user': 'admin', 'password': password, 'url': 'db01.corp', 'uuid': uid or self.uuid,
        }]) + f'<!-- {label} -->'.encode()
        self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile(f'{label}.xml', xml), 'label': label})
        self.client.post(reverse('vault-import-confirm'))

    def _credential(self, password):
        from .crypto import decrypt_for_user
        for c in Credential.objects.filter(owner=self.user, duplicate_group=self.group):
            if decrypt_for_user(self.user, c.encrypted_password) == password:
                return c

    def test_group_has_two_distinct_versions(self):
        self.assertEqual(Credential.objects.filter(duplicate_group=self.group).count(), 2)

    def test_review_page_shows_markers_but_no_secret_or_fingerprint(self):
        from .crypto import secret_fingerprint
        html = self.client.get(reverse('vault-review')).content.decode()
        self.assertIn('different from first', html)
        self.assertNotIn(SECRET, html)
        self.assertNotIn('Other-Pa55', html)
        self.assertNotIn(secret_fingerprint(SECRET), html)
        self.assertNotIn(secret_fingerprint('Other-Pa55'), html)

    def test_list_links_to_review_with_pending_count(self):
        response = self.client.get(reverse('vault-list'))
        self.assertContains(response, '1 duplicate group')
        self.assertContains(response, 'bi-hourglass-split')

    def test_resolve_with_winner_soft_deletes_losers_and_keeps_every_row(self):
        from .models import CredentialOrigin
        winner = self._credential('Other-Pa55')
        loser = self._credential(SECRET)
        rows_before = Credential.objects.count()
        response = self.client.post(reverse('vault-review-resolve', args=[self.group.pk]), {'winner': str(winner.pk)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Credential.objects.count(), rows_before)
        loser.refresh_from_db()
        winner.refresh_from_db()
        self.assertTrue(loser.is_deleted)
        self.assertFalse(winner.is_deleted)
        self.assertIn('deleted', loser.versions.first().changed_fields)
        self.assertIn('duplicate resolved', winner.versions.first().changed_fields)
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'resolved')
        origins = CredentialOrigin.objects.filter(credential=winner)
        self.assertEqual(origins.count(), 3)
        self.assertEqual(set(origins.filter(verdict='selected').values_list('source__label', flat=True)), {'Luis'})
        self.assertEqual(origins.filter(verdict='rejected').count(), 2)

    def test_winner_that_matches_two_sources_marks_both_selected(self):
        from .models import CredentialOrigin
        winner = self._credential(SECRET)
        self.client.post(reverse('vault-review-resolve', args=[self.group.pk]), {'winner': str(winner.pk)})
        selected = CredentialOrigin.objects.filter(credential=winner, verdict='selected')
        self.assertEqual({o.source.label for o in selected}, {'Dante', 'Ana'})

    def test_none_is_right_keeps_everything_and_rejects_every_origin(self):
        from .models import CredentialOrigin
        self.client.post(reverse('vault-review-none', args=[self.group.pk]))
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'none_right')
        self.assertEqual(Credential.objects.filter(duplicate_group=self.group, is_deleted=False).count(), 2)
        self.assertEqual(CredentialOrigin.objects.exclude(verdict='rejected').count(), 0)
        response = self.client.get(reverse('vault-list'))
        self.assertContains(response, 'bi-exclamation-diamond-fill')

    def test_reopen_returns_group_to_pending(self):
        from .models import CredentialOrigin
        self.client.post(reverse('vault-review-none', args=[self.group.pk]))
        self.client.post(reverse('vault-review-reopen', args=[self.group.pk]))
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'pending')
        self.assertEqual(CredentialOrigin.objects.exclude(verdict='pending').count(), 0)

    def test_resolve_endpoints_reject_get(self):
        for name in ('vault-review-resolve', 'vault-review-none', 'vault-review-reopen'):
            self.assertEqual(self.client.get(reverse(name, args=[self.group.pk])).status_code, 405)

    def test_other_users_cannot_touch_the_group(self):
        self.client.force_login(self.other)
        winner = self._credential(SECRET)
        response = self.client.post(reverse('vault-review-resolve', args=[self.group.pk]), {'winner': str(winner.pk)})
        self.assertEqual(response.status_code, 404)
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'pending')

    def test_resolve_is_blocked_when_a_candidate_cannot_be_edited(self):
        winner = self._credential(SECRET)
        loser = self._credential('Other-Pa55')
        loser.owner = self.other
        loser.save()
        self.client.post(reverse('vault-review-resolve', args=[self.group.pk]), {'winner': str(winner.pk)})
        loser.refresh_from_db()
        self.assertFalse(loser.is_deleted)
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'pending')

    def test_reimporting_a_rejected_source_changes_nothing(self):
        winner = self._credential('Other-Pa55')
        self.client.post(reverse('vault-review-resolve', args=[self.group.pk]), {'winner': str(winner.pk)})
        count = Credential.objects.count()
        self._import('Ana again', SECRET)
        self.assertEqual(Credential.objects.count(), count)
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'resolved')

    def test_new_version_after_resolution_reopens_the_group(self):
        winner = self._credential('Other-Pa55')
        self.client.post(reverse('vault-review-resolve', args=[self.group.pk]), {'winner': str(winner.pk)})
        self._import('Marta', 'Brand-New-Pa55')
        self.group.refresh_from_db()
        self.assertEqual(self.group.state, 'pending')
        self.assertEqual(Credential.objects.filter(duplicate_group=self.group, is_deleted=False).count(), 2)


class MigrationTabAndIconTests(TestCase):
    def setUp(self):
        import uuid
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)
        self.uuid = uuid.UUID('11111111-2222-3333-4444-555555555555')

    def _import(self, label, password):
        from django.core.files.uploadedfile import SimpleUploadedFile
        xml = build_keepass_xml([{
            'title': 'prod-db-01', 'user': 'admin', 'password': password, 'url': 'db01.corp', 'uuid': self.uuid,
        }]) + f'<!-- {label} -->'.encode()
        self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile(f'{label}.xml', xml), 'label': label})
        self.client.post(reverse('vault-import-confirm'))

    def _detail(self, credential):
        return self.client.get(reverse('vault-detail', args=[credential.pk])).content.decode()

    def test_hand_made_credential_has_no_migration_tab(self):
        credential = make_credential(self.user)
        self.assertNotIn('tab-migration', self._detail(credential))

    def test_single_source_tab_has_no_marks(self):
        self._import('Ana', SECRET)
        html = self._detail(Credential.objects.get(owner=self.user))
        self.assertIn('tab-migration', html)
        self.assertNotIn('aria-label="Selected"', html)
        self.assertNotIn('aria-label="Rejected"', html)

    def test_pending_group_tab_lists_every_origin_without_marks(self):
        self._import('Ana', SECRET)
        self._import('Luis', 'Other-Pa55')
        credential = Credential.objects.filter(owner=self.user).first()
        html = self._detail(credential)
        self.assertIn('Ana', html)
        self.assertIn('Luis', html)
        self.assertNotIn('aria-label="Selected"', html)
        self.assertNotIn('aria-label="Rejected"', html)
        self.assertIn('bi-hourglass-split', html)

    def test_resolved_tab_shows_one_check_and_two_crosses(self):
        from .models import DuplicateGroup
        self._import('Dante', SECRET)
        self._import('Ana', 'Other-Pa55')
        self._import('Luis', 'Third-Pa55')
        group = DuplicateGroup.objects.get()
        from .crypto import decrypt_for_user
        winner = next(c for c in Credential.objects.filter(duplicate_group=group)
                      if decrypt_for_user(self.user, c.encrypted_password) == 'Third-Pa55')
        self.client.post(reverse('vault-review-resolve', args=[group.pk]), {'winner': str(winner.pk)})
        html = self._detail(winner)
        self.assertEqual(html.count('aria-label="Selected"'), 2)   # table row + mobile card
        self.assertEqual(html.count('aria-label="Rejected"'), 4)

    def test_none_right_tab_shows_a_cross_on_every_origin(self):
        from .models import DuplicateGroup
        self._import('Dante', SECRET)
        self._import('Ana', 'Other-Pa55')
        self._import('Luis', 'Third-Pa55')
        group = DuplicateGroup.objects.get()
        self.client.post(reverse('vault-review-none', args=[group.pk]))
        html = self._detail(Credential.objects.filter(duplicate_group=group).first())
        self.assertEqual(html.count('aria-label="Rejected"'), 6)
        self.assertNotIn('aria-label="Selected"', html)

    def test_tab_never_shows_secrets_or_fingerprints(self):
        from .crypto import secret_fingerprint
        self._import('Ana', SECRET)
        self._import('Luis', 'Other-Pa55')
        credential = Credential.objects.filter(owner=self.user).first()
        html = self._detail(credential)
        for value in (SECRET, 'Other-Pa55', secret_fingerprint(SECRET), secret_fingerprint('Other-Pa55')):
            self.assertNotIn(value, html)

    def test_list_and_detail_show_a_type_icon_per_credential_type(self):
        make_credential(self.user, Credential.TYPE_SSH_KEY, name='bastion')
        make_credential(self.user, Credential.TYPE_CERTIFICATE, name='wildcard')
        make_credential(self.user, Credential.TYPE_API_KEY, name='stripe')
        make_credential(self.user, Credential.TYPE_SECRET, name='backup')
        make_credential(self.user, Credential.TYPE_PASSWORD, name='db')
        html = self.client.get(reverse('vault-list')).content.decode()
        for label in ('SSH Key', 'Certificate', 'API Key', 'Secret', 'Password'):
            self.assertIn(f'aria-label="{label}"', html)
        detail = self._detail(Credential.objects.get(name='bastion'))
        self.assertIn('aria-label="SSH Key"', detail)


class BulkMoveTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.other = User.objects.create_user('agent_test', password='x')
        self.client.force_login(self.user)
        self.source = Container.objects.create(name='Databases', created_by=self.user)
        self.dest = Container.objects.create(name='Archive', created_by=self.user)
        self.creds = []
        for name in ('db-1', 'db-2', 'db-3'):
            c = make_credential(self.user, name=name, container=self.source)
            set_secret(c, self.user, 'encrypted_password', f'{SECRET}-{name}')
            self.creds.append(c)

    def _move(self, creds, container):
        data = {'ids': [str(c.pk) for c in creds], 'container': container}
        return self.client.post(reverse('vault-move'), data, follow=True)

    def test_moves_several_and_logs_each(self):
        response = self._move(self.creds, str(self.dest.pk))
        self.assertContains(response, 'Moved 3 credentials.')
        for c in self.creds:
            c.refresh_from_db()
            self.assertEqual(c.container_id, self.dest.pk)
            self.assertIn('moved from Databases to Archive', c.versions.first().changed_fields)

    def test_secret_is_re_encrypted_for_the_destination(self):
        from .crypto import decrypt_for_container
        self._move(self.creds[:1], str(self.dest.pk))
        c = self.creds[0]
        c.refresh_from_db()
        self.assertEqual(decrypt_for_container(self.dest, self.user, c.encrypted_password), f'{SECRET}-db-1')

    def test_moving_out_of_every_container_re_encrypts_under_the_owner_key(self):
        from .crypto import decrypt_for_user
        self._move(self.creds[:1], 'none')
        c = self.creds[0]
        c.refresh_from_db()
        self.assertIsNone(c.container_id)
        self.assertEqual(decrypt_for_user(self.user, c.encrypted_password), f'{SECRET}-db-1')

    def test_origin_records_are_untouched_by_a_move(self):
        from django.utils import timezone
        from .models import CredentialOrigin, ImportSource
        source = ImportSource.objects.create(user=self.user, label='Ana', file_name='a.kdbx', file_hash='h')
        CredentialOrigin.objects.create(credential=self.creds[0], source=source, kdbx_uuid='u', group_path='Infra/DB')
        self._move(self.creds[:1], str(self.dest.pk))
        origin = CredentialOrigin.objects.get()
        self.assertEqual((origin.credential_id, origin.group_path, origin.kdbx_uuid), (self.creds[0].pk, 'Infra/DB', 'u'))

    def test_credential_the_user_cannot_edit_is_skipped_and_listed(self):
        team = Team.objects.create(name='Devs')
        team.members.add(self.user)
        shared = Container.objects.create(name='Shared', created_by=self.other)
        ContainerAccess.objects.create(container=shared, team=team, access_level=ContainerAccess.ACCESS_READ)
        foreign = make_credential(self.other, name='theirs', container=shared)
        set_secret(foreign, self.other, 'encrypted_password', SECRET)
        response = self._move([self.creds[0], foreign], str(self.dest.pk))
        self.assertContains(response, 'Moved 1 credential.')
        self.assertContains(response, 'theirs (no edit permission)')
        foreign.refresh_from_db()
        self.assertEqual(foreign.container_id, shared.pk)

    def test_credential_not_visible_to_the_user_is_ignored_and_not_named(self):
        hidden = make_credential(self.other, name='hidden-one')
        response = self._move([self.creds[0], hidden], str(self.dest.pk))
        self.assertNotContains(response, 'hidden-one')
        hidden.refresh_from_db()
        self.assertIsNone(hidden.container_id)

    def test_destination_without_write_access_moves_nothing(self):
        team = Team.objects.create(name='Devs')
        team.members.add(self.user)
        read_only = Container.objects.create(name='ReadOnly', created_by=self.other)
        ContainerAccess.objects.create(container=read_only, team=team, access_level=ContainerAccess.ACCESS_READ)
        response = self._move(self.creds, str(read_only.pk))
        self.assertContains(response, 'You cannot move credentials into that container.')
        for c in self.creds:
            c.refresh_from_db()
            self.assertEqual(c.container_id, self.source.pk)

    def test_current_container_is_rejected(self):
        before = [c.versions.count() for c in self.creds]
        response = self._move(self.creds, str(self.source.pk))
        self.assertContains(response, 'already in that container')
        self.assertEqual([c.versions.count() for c in self.creds], before)

    def test_partly_already_there_are_skipped(self):
        set_container = self.creds[0]
        set_container.container = self.dest
        set_container.save()
        response = self._move(self.creds[:2], str(self.dest.pk))
        self.assertContains(response, 'Moved 1 credential.')
        self.assertContains(response, 'db-1 (already there)')

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(reverse('vault-move')).status_code, 405)

    def test_list_offers_only_writable_containers_and_drop_targets(self):
        team = Team.objects.create(name='Devs')
        team.members.add(self.user)
        read_only = Container.objects.create(name='ReadOnly', created_by=self.other)
        ContainerAccess.objects.create(container=read_only, team=team, access_level=ContainerAccess.ACCESS_READ)
        html = self.client.get(reverse('vault-list')).content.decode()
        self.assertIn('id="moveModal"', html)
        self.assertIn(f'data-dest="{self.dest.pk}"', html)
        self.assertNotIn(f'data-dest="{read_only.pk}"', html)
        self.assertIn(f'data-drop-container="{self.dest.pk}"', html)
        self.assertNotIn(f'data-drop-container="{read_only.pk}"', html)
        self.assertIn('class="form-check-input mt-2 js-select"', html)

    def test_only_the_drag_handle_is_draggable_so_text_stays_selectable(self):
        html = self.client.get(reverse('vault-list')).content.decode()
        self.assertEqual(html.count('draggable="true"'), 3)   # one handle per credential row, none on the rows
        self.assertNotIn('<tr draggable', html)

    def test_sidebar_is_sticky_on_desktop(self):
        html = self.client.get(reverse('vault-list')).content.decode()
        self.assertIn('class="card vault-sidebar"', html)
        self.assertIn('position: sticky', html)


class ImportedCredentialCopyTests(TestCase):
    """The list copy button must hand back the password that was imported."""

    def test_copy_returns_the_imported_password(self):
        import uuid
        from django.core.files.uploadedfile import SimpleUploadedFile
        user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(user)
        xml = build_keepass_xml([{
            'title': 'prod-db-01', 'user': 'admin', 'password': SECRET, 'url': 'db01.corp', 'uuid': uuid.uuid4(),
        }])
        self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile('a.xml', xml), 'label': 'Ana'})
        self.client.post(reverse('vault-import-confirm'))
        credential = Credential.objects.get(owner=user)
        response = self.client.post(reverse('vault-copy', args=[credential.pk]), {'field': 'key'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['secret'], SECRET)


class ListSearchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)
        make_credential(self.user, name='prod-db-01', username='admin', url='https://db01.corp')
        make_credential(self.user, name='bastion', username='ops', url='https://jump.corp')

    def _names(self, **params):
        response = self.client.get(reverse('vault-list'), params)
        return sorted(c.name for c in response.context['credentials'])

    def test_search_by_name_username_and_url_ignores_case(self):
        self.assertEqual(self._names(q='PROD'), ['prod-db-01'])
        self.assertEqual(self._names(q='ops'), ['bastion'])
        self.assertEqual(self._names(q='db01'), ['prod-db-01'])

    def test_search_with_no_match_is_empty(self):
        self.assertEqual(self._names(q='zzz'), [])

    def test_blank_search_lists_everything(self):
        self.assertEqual(self._names(q=''), ['bastion', 'prod-db-01'])


class ListCopyButtonTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)

    def _html(self):
        return self.client.get(reverse('vault-list')).content.decode()

    def test_username_credential_and_url_buttons_are_rendered(self):
        make_credential(self.user, name='prod-db-01', username='admin', url='https://db01.corp')
        html = self._html()
        self.assertIn('data-copy-text="admin"', html)
        self.assertIn('data-copy-text="https://db01.corp"', html)
        self.assertIn('title="Copy credential"', html)

    def test_buttons_for_empty_username_and_url_are_not_rendered(self):
        make_credential(self.user, Credential.TYPE_SECRET, name='backup')
        html = self._html()
        self.assertNotIn('title="Copy username"', html)
        self.assertNotIn('title="Copy URL"', html)
        self.assertIn('title="Copy credential"', html)

    def test_credential_id_is_a_quoted_string_in_the_onclick(self):
        """An ObjectId such as 6b21... is not valid unquoted JavaScript: the click would throw and copy nothing."""
        credential = make_credential(self.user, name='prod-db-01')
        html = self._html()
        self.assertIn(f"copySecret('{credential.pk}', this, 'key')", html)
        self.assertNotIn(f"copySecret({credential.pk},", html)

    def test_api_key_keeps_its_second_secret_button(self):
        make_credential(self.user, Credential.TYPE_API_KEY, name='stripe', encrypted_passphrase='x')
        self.assertIn('title="Copy API secret"', self._html())


class NewCredentialInFolderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.other = User.objects.create_user('agent_test', password='x')
        self.client.force_login(self.user)
        self.folder = Container.objects.create(name='Databases', created_by=self.user)

    def test_new_link_carries_the_current_folder(self):
        html = self.client.get(reverse('vault-list'), {'container': str(self.folder.pk)}).content.decode()
        self.assertIn(f"{reverse('vault-create')}?container={self.folder.pk}", html)

    def test_new_link_has_no_folder_outside_a_folder_view(self):
        for params in ({}, {'container': 'none'}):
            html = self.client.get(reverse('vault-list'), params).content.decode()
            self.assertNotIn(f"{reverse('vault-create')}?container=", html)

    def test_form_preselects_a_writable_folder(self):
        response = self.client.get(reverse('vault-create'), {'container': str(self.folder.pk)})
        self.assertEqual(str(response.context['form']['container'].value()), str(self.folder.pk))

    def test_form_ignores_a_folder_the_user_cannot_write_to(self):
        team = Team.objects.create(name='Devs')
        team.members.add(self.user)
        read_only = Container.objects.create(name='ReadOnly', created_by=self.other)
        ContainerAccess.objects.create(container=read_only, team=team, access_level=ContainerAccess.ACCESS_READ)
        for value in (str(read_only.pk), 'garbage'):
            response = self.client.get(reverse('vault-create'), {'container': value})
            self.assertIsNone(response.context['form']['container'].value())

    def test_credential_is_created_in_the_folder_and_user_returns_to_it(self):
        response = self.client.post(reverse('vault-create'), {
            'name': 'new-db', 'credential_type': 'password', 'visibility': 'personal',
            'container': str(self.folder.pk), 'password': SECRET,
        })
        self.assertRedirects(response, f"{reverse('vault-list')}?container={self.folder.pk}")
        self.assertEqual(Credential.objects.get(name='new-db').container_id, self.folder.pk)


class PasswordPolicyTests(TestCase):
    def test_defaults(self):
        from .policy import get_policy
        self.assertEqual(get_policy(), {
            'min_length': 8, 'min_upper': 1, 'min_numbers': 1, 'min_special': 1, 'renewal_days': 30,
        })

    def test_invalid_stored_values_fall_back_to_the_default(self):
        from .policy import get_policy
        AppSetting.objects.create(key='vault_policy_min_length', value='banana')
        AppSetting.objects.create(key='vault_policy_renewal_days', value='-4')
        policy = get_policy()
        self.assertEqual(policy['min_length'], 8)
        self.assertEqual(policy['renewal_days'], 30)

    def test_rules(self):
        from .policy import meets_policy
        self.assertTrue(meets_policy('Abcdef1!'))
        self.assertFalse(meets_policy('Abcde1!'))        # 7 characters
        self.assertFalse(meets_policy('abcdef1!'))       # no uppercase
        self.assertFalse(meets_policy('Abcdefg!'))       # no number
        self.assertFalse(meets_policy('Abcdefg1'))       # no special character
        self.assertTrue(meets_policy('Abcdef1 '))        # a space counts as special

    def test_zero_turns_a_rule_off(self):
        from .policy import get_policy, meets_policy
        for key in ('upper', 'numbers', 'special'):
            AppSetting.objects.create(key=f'vault_policy_min_{key}', value='0')
        self.assertTrue(meets_policy('abcdefgh', get_policy()))

    def test_score_runs_from_very_weak_to_strong(self):
        from .policy import score_password
        self.assertLessEqual(score_password('password'), 1)
        self.assertEqual(score_password('correct horse battery staple'), 4)

    def test_evaluate_flags_a_weak_password_with_a_deadline(self):
        from datetime import timedelta
        from django.utils import timezone
        from .policy import evaluate
        now = timezone.now()
        result = evaluate('abc', now=now)
        self.assertTrue(result['below_policy'])
        self.assertEqual(result['renew_by'], now + timedelta(days=30))

    def test_evaluate_clears_everything_for_a_compliant_password(self):
        from .policy import evaluate
        result = evaluate('Abcdef1!')
        self.assertFalse(result['below_policy'])
        self.assertIsNone(result['renew_by'])

    def test_zero_day_period_means_no_deadline(self):
        from .policy import evaluate
        AppSetting.objects.create(key='vault_policy_renewal_days', value='0')
        result = evaluate('abc')
        self.assertTrue(result['below_policy'])
        self.assertIsNone(result['renew_by'])


class PasswordScoreOnSaveTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)

    def _create(self, **data):
        base = {'name': 'cred', 'credential_type': 'password', 'visibility': 'personal'}
        base.update(data)
        return self.client.post(reverse('vault-create'), base)

    def test_create_scores_the_password(self):
        self._create(password='correct horse battery staple')
        credential = Credential.objects.get(name='cred')
        self.assertEqual(credential.password_score, 4)

    def test_weak_password_is_saved_flagged_with_a_deadline(self):
        response = self._create(password='abc')
        self.assertEqual(response.status_code, 302)
        credential = Credential.objects.get(name='cred')
        self.assertTrue(credential.below_policy)
        self.assertIsNotNone(credential.renew_by)

    def test_compliant_password_has_no_flag(self):
        self._create(password='Abcdef1!x')
        credential = Credential.objects.get(name='cred')
        self.assertFalse(credential.below_policy)
        self.assertIsNone(credential.renew_by)

    def test_blank_password_on_edit_keeps_score_flag_and_deadline(self):
        self._create(password='abc')
        credential = Credential.objects.get(name='cred')
        before = (credential.password_score, credential.below_policy, credential.renew_by)
        self.client.post(reverse('vault-edit', args=[credential.pk]), {
            'name': 'renamed', 'credential_type': 'password', 'visibility': 'personal', 'password': '',
        })
        credential.refresh_from_db()
        self.assertEqual(credential.name, 'renamed')
        self.assertEqual((credential.password_score, credential.below_policy, credential.renew_by), before)

    def test_new_compliant_password_on_edit_clears_flag_and_deadline(self):
        self._create(password='abc')
        credential = Credential.objects.get(name='cred')
        self.client.post(reverse('vault-edit', args=[credential.pk]), {
            'name': 'cred', 'credential_type': 'password', 'visibility': 'personal', 'password': 'Abcdef1!x',
        })
        credential.refresh_from_db()
        self.assertFalse(credential.below_policy)
        self.assertIsNone(credential.renew_by)

    def test_ssh_keys_are_not_scored(self):
        self.client.post(reverse('vault-create'), {
            'name': 'key', 'credential_type': 'ssh_key', 'visibility': 'personal', 'private_key': PRIVATE_KEY,
        })
        credential = Credential.objects.get(name='key')
        self.assertIsNone(credential.password_score)
        self.assertFalse(credential.below_policy)

    def test_secret_and_api_key_are_scored(self):
        self._create(name='s', credential_type='secret', password='abc')
        self._create(name='a', credential_type='api_key', password='abc')
        self.assertIsNotNone(Credential.objects.get(name='s').password_score)
        self.assertIsNotNone(Credential.objects.get(name='a').password_score)

    def test_import_scores_and_never_rejects_a_weak_password(self):
        import uuid
        from django.core.files.uploadedfile import SimpleUploadedFile
        xml = build_keepass_xml([
            {'title': 'weak-one', 'user': 'a', 'password': 'abc', 'url': '', 'uuid': uuid.uuid4()},
            {'title': 'strong-one', 'user': 'b', 'password': 'Correct-Horse-Battery-Staple-7', 'url': '', 'uuid': uuid.uuid4()},
        ])
        self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile('a.xml', xml), 'label': 'Ana'})
        self.client.post(reverse('vault-import-confirm'))
        weak = Credential.objects.get(name='weak-one')
        strong = Credential.objects.get(name='strong-one')
        self.assertTrue(weak.below_policy)
        self.assertIsNotNone(weak.renew_by)
        self.assertGreaterEqual(strong.password_score, 3)
        self.assertFalse(strong.below_policy)

    def test_the_score_never_exposes_the_password(self):
        self._create(password='Sup3r-Secret-Value!')
        credential = Credential.objects.get(name='cred')
        html = self.client.get(reverse('vault-detail', args=[credential.pk])).content.decode()
        self.assertNotIn('Sup3r-Secret-Value!', html)


class PasswordPolicySettingsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff_test', password='x', is_staff=True)
        self.user = User.objects.create_user('ope_test', password='x')
        self.url = reverse('settings-vault-password-policy')

    def _post(self, **overrides):
        data = {'min_length': 12, 'min_upper': 2, 'min_numbers': 1, 'min_special': 0, 'renewal_days': 60}
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_staff_saves_the_policy(self):
        from .policy import get_policy
        self.client.force_login(self.staff)
        self._post()
        self.assertEqual(get_policy(), {
            'min_length': 12, 'min_upper': 2, 'min_numbers': 1, 'min_special': 0, 'renewal_days': 60,
        })

    def test_invalid_values_are_rejected_and_nothing_changes(self):
        from .policy import get_policy
        self.client.force_login(self.staff)
        for bad in ({'min_length': -1}, {'min_length': 'abc'}, {'renewal_days': 99999}, {'min_upper': 11}):
            response = self._post(**bad)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(get_policy()['min_length'], 8)

    def test_reset_restores_the_defaults(self):
        from .policy import get_policy
        self.client.force_login(self.staff)
        self._post()
        self.client.post(self.url, {'reset': '1'})
        self.assertEqual(get_policy()['min_length'], 8)

    def test_non_staff_cannot_open_or_change_it(self):
        from .policy import get_policy
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self._post().status_code, 403)
        self.assertEqual(get_policy()['min_length'], 8)

    def test_staff_page_shows_the_current_values_and_the_vault_settings_link_it(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.url), 'name="min_length" value="8"')
        self.assertContains(self.client.get(reverse('settings-vault')), self.url)


class ScoreDisplayAndFilterTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        self.user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(self.user)
        now = timezone.now()
        self.strong = make_credential(self.user, name='strong-one', password_score=4)
        self.weak = make_credential(self.user, name='weak-one', password_score=1, below_policy=True,
                                    renew_by=now + timedelta(days=10))
        self.overdue = make_credential(self.user, name='overdue-one', password_score=0, below_policy=True,
                                       renew_by=now - timedelta(days=1))
        self.fair = make_credential(self.user, name='fair-one', password_score=2)
        self.unscored = make_credential(self.user, name='old-one')
        self.ssh = make_credential(self.user, Credential.TYPE_SSH_KEY, name='ssh-one')

    def _names(self, **params):
        return sorted(c.name for c in self.client.get(reverse('vault-list'), params).context['credentials'])

    def test_filter_values(self):
        self.assertEqual(self._names(score='weak'), ['overdue-one', 'weak-one'])
        self.assertEqual(self._names(score='fair'), ['fair-one'])
        self.assertEqual(self._names(score='strong'), ['strong-one'])
        self.assertEqual(self._names(score='unscored'), ['old-one'])      # SSH keys are not "unscored"
        self.assertEqual(self._names(score='past'), ['overdue-one'])

    def test_unknown_filter_value_is_ignored(self):
        self.assertEqual(len(self._names(score='nonsense')), 6)

    def test_score_combines_with_search(self):
        self.assertEqual(self._names(score='weak', q='overdue'), ['overdue-one'])

    def test_badges_and_unscored_are_rendered(self):
        html = self.client.get(reverse('vault-list')).content.decode()
        for label in ('Strong', 'Weak', 'Very weak', 'Fair', 'Unscored'):
            self.assertIn(label, html)

    def test_overdue_is_red_and_a_future_deadline_is_not(self):
        html = self.client.get(reverse('vault-list')).content.decode()
        self.assertIn('Past renewal', html)
        self.assertIn('table-danger', html)
        self.assertIn('border-danger', html)
        self.assertIn('renew by', html)

    def test_detail_page_banners(self):
        overdue = self.client.get(reverse('vault-detail', args=[self.overdue.pk])).content.decode()
        self.assertIn('has passed', overdue)
        self.assertIn('alert-danger', overdue)
        weak = self.client.get(reverse('vault-detail', args=[self.weak.pk])).content.decode()
        self.assertIn('below the policy', weak)
        self.assertNotIn('has passed', weak)
        unscored = self.client.get(reverse('vault-detail', args=[self.unscored.pk])).content.decode()
        self.assertIn('Unscored', unscored)

    def test_form_carries_the_policy_for_the_meter(self):
        html = self.client.get(reverse('vault-create')).content.decode()
        self.assertIn('id="policy-data"', html)
        self.assertIn('"min_length": 8', html)
        self.assertIn('id="meter-bar"', html)

    def test_filter_select_keeps_its_value(self):
        html = self.client.get(reverse('vault-list'), {'score': 'weak'}).content.decode()
        self.assertIn('<option value="weak" selected>', html)


class RescoreTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.other = User.objects.create_user('agent_test', password='x')
        self.client.force_login(self.user)

    def _credential(self, name, password, **fields):
        credential = make_credential(self.user, name=name, **fields)
        set_secret(credential, self.user, 'encrypted_password', password)
        return credential

    def test_unscored_credential_gets_a_score(self):
        credential = self._credential('old', 'correct horse battery staple')
        self.client.post(reverse('vault-rescore'))
        credential.refresh_from_db()
        self.assertEqual(credential.password_score, 4)

    def test_a_stricter_policy_flags_credentials_with_a_deadline(self):
        credential = self._credential('mid', 'Abcdef1!')
        self.client.post(reverse('vault-rescore'))
        credential.refresh_from_db()
        self.assertFalse(credential.below_policy)
        AppSetting.objects.create(key='vault_policy_min_length', value='20')
        self.client.post(reverse('vault-rescore'))
        credential.refresh_from_db()
        self.assertTrue(credential.below_policy)
        self.assertIsNotNone(credential.renew_by)

    def test_existing_deadline_is_kept(self):
        credential = self._credential('weak', 'abc')
        self.client.post(reverse('vault-rescore'))
        credential.refresh_from_db()
        first = credential.renew_by
        self.client.post(reverse('vault-rescore'))
        credential.refresh_from_db()
        self.assertEqual(credential.renew_by, first)

    def test_now_compliant_credential_is_cleared(self):
        from django.utils import timezone
        credential = self._credential('fixed', 'Abcdef1!x', below_policy=True, renew_by=timezone.now())
        self.client.post(reverse('vault-rescore'))
        credential.refresh_from_db()
        self.assertFalse(credential.below_policy)
        self.assertIsNone(credential.renew_by)

    def test_rescore_writes_no_changelog_entry(self):
        credential = self._credential('quiet', 'abc')
        before = credential.versions.count()
        self.client.post(reverse('vault-rescore'))
        self.assertEqual(credential.versions.count(), before)

    def test_credentials_the_user_cannot_edit_are_not_touched(self):
        team = Team.objects.create(name='Devs')
        team.members.add(self.user)
        shared = Container.objects.create(name='Shared', created_by=self.other)
        ContainerAccess.objects.create(container=shared, team=team, access_level=ContainerAccess.ACCESS_READ)
        foreign = make_credential(self.other, name='theirs', container=shared)
        set_secret(foreign, self.other, 'encrypted_password', 'abc')
        self.client.post(reverse('vault-rescore'))
        foreign.refresh_from_db()
        self.assertIsNone(foreign.password_score)

    def test_ssh_keys_are_skipped(self):
        key = make_credential(self.user, Credential.TYPE_SSH_KEY, name='ssh')
        self.client.post(reverse('vault-rescore'))
        key.refresh_from_db()
        self.assertIsNone(key.password_score)

    def test_get_is_not_allowed_and_the_result_message_has_counts(self):
        self.assertEqual(self.client.get(reverse('vault-rescore')).status_code, 405)
        self._credential('weak', 'abc')
        response = self.client.post(reverse('vault-rescore'), follow=True)
        self.assertContains(response, 'Rescored 1 credential: 1 newly below the policy')

    def test_the_button_is_in_the_list(self):
        self.assertContains(self.client.get(reverse('vault-list')), 'Rescore my credentials')


class DeleteConfirmQuotingTests(TestCase):
    def test_a_name_with_an_apostrophe_is_not_spliced_into_javascript(self):
        user = User.objects.create_user('ope_test', password='x')
        self.client.force_login(user)
        make_credential(user, name="O'Brien DB")
        html = self.client.get(reverse('vault-list')).content.decode()
        self.assertNotIn("confirm('Delete", html)
        self.assertIn('onsubmit="return confirm(this.dataset.confirm)"', html)
        self.assertIn('data-confirm="Delete O&#x27;Brien DB?"', html)


class TwoFactorEntriesTests(TestCase):
    """2FA entries of a password credential (v6.6.0)."""

    def setUp(self):
        self.user = User.objects.create_user('ope_test', password='x')
        self.other = User.objects.create_user('agent_test', password='x')
        self.client.force_login(self.user)

    def _data(self, entries=(), **extra):
        data = {
            'name': 'cred', 'credential_type': 'password', 'visibility': 'personal', 'password': 'Abcdef1!x',
            'twofa-TOTAL_FORMS': len(entries), 'twofa-INITIAL_FORMS': 0, 'twofa-MIN_NUM_FORMS': 0, 'twofa-MAX_NUM_FORMS': 10,
        }
        for i, (name, description, value) in enumerate(entries):
            data[f'twofa-{i}-name'] = name
            data[f'twofa-{i}-description'] = description
            data[f'twofa-{i}-value'] = value
        data.update(extra)
        return data

    def _create(self, entries=(), **extra):
        return self.client.post(reverse('vault-create'), self._data(entries, **extra))

    def _edit_data(self, credential, **overrides):
        """POST data that keeps every stored entry (values blank) so tests change only what they mean to."""
        entries = list(credential.two_factor_entries.all())
        data = {
            'name': credential.name, 'credential_type': 'password', 'visibility': 'personal', 'password': '',
            'twofa-TOTAL_FORMS': len(entries), 'twofa-INITIAL_FORMS': len(entries),
            'twofa-MIN_NUM_FORMS': 0, 'twofa-MAX_NUM_FORMS': 10,
        }
        for i, entry in enumerate(entries):
            data.update({
                f'twofa-{i}-id': str(entry.pk), f'twofa-{i}-credential': str(credential.pk),
                f'twofa-{i}-name': entry.name, f'twofa-{i}-description': entry.description, f'twofa-{i}-value': '',
            })
        data.update(overrides)
        return data

    def _copy(self, credential, entry):
        return self.client.post(reverse('vault-copy', args=[credential.pk]), {'field': f'2fa:{entry.pk}'})

    def test_two_entries_are_saved_encrypted(self):
        self._create([('SMS', 'on-call phone', '+57 300 111 2233'), ('Authenticator', 'team phone', 'MS Authenticator')])
        credential = Credential.objects.get(name='cred')
        entries = list(credential.two_factor_entries.all())
        self.assertEqual([e.name for e in entries], ['SMS', 'Authenticator'])
        for entry in entries:
            self.assertNotIn('300 111', entry.encrypted_value)
            self.assertNotIn('MS Authenticator', entry.encrypted_value)
        self.assertEqual(self._copy(credential, entries[0]).json()['secret'], '+57 300 111 2233')
        self.assertEqual(self._copy(credential, entries[1]).json()['secret'], 'MS Authenticator')

    def test_missing_name_or_value_rejects_the_whole_form(self):
        for entries in ([('', 'd', 'v')], [('SMS', 'd', '')]):
            response = self._create(entries)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(Credential.objects.filter(name='cred').exists())

    def test_more_than_ten_entries_are_rejected(self):
        response = self._create([(f'e{i}', '', f'v{i}') for i in range(11)])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Credential.objects.filter(name='cred').exists())

    def test_other_credential_types_show_and_store_no_entries(self):
        self.client.post(reverse('vault-create'), self._data([('SMS', '', '123')], credential_type='secret'))
        credential = Credential.objects.get(name='cred')
        self.assertEqual(credential.two_factor_entries.count(), 0)

    def test_blank_value_keeps_the_stored_value_and_description_can_change(self):
        self._create([('SMS', 'old', '+57 300')])
        credential = Credential.objects.get(name='cred')
        entry = credential.two_factor_entries.get()
        data = self._edit_data(credential, **{'twofa-0-description': 'new'})
        self.client.post(reverse('vault-edit', args=[credential.pk]), data)
        entry.refresh_from_db()
        self.assertEqual(entry.description, 'new')
        self.assertEqual(self._copy(credential, entry).json()['secret'], '+57 300')

    def test_a_typed_value_replaces_the_stored_one(self):
        self._create([('SMS', '', '+57 300')])
        credential = Credential.objects.get(name='cred')
        entry = credential.two_factor_entries.get()
        self.client.post(reverse('vault-edit', args=[credential.pk]), self._edit_data(credential, **{'twofa-0-value': '+1 555'}))
        self.assertEqual(self._copy(credential, entry).json()['secret'], '+1 555')

    def test_remove_deletes_only_that_entry(self):
        self._create([('SMS', '', '+57 300'), ('App', '', 'Authy')])
        credential = Credential.objects.get(name='cred')
        sms = credential.two_factor_entries.get(name='SMS')
        data = self._edit_data(credential)
        index = [e.name for e in credential.two_factor_entries.all()].index('SMS')
        data[f'twofa-{index}-DELETE'] = 'on'
        self.client.post(reverse('vault-edit', args=[credential.pk]), data)
        self.assertEqual([e.name for e in credential.two_factor_entries.all()], ['App'])

    def test_a_rejected_submission_keeps_the_stored_values(self):
        self._create([('SMS', '', '+57 300')])
        credential = Credential.objects.get(name='cred')
        entry = credential.two_factor_entries.get()
        before = entry.encrypted_value
        response = self.client.post(reverse('vault-edit', args=[credential.pk]),
                                    self._edit_data(credential, name='', **{'twofa-0-description': 'changed'}))
        self.assertEqual(response.status_code, 200)
        entry.refresh_from_db()
        self.assertEqual(entry.encrypted_value, before)

    def test_edit_to_another_container_keeps_values_readable_for_a_member(self):
        from .crypto import decrypt_for_credential
        team = Team.objects.create(name='Devs')
        team.members.add(self.user, self.other)
        folder = Container.objects.create(name='Shared', created_by=self.user)
        ContainerAccess.objects.create(container=folder, team=team, access_level=ContainerAccess.ACCESS_READ_WRITE)
        self._create([('SMS', '', '+57 300'), ('App', '', 'Authy')])
        credential = Credential.objects.get(name='cred')
        self.client.post(reverse('vault-edit', args=[credential.pk]), self._edit_data(credential, container=str(folder.pk)))
        credential.refresh_from_db()
        self.assertEqual(credential.container_id, folder.pk)
        values = sorted(decrypt_for_credential(credential, self.other, e.encrypted_value)
                        for e in credential.two_factor_entries.all())
        self.assertEqual(values, ['+57 300', 'Authy'])

    def test_bulk_move_keeps_values_readable(self):
        folder = Container.objects.create(name='Dest', created_by=self.user)
        self._create([('SMS', '', '+57 300')])
        credential = Credential.objects.get(name='cred')
        self.client.post(reverse('vault-move'), {'ids': [str(credential.pk)], 'container': str(folder.pk)})
        credential.refresh_from_db()
        self.assertEqual(credential.container_id, folder.pk)
        self.assertEqual(self._copy(credential, credential.two_factor_entries.get()).json()['secret'], '+57 300')

    def test_container_and_team_key_rotation_keep_values_readable(self):
        from .crypto import decrypt_for_credential, rotate_container_key, rotate_team_key
        team = Team.objects.create(name='Devs')
        team.members.add(self.user, self.other)
        folder = Container.objects.create(name='Shared', created_by=self.user)
        ContainerAccess.objects.create(container=folder, team=team, access_level=ContainerAccess.ACCESS_READ_WRITE)
        self._create([('SMS', '', '+57 300')], container=str(folder.pk))
        credential = Credential.objects.get(name='cred')
        rotate_container_key(folder)
        entry = credential.two_factor_entries.get()
        self.assertEqual(decrypt_for_credential(credential, self.user, entry.encrypted_value), '+57 300')
        # a legacy team credential
        legacy = make_credential(self.user, name='legacy', visibility=Credential.VIS_TEAM, team=team)
        from .models import CredentialTwoFactor
        from .crypto import encrypt_for_credential
        CredentialTwoFactor.objects.create(credential=legacy, name='SMS',
                                           encrypted_value=encrypt_for_credential(legacy, self.user, '+1 555'))
        rotate_team_key(team)
        legacy_entry = legacy.two_factor_entries.get()
        self.assertEqual(decrypt_for_credential(legacy, self.user, legacy_entry.encrypted_value), '+1 555')

    def test_history_says_2fa_changed_and_never_the_values(self):
        self._create([('SMS', 'desc', 'SECRET-PHONE-VALUE')])
        credential = Credential.objects.get(name='cred')
        self.assertIn('2FA changed', credential.versions.first().changed_fields)
        before = credential.versions.count()
        self.client.post(reverse('vault-edit', args=[credential.pk]),
                         self._edit_data(credential, **{'twofa-0-value': 'ANOTHER-SECRET-VALUE'}))
        self.assertEqual(credential.versions.count(), before + 1)
        for version in credential.versions.all():
            self.assertNotIn('SECRET-PHONE-VALUE', version.changed_fields)
            self.assertNotIn('ANOTHER-SECRET-VALUE', version.changed_fields)
            self.assertNotIn('SMS', version.changed_fields)

    def test_copy_refuses_a_foreign_unknown_or_non_password_entry(self):
        from .crypto import encrypt_for_credential
        from .models import CredentialTwoFactor
        self._create([('SMS', '', '+57 300')])
        mine = Credential.objects.get(name='cred')
        other_cred = make_credential(self.user, name='other')
        foreign = CredentialTwoFactor.objects.create(
            credential=other_cred, name='X', encrypted_value=encrypt_for_credential(other_cred, self.user, 'foreign'))
        url = reverse('vault-copy', args=[mine.pk])
        self.assertEqual(self.client.post(url, {'field': f'2fa:{foreign.pk}'}).status_code, 403)
        self.assertEqual(self.client.post(url, {'field': '2fa:' + '0' * 24}).status_code, 403)
        self.assertEqual(self.client.post(url, {'field': '2fa:garbage'}).status_code, 403)
        response = self._copy(mine, mine.two_factor_entries.get())
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])

    def test_pages_never_contain_a_value_or_ciphertext(self):
        self._create([('SMS', 'on-call', 'PHONE-VALUE-123')])
        credential = Credential.objects.get(name='cred')
        entry = credential.two_factor_entries.get()
        pages = [
            self.client.get(reverse('vault-detail', args=[credential.pk])),
            self.client.get(reverse('vault-edit', args=[credential.pk])),
            self.client.get(reverse('vault-list')),
        ]
        for response in pages:
            html = response.content.decode()
            self.assertNotIn('PHONE-VALUE-123', html)
            self.assertNotIn(entry.encrypted_value, html)

    def test_detail_shows_name_description_and_a_copy_button_per_entry(self):
        self._create([('SMS', 'on-call', '+57 300'), ('App', '', 'Authy')])
        credential = Credential.objects.get(name='cred')
        html = self.client.get(reverse('vault-detail', args=[credential.pk])).content.decode()
        self.assertIn('Two-factor authentication', html)
        self.assertIn('on-call', html)
        for entry in credential.two_factor_entries.all():
            self.assertIn(f'data-copy-secret="2fa:{entry.pk}"', html)

    def test_list_shows_only_a_count_and_search_ignores_2fa_text(self):
        self._create([('UniqueFactorName', 'unique-desc', '+57 300'), ('App', '', 'Authy')])
        html = self.client.get(reverse('vault-list')).content.decode()
        self.assertIn('2FA 2', html)
        self.assertNotIn('UniqueFactorName', html)
        response = self.client.get(reverse('vault-list'), {'q': 'UniqueFactorName'})
        self.assertEqual(len(response.context['credentials']), 0)

    def test_import_creates_no_entries(self):
        import uuid
        from django.core.files.uploadedfile import SimpleUploadedFile
        xml = build_keepass_xml([{'title': 'imp', 'user': 'a', 'password': 'Abcdef1!x', 'url': '', 'uuid': uuid.uuid4()}])
        self.client.post(reverse('vault-import'), {'file': SimpleUploadedFile('a.xml', xml), 'label': 'Ana'})
        self.client.post(reverse('vault-import-confirm'))
        self.assertEqual(Credential.objects.get(name='imp').two_factor_entries.count(), 0)

    def test_form_sections_render_in_order_and_url_is_optional(self):
        html = self.client.get(reverse('vault-create')).content.decode()
        login = html.index('1. <span id="heading-section-1-text">')
        url = html.index('2. URL')
        two_factor = html.index('3. <i class="bi bi-shield-lock"></i> Two-factor authentication')
        self.assertLess(login, url)
        self.assertLess(url, two_factor)
        self.assertLess(html.index('id="field-username"'), html.index('id="field-url"'))
        self.assertIn('(optional)', html[url:two_factor])
        response = self._create(url='')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Credential.objects.get(name='cred').url, '')
