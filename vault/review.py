"""Duplicate review: choosing the right version of a credential imported from several KeePass sources.

Every decision is a soft one: no credential row is removed, losers are flagged deleted through the normal save
path (so the changelog gets its "deleted" entry) and their origin records move to the winner.
"""
from django.db import transaction
from django.utils import timezone

from .models import Credential, CredentialOrigin, DuplicateGroup
from .origins import _stored_fingerprint


class ReviewError(Exception):
    """A review action that cannot be carried out; the message is safe to show to the user."""


def _group_credential_ids(group):
    """Every credential of the group, deleted ones included. MongoDB cannot update across collections, so
    origin updates filter on this list of ids instead of joining through the credential."""
    return list(Credential.objects.filter(duplicate_group=group).values_list('pk', flat=True))


def live_candidates(group):
    return list(Credential.objects.filter(duplicate_group=group, is_deleted=False).order_by('created_at'))


def _log(credential, user, text, update_fields):
    """Save with a changelog entry that names the decision."""
    credential._changed_by = user
    credential._extra_changes = [text]
    credential.save(update_fields=update_fields)


def _finish(group, user, state):
    group.state = state
    group.resolved_by = user if state != DuplicateGroup.STATE_PENDING else None
    group.resolved_at = timezone.now() if state != DuplicateGroup.STATE_PENDING else None
    group.save()


@transaction.atomic
def resolve_with_winner(group, winner_pk, user, can_edit):
    candidates = live_candidates(group)
    by_pk = {c.pk: c for c in candidates}
    winner = by_pk.get(winner_pk)
    if group.state != DuplicateGroup.STATE_PENDING:
        raise ReviewError('This group is not pending.')
    if winner is None:
        raise ReviewError('Select one of the versions to keep.')
    blocked = [c for c in candidates if not can_edit(c)]
    if blocked:
        raise ReviewError(f"You cannot edit {', '.join(c.name for c in blocked)}, so this group cannot be resolved.")

    cache = {}
    winner_fps = {_stored_fingerprint(winner, user, cache)}
    winner_fps.update(CredentialOrigin.objects.filter(credential=winner).values_list('fingerprint', flat=True))

    losers = [c for c in candidates if c.pk != winner.pk]
    for loser in losers:
        CredentialOrigin.objects.filter(credential=loser).update(credential=winner)
        loser.is_deleted = True
        _log(loser, user, 'duplicate rejected', ['is_deleted'])

    for origin in CredentialOrigin.objects.filter(credential=winner):
        origin.verdict = (CredentialOrigin.VERDICT_SELECTED if origin.fingerprint in winner_fps
                          else CredentialOrigin.VERDICT_REJECTED)
        origin.save(update_fields=['verdict'])

    from .validation import VALIDATION_FIELDS, stamp
    stamp(winner, user)   # the winner is an explicit human choice, so it is valid
    _log(winner, user, 'duplicate resolved: kept', ['duplicate_group'] + VALIDATION_FIELDS)
    _finish(group, user, DuplicateGroup.STATE_RESOLVED)
    return winner


@transaction.atomic
def mark_none_right(group, user, can_edit):
    if group.state != DuplicateGroup.STATE_PENDING:
        raise ReviewError('This group is not pending.')
    candidates = live_candidates(group)
    blocked = [c for c in candidates if not can_edit(c)]
    if blocked:
        raise ReviewError(f"You cannot edit {', '.join(c.name for c in blocked)}, so this group cannot be changed.")
    CredentialOrigin.objects.filter(credential__in=_group_credential_ids(group)).update(
        verdict=CredentialOrigin.VERDICT_REJECTED,
    )
    for credential in candidates:
        _log(credential, user, 'duplicate flagged: none is right', ['duplicate_group'])
    _finish(group, user, DuplicateGroup.STATE_NONE_RIGHT)


@transaction.atomic
def reopen(group, user, can_edit):
    if group.state != DuplicateGroup.STATE_NONE_RIGHT:
        raise ReviewError('Only a group marked "none is right" can be reopened.')
    candidates = live_candidates(group)
    blocked = [c for c in candidates if not can_edit(c)]
    if blocked:
        raise ReviewError(f"You cannot edit {', '.join(c.name for c in blocked)}, so this group cannot be changed.")
    CredentialOrigin.objects.filter(credential__in=_group_credential_ids(group)).update(
        verdict=CredentialOrigin.VERDICT_PENDING,
    )
    for credential in candidates:
        _log(credential, user, 'duplicate reopened', ['duplicate_group'])
    _finish(group, user, DuplicateGroup.STATE_PENDING)


def build_group_view(group, user, cache):
    """Template data for one group: each live candidate with its sources and a same/different password marker.

    Only a marker is produced: no secret and no fingerprint ever reaches the template.
    """
    candidates = live_candidates(group)
    origins_of = {}
    for origin in CredentialOrigin.objects.filter(credential__in=candidates).select_related('source'):
        origins_of.setdefault(origin.credential_id, []).append(origin)
    reference = _stored_fingerprint(candidates[0], user, cache) if candidates else ''
    cards = []
    for index, credential in enumerate(candidates):
        fingerprint = _stored_fingerprint(credential, user, cache)
        if index == 0:
            marker = 'reference'
        else:
            marker = 'same' if fingerprint == reference else 'different'
        cards.append({
            'credential': credential,
            'origins': origins_of.get(credential.pk, []),
            'password_marker': marker,
        })
    return {'group': group, 'cards': cards, 'name': candidates[0].name if candidates else ''}


def migration_rows(credential):
    """Data for the Migration tab, or None when the credential has no origin records (hand-made credentials).

    A credential in a duplicate group shows every origin of the group. Rows carry only a same/different marker
    against the selected origin (or the first one while nothing is selected): never a fingerprint.
    """
    if credential.duplicate_group_id:
        origins = list(CredentialOrigin.objects.filter(
            credential__duplicate_group=credential.duplicate_group_id,
        ).select_related('source'))
    else:
        origins = list(CredentialOrigin.objects.filter(credential=credential).select_related('source'))
    if not origins:
        return None
    origins.sort(key=lambda o: o.imported_at)
    selected = [o for o in origins if o.verdict == CredentialOrigin.VERDICT_SELECTED]
    reference = selected[0] if selected else origins[0]
    rows = [{
        'origin': o,
        'password_marker': 'same' if o.fingerprint == reference.fingerprint else 'different',
    } for o in origins]
    return {
        'rows': rows,
        'has_selected': bool(selected),
        'compared_to': reference.source.label,
        'group_state': credential.duplicate_group.state if credential.duplicate_group_id else '',
    }
