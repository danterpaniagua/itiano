# Design

## Context

Import lives in `vault/views.py` (`import_credentials`, `import_confirm`) and `vault/origins.py` (`classify`, `apply_entry`, `apply_import`). The preview parses the file, stashes the entries encrypted in the session, and confirm creates an `ImportSource` (label, file name, file hash; unique per user and hash) and applies each entry. Today an identical match only gains an origin record. Tags are a flat `vault.Tag` (`name`, unique, max 100); the credential form saves a comma-separated field with `get_or_create`. See proposal.md for motivation. The ASCII preview of the import page must be approved before any template change.

## Goals / Non-Goals

**Goals:**
- Let the owner send every match to review, and label each import with several reusable source tags.
- Change no model and add no migration.

**Non-Goals:**
- A shared tag model or picker for the whole app (deferred: `.claude/deferred_tagging_improvements.md`).
- Merging fields between candidates, or editing existing credentials from an import.

## Decisions

**D1. Review-all is a flag on classification, stored in the stash.**
`classify` and `apply_entry` take `review_all`. When true, a hit with an identical fingerprint gets the outcome `review` and follows the same path as a differing one: it joins (or opens) the pending group of the target and creates a new candidate with its origin. A hit in a resolved or none-right group whose fingerprint is already known keeps the remembered verdict and creates nothing, so decisions are not undone by a re-import. A hit in a pending group adds one more candidate. The flag is posted with the upload, kept in the encrypted stash and read again at confirm, so preview and confirm cannot disagree.
Alternative: a global setting. Rejected: the owner wants to choose per upload, and the old rules are still wanted once the vault is clean.

**D2. Default on.**
The owner does not yet know which credentials are valid, so the switch starts on. Turning it off restores today's rules exactly.

**D3. Source tags are `Tag` rows named `vault_import:<name>`.**
A small helper in `vault/tags.py` owns the prefix: `source_tag_name(raw)` trims, strips one leading prefix, rejects empty names and names that exceed the 100-character limit with the prefix, and returns the full name. `source_tag_choices()` lists tags starting with the prefix, prefix removed. Convention only, no model change.
Alternative: a `kind` field on `Tag`. Rejected for now: it needs a migration and touches every tag query; the app-wide tagging item may revisit it.

**D4. The picker is a plain multiselect with creation, no new library.**
A `<select multiple>` of the existing source tags plus a text input that adds new names as extra chips, posted as repeated `source_tags` fields. It stacks on mobile (`col-12 col-md-6`). Existing tags are validated on the server against the helper, so a crafted value cannot bypass the prefix rules.
Alternative: a select library (Tom Select). Rejected: a new CDN dependency for one field; the app-wide picker is a separate decision.

**D5. `ImportSource.label` is kept and filled from the tags.**
The label column stays (max 200) and is set to the selected names joined with ", ", truncated to fit. The Migration tab and review screen already read it, so neither template changes. The tag names are also resolved at confirm and attached to each created credential next to the entry's own tags and the parser's `keepass` / `keepassx` tag.

**D6. The reserved prefix is enforced in the credential form.**
`CredentialForm._save_tags` and its clean step reject names starting with the prefix. On edit, the credential's existing `vault_import:` tags are kept and merged with the typed ones, and are hidden from the text field's initial value so they are neither shown as editable nor dropped on save.

**D7. Tag visibility.**
Source tags appear in the normal tag filter with their prefix, so a credential's origin is filterable. Hiding them is possible later without changing storage.

## Risks / Trade-offs

- [Review-all grows the review queue quickly, one group per matching entry] -> The preview shows the count before confirm, and the switch can be turned off.
- [A pending group collects an extra candidate on every new file] -> Intended: each file is a version to review. The review screen shows source tags and file name per candidate.
- [Tags are global, so another user may see a source tag name on a shared credential] -> Same exposure as any tag; visibility follows the credential.
- [Label truncation at 200 characters with many tags] -> The tags themselves are complete; only the display label is cut.
- [Dependency] -> `vault-import-origins` and `vault-duplicate-review` come from `v6-5-0`, not yet archived. Archive it first.
- [Migrations] -> None. No new field, collection or index.

## Migration Plan

No data migration. Existing credentials keep their tags and imports keep their stored labels. Rollback is reverting the code; `vault_import:` tags already created stay as ordinary tags.
