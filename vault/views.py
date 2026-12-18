import json

from cryptography.fernet import InvalidToken
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from notifications.models import notify

from .forms import ContainerQuickCreateForm, CredentialForm
from .models import Container, ContainerAccess, Credential, CredentialTwoFactor, Tag
from .policy import get_policy
from .two_factor import FORMSET_PREFIX, make_formset, save_entries
from bson import ObjectId


def _notify_credential_shared(request, credential):
    notify(
        f"{request.user.username} shared credential '{credential.name}' with your team",
        url=reverse('vault-list'),
        source='vault_share',
        team=credential.team,
    )


def _visible_credentials(user):
    from django.db.models import Q
    return Credential.objects.filter(
        Q(owner=user)
        | Q(visibility='team', team__members=user)
        | Q(container__access_grants__team__members=user)
    ).exclude(is_deleted=True).distinct()


def _can_access(user, credential):
    if credential.owner == user:
        return True
    if credential.visibility == 'team' and credential.team and credential.team.members.filter(pk=user.pk).exists():
        return True
    if credential.container_id and credential.container.access_grants.filter(team__members=user).exists():
        return True
    return False


def _can_edit(user, credential):
    if credential.owner == user:
        return True
    if credential.container_id and credential.container.access_grants.filter(
        team__members=user, access_level='read_write',
    ).exists():
        return True
    return False


def _past_renewal_filter():
    from django.utils import timezone
    return {'below_policy': True, 'renew_by__lt': timezone.now()}


# ?score= values for the vault list (v6.5.0). Unscored means a scored type that has no score yet.
SCORE_FILTERS = {
    'weak': lambda: {'password_score__in': [0, 1]},
    'fair': lambda: {'password_score': 2},
    'strong': lambda: {'password_score__in': [3, 4]},
    'unscored': lambda: {'password_score__isnull': True, 'credential_type__in': list(Credential.SCORED_TYPES)},
    'past': _past_renewal_filter,
}


