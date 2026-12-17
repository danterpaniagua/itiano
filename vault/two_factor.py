"""2FA entries of a password credential (v6.6.0): a name, a description and an encrypted, copy-only value.

The value is one more secret under the credential's encryption boundary. Every path that re-encrypts a credential's
secrets (edit that changes the boundary, bulk move, key rotation) must also walk its entries: see
`reencrypt_entries` and the callers in forms/moves/crypto.
"""
from django import forms
from django.forms import inlineformset_factory

from .crypto import decrypt_for_credential, encrypt_for_credential
from .models import Credential, CredentialTwoFactor

FORMSET_PREFIX = 'twofa'


class TwoFactorForm(forms.ModelForm):
    # Never rendered back: a stored value stays hidden, a blank value keeps it.
    value = forms.CharField(
        required=False, max_length=200,
        widget=forms.PasswordInput(render_value=False, attrs={'class': 'form-control form-control-sm', 'autocomplete': 'off'}),
    )

    class Meta:
        model = CredentialTwoFactor
        fields = ['name', 'description']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'list': 'twofa-suggestions', 'placeholder': 'SMS, Authenticator...'}),
            'description': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['value'].widget.attrs['placeholder'] = (
            'Stored: leave blank to keep' if self.instance.pk else 'Phone number, address...'
        )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('DELETE'):
            return cleaned
        if not self.instance.pk and not cleaned.get('value'):
            self.add_error('value', 'Enter a value for this 2FA entry.')
        return cleaned


TwoFactorFormSet = inlineformset_factory(
    Credential, CredentialTwoFactor, form=TwoFactorForm, extra=0, can_delete=True,
    max_num=CredentialTwoFactor.MAX_PER_CREDENTIAL, validate_max=True,
)


def make_formset(data, credential):
    """Bound to the POST data, or to the credential's current entries (None for a credential not saved yet)."""
    return TwoFactorFormSet(data, instance=credential, prefix=FORMSET_PREFIX)


def save_entries(formset, credential, user, credential_form):
    """Write the entries after the credential itself is saved.

    A typed value is encrypted with the credential's (new) boundary. A blank value keeps the stored one, which is
    re-encrypted from the old boundary to the new one when the edit changed the boundary.
    """
    boundary_changed = bool(getattr(credential_form, 'secret_boundary_changing', False))
    deleted = set(id(f) for f in formset.deleted_forms)
    for form in formset.forms:
        entry = form.instance
        if id(form) in deleted:
            if entry.pk:
                entry.delete()
            continue
        if not entry.pk and not form.has_changed():
            continue                      # an untouched blank row
        if entry.pk and not form.has_changed() and not boundary_changed:
            continue
        old_token = entry.encrypted_value
        entry = form.save(commit=False)
        entry.credential = credential
        value = form.cleaned_data.get('value')
        if value:
            entry.encrypted_value = encrypt_for_credential(credential, user, value)
        elif old_token and boundary_changed:
            plaintext = credential_form._decrypt_under_old_secret_boundary(
                credential_form._original_container_id, credential_form._original_visibility,
                credential_form._original_team_id, old_token,
            )
            entry.encrypted_value = encrypt_for_credential(credential, user, plaintext)
        entry.save()


def reencrypt_entries(credential, user, plaintexts, new_credential=None):
    """Re-encrypt already-decrypted values under the credential's current routing (used by the bulk move)."""
    for entry, plaintext in plaintexts:
        entry.encrypted_value = encrypt_for_credential(new_credential or credential, user, plaintext)
        entry.save(update_fields=['encrypted_value'])


def decrypt_entries(credential, user):
    """[(entry, plaintext)] under the credential's CURRENT routing; call before changing the boundary."""
    return [
        (entry, decrypt_for_credential(credential, user, entry.encrypted_value))
        for entry in credential.two_factor_entries.all() if entry.encrypted_value
    ]
