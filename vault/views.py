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
from .models import Container, ContainerAccess, Credential, Tag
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
    for c in accessible_containers:
        c.visible_count = visible_per_container.get(c.pk, 0)
        c.grants = grants_of.get(c.pk, [])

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
        'personal_containers': personal_containers,
        'shared_by_team': shared_by_team,
        'personal_count': personal_count,
        'total_visible_count': len(visible_pairs),
        'clipboard_ttl': clipboard_ttl_seconds(),
    })


@login_required
def container_create(request):
    form = ContainerQuickCreateForm(request.POST or None, user=request.user)
    if form.is_valid():
        container = form.save()
        return redirect(f"{reverse('vault-list')}?container={container.pk}")
    return render(request, 'vault/container_form.html', {'form': form})


@login_required
def credential_create(request):
    form = CredentialForm(request.POST or None, user=request.user)
    if form.is_valid():
        credential = form.save(commit=False)
        credential.owner = request.user
        credential._changed_by = request.user
        credential.save()
        form._save_tags(credential)
        if credential.visibility == Credential.VIS_TEAM and credential.team_id:
            _notify_credential_shared(request, credential)
        return redirect('vault-list')
    return render(request, 'vault/credential_form.html', {
        'form': form,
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
    if form.is_valid():
        obj = form.save(commit=False)
        obj._changed_by = request.user
        obj.save()
        form._save_tags(obj)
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
    return render(request, 'vault/credential_detail.html', {
        'credential': credential,
        'can_edit': _can_edit(request.user, credential),
        'secret_rows': secret_rows,
        'container_path': _container_path(credential.container) if credential.container_id else '',
        'clipboard_ttl': clipboard_ttl_seconds(),
    })


def _stash_import(request, entries):
    """Keep the parsed import (it holds plaintext secrets) encrypted with the user's key, never plain in the session."""
    from .crypto import encrypt_for_user
    request.session['vault_import'] = encrypt_for_user(request.user, json.dumps(entries))


def _pop_import(request):
    """Return the stashed import entries (and drop them from the session), or None if absent or unreadable."""
    from .crypto import decrypt_for_user
    token = request.session.pop('vault_import', None)
    if not token or not isinstance(token, str):
        return None
    try:
        return json.loads(decrypt_for_user(request.user, token))
    except (InvalidToken, ValueError):
        return None


@login_required
def import_credentials(request):
    error = None
    if request.method == 'POST':
        uploaded = request.FILES.get('file')
        if not uploaded:
            error = 'Please select a file.'
        else:
            filename = uploaded.name.lower()
            try:
                if filename.endswith('.kdbx'):
                    from .importer import parse_kdbx
                    import tempfile, os
                    with tempfile.NamedTemporaryFile(delete=False, suffix='.kdbx') as tmp:
                        for chunk in uploaded.chunks():
                            tmp.write(chunk)
                        tmp_path = tmp.name
                    try:
                        entries = parse_kdbx(tmp_path, request.POST.get('password', ''))
                    finally:
                        os.unlink(tmp_path)
                    source_tag = 'keepass'
                elif filename.endswith('.xml'):
                    from .importer import parse_xml
                    entries = parse_xml(uploaded)
                    source_tag = 'keepassx'
                else:
                    error = 'Unsupported file type. Use .kdbx or .xml.'
                    entries = None

                if entries is not None:
                    existing = set(
                        Credential.objects.filter(owner=request.user).exclude(is_deleted=True).values_list('name', flat=True)
                    )
                    for e in entries:
                        e['duplicate'] = e['name'] in existing
                        e['source_tag'] = source_tag
                    _stash_import(request, entries)
                    return render(request, 'vault/import_preview.html', {
                        'entries': entries,
                        'source_tag': source_tag,
                        'new_count': sum(1 for e in entries if not e['duplicate']),
                        'skip_count': sum(1 for e in entries if e['duplicate']),
                    })
            except Exception as exc:
                error = f'Failed to parse file: {exc}'

    return render(request, 'vault/import_form.html', {'error': error})


@login_required
@require_POST
def import_confirm(request):
    entries = _pop_import(request)
    if not entries:
        return redirect('vault-import')

    existing = set(Credential.objects.filter(owner=request.user).exclude(is_deleted=True).values_list('name', flat=True))
    from .crypto import encrypt_for_user

    for e in entries:
        if e['name'] in existing:
            continue
        cred = Credential(
            owner=request.user,
            credential_type=Credential.TYPE_PASSWORD,
            name=e['name'],
            url=e['url'],
            username=e['username'],
            encrypted_notes=encrypt_for_user(request.user, e['notes']) if e['notes'] else '',
            encrypted_password=encrypt_for_user(request.user, e['password']) if e['password'] else '',
        )
        cred._changed_by = request.user
        cred.save()
        tag_names = list(e.get('tags') or [])
        if e.get('source_tag'):
            tag_names.append(e['source_tag'])
        if tag_names:
            tags = [Tag.objects.get_or_create(name=t)[0] for t in tag_names]
            cred.tags.set(tags)

    return redirect('vault-list')
