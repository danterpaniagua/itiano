# Tasks

## 1. Destination helper

- [x] 1.1 Add `vault/destinations.py` with `sanitize_name` and `default_path` (extension dropped, runs of other characters to one hyphen, hyphens collapsed and trimmed, accents kept, cut to 200, empty becomes `import`) and tests for the four spec examples plus a very long name
- [x] 1.2 Add `ensure_container_path` (find among the user's writable containers by name and parent, oldest first, else create a personal container with no grants) and tests for creating both levels, reusing them, ignoring another user's unwritable `imports`, and rolling back with the surrounding transaction

## 2. Created credentials and the import record

- [x] 2.1 Make `apply_import` / `apply_entry` report the credentials they create (new entries and differing candidates, never matched existing ones); tests for each case
- [x] 2.2 Add `ImportSource.destination` (text, default empty) with its migration, and verify the migration applies on the test database and existing rows read as empty

## 3. Import flow

- [ ] 3.1 Show a preview of the Destination field on the import page and the destination line on the preview step (HTML mockup with fake data plus ASCII for structure) and get approval before touching templates
- [ ] 3.2 Add the Destination field (default, writable containers, Personal) to `import_form.html`, mobile-first, and validate it in `import_credentials` against the user's writable containers; tests for a foreign container rejected and the default shown
- [ ] 3.3 Keep the choice in the encrypted stash, show the resolved path and "will be created" on `import_preview.html`, and verify nothing is created at preview
- [ ] 3.4 In `import_confirm`, re-validate the destination, call `ensure_container_path` inside the transaction, move the created credentials with `move_credential` one by one, save `destination` on the import record and report failures by name; tests for moved new entries, existing ones untouched, Personal chosen, a failing move reported, and access lost before confirm

## 4. Docs

- [ ] 4.1 Update `vault/templates/vault/docs.html`, `.claude/feature_vault.md` and `docs/versions.md` for the destination and the sanitized default, and verify the docs page renders the new text
