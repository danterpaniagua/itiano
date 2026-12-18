from django.contrib.auth.models import User
from django.db import models


class TeamKeyWrap(models.Model):
    team = models.ForeignKey('core.Team', on_delete=models.CASCADE, related_name='key_wraps')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='team_key_wraps')
    wrapped_key = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('team', 'user')]

    def __str__(self):
        return f"TeamKeyWrap({self.team}, {self.user})"


class Container(models.Model):
    name = models.CharField(max_length=200)
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='children')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class ContainerAccess(models.Model):
    ACCESS_READ = 'read'
    ACCESS_READ_WRITE = 'read_write'
    ACCESS_LEVELS = [
        (ACCESS_READ, 'Read'),
        (ACCESS_READ_WRITE, 'Read/Write'),
    ]

    container = models.ForeignKey(Container, on_delete=models.CASCADE, related_name='access_grants')
    team = models.ForeignKey('core.Team', on_delete=models.CASCADE, related_name='container_access_grants')
    access_level = models.CharField(max_length=10, choices=ACCESS_LEVELS, default=ACCESS_READ)

    class Meta:
        unique_together = [('container', 'team')]

    def __str__(self):
        return f"{self.team} → {self.container} ({self.access_level})"


class ContainerKeyWrap(models.Model):
    container = models.ForeignKey(Container, on_delete=models.CASCADE, related_name='key_wraps')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='container_key_wraps')
    wrapped_key = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('container', 'user')]

    def __str__(self):
        return f"ContainerKeyWrap({self.container}, {self.user})"


class UserVaultKey(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='vault_key')
    encrypted_key = models.TextField()
    # salt is None for keys created before v5.8.17 (legacy SHA-256 derivation).
    # New keys use PBKDF2-HMAC-SHA256 with this random salt.
    salt = models.CharField(max_length=64, blank=True, default='')

    def __str__(self):
        return f"VaultKey({self.user})"


class Tag(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Credential(models.Model):
    TYPE_PASSWORD = 'password'
    TYPE_SSH_KEY = 'ssh_key'
    TYPE_CERTIFICATE = 'certificate'
    TYPE_API_KEY = 'api_key'
    TYPE_SECRET = 'secret'
    TYPES = [
        (TYPE_PASSWORD, 'Password'),
        (TYPE_SSH_KEY, 'SSH Key'),
        (TYPE_CERTIFICATE, 'Certificate'),
        (TYPE_API_KEY, 'API Key'),
        (TYPE_SECRET, 'Secret'),
    ]

    VIS_PERSONAL = 'personal'
    VIS_TEAM = 'team'
    VISIBILITIES = [
        (VIS_PERSONAL, 'Personal'),
        (VIS_TEAM, 'Team'),
    ]

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='credentials')
    team = models.ForeignKey('core.Team', on_delete=models.SET_NULL, null=True, blank=True, related_name='credentials')
    # Legacy team-sharing fields (team/visibility) are kept as-is — not repurposed or
    # removed — until the tree UI (v5.10.3) fully replaces them as the navigation model.
    container = models.ForeignKey('Container', on_delete=models.PROTECT, null=True, blank=True, related_name='credentials')
    visibility = models.CharField(max_length=10, choices=VISIBILITIES, default=VIS_PERSONAL)
    credential_type = models.CharField(max_length=20, choices=TYPES)
    name = models.CharField(max_length=200)
    # Notes are encrypted independently from the secret fields, with their own
    # sharing toggle — sharing a credential's password must never imply
    # sharing its notes. Default (notes_shared=False) always uses the
    # owner's personal key, regardless of how the secret itself is shared.
    encrypted_notes = models.TextField(blank=True)
    notes_shared = models.BooleanField(default=False)
    tags = models.ManyToManyField(Tag, blank=True, related_name='credentials')
    expiry_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Password fields
    url = models.CharField(max_length=500, blank=True)
    username = models.CharField(max_length=200, blank=True)
    encrypted_password = models.TextField(blank=True)

    # SSH key / Certificate fields
    encrypted_private_key = models.TextField(blank=True)
    public_key = models.TextField(blank=True)
    encrypted_passphrase = models.TextField(blank=True)

    # Certificate fields
    certificate_pem = models.TextField(blank=True)

    is_deleted = models.BooleanField(default=False)

    # Set when an import found differing versions of the same entry (v6.5.0).
    # Stays set after the group is resolved so the winner's Migration tab can list every version.
    duplicate_group = models.ForeignKey(
        'DuplicateGroup', on_delete=models.SET_NULL, null=True, blank=True, related_name='credentials',
    )

    # Review state (v6.7.1): has anybody confirmed this credential? Set by vault/validation.py only, never by the
    # form. validated_by / validated_at say who made it valid and when; both stay empty for a credential that was
    # valid from the start (created by hand).
    REVIEW_PENDING = 'pending'
    REVIEW_VALID = 'valid'
    REVIEW_STATES = [(REVIEW_PENDING, 'Pending review'), (REVIEW_VALID, 'Valid')]
    review_state = models.CharField(max_length=10, choices=REVIEW_STATES, default=REVIEW_VALID)
    validated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    validated_at = models.DateTimeField(null=True, blank=True)

    # Password strength (v6.5.0): zxcvbn 0-4 computed on the server when a password is saved. Never the password
    # itself. below_policy / renew_by implement the warn-only renewal deadline (see vault/policy.py).
    password_score = models.PositiveSmallIntegerField(null=True, blank=True)
    below_policy = models.BooleanField(default=False)
    renew_by = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    SCORED_TYPES = (TYPE_PASSWORD, TYPE_SECRET, TYPE_API_KEY)
    SCORE_LABELS = ['Very weak', 'Weak', 'Fair', 'Good', 'Strong']
    SCORE_COLORS = ['#dc3545', '#fd7e14', '#ffc107', '#7cc576', '#198754']

    @property
    def is_scored_type(self):
        return self.credential_type in self.SCORED_TYPES

    @property
    def score_label(self):
        return self.SCORE_LABELS[self.password_score] if self.password_score is not None else ''

    @property
    def score_color(self):
        return self.SCORE_COLORS[self.password_score] if self.password_score is not None else ''

    def renewal_overdue(self):
        from django.utils import timezone
        return bool(self.below_policy and self.renew_by and self.renew_by < timezone.now())

    def is_expiring_soon(self):
        if not self.expiry_date:
            return False
        from django.utils import timezone
        return (self.expiry_date - timezone.now().date()).days <= 30


