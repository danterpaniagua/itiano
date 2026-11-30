from django.contrib.auth.models import User
from django.test import TestCase

from core.models import Team

from .crypto import decrypt_for_user, decrypt_notes_for_credential
from .forms import CredentialForm
from .models import Container, ContainerAccess, Credential

NOTE = 'only the owner should read this'


def form_data(**overrides):
    data = {
        'name': 'Prod DB', 'credential_type': Credential.TYPE_PASSWORD, 'visibility': Credential.VIS_PERSONAL,
        'password': 'S3cr3t', 'notes': NOTE,
    }
    data.update(overrides)
    return data


class CredentialFormNotesTests(TestCase):
    """The form field is `notes` (plaintext); the model only stores `encrypted_notes`."""

    def setUp(self):
        self.owner = User.objects.create_user('ope_test', password='x')

    def _create(self, **overrides):
        form = CredentialForm(form_data(**overrides), user=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        credential = form.save(commit=False)
        credential.owner = self.owner
        form.instance = credential
        credential.save()
        return credential

    def test_saved_notes_are_encrypted_and_decrypt_for_the_owner(self):
        credential = self._create()
        self.assertTrue(credential.encrypted_notes)
        self.assertNotIn(NOTE, credential.encrypted_notes)
        self.assertEqual(decrypt_for_user(self.owner, credential.encrypted_notes), NOTE)

    def test_empty_notes_store_nothing(self):
        credential = self._create(notes='')
        self.assertEqual(credential.encrypted_notes, '')

    def test_editing_shows_decrypted_notes_and_unchanged_notes_keep_the_ciphertext(self):
        credential = self._create()
        before = credential.encrypted_notes
        form = CredentialForm(form_data(name='Prod DB 2'), instance=credential, user=self.owner)
        self.assertEqual(form.fields['notes'].initial, NOTE)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(saved.encrypted_notes, before)

    def test_changed_notes_are_re_encrypted(self):
        credential = self._create()
        form = CredentialForm(form_data(notes='new text'), instance=credential, user=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(decrypt_for_user(self.owner, saved.encrypted_notes), 'new text')

    def test_user_without_notes_access_cannot_change_them(self):
        credential = self._create()
        before = credential.encrypted_notes
        form = CredentialForm(form_data(notes='hijacked'), instance=credential, user=self.owner, show_notes=False)
        self.assertTrue(form.fields['notes'].disabled)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(saved.encrypted_notes, before)


class SharedNotesTests(TestCase):
    def test_shared_notes_in_a_container_are_readable_by_a_team_member(self):
        owner = User.objects.create_user('ope_test', password='x')
        member = User.objects.create_user('dev_test', password='x')
        team = Team.objects.create(name='Operaciones')
        team.members.add(owner, member)
        container = Container.objects.create(name='Shared', created_by=owner)
        ContainerAccess.objects.create(container=container, team=team, access_level=ContainerAccess.ACCESS_READ_WRITE)

        form = CredentialForm(
            form_data(container=str(container.pk), notes_shared='on'), user=owner,
        )
        self.assertTrue(form.is_valid(), form.errors)
        credential = form.save(commit=False)
        credential.owner = owner
        form.instance = credential
        credential.save()

        self.assertTrue(credential.notes_shared)
        self.assertEqual(decrypt_notes_for_credential(credential, member, credential.encrypted_notes), NOTE)