@login_required
def credential_list(request):
    tag_filter = request.GET.get('tag', '')
    q = request.GET.get('q', '').strip()
    container_filter = request.GET.get('container', '')

    credentials = _visible_credentials(request.user)
    if tag_filter:
        credentials = credentials.filter(tags__name=tag_filter)
    if q:
        credentials = credentials.filter(
            Q(name__icontains=q) | Q(username__icontains=q) | Q(url__icontains=q)
        )
    score_filter = request.GET.get('score', '')
    if score_filter in SCORE_FILTERS:
        credentials = credentials.filter(**SCORE_FILTERS[score_filter]())
    else:
        score_filter = ''
    review_filter = 'pending' if request.GET.get('review') == 'pending' else ''
    if review_filter:
        credentials = credentials.filter(review_state=Credential.REVIEW_PENDING)
    if container_filter == 'none':
        credentials = credentials.filter(container__isnull=True)
    elif container_filter and ObjectId.is_valid(container_filter):  # old numeric ids in bookmarks are ignored
        credentials = credentials.filter(container_id=container_filter)

    credentials = list(credentials)
    # MongoDB: every query is a network round trip, so permissions and tags are resolved in bulk, not per credential.
    rw_container_ids = set(ContainerAccess.objects.filter(
        team__members=request.user, access_level='read_write',
    ).values_list('container_id', flat=True))
    for c in credentials:
        c.can_edit = c.owner_id == request.user.pk or (c.container_id is not None and c.container_id in rw_container_ids)
    tag_rows = list(Credential.tags.through.objects.filter(
        credential_id__in=[c.pk for c in credentials],
    ).values_list('credential_id', 'tag_id'))
    tag_by_id = {t.pk: t for t in Tag.objects.filter(pk__in={tag_id for _, tag_id in tag_rows})}
    tags_of = {}
    for credential_id, tag_id in tag_rows:
        if tag_id in tag_by_id:
            tags_of.setdefault(credential_id, []).append(tag_by_id[tag_id])
    for c in credentials:
        c.tag_list = sorted(tags_of.get(c.pk, []), key=lambda t: t.name)
    # 2FA entries: only a count per credential, from one query (never names or values in the list).
    two_factor_counts = {}
    for credential_id in CredentialTwoFactor.objects.filter(
        credential_id__in=[c.pk for c in credentials],
    ).values_list('credential_id', flat=True):
        two_factor_counts[credential_id] = two_factor_counts.get(credential_id, 0) + 1
    for c in credentials:
        c.two_factor_count = two_factor_counts.get(c.pk, 0)
    # Only unresolved groups show an icon; a resolved group leaves its winner looking like any other credential.
    from .models import DuplicateGroup
    group_state = dict(DuplicateGroup.objects.filter(
        pk__in={c.duplicate_group_id for c in credentials if c.duplicate_group_id},
    ).values_list('pk', 'state'))
    for c in credentials:
        state = group_state.get(c.duplicate_group_id, '')
        c.dup_state = state if state in (DuplicateGroup.STATE_PENDING, DuplicateGroup.STATE_NONE_RIGHT) else ''

    all_tags = Tag.objects.filter(credentials__in=_visible_credentials(request.user)).distinct()

    # Sidebar: containers this user has some access to (any ContainerAccess
    # level via a team, or they created it) — not every container that
    # exists globally. Per-node counts reflect what THIS user can see
    # (_visible_credentials), not the container's total credential count.
    #
    # v5.10.7: regrouped into a Personal root (zero ContainerAccess grants —
    # created_by-only) and a Shared root, one sub-tree per team with a grant
    # (a container shared with two teams appears once under each). Trees are
    # built as real nested structures (`.node_children`), not the old flat
    # `.depth`-annotated list, so the template can wrap each parent's
    # children in a collapsible div (v5.10.6 avoided recursion for a simple
    # indent-only list; the new per-node collapse UI genuinely needs nesting).
    visible_all = _visible_credentials(request.user)
    visible_pairs = list(visible_all.values_list('pk', 'container_id'))  # (credential, container): distinct per credential
    visible_per_container = {}
    for _, container_id in visible_pairs:
        visible_per_container[container_id] = visible_per_container.get(container_id, 0) + 1
    personal_count = visible_per_container.get(None, 0)
    accessible_containers = list(
        Container.objects.filter(
            Q(access_grants__team__members=request.user) | Q(created_by=request.user)
        ).distinct().select_related('parent').order_by('name')
    )
    grants_of = {}
    for grant in ContainerAccess.objects.filter(
        container_id__in=[c.pk for c in accessible_containers],
    ).select_related('team'):
        grants_of.setdefault(grant.container_id, []).append(grant)
    from .moves import writable_containers
    writable_ids = set(writable_containers(request.user).values_list('pk', flat=True))
    container_by_id = {c.pk: c for c in accessible_containers}
    for c in accessible_containers:
        c.visible_count = visible_per_container.get(c.pk, 0)
        c.grants = grants_of.get(c.pk, [])
        c.can_write = c.pk in writable_ids

    def _path(container):
        parts = []
        while container is not None and len(parts) < 20:
            parts.append(container.name)
            container = container_by_id.get(container.parent_id)
        return ' / '.join(reversed(parts))

    move_targets = [{'pk': c.pk, 'path': _path(c)} for c in accessible_containers if c.can_write]
    move_targets.sort(key=lambda t: t['path'].lower())

    def _build_tree(containers):
        """Nest a flat, name-ordered container list into root nodes with
        `.node_children`. A container whose parent isn't ALSO in this same
        list becomes a root here instead of being dropped — this is what
        lets a child show at the top level of a team's tree when only the
        child (not its parent) is shared with that team.
        """
        by_id = {c.pk: c for c in containers}
        for c in containers:
            c.node_children = []
        roots = []
        for c in containers:
            parent = by_id.get(c.parent_id)
            (parent.node_children if parent else roots).append(c)
        return roots

    personal_containers = _build_tree([c for c in accessible_containers if not c.grants])

    containers_by_team = {}
    for c in accessible_containers:
        for grant in c.grants:
            containers_by_team.setdefault(grant.team, []).append(c)
    shared_by_team = [
        (team, _build_tree(team_containers))
        for team, team_containers in sorted(containers_by_team.items(), key=lambda kv: kv[0].name)
    ]

    return render(request, 'vault/credential_list.html', {
        'credentials': credentials,
        'all_tags': all_tags,
        'tag_filter': tag_filter,
        'q': q,
        'container_filter': container_filter,
        'score_filter': score_filter,
        'review_filter': review_filter,
        'pending_review': _visible_credentials(request.user).filter(review_state=Credential.REVIEW_PENDING).count(),
        'personal_containers': personal_containers,
        'shared_by_team': shared_by_team,
        'personal_count': personal_count,
        'total_visible_count': len(visible_pairs),
        'clipboard_ttl': clipboard_ttl_seconds(),
        'move_targets': move_targets,
        'pending_groups': DuplicateGroup.objects.filter(owner=request.user, state=DuplicateGroup.STATE_PENDING).count(),
    })