class CredentialVersion(models.Model):
    credential = models.ForeignKey(Credential, on_delete=models.CASCADE, related_name='versions')
    version_number = models.PositiveIntegerField()
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    changed_fields = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Plaintext snapshot
    name = models.CharField(max_length=200, blank=True)
    credential_type = models.CharField(max_length=20, blank=True)
    visibility = models.CharField(max_length=10, blank=True)
    url = models.CharField(max_length=500, blank=True)
    username = models.CharField(max_length=200, blank=True)
    public_key = models.TextField(blank=True)
    certificate_pem = models.TextField(blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    is_deleted = models.BooleanField(default=False)
    notes_shared = models.BooleanField(default=False)

    # Encrypted snapshot (ciphertext stored as-is)
    encrypted_password = models.TextField(blank=True)
    encrypted_private_key = models.TextField(blank=True)
    encrypted_passphrase = models.TextField(blank=True)
    encrypted_notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-version_number']
        unique_together = [('credential', 'version_number')]

    def __str__(self):
        return f"{self.credential} v{self.version_number}"


class DuplicateGroup(models.Model):
    """Differing versions of one KeePass entry, awaiting or having received a human decision."""
    STATE_PENDING = 'pending'
    STATE_RESOLVED = 'resolved'
    STATE_NONE_RIGHT = 'none_right'
    STATES = [
        (STATE_PENDING, 'Pending'),
        (STATE_RESOLVED, 'Resolved'),
        (STATE_NONE_RIGHT, 'None is right'),
    ]

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='duplicate_groups')
    state = models.CharField(max_length=12, choices=STATES, default=STATE_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Duplicate group {self.pk} ({self.state})"


class ImportSource(models.Model):
    """One uploaded KeePass file. The hash stops the same file from being imported twice by the same user."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='import_sources')
    label = models.CharField(max_length=200)
    file_name = models.CharField(max_length=255)
    file_hash = models.CharField(max_length=64)
    # Import metadata (v6.7.1), all non-secret: the file itself is never stored.
    source_tags = models.JSONField(default=list, blank=True)   # bare names, without the vault_import: prefix
    file_format = models.CharField(max_length=10, blank=True)
    file_size = models.BigIntegerField(default=0)
    entry_count = models.PositiveIntegerField(default=0)
    new_count = models.PositiveIntegerField(default=0)
    identical_count = models.PositiveIntegerField(default=0)
    review_count = models.PositiveIntegerField(default=0)
    destination = models.CharField(max_length=500, blank=True)   # v6.7.2: container path the credentials went to
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('user', 'file_hash')]
        ordering = ['-imported_at']

    def __str__(self):
        return f"{self.label} ({self.file_name})"


class CredentialOrigin(models.Model):
    """Where one imported entry came from. Holds metadata and a keyed fingerprint, never a plaintext secret."""
    VERDICT_PENDING = 'pending'
    VERDICT_SELECTED = 'selected'
    VERDICT_REJECTED = 'rejected'
    VERDICTS = [
        (VERDICT_PENDING, 'Pending'),
        (VERDICT_SELECTED, 'Selected'),
        (VERDICT_REJECTED, 'Rejected'),
    ]

    # PROTECT: credentials are never hard-deleted, so an origin row must never be cascaded away either.
    credential = models.ForeignKey(Credential, on_delete=models.PROTECT, related_name='origins')
    source = models.ForeignKey(ImportSource, on_delete=models.PROTECT, related_name='origins')
    kdbx_uuid = models.CharField(max_length=64, blank=True, db_index=True)
    group_path = models.CharField(max_length=500, blank=True)
    created_at_src = models.DateTimeField(null=True, blank=True)
    modified_at_src = models.DateTimeField(null=True, blank=True)
    expiry_src = models.DateTimeField(null=True, blank=True)
    extra = models.JSONField(default=dict, blank=True)
    fingerprint = models.CharField(max_length=64, blank=True)
    verdict = models.CharField(max_length=10, choices=VERDICTS, default=VERDICT_PENDING)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['imported_at']

    def __str__(self):
        return f"{self.source.label}: {self.credential_id}"


class CredentialTwoFactor(models.Model):
    """One two-factor method of a password credential (v6.6.0): a name, a description and an encrypted value.

    The value is a secret (for example a phone number): encrypted with the credential's own boundary, never
    rendered, copied through the copy endpoint. PROTECT keeps the rule that nothing here is ever cascaded away.
    """
    MAX_PER_CREDENTIAL = 10

    credential = models.ForeignKey(Credential, on_delete=models.PROTECT, related_name='two_factor_entries')
    name = models.CharField(max_length=60)
    description = models.CharField(max_length=200, blank=True)
    encrypted_value = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']

    def __str__(self):
        return f"{self.name} ({self.credential_id})"
