"""Matching of imported KeePass entries against the vault, and recording where each one came from.

Secrets are only ever compared through their keyed fingerprint (crypto.secret_fingerprint). The one place a
stored password is decrypted is `_stored_fingerprint`, for credentials that were typed in by hand and so have no
origin fingerprint yet; the plaintext never leaves that function.
"""
from datetime import timezone as dt_timezone

from cryptography.fernet import InvalidToken
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, make_aware

from .crypto import decrypt_for_credential, secret_fingerprint
from .models import Credential, CredentialOrigin, DuplicateGroup, Tag

OUTCOME_NEW = 'new'
OUTCOME_IDENTICAL = 'identical'
OUTCOME_DIFFERING = 'differing'

MATCH_UUID = 'uuid'
MATCH_FALLBACK = 'fallback'


def _norm(value):
    return (value or '').strip().lower()


def _parse_dt(text):
    if not text:
        return None
    dt = parse_datetime(text)
    if dt is None:
        return None
    return make_aware(dt, dt_timezone.utc) if is_naive(dt) else dt


def _stored_fingerprint(credential, user, cache):
    """Fingerprint of the credential's CURRENT stored password (it may have been edited since import)."""
    if credential.pk in cache:
        return cache[credential.pk]
    fingerprint = ''
    if credential.encrypted_password:
        try:
            fingerprint = secret_fingerprint(decrypt_for_credential(credential, user, credential.encrypted_password))
        except (InvalidToken, PermissionDenied):
            fingerprint = ''
    cache[credential.pk] = fingerprint
    return fingerprint


def _group_credentials(group):
    return list(Credential.objects.filter(duplicate_group=group, is_deleted=False))


def _known_fingerprints(credentials, user, cache):
    """Fingerprints already represented by these credentials: every origin of theirs plus the stored password."""
    known = {}
    for credential in credentials:
        stored = _stored_fingerprint(credential, user, cache)
        if stored:
            known.setdefault(stored, credential)
    origins = CredentialOrigin.objects.filter(credential__in=credentials)
    by_pk = {c.pk: c for c in credentials}
    for origin in origins:
        if origin.fingerprint:
            known.setdefault(origin.fingerprint, by_pk[origin.credential_id])
    return known


def find_target(user, entry):
    """The existing credential an entry corresponds to, and on what basis: UUID first, then name + user + URL."""
    if entry.get('uuid'):
        origin = (CredentialOrigin.objects
                  .filter(kdbx_uuid=entry['uuid'], credential__owner=user, credential__is_deleted=False)
                  .select_related('credential').first())
        if origin:
            return origin.credential, MATCH_UUID
    wanted = (_norm(entry.get('name')), _norm(entry.get('username')), _norm(entry.get('url')))
    for credential in Credential.objects.filter(owner=user, is_deleted=False, name__iexact=entry.get('name', '').strip()):
        if (_norm(credential.name), _norm(credential.username), _norm(credential.url)) == wanted:
            return credential, MATCH_FALLBACK
    return None, ''


def classify(user, entry, cache=None):
    """Describe what an import would do with one entry, without changing anything."""
    return _classify(user, entry, cache)


def _classify(user, entry, cache):
    cache = {} if cache is None else cache
    target, basis = find_target(user, entry)
    if target is None:
        return {'target': None, 'basis': '', 'outcome': OUTCOME_NEW, 'member': None}
    fingerprint = entry.get('fingerprint', '')
    if target.duplicate_group_id:
        members = _group_credentials(target.duplicate_group)
        known = _known_fingerprints(members, user, cache)
        member = known.get(fingerprint)
        if member is not None or not fingerprint and not known:
            return {'target': target, 'basis': basis, 'outcome': OUTCOME_IDENTICAL, 'member': member or target}
        return {'target': target, 'basis': basis, 'outcome': OUTCOME_DIFFERING, 'member': None}
    known = _known_fingerprints([target], user, cache)
    if fingerprint in known or (not fingerprint and not known):
        return {'target': target, 'basis': basis, 'outcome': OUTCOME_IDENTICAL, 'member': target}
    return {'target': target, 'basis': basis, 'outcome': OUTCOME_DIFFERING, 'member': None}


