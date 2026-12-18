"""One-off: put source tags on an import that was made before source tags existed (or any earlier import).

Re-importing the same file is refused (same hash), so this is how tags are added afterwards. It sets the import's
`source_tags` and `label`, and adds the `vault_import:<tag>` tags to the credentials THAT import created, meaning the
credentials whose oldest origin record belongs to it. Credentials that already existed and were only matched are left
alone, as are their tags and data. Nothing is hard-deleted and no secret is read.

Dry run by default: nothing is written unless --apply is given.

    python manage.py vault_tag_import --user ope_test --file-name Servicios-IT.kdbx --tags Keepass dantep Servicios-IT
    python manage.py vault_tag_import --user ope_test --file-name Servicios-IT.kdbx --tags Keepass dantep Servicios-IT --apply
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from vault.models import Credential, CredentialOrigin, ImportSource, Tag
from vault.tags import SourceTagError, bare_name, clean_source_tag_names


def created_credential_ids(source):
    """Credentials this import created: the ones whose oldest origin record is from it."""
    ids = list(CredentialOrigin.objects.filter(source=source).values_list('credential_id', flat=True))
    oldest = {}
    for origin in CredentialOrigin.objects.filter(credential__in=ids).order_by('imported_at', 'pk'):
        oldest.setdefault(origin.credential_id, origin.source_id)
    return sorted(cid for cid, source_id in oldest.items() if source_id == source.pk), len(set(ids))


class Command(BaseCommand):
    help = 'Add source tags (vault_import:<tag>) to an earlier KeePass import and to the credentials it created.'

    def add_arguments(self, parser):
        parser.add_argument('--user', required=True, help='Username that made the import.')
        parser.add_argument('--file-name', required=True, help='File name of the import, as shown on the import record.')
        parser.add_argument('--tags', nargs='+', required=True, help='Bare tag names, without the vault_import: prefix.')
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
        try:
            full_names = clean_source_tag_names(options['tags'])
        except SourceTagError as exc:
            raise CommandError(str(exc))
        wanted = [bare_name(n) for n in full_names]

        created_ids, touched = created_credential_ids(source)
        matched_only = touched - len(created_ids)
        merged = list(dict.fromkeys(list(source.source_tags or []) + wanted))

        self.stdout.write(
            f'Import: {source.file_name} (imported {source.imported_at:%Y-%m-%d %H:%M}), user {user.username}\n'
            f'Source tags after: {", ".join(merged)}\n'
            f'Credentials it created (will get {len(full_names)} tag(s)): {len(created_ids)}\n'
            f'Credentials it only matched (left untouched): {matched_only}'
        )
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Dry run: nothing was changed. Add --apply to write.'))
            return

        with transaction.atomic():
            tags = [Tag.objects.get_or_create(name=n)[0] for n in full_names]
            for credential in Credential.objects.filter(pk__in=created_ids):
                credential.tags.add(*tags)
            source.source_tags = merged
            source.label = ', '.join(merged)[:200]
            source.save(update_fields=['source_tags', 'label'])
        self.stdout.write(self.style.SUCCESS(f'Done: {len(created_ids)} credential(s) tagged.'))
