# Spec Delta

## Purpose

Lets a password credential record any number of two-factor methods, each with a name, a description and a value that is protected as a secret, so people know how an account is secured without the values being exposed.

## ADDED Requirements

### Requirement: 2FA entries
A password credential SHALL accept zero or more 2FA entries, at most 10, each with a name (required, at most 60 characters), a description (optional, at most 200) and a value (required, at most 200, free text, never verified). Other credential types MUST NOT show or store them.

#### Scenario: Two entries
- **WHEN** a user saves a password credential with an "SMS" entry and an "Authenticator" entry
- **THEN** both entries are saved on the credential

#### Scenario: Missing name
- **WHEN** a user submits an entry that has a value but no name
- **THEN** the form is rejected with an error and nothing is saved

#### Scenario: Too many
- **WHEN** a user submits more than 10 entries
- **THEN** the form is rejected with an error

#### Scenario: Other types
- **WHEN** a user edits an SSH key credential
- **THEN** the form shows no 2FA entries

### Requirement: Values stored as secrets
The system SHALL store each 2FA value encrypted with the credential's encryption boundary (its container key, otherwise its legacy team key, otherwise its owner's key), and MUST NOT render a value in any page, in any response other than the copy response, or in any log. Names and descriptions are plain text.

#### Scenario: Stored encrypted
- **WHEN** a credential is saved with a 2FA value
- **THEN** the stored value is ciphertext that does not contain the value

#### Scenario: Never rendered
- **WHEN** a user opens the detail page, the edit form or the list of a credential with 2FA entries
- **THEN** the HTML contains no value and no ciphertext

### Requirement: Copy a value
The detail page SHALL show each entry's name and description with a copy button for its value, and the copy SHALL go through the same authorised, uncached endpoint as other secrets and follow the clipboard-clear timeout.

#### Scenario: Copy one value
- **WHEN** an authorised user presses the copy button of the "SMS" entry
- **THEN** the decrypted value of that entry, and only that entry, is placed on the clipboard

#### Scenario: Entry of another credential
- **WHEN** a copy is requested for an entry that belongs to a different credential
- **THEN** the request is refused with 403

### Requirement: Editing entries
Editing a credential SHALL show its existing entries with their name and description, and a blank value field SHALL keep the stored value. A typed value SHALL replace it, a remove choice on an entry SHALL delete that entry, and an add control SHALL allow new entries up to the limit.

#### Scenario: Blank value keeps
- **WHEN** a user changes only the description of an entry and leaves its value blank
- **THEN** the stored value is unchanged

#### Scenario: Replace a value
- **WHEN** a user types a new value for an entry and saves
- **THEN** the entry's copy button returns the new value

#### Scenario: Remove an entry
- **WHEN** a user ticks remove on an entry and saves
- **THEN** that entry is gone and the other entries are unchanged

### Requirement: Values follow the encryption boundary
Every 2FA value SHALL be re-encrypted wherever the credential's other secrets are: when an edit changes its container, visibility or team, when it is moved with the bulk move, and when a team or container key is rotated. It MUST remain readable afterwards.

#### Scenario: Edit to another container
- **WHEN** an owner moves a credential with two entries to a container and leaves the values blank
- **THEN** a member of that container can copy both original values

#### Scenario: Bulk move
- **WHEN** a credential with 2FA entries is bulk-moved to another container
- **THEN** every value can still be copied

#### Scenario: Key rotation
- **WHEN** a container key is rotated because a member left
- **THEN** the remaining members can still copy every value

### Requirement: Indicator in the list
The list and mobile cards SHALL show a "2FA" indicator with the number of entries for credentials that have any, and MUST NOT show names, descriptions or values there. List search MUST NOT match 2FA names or descriptions.

#### Scenario: Indicator
- **WHEN** a credential has two entries
- **THEN** its row and card show "2FA 2"

#### Scenario: Search ignores 2FA text
- **WHEN** a user searches for the name of a 2FA entry
- **THEN** credentials are not matched on it

### Requirement: Change history without values
The change history SHALL record "2FA changed" whenever an entry is added, removed, renamed, re-described or has its value replaced, and MUST NOT include any name, description or value in that text.

#### Scenario: Value replaced
- **WHEN** a user replaces the value of an entry
- **THEN** a new version lists "2FA changed" and no value

### Requirement: Imports do not set 2FA entries
KeePass import MUST NOT create 2FA entries.

#### Scenario: Imported credential
- **WHEN** a KeePass entry is imported
- **THEN** the credential has no 2FA entries
