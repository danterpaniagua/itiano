# Tasks

Tests are written with each group but are only executed when the user asks (inside Docker, per `.claude/commands/local-dev.md`); until then each "verify" below is reported as pending.

## 1. Models and migration

- [x] 1.1 Add `ImportSource`, `CredentialOrigin` and `DuplicateGroup` to `vault/models.py` and a nullable `Credential.duplicate_group` FK (`SET_NULL`); verify `makemigrations` yields one new migration that only creates collections and adds the nullable field.
- [x] 1.2 Add the keyed fingerprint helper to `vault/crypto.py` (HMAC-SHA256, key derived from `SECRET_KEY` with a fixed domain label, empty password gives empty fingerprint); verify a unit test covers equal, different and empty inputs and that the output contains no plaintext.
- [x] 1.3 Register the new models read-only in `vault/admin.py`; verify they appear in `/admin/vault/` without add or delete permission.

## 2. Import with origins

- [x] 2.1 Extend `parse_kdbx` and `parse_xml` to return UUID, group path, created, modified and expiry times, non-protected custom fields and the password fingerprint; verify parser tests on a small `.kdbx` and `.xml` fixture.
- [x] 2.2 Add the required source label (default: file name) and file hash to the import form and view, rejecting a blank label; verify tests for default label, blank label and unsupported file type.
- [x] 2.3 Implement match classification (UUID first, then name + username + URL) and the new/identical/differing outcome, including re-import memory against resolved groups; verify tests for each row of the design's outcome table and for re-importing a rejected source.
- [x] 2.4 Rework `import_preview.html` to show match basis and outcome per entry, with a table in `table-responsive` and `d-md-none` cards, and a confirm that skips nothing; verify the preview in a mobile-width browser and with a test that no row is marked skipped.
- [x] 2.5 Rewrite `import_confirm` to create new credentials, attach origins to identical ones and create or extend pending duplicate groups for differing ones, ignoring a file hash already imported by the user; verify tests for all three outcomes and for the same file twice.
- [x] 2.6 Update the import section of `vault/templates/vault/docs.html`; verify the docs tab describes source label, matching and outcomes.

## 3. Duplicate review

- [x] 3.1 Add URLs and POST views for review list, resolve-with-winner, none-right and reopen, restricted to groups whose credentials the user can edit; verify tests for permission failures and GET rejection.
- [x] 3.2 Implement winner resolution (soft-delete losers with changelog entry, re-point origins, set verdicts by fingerprint, state `resolved`) in one transaction; verify a test that no credential row is removed and every loser has a "deleted" version.
- [x] 3.3 Build the review template (side-by-side cards on desktop, stacked on mobile, same/different indicator, state filter, no secrets or fingerprints in HTML) following the approved mockup; verify with a test that the response body contains neither plaintext nor fingerprint, and check at mobile width.
- [x] 3.4 Add the pending-groups link and count to the vault list and the pending and none-right icons to list and detail; verify a test for count and icon rendering.
- [x] 3.5 Document review in `vault/templates/vault/docs.html` and `.claude/feature_vault.md`; verify both describe states, resolution and re-import memory.

## 4. Migration tab and type icons

- [x] 4.1 Add the type icon include and use it in the list, mobile cards and detail header; verify with a test per type and by checking the icon font is loaded.
- [x] 4.2 Add the Migration tab to the detail page, shown only when origins exist, reading through the duplicate group, with check, cross or no mark per verdict and no secrets or fingerprints; verify tests for resolved (one check, rest crosses), none-right (all crosses), pending and no-origin cases.
- [x] 4.3 Make the tab table responsive with `d-md-none` cards; verify at mobile width.
- [x] 4.4 Update docs for the tab and icons in `vault/templates/vault/docs.html` and `.claude/feature_vault.md`; verify both mention them.

## 5. Bulk move and drag and drop

- [x] 5.1 Provide a form-free move helper that re-encrypts secrets and shared notes with the same crypto routing as the edit form (design D7, `vault/moves.py`, edit form untouched); verify a test decrypts the moved secret under the new container key and under the owner key.
- [x] 5.2 Add the bulk move POST endpoint (per-credential permission check, writable destination check, current container rejected, changelog entry, skipped ids reported); verify tests for full move, partial move, read-only destination and current container.
- [x] 5.3 Add list checkboxes, the selection bar and the "Move to..." dialog with the current container disabled, mobile first; verify at mobile width and with a test for the rendered dialog.
- [x] 5.4 Add desktop drag and drop onto the sidebar containers with the count drag image, adding an unselected grabbed card to the selection and rejecting the current container; verify manually in a desktop browser (no automated test).
- [x] 5.5 Document selection, move and drag and drop in `vault/templates/vault/docs.html` and `.claude/feature_vault.md`; verify both describe the touch fallback.

## 6. Delivery