@login_required
def container_create(request):
    form = ContainerQuickCreateForm(request.POST or None, user=request.user)
    if form.is_valid():
        container = form.save()
        return redirect(f"{reverse('vault-list')}?container={container.pk}")
    return render(request, 'vault/container_form.html', {'form': form})


def _two_factor_formset(request, credential):
    """The 2FA entries formset and whether it applies: only password credentials have entries."""
    if request.method == 'POST':
        # A POST without the formset's management fields (a stale page, a hand-made request) changes no entries.
        active = (request.POST.get('credential_type') == Credential.TYPE_PASSWORD
                  and f'{FORMSET_PREFIX}-TOTAL_FORMS' in request.POST)
        return make_formset(request.POST if active else None, credential), active
    active = credential is None or credential.credential_type == Credential.TYPE_PASSWORD
    return make_formset(None, credential), active


@login_required
def credential_create(request):
    # Coming from a folder in the list: preselect that container, but only if the user may write into it.
    initial = {}
    folder = request.GET.get('container', '')
    if folder and ObjectId.is_valid(folder):
        from .moves import writable_containers
        if writable_containers(request.user).filter(pk=folder).exists():
            initial['container'] = folder
    form = CredentialForm(request.POST or None, initial=initial, user=request.user)
    formset, two_factor_active = _two_factor_formset(request, None)
    form_ok = form.is_valid()
    formset_ok = formset.is_valid() if two_factor_active else True
    if form_ok and formset_ok:
        credential = form.save(commit=False)
        credential.owner = request.user
        credential._changed_by = request.user
        if two_factor_active and formset.has_changed():
            credential._extra_changes = ['2FA changed']
        credential.save()
        form._save_tags(credential)
        if two_factor_active:
            save_entries(formset, credential, request.user, form)
        if credential.visibility == Credential.VIS_TEAM and credential.team_id:
            _notify_credential_shared(request, credential)
        if credential.container_id:
            return redirect(f"{reverse('vault-list')}?container={credential.container_id}")
        return redirect('vault-list')
    return render(request, 'vault/credential_form.html', {
        'form': form,
        'two_factor_formset': formset,
        'policy': get_policy(),
        'title': 'New Credential',
    })


