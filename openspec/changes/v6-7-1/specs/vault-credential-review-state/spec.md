# Spec Delta

## Purpose

Tracks whether each vault credential has been confirmed as valid, so credentials that nobody has checked yet can be seen, filtered and cleared, by agreement with an imported file or by hand.

## ADDED Requirements

### Requirement: Review state
The system SHALL give every credential a review state, `pending` or `valid`. A credential created by hand SHALL be valid. A credential created by an import entry that matched nothing SHALL be pending. The credential form MUST NOT let the user set the state directly.

#### Scenario: Created by hand
- **WHEN** a user creates a credential in the form
- **THEN** it is valid

#### Scenario: Created by import
- **WHEN** an import creates a credential from an entry that matched nothing
- **THEN** it is pending

### Requirement: Initial baseline
The system SHALL set every credential that exists when this change is deployed to pending, once. Soft-deleted credentials SHALL be set valid and MUST NOT show as pending.

#### Scenario: Existing credentials pending
- **WHEN** the change is deployed on a vault with 300 credentials, 20 of them soft-deleted
- **THEN** the 280 live credentials are pending and the 20 deleted ones are valid

### Requirement: Validation record
The system SHALL save, every time a credential becomes valid, the user who made it valid and the time, whether it was done by hand, in bulk, by an identical import entry or by choosing a group winner. For an import, the user SHALL be the one who ran it. The detail page SHALL show who validated the credential and when. Credentials that were valid from the start MUST show no validator.

#### Scenario: Marked by hand
- **WHEN** a user marks a pending credential valid
- **THEN** the credential records that user and the current time and the detail page shows "Validated by" them with the date

#### Scenario: Cleared by import
- **WHEN** a user's import clears a pending credential through an identical entry
- **THEN** the credential records that user and the time of the import

#### Scenario: Group winner
- **WHEN** a user keeps one candidate of a group
- **THEN** the winner records that user and the time

#### Scenario: Valid from the start
- **WHEN** a credential was created by hand
- **THEN** it is valid and shows no validator

### Requirement: Cleared by an identical entry
The system SHALL set a pending credential to valid when an import entry matches it with the same password, and SHALL add an origin record to it. The credential's data MUST NOT be edited. A credential that belongs to a pending duplicate group MUST NOT be cleared this way. Each clearing SHALL be recorded in the credential's changelog with the source tags of the import.

#### Scenario: Identical entry clears
- **WHEN** an import entry has the same password as a pending credential that is in no duplicate group
- **THEN** the credential becomes valid, gains an origin record and its changelog names the import

#### Scenario: Differing entry does not clear
- **WHEN** an import entry matches a pending credential but has a different password
- **THEN** a new candidate joins a pending duplicate group and neither credential is valid

#### Scenario: Credential in a pending group
- **WHEN** an identical entry matches a credential that belongs to a pending duplicate group
- **THEN** the credential stays pending and gains an origin record

### Requirement: Cleared by hand
The system SHALL let a user who may edit a pending credential mark it valid from that credential's own page only: the list MUST NOT offer a Mark valid control, neither per row nor in bulk. A user who cannot edit the credential MUST NOT be offered the action or be able to use it, and a credential that is already valid SHALL be left unchanged. Each change SHALL be recorded in the changelog, and the action MUST use POST.

#### Scenario: Mark one valid
- **WHEN** a user marks a pending credential valid on its detail page
- **THEN** it becomes valid and the changelog records who did it

#### Scenario: No control in the list
- **WHEN** the vault list shows pending credentials
- **THEN** no row, card or bulk action offers Mark valid

#### Scenario: Read-only user
- **WHEN** a user who cannot edit a pending credential opens its page, or posts to the mark-valid endpoint
- **THEN** the page offers no Mark valid button and the post is refused

#### Scenario: GET rejected
- **WHEN** a GET is sent to a mark-valid endpoint
- **THEN** the request is rejected as method not allowed

### Requirement: Pending icon and filter
The system SHALL show a distinct pending-review icon on pending credentials in the list, in cards on mobile and in the detail header, different from the duplicate-group icons, and SHALL let the list be filtered to pending credentials, combined with the other filters.

#### Scenario: Icon shown
- **WHEN** a pending credential is listed
- **THEN** the pending-review icon is shown, and a valid credential shows none

#### Scenario: Filter
- **WHEN** the list is filtered to pending review
- **THEN** only the user's visible pending credentials are listed
