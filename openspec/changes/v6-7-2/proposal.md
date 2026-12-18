# Proposal

## Why

Every KeePass import today lands its new credentials in Personal, loose among everything else. A user who merges several files wants each file's credentials grouped together, so they can be reviewed, shared or moved as a set. Moving them afterwards works (filter by source tag, select, Move to) but is manual, and has to be repeated for every file.

## What Changes

- Add a "Destination" field to the import page. Its default is the container path `imports/<name>`, where `<name>` is the uploaded file name without its extension, sanitized: spaces and special characters become a hyphen, repeated hyphens collapse, leading and trailing hyphens are dropped, and letters (accents included), digits, hyphen and underscore are kept. `Servidores Azure-SF.kdbx` becomes `imports/Servidores-Azure-SF`. A name that sanitizes to nothing falls back to `import`.
- The default container, and its parent `imports`, are created at confirm when they do not exist yet: personal containers (no team access) owned by the importing user. When they exist they are reused, so a second file with the same name goes to the same container.
- The user can pick another container they may write to, or Personal (no container), instead of the default.
- Only the credentials the import creates go to the destination: new entries, and the new candidates that join a duplicate group. Existing credentials are never moved or edited by an import.
- Created credentials are moved with the existing move code, so their secrets are re-encrypted for the container's audience. A move that fails leaves that credential in Personal and is reported.
- The preview shows the resolved destination and whether it will be created. The import record keeps the destination path as text.
- Update the vault docs section, `.claude/feature_vault.md` and `docs/versions.md`.

Files that were already imported need nothing from this change: filter the list by their `vault_import:` tag and use the existing bulk "Move to".

Out of scope: moving or re-homing existing credentials from an import, choosing a different destination per entry, team access on the auto-created containers, renaming or deleting containers, a destination for the already-imported files, and changes to the tag rules.

## Capabilities

### New Capabilities
- `vault-import-destination`: the Destination field, the sanitized default `imports/<name>`, creating and reusing the default containers, the other choices, which credentials are moved, and the destination kept on the import record.

### Modified Capabilities
- `vault-credentials`: the "KeePass import preview" requirement also shows the destination.

Dependency: change `v6-7-1` changes the same requirement and is not archived yet, so its version of "KeePass import preview" is the base of the delta here. Archive `v6-7-1` first.

## Impact

- Code: a small new module `vault/destinations.py` (name sanitizing, find or create the container path), `vault/origins.py` (`apply_import` reports which credentials it created), `vault/views.py` (`import_credentials`, `import_confirm`), `vault/models.py` and one migration (`ImportSource.destination`), `vault/moves.py` is reused unchanged, templates `import_form.html` and `import_preview.html`, and the docs.
- Data: new `Container` rows when the default is used; one new text field with a default on `ImportSource`. No rewrite of existing rows.
- Security: moves reuse the existing re-encryption. The auto-created containers have no team access, so only their creator can read what is in them; a container key is created on first use by the importing user.
- Docs: `vault/templates/vault/docs.html`, `.claude/feature_vault.md`, `docs/versions.md`, and a mockup of the new field.
