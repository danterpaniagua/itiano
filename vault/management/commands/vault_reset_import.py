"""One-off: reset an earlier import so the same file can be uploaded again (for example with new source tags).

A soft reset, nothing is hard-deleted:
  * the credentials THAT import created (those whose oldest origin record belongs to it) are soft-deleted through the
    normal save path, so each gets a "deleted" changelog entry naming the reset;
  * the import record is retired: its file hash and file name are renamed so the same file is no longer refused as
    already imported (the record, its origin records and the credentials stay in the database);
  * credentials that already existed and were only matched by the import are left alone, and so are their tags;
  * a duplicate group left with fewer than two live credentials is closed so it stops showing as pending.

Edits or validations made on the soft-deleted credentials since the import stay only in those deleted rows. The
origin records of the matched credentials stay too: uploading the file again adds new ones next to them.

Dry run by default: nothing is written unless --apply is given. Take a backup first.

    python manage.py vault_reset_import --user ope_test --file-name "Servicios-IT.kdbx"
    python manage.py vault_reset_import --user ope_test --file-name "Servicios-IT.kdbx" --apply
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from vault.management.commands.vault_tag_import import created_credential_ids
from vault.models import Credential, DuplicateGroup, ImportSource

RESET_PREFIX = 'reset-'
EDIT_GRACE = timedelta(seconds=5)   # saves right after creation (tags, group) are not edits


def retired_hash(file_hash):
    return (RESET_PREFIX + file_hash)[:64]


def retired_name(file_name):
    return f'[reset] {file_name}'[:255]


class Command(BaseCommand):
    help = 'Soft-reset an earlier KeePass import so the same file can be uploaded again.'

    def add_arguments(self, parser):
        parser.add_argument('--user', required=True, help='Username that made the import.')
        parser.add_argument('--file-name', required=True, help='File name of the import, as shown on the import record.')
        parser.add_argument('--apply', action='store_true', help='Write the changes. Without it nothing is changed.')

    def handle(self, *args, **options):
        user = User.objects.filter(username=options['user']).first()
        if user is None:
            raise CommandError(f"No user named {options['user']}.")
        sources = list(ImportSource.objects.filter(user=user, file_name=options['file_name']))
        if not sources:
            raise CommandError(f"{user.username} has no import of {options['file_name']}.")
        if len(sources) > 1:
            raise CommandError(f"{user.username} has {len(sources)} imports of {options['file_name']}; "
                               'nothing was changed because the target is ambiguous.')
        source = sources[0]

        created_ids, touched = created_credential_ids(source)
        created = list(Credential.objects.filter(pk__in=created_ids))
        live = [c for c in created if not c.is_deleted]
        edited = [c for c in live if c.validated_by_id or (c.updated_at - c.created_at) > EDIT_GRACE]
        group_ids = sorted({c.duplicate_group_id for c in live if c.duplicate_group_id}, key=str)

        self.stdout.write(
            f'Import: {source.file_name} (imported {source.imported_at:%Y-%m-%d %H:%M}), user {user.username}\n'
            f'Credentials it created that are live (will be soft-deleted): {len(live)}\n'
            f'  of those, edited or validated since the import (their changes stay in the deleted rows): {len(edited)}\n'
            f'Already deleted (left as they are): {len(created) - len(live)}\n'
            f'Duplicate groups touched: {len(group_ids)}\n'
            f'Credentials it only matched (left untouched): {touched - len(created_ids)}\n'
            f'The import record will be retired so the file can be uploaded again.'
        )
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Dry run: nothing was changed. Add --apply to write.'))
            return

        with transaction.atomic():
            for credential in live:
                credential.is_deleted = True
                credential._changed_by = user
                credential._extra_changes = [f'import reset: {source.label}']
                credential.save(update_fields=['is_deleted'])
                credential._extra_changes = []
            for group in DuplicateGroup.objects.filter(pk__in=group_ids):
                remaining = list(Credential.objects.filter(duplicate_group=group, is_deleted=False))
                if len(remaining) < 2:
                    Credential.objects.filter(pk__in=[c.pk for c in remaining]).update(duplicate_group=None)
                    group.state = DuplicateGroup.STATE_RESOLVED
                    group.resolved_by = user
                    group.resolved_at = timezone.now()
                    group.save()
            source.file_hash = retired_hash(source.file_hash)
            source.file_name = retired_name(source.file_name)
            source.save(update_fields=['file_hash', 'file_name'])
        self.stdout.write(self.style.SUCCESS(
            f'Done: {len(live)} credential(s) soft-deleted and the import retired. Upload the file again.'
        ))
