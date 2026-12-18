# Spec Delta

## Purpose

Lets an import send the credentials it creates to a container, by default one named after the imported file under `imports`, so each file's credentials stay together.

## ADDED Requirements

### Requirement: Destination choice
The system SHALL show a "Destination" field on the import page. It SHALL default to the container path `imports/<name>` derived from the file name, and SHALL also offer every container the user may write to and Personal (no container). A container the user cannot write to MUST be rejected, at upload and again at confirm.

#### Scenario: Default offered
- **WHEN** a user opens the import page
- **THEN** the destination is the default `imports/<name>` path once a file is chosen, with the writable containers and Personal as the other options

#### Scenario: Container without write access
- **WHEN** a request names a container the user cannot write to
- **THEN** the form is shown again with an error and nothing is parsed

#### Scenario: Access lost before confirm
- **WHEN** the user loses write access to the chosen container between preview and confirm
- **THEN** the confirm creates nothing and tells the user the destination is no longer available

### Requirement: Sanitized default name
The system SHALL build the default name from the uploaded file name without its last extension, replacing every run of characters that are not letters, digits, hyphens or underscores with a single hyphen, collapsing repeated hyphens, trimming hyphens at both ends, and cutting the result to the container name limit. Letters with accents MUST be kept. A name that is empty after sanitizing SHALL become `import`.

#### Scenario: Spaces and hyphens
- **WHEN** the file is `Servidores Azure-SF.kdbx`
- **THEN** the default destination is `imports/Servidores-Azure-SF`

#### Scenario: Special characters
- **WHEN** the file is `Claves (2026) #final!.xml`
- **THEN** the default destination is `imports/Claves-2026-final`

#### Scenario: Accents kept
- **WHEN** the file is `Contraseñas Producción.kdbx`
- **THEN** the default destination is `imports/Contraseñas-Producción`

#### Scenario: Nothing left
- **WHEN** the file name sanitizes to an empty string
- **THEN** the default destination is `imports/import`

### Requirement: Default containers are created or reused
The system SHALL, at confirm, create the `imports` container and the named child container when the user has no writable container with that name and parent, as personal containers with no team access, owned by the importing user. When they exist the system SHALL reuse them. Nothing MUST be created by the preview, and a failed import MUST NOT leave a container behind.

#### Scenario: First import creates both
- **WHEN** a user with no `imports` container confirms an import with the default destination
- **THEN** `imports` and `imports/<name>` are created, owned by the user, with no team access

#### Scenario: Second file reuses
- **WHEN** a second import resolves to the same `imports/<name>`
- **THEN** no new container is created and its credentials go to the existing one

#### Scenario: Preview creates nothing
- **WHEN** a file is previewed with the default destination
- **THEN** the preview says the container will be created and no container exists yet

### Requirement: Only created credentials move
The system SHALL move to the destination only the credentials the import creates: new entries and the new candidates that join a duplicate group. Credentials that already existed MUST NOT be moved or edited, and the move SHALL re-encrypt each credential's secrets for the destination's audience. A move that fails SHALL leave that credential in Personal and be reported by name.

#### Scenario: New entries moved
- **WHEN** an import creates 3 new credentials and matches 2 existing ones
- **THEN** the 3 new ones are in the destination and the 2 existing ones are where they were

#### Scenario: Differing candidate moved
- **WHEN** an import creates a candidate for a differing match
- **THEN** the candidate is in the destination and the existing credential stays put

#### Scenario: Personal chosen
- **WHEN** the user picks Personal as the destination
- **THEN** no container is created and nothing is moved

#### Scenario: A move fails
- **WHEN** moving one created credential fails
- **THEN** that credential stays in Personal, the others are moved, and the result names the one that failed

### Requirement: Destination kept on the import record
The system SHALL save the destination path as text on the import record, empty when Personal was chosen.

#### Scenario: Path saved
- **WHEN** an import with the default destination is confirmed
- **THEN** the import record holds `imports/<name>`