@login_required
def credential_edit(request, pk):
    credential = get_object_or_404(Credential, pk=pk, is_deleted=False)
    if not _can_edit(request.user, credential):
        raise PermissionDenied
    is_owner = credential.owner == request.user
    show_notes = is_owner or credential.notes_shared
    form = CredentialForm(
        request.POST or None, instance=credential, user=request.user,
        show_notes=show_notes, can_toggle_notes_shared=is_owner,
    )
    formset, two_factor_active = _two_factor_formset(request, credential)
    form_ok = form.is_valid()
    formset_ok = formset.is_valid() if two_factor_active else True
    if form_ok and formset_ok:
        obj = form.save(commit=False)
        obj._changed_by = request.user
        if two_factor_active and formset.has_changed():
            obj._extra_changes = ['2FA changed']
        obj.save()
        form._save_tags(obj)
        if two_factor_active:
            save_entries(formset, obj, request.user, form)
        newly_team_shared = (
            obj.visibility == Credential.VIS_TEAM and obj.team_id
            and (obj.team_id != form._original_team_id or form._original_visibility != Credential.VIS_TEAM)
        )
        if newly_team_shared:
            _notify_credential_shared(request, obj)
        return redirect('vault-list')
    history = credential.versions.select_related('changed_by')[:20]
    return render(request, 'vault/credential_form.html', {
        'form': form,
        'two_factor_formset': formset,
        'policy': get_policy(),
        'title': 'Edit Credential',
        'credential': credential,
        'history': history,
    })


@login_required
@require_POST
def credential_delete(request, pk):
    credential = get_object_or_404(Credential, pk=pk, is_deleted=False)
    if not _can_edit(request.user, credential):
        raise PermissionDenied
    credential.is_deleted = True
    credential._changed_by = request.user
    credential.save(update_fields=['is_deleted'])
    return redirect('vault-list')


CREDENTIAL_COPY_FIELDS = {
    Credential.TYPE_PASSWORD: {'key': 'encrypted_password'},
    Credential.TYPE_SECRET: {'key': 'encrypted_password'},
    Credential.TYPE_API_KEY: {'key': 'encrypted_password', 'secret': 'encrypted_passphrase'},
    Credential.TYPE_SSH_KEY: {'key': 'encrypted_private_key'},
    Credential.TYPE_CERTIFICATE: {'key': 'encrypted_private_key'},
}


@login_required
@require_POST
@never_cache
def credential_copy(request, pk):
    credential = get_object_or_404(Credential, pk=pk, is_deleted=False)
    if not _can_access(request.user, credential):
        raise PermissionDenied
    slot = request.POST.get('field', 'key')
    if slot.startswith('2fa:'):
        # One 2FA entry of THIS credential (a foreign or unknown id is refused like any bad slot).
        entry_id = slot[4:]
        entry = (CredentialTwoFactor.objects.filter(pk=entry_id, credential=credential).first()
                 if credential.credential_type == Credential.TYPE_PASSWORD and ObjectId.is_valid(entry_id) else None)
        if entry is None or not entry.encrypted_value:
            raise PermissionDenied
        from .crypto import decrypt_for_credential
        return JsonResponse({'secret': decrypt_for_credential(credential, request.user, entry.encrypted_value)})
    field = CREDENTIAL_COPY_FIELDS.get(credential.credential_type, {}).get(slot)
    if not field:
        raise PermissionDenied
    token = getattr(credential, field)
    if not token:
        raise PermissionDenied
    from .crypto import decrypt_for_credential
    secret = decrypt_for_credential(credential, request.user, token)
    return JsonResponse({'secret': secret})


COPY_LABELS = {
    Credential.TYPE_PASSWORD: {'key': 'Password'},
    Credential.TYPE_SECRET: {'key': 'Secret'},
    Credential.TYPE_API_KEY: {'key': 'API key', 'secret': 'API secret'},
    Credential.TYPE_SSH_KEY: {'key': 'Private key'},
    Credential.TYPE_CERTIFICATE: {'key': 'Private key'},
}

CLIPBOARD_TTL_DEFAULT = 30
CLIPBOARD_TTL_MAX = 3600


