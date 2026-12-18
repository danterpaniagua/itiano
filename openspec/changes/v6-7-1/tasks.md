# Tasks

## 1. Source tag helper and form rule

- [x] 1.1 Add `vault/tags.py` with `source_tag_name` and `source_tag_choices` (prefix, trim, empty and length checks) and unit tests for prefix added once, empty name, and 100-character limit
- [x] 1.2 Reject `vault_import:` tags in `CredentialForm` and keep a credential's existing source tags on edit; tests for typed prefix rejected and source tags kept after an edit

## 2. Import metadata

- [x] 2.1 Add `source_tags`, `file_format`, `file_size`, `entry_count`, `new_count`, `identical_count` and `review_count` to `ImportSource` with defaults and migration 0005, and verify the migration applies on the test database and existing rows read as empty and zero

## 3. Review state (backend)

- [x] 3.1 Add `Credential.review_state` (`pending` or `valid`, default `valid`), `validated_by` and `validated_at` (both empty by default) with migration 0006: the fields, then a data step that sets live credentials to pending and soft-deleted ones to valid with bulk updates; check the `vault_credential` row count before running in production; tests for the baseline on live and deleted rows and for a hand-created credential being valid with no validator; add one helper that sets state, validator, timestamp and the changelog entry together, with a test for it
- [x] 3.2 In `vault/origins.py`, create import-made credentials as pending, and on an identical entry clear a pending credential that is in no duplicate group (origin added, data unchanged, validator and timestamp saved, changelog entry naming the source tags); tests for identical clears, differing does not clear, a member of a pending group stays pending, a resolved group is left alone, and the credential's data and tags unchanged
- [x] 3.3 In `vault/review.py`, make the winner valid (validator and timestamp saved) and leave every candidate pending on none-is-right, reopening unchanged; tests for both
- [x] 3.4 Add the mark-valid action (one credential, and a selection) with per-credential edit permission, a skipped report, already-valid ignored, validator and timestamp saved and a changelog entry each, and POST only; tests for permission skip, GET rejected and the changelog

## 4. Import page, preview and list

- [x] 4.1 Show a preview of the import page without any switch, the preview step with the three outcomes, and the pending icon, filter and Mark valid on the list and detail page (HTML mockup with fake data, plus ASCII for structure), and get approval before touching templates
- [x] 4.2 Replace the label field with the Source Tag multiselect in `import_form.html`, mobile-first (`col-12 col-md-6`); verify a file without a source tag re-renders with the error
- [x] 4.3 Update `import_credentials` and `import_confirm`: validate tags with the helper, keep tags, format, size and entry count in the stash, save the tag names, format, size, entry count and the new, identical and review counts on `ImportSource`, fill `label` from the tags, attach the source tags to created credentials, reject an already imported file hash at upload before parsing with a message naming the earlier import (keep the guard at confirm), and note a reused file name with a different hash; update the existing import tests that post `label`, and add tests for tags and counts saved even when no credential is created, an already imported upload rejected before parsing, a stale confirm adding nothing, and a reused name with a new hash accepted
- [x] 4.4 Update `import_preview.html` with the source tags, the file data and the new, identical (confirms existing) and review counts, with the card layout kept for mobile; verify the counts for a file with 3 identical matches
- [x] 4.5 Add the pending icon, the `?review=pending` filter, the "Validated by X on date" line and the Mark valid button on the detail page, and the Mark valid button on the list row (icon-only) and the bulk action on the existing multi-select, mobile-first; verify with tests for the filter combining with others and the icon on pending only

## 5. Docs

- [x] 5.1 Update `vault/templates/vault/docs.html`, `.claude/feature_vault.md` and `docs/versions.md` for source tags, the reserved prefix, the pending review state and import metadata, and verify the docs page renders the new text
