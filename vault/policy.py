"""Password strength score and the staff-configurable policy (v6.5.0).

The policy is warn-only: a password below it is still saved, flagged, and given a renewal deadline. Only the
integer score, the flag and the deadline are stored; the password never leaves the caller and is never logged.
"""
from datetime import timedelta

from django.utils import timezone


MAX_SCORED_LENGTH = 100   # zxcvbn cost grows with length; the first 100 characters decide the score

# key -> (default, minimum, maximum)
POLICY_FIELDS = {
    'min_length': ('vault_policy_min_length', 8, 1, 128),
    'min_upper': ('vault_policy_min_upper', 1, 0, 10),
    'min_numbers': ('vault_policy_min_numbers', 1, 0, 10),
    'min_special': ('vault_policy_min_special', 1, 0, 10),
    'renewal_days': ('vault_policy_renewal_days', 30, 0, 3650),
}


def get_policy():
    """Current policy as a dict. A missing or invalid stored value falls back to its default."""
    from settings_hub.models import get_app_setting
    policy = {}
    for name, (key, default, low, high) in POLICY_FIELDS.items():
        try:
            value = int(get_app_setting(key, str(default)))
        except (TypeError, ValueError):
            value = default
        policy[name] = value if low <= value <= high else default
    return policy


def parse_policy_form(data):
    """Validate submitted values. Returns (values, error); values are saved only when error is None."""
    values = {}
    for name, (key, default, low, high) in POLICY_FIELDS.items():
        raw = (data.get(name) or '').strip()
        try:
            value = int(raw)
        except ValueError:
            return None, f'{name.replace("_", " ").capitalize()} must be a whole number.'
        if not low <= value <= high:
            return None, f'{name.replace("_", " ").capitalize()} must be between {low} and {high}.'
        values[name] = value
    return values, None


def save_policy(values):
    from settings_hub.models import AppSetting
    for name, value in values.items():
        AppSetting.objects.update_or_create(key=POLICY_FIELDS[name][0], defaults={'value': str(value)})


def reset_policy():
    from settings_hub.models import AppSetting
    AppSetting.objects.filter(key__in=[f[0] for f in POLICY_FIELDS.values()]).delete()


def meets_policy(password, policy=None):
    """True when the password satisfies every rule. A special character is any character that is not a letter or
    a digit (spaces and non-ASCII symbols included)."""
    policy = policy or get_policy()
    return (
        len(password) >= policy['min_length']
        and sum(c.isupper() for c in password) >= policy['min_upper']
        and sum(c.isdigit() for c in password) >= policy['min_numbers']
        and sum(not c.isalnum() for c in password) >= policy['min_special']
    )


def score_password(password):
    """zxcvbn score 0 (very weak) to 4 (strong)."""
    from zxcvbn import zxcvbn
    return int(zxcvbn(password[:MAX_SCORED_LENGTH])['score'])


def evaluate(password, policy=None, now=None):
    """Everything stored for a freshly saved password: score, below-policy flag and renewal deadline."""
    policy = policy or get_policy()
    now = now or timezone.now()
    below = not meets_policy(password, policy)
    renew_by = now + timedelta(days=policy['renewal_days']) if below and policy['renewal_days'] else None
    return {'password_score': score_password(password), 'below_policy': below, 'renew_by': renew_by}


def apply_to(credential, password, policy=None):
    """Set the score, flag and deadline on a credential from a plaintext password (scored types only)."""
    if not password or credential.credential_type not in credential.SCORED_TYPES:
        return
    for field, value in evaluate(password, policy).items():
        setattr(credential, field, value)


def rescore_state(credential, password, policy, now=None):
    """Update values for an existing credential on rescore: an existing deadline is kept while still below policy."""
    now = now or timezone.now()
    fresh = evaluate(password, policy, now)
    if fresh['below_policy'] and credential.below_policy and credential.renew_by:
        fresh['renew_by'] = credential.renew_by
    return fresh


def rescore_credentials(user, credentials):
    """Rescore the given credentials with the current policy. Secrets are decrypted in memory only.

    One Fernet is built per encryption boundary (the key derivation is expensive), a flagged credential keeps its
    renewal date, and the write is a plain queryset update: a rescore is not a user edit, so no changelog entry.
    """
    from cryptography.fernet import InvalidToken
    from django.core.exceptions import PermissionDenied

    from .crypto import (
        _resolve_credential_boundary, get_container_fernet, get_team_fernet, get_user_fernet,
    )
    from .models import Credential

    policy = get_policy()
    fernets = {}

    def fernet_for(credential):
        kind, target = _resolve_credential_boundary(credential)
        cache_key = (kind, target.pk)
        if cache_key not in fernets:
            if kind == 'container':
                fernets[cache_key] = get_container_fernet(target, user)
            elif kind == 'team':
                fernets[cache_key] = get_team_fernet(target, user)
            else:
                fernets[cache_key] = get_user_fernet(target)
        return fernets[cache_key]

    result = {'scored': 0, 'newly_below': 0, 'now_compliant': 0, 'unchanged': 0, 'skipped': []}
    for credential in credentials:
        if not credential.encrypted_password:
            continue
        try:
            password = fernet_for(credential).decrypt(credential.encrypted_password.encode()).decode()
        except (InvalidToken, PermissionDenied):
            result['skipped'].append(credential.name)
            continue
        fresh = rescore_state(credential, password, policy)
        if fresh['below_policy'] and not credential.below_policy:
            result['newly_below'] += 1
        elif not fresh['below_policy'] and credential.below_policy:
            result['now_compliant'] += 1
        else:
            result['unchanged'] += 1
        Credential.objects.filter(pk=credential.pk).update(**fresh)
        result['scored'] += 1
    return result