def clipboard_ttl_seconds():
    """Seconds before a copied secret is cleared from the clipboard (0 = never). One value for every user."""
    from settings_hub.models import get_app_setting
    try:
        ttl = int(get_app_setting('vault_clipboard_ttl_seconds', str(CLIPBOARD_TTL_DEFAULT)))
    except (TypeError, ValueError):
        return CLIPBOARD_TTL_DEFAULT
    return min(max(ttl, 0), CLIPBOARD_TTL_MAX)


def _container_path(container):
    parts = []
    while container is not None and len(parts) < 20:
        parts.append(container.name)
        container = container.parent
    return ' / '.join(reversed(parts))


@login_required
def credential_detail(request, pk):
    credential = get_object_or_404(Credential, pk=pk, is_deleted=False)
    if not _can_access(request.user, credential):
        raise PermissionDenied
    # Only slot and label reach the template: a secret, a masked value or a ciphertext is never rendered.
    secret_rows = [
        {'slot': slot, 'label': COPY_LABELS[credential.credential_type][slot]}
        for slot, field in CREDENTIAL_COPY_FIELDS.get(credential.credential_type, {}).items()
        if getattr(credential, field)
    ]
    from .models import DuplicateGroup
    from .review import migration_rows
    dup_state = credential.duplicate_group.state if credential.duplicate_group_id else ''
    return render(request, 'vault/credential_detail.html', {
        'migration': migration_rows(credential),
        'dup_state': dup_state if dup_state in (DuplicateGroup.STATE_PENDING, DuplicateGroup.STATE_NONE_RIGHT) else '',
        'credential': credential,
        'can_edit': _can_edit(request.user, credential),
        'secret_rows': secret_rows,
        'container_path': _container_path(credential.container) if credential.container_id else '',
        'two_factor_rows': [
            {'id': e.pk, 'name': e.name, 'description': e.description}
            for e in credential.two_factor_entries.all() if credential.credential_type == Credential.TYPE_PASSWORD
        ],
        'clipboard_ttl': clipboard_ttl_seconds(),
    })


def _stash_import(request, payload):
    """Keep the parsed import (it holds plaintext secrets) encrypted with the user's key, never plain in the session."""
    from .crypto import encrypt_for_user
    request.session['vault_import'] = encrypt_for_user(request.user, json.dumps(payload))


def _pop_import(request):
    """Return the stashed import payload (and drop it from the session), or None if absent or unreadable."""
    from .crypto import decrypt_for_user
    token = request.session.pop('vault_import', None)
    if not token or not isinstance(token, str):
        return None
    try:
        payload = json.loads(decrypt_for_user(request.user, token))
    except (InvalidToken, ValueError):
        return None
    if not isinstance(payload, dict) or not payload.get('entries') or not payload.get('file_hash'):
        return None
    return payload


MATCH_LABELS = {'uuid': 'Same UUID', 'fallback': 'Name + username + URL', '': 'No match'}


def _parse_upload(uploaded, password):
    """Parse an uploaded .kdbx or .xml; returns (entries, source_tag) or (None, None) for another file type."""
    import os
    import tempfile
    filename = uploaded.name.lower()
    if filename.endswith('.kdbx'):
        from .importer import parse_kdbx
        with tempfile.NamedTemporaryFile(delete=False, suffix='.kdbx') as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name
        try:
            return parse_kdbx(tmp_path, password), 'keepass'
        finally:
            os.unlink(tmp_path)
    if filename.endswith('.xml'):
        from .importer import parse_xml
        return parse_xml(uploaded), 'keepassx'
    return None, None


def _import_form_context(request, picked, error=None):
    from .tags import source_tag_choices
    return {'error': error, 'picked': picked, 'choices': source_tag_choices()}


