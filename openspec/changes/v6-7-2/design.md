# Design

## Context

Import confirm (`vault/views.py: import_confirm`) creates an `ImportSource`, then `apply_import` creates credentials in the user's personal boundary (`origins._create_credential`, encrypted with the user's key). `Container` has `name` (max 200), a nullable `parent`, `created_by`, and no uniqueness on name. `vault/moves.py` re-encrypts a credential's secrets, notes (when shared) and 2FA values for a new container. A container's key is created the first time its owner encrypts into it, so a container with no team access works for its creator. See proposal.md for motivation. The layout of the new field needs an approved preview before any template change.

## Goals / Non-Goals

**Goals:**
- Group each import's new credentials in a container, by default one per file, with no manual steps.
- Reuse the existing move and encryption code unchanged.

**Non-Goals:**
- Touching existing credentials, per-entry destinations, team access on the auto-created containers, container renaming or cleanup.

## Decisions

**D1. The default name is sanitized from the file name.**
`vault/destinations.py: sanitize_name(file_name)` drops the last extension, replaces every run of characters that are not a letter (Unicode word characters, so accents stay), digit, hyphen or underscore with one hyphen, collapses repeated hyphens, trims hyphens at both ends, cuts to the 200-character container limit, and returns `import` when nothing is left. `default_path` returns `imports/<name>`.
Alternative: keep the file name as is. Rejected: spaces and symbols in container names are awkward in URLs and the tree.

**D2. Find or create the path with the importing user's rights.**
`ensure_container_path(user, names)` walks the segments: at each level it looks among `writable_containers(user)` for a container with that exact name and parent (the oldest if several) and creates a missing one with `created_by=user` and no access grants. It runs inside the confirm transaction, so a failed import leaves no stray containers. A different user's `imports` container that the importer cannot write to is ignored, and the importer gets their own.
Alternative: a uniqueness constraint on name and parent. Rejected: it would change container creation for the whole vault.

**D3. The choice is made on the import page and kept in the stash.**
The field posts `destination`: `default`, `none` (Personal) or a container id. The id is validated against `writable_containers(user)` when the page is posted, and again at confirm, so a stale preview cannot write into a container that lost access. The preview shows the resolved path and "will be created" or "existing". Nothing is created at preview.

**D4. Only created credentials are moved, with the existing move code.**
`apply_import` gets an optional list that `apply_entry` fills with the credentials it creates (new entries and the new candidates of a duplicate group). After it, confirm calls `move_credential` for each. Each move is atomic on its own; a failure leaves that credential in Personal and is reported with its name, like the bulk move. Existing credentials, including those matched by the import, are never passed to the move.
Alternative: create the credentials already inside the container. Rejected: it would duplicate the encryption routing that `move_credential` already owns.

**D5. The destination path is saved as text on the import record.**
`ImportSource.destination` (CharField, default empty): `imports/Servicios-IT`, a chosen container's path, or empty for Personal. It is informational, so it stays correct text even if a container is later renamed or deleted. It is added in one migration with a default.

## Risks / Trade-offs

- [Two imports of files with different names but the same sanitized name share a container] -> Intended reuse; the source tags still tell the files apart.
- [Many credentials moved one by one, each re-encrypted] -> The existing bulk move does the same; a large import takes longer at confirm. Accepted.
- [A move fails halfway, leaving some credentials in Personal] -> Each move is atomic and the failures are listed, so the user can move the rest with the bulk move.
- [A user has a writable `imports` container they did not intend to reuse] -> It is reused by name; the preview shows the resolved path before confirm.
- [Migrations] -> One text field with a default on `ImportSource`; no lock concern, the collection holds one row per imported file.

## Migration Plan

One migration adds `ImportSource.destination`; existing imports read as empty. Containers are created lazily at the first confirm that uses the default. Rollback is reverting the code and the migration; created containers and moved credentials stay where they are.
