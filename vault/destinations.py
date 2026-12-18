"""Where an import's new credentials go (v6.7.2): the default container path and finding or creating it.

The default is `imports/<name>`, with <name> taken from the uploaded file name. Containers are looked up among the ones
the user may write to, and missing ones are created as personal containers (no team access) owned by the user.
"""
import os
import re

from django.db.models import Q

from .models import Container
from .moves import writable_containers

IMPORTS_ROOT = 'imports'
FALLBACK_NAME = 'import'
NAME_MAX = Container._meta.get_field('name').max_length


def sanitize_name(file_name):
    """File name without its last extension, every run of other characters replaced by one hyphen.

    Letters (accents included), digits, hyphen and underscore are kept; hyphens are collapsed and trimmed at both
    ends; the result is cut to the container name limit and falls back to `import` when nothing is left.
    """
    base = os.path.splitext(os.path.basename(file_name or ''))[0]
    name = re.sub(r'[^\w-]+', '-', base)
    name = re.sub(r'-{2,}', '-', name).strip('-')[:NAME_MAX].strip('-')
    return name or FALLBACK_NAME


def default_path(file_name):
    return f'{IMPORTS_ROOT}/{sanitize_name(file_name)}'


def path_segments(path):
    return [segment for segment in path.split('/') if segment]


def _level(user, name, parent):
    """The user's oldest writable container with this name under this parent, or None."""
    matches = writable_containers(user).filter(name=name)
    matches = matches.filter(parent__isnull=True) if parent is None else matches.filter(parent=parent)
    return matches.order_by('created_at', 'pk').first()


def find_container_path(user, path):
    """The container at this path among the user's writable ones, or None when any level is missing."""
    parent = None
    for name in path_segments(path):
        parent = _level(user, name, parent)
        if parent is None:
            return None
    return parent


def ensure_container_path(user, path):
    """Find the container at this path, creating each missing level as a personal container owned by the user."""
    parent = None
    for name in path_segments(path):
        container = _level(user, name, parent)
        if container is None:
            container = Container.objects.create(name=name, parent=parent, created_by=user)
        parent = container
    return parent