@login_required
def import_credentials(request):
    import hashlib
    from .models import ImportSource
    from .origins import OUTCOME_DIFFERING, OUTCOME_IDENTICAL, OUTCOME_NEW, classify
    from .tags import SourceTagError, clean_source_tag_names, bare_name

    picked = [n.strip() for n in request.POST.getlist('source_tags') if n.strip()]
    if request.method != 'POST':
        return render(request, 'vault/import_form.html', _import_form_context(request, picked))

    uploaded = request.FILES.get('file')
    error = None
    tag_names = []
    if not uploaded:
        error = 'Please select a file.'
    else:
        try:
            tag_names = clean_source_tag_names(picked)
        except SourceTagError as exc:
            error = str(exc)
    if error:
        return render(request, 'vault/import_form.html', _import_form_context(request, picked, error))

    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    file_hash = digest.hexdigest()

    # Same content as an earlier import: refuse before parsing, so no master password is needed either.
    earlier = ImportSource.objects.filter(user=request.user, file_hash=file_hash).first()
    if earlier:
        shown = ', '.join(earlier.source_tags) if earlier.source_tags else earlier.label
        error = (f'This file was already imported on {earlier.imported_at:%Y-%m-%d %H:%M} as {shown} '
                 f'({earlier.file_name}). Nothing was parsed.')
        return render(request, 'vault/import_form.html', _import_form_context(request, picked, error))
    same_name = ImportSource.objects.filter(user=request.user, file_name=uploaded.name).first()
    name_note = (f'A file named {uploaded.name} was imported before ({same_name.imported_at:%Y-%m-%d}). '
                 f'This one has different content.') if same_name else ''

    try:
        entries, parser_tag = _parse_upload(uploaded, request.POST.get('password', ''))
    except Exception as exc:
        return render(request, 'vault/import_form.html', _import_form_context(
            request, picked, f'Failed to parse file: {exc}'))
    if entries is None:
        return render(request, 'vault/import_form.html', _import_form_context(
            request, picked, 'Unsupported file type. Use .kdbx or .xml.'))

    bare = [bare_name(n) for n in tag_names]
    for e in entries:
        e['source_tag'] = parser_tag
    _stash_import(request, {
        'source_tags': bare, 'file_name': uploaded.name, 'file_hash': file_hash,
        'file_format': 'kdbx' if parser_tag == 'keepass' else 'xml', 'file_size': uploaded.size,
        'entries': entries,
    })
    cache = {}
    rows = []
    for e in entries:
        result = classify(request.user, e, cache)
        rows.append({**e, 'basis': MATCH_LABELS[result['basis']], 'outcome': result['outcome']})
    return render(request, 'vault/import_preview.html', {
        'entries': rows,
        'source_tags': bare,
        'file_name': uploaded.name,
        'file_format': 'kdbx' if parser_tag == 'keepass' else 'xml',
        'file_size': uploaded.size,
        'name_note': name_note,
        'new_count': sum(1 for r in rows if r['outcome'] == OUTCOME_NEW),
        'identical_count': sum(1 for r in rows if r['outcome'] == OUTCOME_IDENTICAL),
        'differing_count': sum(1 for r in rows if r['outcome'] == OUTCOME_DIFFERING),
    })


@login_required
@require_POST
def import_confirm(request):
    from django.contrib import messages
    from django.db import transaction
    payload = _pop_import(request)
    if not payload:
        return redirect('vault-import')

    from .models import ImportSource
    from .origins import apply_import
    from .tags import source_tag_name
    if ImportSource.objects.filter(user=request.user, file_hash=payload['file_hash']).exists():
        messages.info(request, 'This file was already imported, so nothing was added.')
        return redirect('vault-list')

    bare = list(payload.get('source_tags') or [])
    full_names = [source_tag_name(n) for n in bare]
    entries = payload['entries']
    for e in entries:
        e['tags'] = list(dict.fromkeys(list(e.get('tags') or []) + full_names))

    with transaction.atomic():
        source = ImportSource.objects.create(
            user=request.user, label=', '.join(bare)[:200], file_name=payload['file_name'],
            file_hash=payload['file_hash'], source_tags=bare, file_format=payload.get('file_format', ''),
            file_size=payload.get('file_size', 0), entry_count=len(entries),
        )
        counts = apply_import(request.user, source, entries)
        source.new_count = counts['new']
        source.identical_count = counts['identical']
        source.review_count = counts['differing']
        source.save(update_fields=['new_count', 'identical_count', 'review_count'])
    messages.success(
        request,
        f"Imported from {source.label}: {counts['new']} new (pending review), {counts['identical']} identical "
        f"(existing credentials confirmed), {counts['differing']} to review.",
    )
    return redirect('vault-list')


