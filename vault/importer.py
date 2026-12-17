import base64
import uuid as uuid_lib
import xml.etree.ElementTree as ET

from .crypto import secret_fingerprint

# Standard KeePass fields that are mapped to credential columns, never kept as custom metadata.
_STANDARD_KEYS = {'Title', 'UserName', 'Password', 'URL', 'Notes', 'Tags'}


def _iso(value):
    """Datetimes travel through the session as ISO strings (the import stash is JSON)."""
    return value.isoformat() if value else ''


def _custom_fields_kdbx(entry):
    """Non-protected custom string fields only: a protected field may hold a secret and is never copied."""
    fields = {}
    for string in entry._element.findall('String'):
        key = string.findtext('Key', '')
        value_el = string.find('Value')
        if not key or key in _STANDARD_KEYS or value_el is None:
            continue
        if (value_el.get('Protected') or '').lower() == 'true':
            continue
        fields[key] = value_el.text or ''
    return fields


def parse_kdbx(file, password=None):
    from pykeepass import PyKeePass
    kp = PyKeePass(file, password=password or None)
    entries = []
    for entry in kp.entries:
        path = entry.path or []
        pw = entry.password or ''
        entries.append({
            'name': entry.title or '',
            'url': entry.url or '',
            'username': entry.username or '',
            'password': pw,
            'notes': entry.notes or '',
            'tags': list(entry.tags or []),
            'uuid': str(entry.uuid) if entry.uuid else '',
            'group_path': '/'.join(p for p in path[:-1] if p),
            'created': _iso(entry.ctime),
            'modified': _iso(entry.mtime),
            'expires': _iso(entry.expiry_time) if entry.expires else '',
            'extra': _custom_fields_kdbx(entry),
            'fingerprint': secret_fingerprint(pw),
        })
    return entries


def _xml_uuid(text):
    """KeePass XML stores the entry UUID as base64 of its 16 bytes; fall back to the raw text."""
    text = (text or '').strip()
    if not text:
        return ''
    try:
        return str(uuid_lib.UUID(bytes=base64.b64decode(text, validate=True)))
    except (ValueError, TypeError):
        return text


def _xml_walk(node, groups):
    """Yield (Entry element, group name path) for every live entry, skipping History snapshots."""
    for child in node:
        if child.tag == 'Group':
            yield from _xml_walk(child, groups + [child.findtext('Name', '').strip()])
        elif child.tag == 'Entry':
            yield child, groups


def parse_xml(file):
    tree = ET.parse(file)
    root = tree.getroot()
    entries = []
    # The first Group under Root is the database root group; it is not part of an entry's path.
    for entry, groups in _xml_walk(root.find('Root') if root.find('Root') is not None else root, []):
        fields = {}
        for string in entry.findall('String'):
            key = string.findtext('Key', '')
            value_el = string.find('Value')
            value = (value_el.text or '') if value_el is not None else ''
            protected = value_el is not None and (value_el.get('Protected') or '').lower() == 'true'
            fields[key] = (value, protected)
        name = fields.get('Title', ('', False))[0].strip()
        if not name:
            continue
        tag_text = fields.get('Tags', ('', False))[0]
        tags = [t.strip() for t in tag_text.split(';') if t.strip()] if tag_text else []
        pw = fields.get('Password', ('', False))[0]
        times = entry.find('Times')
        expires = ''
        if times is not None and (times.findtext('Expires', '') or '').lower() == 'true':
            expires = times.findtext('ExpiryTime', '')
        entries.append({
            'name': name,
            'url': fields.get('URL', ('', False))[0],
            'username': fields.get('UserName', ('', False))[0],
            'password': pw,
            'notes': fields.get('Notes', ('', False))[0],
            'tags': tags,
            'uuid': _xml_uuid(entry.findtext('UUID', '')),
            'group_path': '/'.join(g for g in groups[1:] if g),
            'created': times.findtext('CreationTime', '') if times is not None else '',
            'modified': times.findtext('LastModificationTime', '') if times is not None else '',
            'expires': expires,
            'extra': {k: v for k, (v, protected) in fields.items()
                      if k not in _STANDARD_KEYS and not protected},
            'fingerprint': secret_fingerprint(pw),
        })
    return entries
