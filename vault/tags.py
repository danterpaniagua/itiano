"""Source tags: the reserved `vault_import:` tags that say which import a credential came from.

Convention only, no model of their own: a source tag is an ordinary `Tag` whose name starts with the prefix. The
system adds the prefix, so users select and type the bare name.
"""
from .models import Tag

SOURCE_TAG_PREFIX = 'vault_import:'
TAG_NAME_MAX = Tag._meta.get_field('name').max_length


class SourceTagError(ValueError):
    """A source tag name that cannot be used; the message is safe to show to the user."""


def source_tag_name(raw):
    """Full tag name for what the user typed or picked: trimmed, the prefix added exactly once."""
    name = (raw or '').strip()
    if name.startswith(SOURCE_TAG_PREFIX):
        name = name[len(SOURCE_TAG_PREFIX):].strip()
    if not name:
        raise SourceTagError('A source tag cannot be empty.')
    full = SOURCE_TAG_PREFIX + name
    if len(full) > TAG_NAME_MAX:
        raise SourceTagError(
            f'Source tag "{name[:30]}..." is too long: at most {TAG_NAME_MAX - len(SOURCE_TAG_PREFIX)} characters.'
        )
    return full


def bare_name(tag_name):
    """The name as users see it, without the prefix."""
    return tag_name[len(SOURCE_TAG_PREFIX):] if tag_name.startswith(SOURCE_TAG_PREFIX) else tag_name


def is_source_tag(tag_name):
    return tag_name.startswith(SOURCE_TAG_PREFIX)


def source_tag_choices():
    """Bare names of every source tag created so far, sorted."""
    return sorted(bare_name(t.name) for t in Tag.objects.filter(name__startswith=SOURCE_TAG_PREFIX))


def clean_source_tag_names(raw_names):
    """Validate a list of picked or typed names: full tag names, no duplicates, at least one."""
    names = []
    for raw in raw_names:
        if not (raw or '').strip():
            continue
        full = source_tag_name(raw)
        if full not in names:
            names.append(full)
    if not names:
        raise SourceTagError('At least one source tag is required.')
    return names