def _review_redirect(state='pending'):
    return redirect(f"{reverse('vault-review')}?state={state}")


@login_required
def review_list(request):
    from .models import DuplicateGroup
    from .review import build_group_view
    state = request.GET.get('state', DuplicateGroup.STATE_PENDING)
    if state not in dict(DuplicateGroup.STATES):
        state = DuplicateGroup.STATE_PENDING
    mine = DuplicateGroup.objects.filter(owner=request.user)
    counts = {key: mine.filter(state=key).count() for key, _ in DuplicateGroup.STATES}
    cache = {}
    groups = [build_group_view(g, request.user, cache) for g in mine.filter(state=state)]
    return render(request, 'vault/duplicate_review.html', {
        'groups': [g for g in groups if g['cards']],
        'state': state,
        'state_filters': [(key, label, counts[key]) for key, label in DuplicateGroup.STATES],
    })


def _review_action(request, pk, action):
    from django.contrib import messages
    from .models import DuplicateGroup
    from .review import ReviewError
    group = get_object_or_404(DuplicateGroup, pk=pk, owner=request.user)
    try:
        action(group, lambda c: _can_edit(request.user, c))
    except ReviewError as exc:
        messages.error(request, str(exc))
        return _review_redirect(group.state)
    return None


@login_required
@require_POST
def review_resolve(request, pk):
    from django.contrib import messages
    from . import review
    raw = request.POST.get('winner', '')
    winner_pk = ObjectId(raw) if ObjectId.is_valid(raw) else None
    failed = _review_action(
        request, pk,
        lambda g, can_edit: review.resolve_with_winner(g, winner_pk, request.user, can_edit),
    )
    if failed:
        return failed
    messages.success(request, 'Duplicate resolved. The other versions were soft-deleted.')
    return _review_redirect()


@login_required
@require_POST
def review_none_right(request, pk):
    from django.contrib import messages
    from . import review
    failed = _review_action(request, pk, lambda g, can_edit: review.mark_none_right(g, request.user, can_edit))
    if failed:
        return failed
    messages.success(request, 'Group kept as is and flagged: none of the versions was marked as right.')
    return _review_redirect()


@login_required
@require_POST
def review_reopen(request, pk):
    from django.contrib import messages
    from . import review
    failed = _review_action(request, pk, lambda g, can_edit: review.reopen(g, request.user, can_edit))
    if failed:
        return failed
    messages.success(request, 'Group reopened for review.')
    return _review_redirect()


