# Tasks

## 1. Source tag helper and form rule

- [ ] 1.1 Add `vault/tags.py` with `source_tag_name` and `source_tag_choices` (prefix, trim, empty and length checks) and unit tests for prefix added once, empty name, and 100-character limit
- [ ] 1.2 Reject `vault_import:` tags in `CredentialForm` and keep a credential's existing source tags on edit; tests for typed prefix rejected and source tags kept after an edit

## 2. Review all matches

- [ ] 2.1 Add `review_all` to `classify` and `apply_entry` in `vault/origins.py` (identical hit becomes a candidate in a pending group; remembered verdicts in resolved groups still apply); tests for identical with switch on, identical with switch off, no match, resolved group memory, and pending group gaining a candidate
- [ ] 2.2 Check that choosing a winner between two candidates with the same password selects both origins and soft-deletes the loser with its changelog entry; add the test

## 3. Import page and confirm

- [ ] 3.1 Show an ASCII preview of the import page and the preview step (Source Tag multiselect, Review all matches switch, review count) and get approval before touching templates
- [ ] 3.2 Replace the label field with the Source Tag multiselect and add the Review all matches switch (default on) in `import_form.html`, mobile-first (`col-12 col-md-6`); verify a file without a source tag re-renders with the error
- [ ] 3.3 Update `import_credentials` and `import_confirm`: validate tags with the helper, keep switch and tags in the stash, fill `ImportSource.label` from the tags, attach the source tags to every created credential; tests for two tags on a created credential, existing credential tags unchanged, and the same-file-twice rule
- [ ] 3.4 Update `import_preview.html` with the source tags, the review count and a "review" badge for forced matches, with the card layout kept for mobile; verify counts for a file with 3 matches

## 4. Docs

- [ ] 4.1 Update `vault/templates/vault/docs.html`, `.claude/feature_vault.md` and `docs/versions.md` for source tags, the reserved prefix and review-all mode, and verify the docs page renders the new text