- [x] 6.1 Copy the approved mockup to `docs/mockup/mockup_vault_dedup_migration.html`; verify the file exists and opens locally.
- [x] 6.2 Add the v6.5.0 row to `docs/versions.md` pointing to this change, and bump `VERSION` to 6.5.0; verify the index row and file content.
- [x] 6.3 Run `openspec validate v6-5-0 --strict` and confirm it passes; verify its output.
- [x] 6.4 Integration check against the spec: import two differing `.kdbx` files with different labels, resolve one group with a winner and one as none-right, move credentials in bulk, and confirm origins survive; report as pending until tests are requested.

## 7. Fixes found while testing the list (already delivered)

- [x] 7.1 Quote the credential id in the list's click handlers so copying works with ObjectIds, and add copy buttons for username, credential and URL through one shared include; verify `ListCopyButtonTests` and `ImportedCredentialCopyTests`.
- [x] 7.2 Make only a grip handle draggable (rows stay selectable) and keep the sidebar sticky on desktop; verify `BulkMoveTests` assertions on `draggable` and `vault-sidebar`.
- [x] 7.3 Preselect the viewed container on New and return to it after saving; verify `NewCredentialInFolderTests`.
- [x] 7.4 Document the copy buttons, drag handle and New-in-folder in `vault/templates/vault/docs.html` and `.claude/feature_vault.md`; verify the drag-handle, copy-button and New-in-folder notes are present.

## 8. Password score and policy core

- [x] 8.1 Add `zxcvbn` to `requirements.txt` and rebuild the image; verify `import zxcvbn` works inside the container.
- [x] 8.2 Add `password_score`, `below_policy` and `renew_by` to `Credential` with a new migration; verify `makemigrations --check` is clean and the migration only adds fields.
- [x] 8.3 Add `vault/policy.py` (defaults 8/1/1/1/30, invalid stored values fall back, `check`, `renew_by`, `score` with the 100-character cut); verify unit tests for each rule, the defaults, invalid values and the 0-day period.
- [x] 8.4 Score and flag in `CredentialForm.save` on create and on edit only when a new password is typed, for password, secret and API key types, never for SSH keys and certificates; verify tests for create, blank password on edit, a compliant password clearing the flag, and the skipped types.
- [x] 8.5 Score and flag in the KeePass import path from the in-memory password, never rejecting an entry; verify an import test with a weak and a strong password, and that nothing sensitive is logged.
- [x] 8.6 Document the score, policy and renewal rules in `vault/templates/vault/docs.html` and `.claude/feature_vault.md`; verify both describe warn-only behavior and unscored existing credentials.

## 9. Staff policy settings

- [x] 9.1 Add the staff-only settings view and template at `/settings/vault/password-policy/` (five fields, validation, reset to defaults, mobile-first form) next to the clipboard setting, using `AppSetting`; verify tests for saving, invalid values, non-staff denial and the defaults.
- [x] 9.2 Link the page from the vault settings and mention it in `settings_hub` docs; verify the link renders for staff only.

## 10. Score display, meter and filter

- [x] 10.1 Get your approval of `docs/mockup/mockup_vault_password_score.html` before building any layout (list badge and filter, form meter, detail banner, settings page); approved by the user on 2026-12-16.
- [x] 10.2 Show the score badge, "Unscored", the renewal warning and the red past-due state in list rows and mobile cards and on the detail page; verify tests for badge, unscored, due-soon and past-due rendering with the secret never in the HTML.
- [x] 10.3 Add the live meter and rule checklist to the create and edit form with the zxcvbn browser library and the policy as JSON; verify the form renders the policy values and check the meter manually in a browser.
- [x] 10.4 Add the `?score=` filter (weak, fair, strong, unscored, past) to the view and a select in the list header, combinable with search, tag and container; verify tests for each value and a combination with `q`.
- [x] 10.5 Update the in-app docs and `.claude/feature_vault.md` for the meter, badge and filter; verify both mention them.

## 11. Rescore on demand

- [x] 11.1 Add the POST `/vault/rescore/` endpoint and logic (edit permission per credential, scored types only, in-memory decrypt, apply the current policy, keep existing renewal dates, skip and report undecryptable ones, queryset update with no changelog entry, one Fernet reused per boundary); verify tests for unscored to scored, tightened policy, kept deadline, skipped non-editable credentials, GET rejection and that no secret reaches the response or logs.
- [x] 11.2 Add the "Rescore my credentials" button and result message to the vault list, mobile first, as in the approved mockup (task 10.1); verify the button renders with a confirm, and the result message lists counts and skipped credentials.
- [x] 11.3 Document rescoring in `vault/templates/vault/docs.html` and `.claude/feature_vault.md`; verify both explain when to use it (old credentials, policy changes).

## Workflow follow-up

- Archive the change after the user approves the delivered branch.