@login_required
@require_POST
def credential_move(request):
    """Move the selected credentials into one container (or out of every container)."""
    from django.contrib import messages
    from django.utils.http import url_has_allowed_host_and_scheme
    from .moves import move_credential, writable_containers

    target = request.POST.get('next', '')
    back = target if target and url_has_allowed_host_and_scheme(target, {request.get_host()}) else reverse('vault-list')

    raw_destination = request.POST.get('container', '')
    destination = None
    if raw_destination and raw_destination != 'none':
        if not ObjectId.is_valid(raw_destination):
            messages.error(request, 'Choose where to move the credentials.')
            return redirect(back)
        destination = writable_containers(request.user).filter(pk=raw_destination).first()
        if destination is None:
            messages.error(request, 'You cannot move credentials into that container.')
            return redirect(back)
    elif raw_destination != 'none':
        messages.error(request, 'Choose where to move the credentials.')
        return redirect(back)

    ids = [i for i in request.POST.getlist('ids') if ObjectId.is_valid(i)]
    credentials = list(_visible_credentials(request.user).filter(pk__in=ids).select_related('container'))
    if not credentials:
        messages.error(request, 'Select at least one credential to move.')
        return redirect(back)

    destination_id = destination.pk if destination else None
    if all(c.container_id == destination_id for c in credentials):
        messages.error(request, 'The credentials are already in that container.')
        return redirect(back)

    moved, skipped = 0, []
    for credential in credentials:
        if credential.container_id == destination_id:
            skipped.append(f'{credential.name} (already there)')
        elif not _can_edit(request.user, credential):
            skipped.append(f'{credential.name} (no edit permission)')
        else:
            move_credential(credential, request.user, destination)
            moved += 1
    messages.success(request, f"Moved {moved} credential{'s' if moved != 1 else ''}.")
    if skipped:
        messages.warning(request, 'Skipped: ' + ', '.join(skipped))
    return redirect(back)


@login_required
@require_POST
def credential_validate(request, pk):
    """Mark one pending credential valid."""
    from django.contrib import messages
    from django.utils.http import url_has_allowed_host_and_scheme
    from .validation import mark_valid
    credential = get_object_or_404(Credential, pk=pk, is_deleted=False)
    if not _can_access(request.user, credential):
        raise PermissionDenied
    if not _can_edit(request.user, credential):
        raise PermissionDenied
    target = request.POST.get('next', '')
    back = target if target and url_has_allowed_host_and_scheme(target, {request.get_host()}) else reverse(
        'vault-detail', args=[credential.pk])
    if mark_valid(credential, request.user):
        messages.success(request, f'{credential.name} marked valid.')
    else:
        messages.info(request, f'{credential.name} is already valid.')
    return redirect(back)


@login_required
@require_POST
def credentials_validate(request):
    """Mark the selected credentials valid; credentials the user cannot edit are skipped and reported."""
    from django.contrib import messages
    from django.utils.http import url_has_allowed_host_and_scheme
    from .validation import mark_valid_many
    target = request.POST.get('next', '')
    back = target if target and url_has_allowed_host_and_scheme(target, {request.get_host()}) else reverse('vault-list')
    ids = [i for i in request.POST.getlist('ids') if ObjectId.is_valid(i)]
    credentials = list(_visible_credentials(request.user).filter(pk__in=ids))
    if not credentials:
        messages.error(request, 'Select at least one credential to mark valid.')
        return redirect(back)
    done, skipped = mark_valid_many(credentials, request.user, _can_edit)
    messages.success(request, f"Marked {done} credential{'s' if done != 1 else ''} valid.")
    if skipped:
        messages.warning(request, 'Skipped: ' + ', '.join(skipped))
    return redirect(back)


@login_required
@require_POST
def credentials_rescore(request):
    """Score again, with the current policy, the credentials this user may edit (decrypted in memory only)."""
    from django.contrib import messages
    from .policy import rescore_credentials
    candidates = [c for c in _visible_credentials(request.user).filter(
        credential_type__in=list(Credential.SCORED_TYPES),
    ).select_related('container', 'team', 'owner') if _can_edit(request.user, c)]
    result = rescore_credentials(request.user, candidates)
    messages.success(
        request,
        f"Rescored {result['scored']} credential{'s' if result['scored'] != 1 else ''}: "
        f"{result['newly_below']} newly below the policy, {result['now_compliant']} now meet it, "
        f"{result['unchanged']} unchanged.",
    )
    if result['skipped']:
        messages.warning(request, 'Skipped (could not be decrypted): ' + ', '.join(result['skipped']))
    return redirect('vault-list')