def _verdict_for(group, fingerprint):
    """Remembered decision: what the group already decided about a version with this fingerprint."""
    if group is None or group.state == DuplicateGroup.STATE_PENDING:
        return CredentialOrigin.VERDICT_PENDING
    verdicts = set(CredentialOrigin.objects.filter(
        credential__duplicate_group=group, fingerprint=fingerprint,
    ).values_list('verdict', flat=True))
    if CredentialOrigin.VERDICT_SELECTED in verdicts:
        return CredentialOrigin.VERDICT_SELECTED
    if CredentialOrigin.VERDICT_REJECTED in verdicts:
        return CredentialOrigin.VERDICT_REJECTED
    return CredentialOrigin.VERDICT_PENDING


def _add_origin(credential, source, entry, verdict=CredentialOrigin.VERDICT_PENDING):
    return CredentialOrigin.objects.create(
        credential=credential, source=source, kdbx_uuid=entry.get('uuid', ''),
        group_path=entry.get('group_path', ''),
        created_at_src=_parse_dt(entry.get('created')),
        modified_at_src=_parse_dt(entry.get('modified')),
        expiry_src=_parse_dt(entry.get('expires')),
        extra=entry.get('extra') or {}, fingerprint=entry.get('fingerprint', ''), verdict=verdict,
    )


def _create_credential(user, entry):
    from .crypto import encrypt_for_user
    credential = Credential(
        owner=user,
        review_state=Credential.REVIEW_PENDING,   # nothing has confirmed an imported entry yet
        credential_type=Credential.TYPE_PASSWORD,
        name=entry['name'],
        url=entry['url'],
        username=entry['username'],
        encrypted_notes=encrypt_for_user(user, entry['notes']) if entry['notes'] else '',
        encrypted_password=encrypt_for_user(user, entry['password']) if entry['password'] else '',
    )
    from .policy import apply_to
    apply_to(credential, entry['password'])   # from the plaintext already in memory; imports are never rejected
    credential._changed_by = user
    credential.save()
    tag_names = list(entry.get('tags') or [])
    if entry.get('source_tag'):
        tag_names.append(entry['source_tag'])
    if tag_names:
        credential.tags.set([Tag.objects.get_or_create(name=t)[0] for t in tag_names])
    return credential


def apply_entry(user, source, entry, cache=None, created=None):
    """Store one confirmed entry. Nothing is ever skipped: it becomes a credential, or an origin of one.

    When `created` is a list, every credential this entry creates (a new entry, or a differing candidate) is
    appended to it; credentials the entry only matched are never added.
    """
    result = classify(user, entry, cache)
    outcome, target, member = result['outcome'], result['target'], result['member']

    if outcome == OUTCOME_NEW:
        credential = _create_credential(user, entry)
        _add_origin(credential, source, entry)
        if created is not None:
            created.append(credential)
        return OUTCOME_NEW

    if outcome == OUTCOME_IDENTICAL:
        group = member.duplicate_group if member.duplicate_group_id else None
        _add_origin(member, source, entry, _verdict_for(group, entry.get('fingerprint', '')))
        # Agreement confirms a credential that no group has doubts about; its data is never edited.
        if group is None:
            from .validation import mark_valid
            mark_valid(member, user, f'confirmed by import: {source.label}')
        return OUTCOME_IDENTICAL

    # Differing: a new candidate joins (or opens) the pending duplicate group of the target.
    group = target.duplicate_group if target.duplicate_group_id else None
    if group is None:
        group = DuplicateGroup.objects.create(owner=user)
        Credential.objects.filter(pk=target.pk).update(duplicate_group=group)
    elif group.state != DuplicateGroup.STATE_PENDING:
        group.state = DuplicateGroup.STATE_PENDING
        group.resolved_by = None
        group.resolved_at = None
        group.save()
        # MongoDB cannot update across collections: filter on the group's credential ids, not a join.
        group_ids = list(Credential.objects.filter(duplicate_group=group).values_list('pk', flat=True))
        CredentialOrigin.objects.filter(credential__in=group_ids).update(verdict=CredentialOrigin.VERDICT_PENDING)
    credential = _create_credential(user, entry)
    Credential.objects.filter(pk=credential.pk).update(duplicate_group=group)
    _add_origin(credential, source, entry)
    if created is not None:
        created.append(credential)
    return OUTCOME_DIFFERING


@transaction.atomic
def apply_import(user, source, entries, created=None):
    """Apply every entry; `created`, when given, collects the credentials the import creates (see apply_entry)."""
    cache = {}
    counts = {OUTCOME_NEW: 0, OUTCOME_IDENTICAL: 0, OUTCOME_DIFFERING: 0}
    for entry in entries:
        counts[apply_entry(user, source, entry, cache, created)] += 1
    return counts
