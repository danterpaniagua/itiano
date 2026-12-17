"""Moving credentials between containers, with the secrets re-encrypted for the new audience.

Uses the same routing as the edit form (crypto.encrypt_for_credential / decrypt_for_credential), so a move behaves
exactly like changing the container on the edit page without retyping any secret. Origin records are not touched:
they describe where an entry was imported from, not where it lives now.
"""
from django.db import transaction
from django.db.models import Q

from .crypto import (
    decrypt_for_credential, decrypt_notes_for_credential, encrypt_for_credential, encrypt_notes_for_credential,
)
from .models import Container, ContainerAccess

SECRET_FIELDS = ['encrypted_password', 'encrypted_private_key', 'encrypted_passphrase']


def writable_containers(user):
    """Containers the user may put credentials into: read-write via a team, or created by the user."""
    return Container.objects.filter(
        Q(access_grants__team__members=user, access_grants__access_level=ContainerAccess.ACCESS_READ_WRITE)
        | Q(created_by=user)
    ).distinct()


@transaction.atomic
def move_credential(credential, user, container):
    """Move one credential into `container` (None = personal) and log it. The caller checks permissions."""
    plaintext = {
        field: decrypt_for_credential(credential, user, getattr(credential, field))
        for field in SECRET_FIELDS if getattr(credential, field)
    }
    # Notes only change boundary while shared; unshared notes stay under the owner's key whatever the container.
    shared_notes = None
    if credential.notes_shared and credential.encrypted_notes:
        shared_notes = decrypt_notes_for_credential(credential, user, credential.encrypted_notes)

    from .two_factor import decrypt_entries, reencrypt_entries
    entries = decrypt_entries(credential, user)   # 2FA values, decrypted under the OLD routing

    old_name = credential.container.name if credential.container_id else 'Personal'
    credential.container = container
    for field, value in plaintext.items():
        setattr(credential, field, encrypt_for_credential(credential, user, value))
    if shared_notes is not None:
        credential.encrypted_notes = encrypt_notes_for_credential(credential, user, shared_notes)

    credential._changed_by = user
    credential._extra_changes = [f"moved from {old_name} to {container.name if container else 'Personal'}"]
    credential.save()
    reencrypt_entries(credential, user, entries)
