# contacts Specification

## Purpose
Staff-only directory of contacts, each with communication channels (email, POST webhook, phone, etc.), optionally linked to a user account.

## Requirements

### Requirement: Staff-only access
The system SHALL restrict all `/contacts/` pages to authenticated staff; non-staff users MUST get a permission-denied response.

#### Scenario: Non-staff
- **WHEN** a non-staff logged-in user opens `/contacts/`
- **THEN** the response is 403

### Requirement: Contact CRUD
The system SHALL let staff list contacts (ordered by last name, first name), view a contact with its channels, create and edit contacts with first name, last name and an optional linked user, and delete a contact after a POST confirmation. Deleting a contact MUST delete its channels.

#### Scenario: Delete confirmation
- **WHEN** staff open the delete URL with GET
- **THEN** a confirmation page is shown and nothing is deleted until POST

### Requirement: User linking
A contact SHALL link to at most one user, and a user to at most one contact. The user choices SHALL list only users without a contact (plus the contact's current user when editing). Deleting the linked user MUST leave the contact with no user.

#### Scenario: Linked user hidden
- **WHEN** staff create a contact
- **THEN** users already linked to another contact are not offered

### Requirement: Channels
The system SHALL let staff add, edit and delete channels of type Email, POST, Phone, Hangouts, Jira or Telegram, each with label, value, URL, headers (key/value pairs, blank keys dropped), body template and primary flag. Channels SHALL be ordered primary first, then by type and label. Channel delete SHALL only act on POST.

#### Scenario: Headers
- **WHEN** a channel form is saved with header rows
- **THEN** non-blank keys are stored as a headers map

### Requirement: Test POST channel
The system SHALL provide a POST-only test endpoint that sends an HTTP POST to a POST-type channel's URL using the channel (or request-overridden) body and headers with a 10-second timeout, defaulting Content-Type to application/json, and returning JSON with the status code and up to 4096 bytes of body.

#### Scenario: Non-POST channel
- **WHEN** a test is requested for an email channel
- **THEN** the response is 400 "Only POST channels can be tested."

#### Scenario: Connection failure
- **WHEN** the request cannot connect
- **THEN** the response is 502 with an error message

#### Scenario: HTTP error status
- **WHEN** the target replies with an HTTP error
- **THEN** its status code and body are returned in JSON
