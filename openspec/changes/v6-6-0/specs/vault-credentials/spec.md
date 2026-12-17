# Spec Delta

## ADDED Requirements

### Requirement: Password form sections
The create and edit form for a password credential SHALL group its fields into three sections in this order: name, username and password; the credential's URL; and the 2FA entries. The URL SHALL be optional and labelled as such, and a password credential SHALL save with an empty URL.

#### Scenario: Section order
- **WHEN** a user opens the form for a password credential
- **THEN** it shows the name, username and password section, then the URL section, then the 2FA section

#### Scenario: Empty URL
- **WHEN** a user saves a password credential without a URL
- **THEN** the credential is saved with no URL

## MODIFIED Requirements

### Requirement: Copy secret
The system SHALL return a decrypted secret as JSON from `POST /vault/<pk>/copy/` to users who may access the credential, with `Cache-Control: no-store`. The `field` parameter selects the slot: `key` for all types (password, private key as appropriate to the type), `secret` for API keys only (the passphrase field), and `2fa:<entry id>` for the value of one 2FA entry of a password credential. An unknown slot, an empty field, or a 2FA entry that does not belong to the credential MUST yield 403.

#### Scenario: Copy API secret
- **WHEN** an authorized user posts `field=secret` for an API key credential
- **THEN** the JSON response contains the decrypted secret and is not cacheable

#### Scenario: Invalid slot
- **WHEN** `field=secret` is posted for a password credential
- **THEN** the response is 403

#### Scenario: Copy a 2FA value
- **WHEN** an authorized user posts `field=2fa:<id>` for an entry of a password credential
- **THEN** the JSON response contains that entry's decrypted value and is not cacheable

#### Scenario: Foreign or unknown 2FA entry
- **WHEN** `field=2fa:<id>` names an entry of another credential or one that does not exist
- **THEN** the response is 403
