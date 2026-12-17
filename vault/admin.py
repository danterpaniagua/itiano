from django.contrib import admin

from .models import Credential, CredentialOrigin, DuplicateGroup, ImportSource, Tag, UserVaultKey


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ['name']
    search_fields = ['name']


@admin.register(Credential)
class CredentialAdmin(admin.ModelAdmin):
    list_display = ['name', 'credential_type', 'visibility', 'owner', 'team', 'expiry_date', 'is_deleted']
    list_filter = ['credential_type', 'visibility', 'is_deleted']
    search_fields = ['name', 'username', 'url']
    readonly_fields = ['encrypted_password', 'encrypted_private_key', 'encrypted_passphrase']


@admin.register(UserVaultKey)
class UserVaultKeyAdmin(admin.ModelAdmin):
    list_display = ['user']
    readonly_fields = ['encrypted_key']


class _ReadOnlyAdmin(admin.ModelAdmin):
    """Origin data is an audit trail: viewable in admin, never editable or deletable there."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ImportSource)
class ImportSourceAdmin(_ReadOnlyAdmin):
    list_display = ['label', 'file_name', 'user', 'imported_at']


@admin.register(CredentialOrigin)
class CredentialOriginAdmin(_ReadOnlyAdmin):
    list_display = ['credential', 'source', 'group_path', 'verdict', 'imported_at']
    list_filter = ['verdict']


@admin.register(DuplicateGroup)
class DuplicateGroupAdmin(_ReadOnlyAdmin):
    list_display = ['pk', 'owner', 'state', 'created_at']
    list_filter = ['state']
