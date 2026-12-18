"""Review state (v6.7.1): making a credential valid, and recording who did it and when.

Every path that makes a credential valid (by hand, in bulk, an identical import entry, a group winner) goes
through here, so the state, the validator, the timestamp and the changelog entry always change together.
Nothing here edits the credential's data, and `updated_at` is left alone.
"""
from django.utils import timezone

from .models import Credential

VALIDATION_FIELDS = ['review_state', 'validated_by', 'validated_at']


def stamp(credential, user):
    """Set the three fields on the instance without saving, for callers that save with their own changelog line."""
    credential.review_state = Credential.REVIEW_VALID
    credential.validated_by = user
    credential.validated_at = timezone.now()


def mark_valid(credential, user, reason='marked valid'):
    """Make a pending credential valid. Returns False, and changes nothing, when it is already valid."""
    if credential.review_state == Credential.REVIEW_VALID:
        return False
    stamp(credential, user)
    credential._changed_by = user
    credential._extra_changes = [reason]
    try:
        credential.save(update_fields=VALIDATION_FIELDS)
    finally:
        credential._extra_changes = []
    return True


def mark_valid_many(credentials, user, can_edit):
    """Validate a selection. Returns (validated count, skipped labels): read-only ones are reported, valid ones ignored."""
    done, skipped = 0, []
    for credential in credentials:
        if credential.review_state == Credential.REVIEW_VALID:
            continue
        if not can_edit(user, credential):
            skipped.append(f'{credential.name} (no edit permission)')
            continue
        if mark_valid(credential, user):
            done += 1
    return done, skipped
