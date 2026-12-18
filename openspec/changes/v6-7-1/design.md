# Design

## Context

Import lives in `vault/views.py` (`import_credentials`, `import_confirm`) and `vault/origins.py` (`classify`, `apply_entry`, `apply_import`). The preview parses the file, stashes the entries encrypted in the session, and confirm creates an `ImportSource` and applies each entry: new entries become credentials, identical ones gain an origin record, differing ones join a pending duplicate group (`vault/review.py` resolves it). Tags are a flat `vault.Tag` (`name`, unique, max 100); the credential form saves a comma-separated field with `get_or_create`. See proposal.md for motivation. Layout changes need an approved preview before any template change.

## Goals / Non-Goals

**Goals:**
- Make "which credentials are confirmed" visible and filterable, and let a second source or a person confirm them.
- Label each import with several reusable source tags and keep its non-secret metadata.
- Keep the `Tag` model unchanged.

**Non-Goals:**
- A shared tag model or picker for the whole app (deferred: `.claude/deferred_tagging_improvements.md`).
- Merging fields between candidates, or editing a credential's data from an import.
- A "review all matches" mode (dropped: the pending state covers the first run).

## Decisions

**D1. `Credential.review_state`, two values.**
A short choice field, `pending` or `valid`, default `valid`. It is separate from `DuplicateGroup.state`: the group says "versions disagree", the credential state says "nobody has confirmed this". The credential form does not expose it. Changes go through one small function that saves only that field with a changelog entry (`_extra_changes`), so the version snapshot records who and why.
Alternative: wrap each existing credential in its own duplicate group. Rejected: one group per credential is heavy and mixes two meanings.

**D1b. Who validated and when are saved on the credential.**
`validated_by` (nullable user, `SET_NULL`) and `validated_at` (nullable datetime). One helper, used by every path that makes a credential valid (hand on the credential page, import agreement, group winner), sets state, user and timestamp together and writes the changelog entry. For an import the user is the one who ran it, and the changelog entry says it was by import. Credentials that start valid (created by hand, soft-deleted at the baseline) have both fields empty: nobody validated them. The detail page shows "Validated by X on date". The changelog keeps the full history; these two fields answer the current question without reading it.
Alternative: only the changelog. Rejected: the version snapshot is not queryable by user or date for lists and reports.

**D2. One data migration sets the baseline.**
`AddField` for the state (default `valid`), `validated_by` and `validated_at` (both empty), then `RunPython` that sets non-deleted credentials to `pending` and deleted ones to `valid`, each as a single bulk update so every existing document carries the field explicitly (MongoDB does not backfill defaults into old documents). The migration is the cut-over: it runs once at deploy, like the v6.7.0 rank cut-over. Rollback drops the field. Per the migration rules, check the `vault_credential` row count before running in production.

**D3. Who starts valid or pending.**
Created by hand: valid. Created by an import entry that matched nothing: pending, because no second source has confirmed it. This is an assumption the owner can flip; it is one constant in `_create_credential`.

**D4. Clearing by agreement (option B, chosen by the owner).**
In `apply_entry`, the identical path adds the origin record and, when the member credential is pending and not in a duplicate group, sets it to `valid` with the changelog entry "confirmed by import <source tags>". A credential in a pending group is not cleared: its versions still disagree. A credential in a resolved group is already valid (its winner) or stays as it is. Data is never edited. Accepted risk: one wrong file can confirm a wrong password; the owner accepted it because every credential starts pending and the changelog records each clearing.

**D5. Group resolution sets the state.**
`resolve_with_winner` sets the winner `valid` (it is the explicit human choice). `mark_none_right` leaves every candidate `pending`. Reopening a group does not change states.

**D6. Mark valid by hand.**
One POST endpoint for one credential, used only from the credential's own page: the list has no Mark valid control, per row or in bulk, by the owner's decision. A user who cannot edit the credential gets a refusal. Already valid credentials are ignored.

**D7. Icon and filter.**
A distinct icon for pending review, different from the two duplicate-group icons, on list rows, cards and the detail header. The list filter `?review=pending` follows the existing filter pattern and combines with the others.

**D8. Source tags are `Tag` rows named `vault_import:<name>`.**
`vault/tags.py` owns the prefix: `source_tag_name` trims, strips one leading prefix, rejects empty names and names over the 100-character limit with the prefix; `source_tag_choices` lists tags starting with the prefix, prefix removed. Convention only, no model change.
Alternative: a `kind` field on `Tag`. Rejected for now: a migration and changes to every tag query; the app-wide tagging item may revisit it.

**D9. The picker is a plain multiselect with creation, no new library.**
A `<select>` of the existing source tags plus a text input that adds new names as chips, posted as repeated `source_tags` fields, `col-12 col-md-6` so it stacks on mobile. The server validates every value with the helper, so a crafted value cannot bypass the prefix rules.
Alternative: a select library. Rejected: a new CDN dependency for one field; the app-wide picker is a separate decision.

**D10. Import metadata on `ImportSource`.**
New fields: `source_tags` (JSON list of bare names), `file_format`, `file_size`, `entry_count`, `new_count`, `identical_count`, `review_count`. Format, size and entry count are known at preview and kept in the stash; the counts come from applying the entries and are saved at confirm in the same transaction. `label` stays (max 200), filled from the tags joined with ", ", so older imports and the Migration tab and review screen keep working. The file itself, the master password and any secret are never stored.
Alternative: derive the tags only from the credentials' tags. Rejected: identical entries create no credential, so the import would lose its tags.

**D11. The reserved prefix is enforced in the credential form.**
`CredentialForm` rejects names starting with the prefix. On edit, the existing `vault_import:` tags are hidden from the text field and merged back on save, so they are neither editable nor dropped.

**D12. Duplicate-file check at upload.**
`import_credentials` already hashes the upload before parsing. It now looks the hash up among the user's `ImportSource` rows and, on a hit, re-renders the form with the earlier import's source tags, file name and date, without parsing or asking for the master password. The check in `import_confirm` stays for two tabs or a stale preview. A reused file name with a different hash is allowed and only gets a note. The check is per user, as the unique constraint is.

**D13. Source tags show in the tag filter with their prefix.**
So a credential's origin is filterable. Hiding them is possible later without changing storage.

## Risks / Trade-offs

- [One wrong file confirms a wrong password] -> Accepted by the owner (D4); each clearing is in the changelog, and a credential in a disagreeing group is never cleared.
- [Every credential starts pending, so the list is noisy at first] -> The filter lists them and each is opened and marked from its own page; imports clear most of it.
- [The data migration touches every credential document] -> Two bulk updates, no per-row loop; check the row count first and run it off-peak.
- [Imported credentials with no match start pending] -> Assumption in D3, one constant to change.
- [Tags are global, so another user may see a source tag name on a shared credential] -> Same exposure as any tag; visibility follows the credential.
- [Label truncation at 200 characters with many tags] -> The tags themselves are complete in `source_tags`.

## Migration Plan

Two migrations: `0005` adds the `ImportSource` metadata fields with defaults; `0006` adds `Credential.review_state` and runs the baseline update. Existing imports keep their stored labels and read as empty tags, zero counts and no format. Rollback is reverting the code and the migrations; `vault_import:` tags already created stay as ordinary tags.
