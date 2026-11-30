# vault-sharing Specification

## Purpose
Sharing of vault credentials through hierarchical containers granted to teams at read or read-write level, plus legacy team sharing, with encryption keys kept in sync with membership.

## Requirements

### Requirement: Container grants
A container SHALL be shareable with several teams, each with its own `read` or `read_write` access level, with at most one grant per team per container. Read versus read-write SHALL be enforced by the application; every member of every granted team SHALL receive the container key.

#### Scenario: Different levels
- **WHEN** one team has `read_write` and another `read` on a container
- **THEN** both teams' members can copy its secrets but only the first team's members can edit

### Requirement: Quick container creation
The system SHALL let any logged-in user create a container at `/vault/containers/new/` with a name and optional parent, set `created_by` to that user, and redirect to `/vault/?container=<id>`. The parent choices SHALL be limited to containers the user created or has `read_write` access to. No access grants are created there.

#### Scenario: Create container
- **WHEN** a user submits a name
- **THEN** the container is created with them as creator and they land on its filtered list

### Requirement: Container creator membership
A container's creator SHALL count as a valid key holder for that container.

#### Scenario: Creator access
- **WHEN** a container has no grants
- **THEN** its creator is still among the users who can decrypt it

### Requirement: Container deletion protection
A container that holds any credential MUST NOT be deletable at the data layer (credential container reference is protected).

#### Scenario: Non-empty container
- **WHEN** deletion of a container with credentials is attempted
- **THEN** it is refused

### Requirement: Key wrap reconciliation
The system SHALL keep container key wraps equal to the current valid membership after a team member is added or removed, or a container grant is created or deleted. Users no longer valid SHALL lose access and the container's credentials SHALL be re-encrypted under a fresh key; a user still valid through another team SHALL keep access. Wraps SHALL be provisioned lazily on first encrypt or decrypt.

#### Scenario: Member removed from only team
- **WHEN** a user is removed from the only team granted on a container
- **THEN** the key is rotated and the user can no longer decrypt its secrets

#### Scenario: Member of two teams
- **WHEN** a user is removed from one of two granted teams they belong to
- **THEN** they can still decrypt

### Requirement: Rotation covers deleted credentials
Key rotation SHALL re-encrypt all credentials of the container including soft-deleted ones.

#### Scenario: Restore after rotation
- **WHEN** a credential is soft-deleted, the key is rotated, and it is restored
- **THEN** its secret still decrypts to the original value

### Requirement: Grant notification
The system SHALL notify the granted team when a container access grant is created, linking to `/vault/?container=<id>`. When a credential is created or edited into team visibility with a team, the team SHALL be notified.

#### Scenario: New grant
- **WHEN** a grant is created
- **THEN** a `vault_share` notification is created for the team

### Requirement: Legacy team sharing
Credentials with visibility `team` and a team SHALL remain readable to team members (not editable by them unless otherwise permitted), encrypted under a team key wrapped per member.

#### Scenario: Legacy member opens
- **WHEN** a legacy team member opens the detail page
- **THEN** it is shown without an edit action

### Requirement: Sidebar tree
`/vault/` SHALL show a sidebar of containers the user created or has a grant on, with per-user visible-credential counts. Containers with no grants SHALL appear under Personal; granted containers SHALL appear under Shared grouped by team, once under each team. A container whose parent is not in the same group SHALL be a root of that group.

#### Scenario: Multi-team container
- **WHEN** a container is granted to two teams the user is in
- **THEN** it appears under both team groups

#### Scenario: Created but shared
- **WHEN** a user's own container has any grant
- **THEN** it appears under Shared, not Personal

### Requirement: Staff vault administration
Team, container and grant management SHALL be available only to staff at `/settings/vault/`; non-staff MUST NOT access it. Container deletion there SHALL show a message rather than fail when the container holds credentials.

#### Scenario: Non-staff access
- **WHEN** a non-staff user requests `/settings/vault/`
- **THEN** access is denied

### Requirement: Staff vault clipboard timeout setting
Staff SHALL set a single app-wide value for clearing copied secrets at `/settings/vault/clipboard-ttl/` (integer 0 to 3600 seconds, default 30, 0 meaning never clear); invalid values MUST be rejected and an invalid stored value SHALL fall back to 30. The value SHALL be passed to the vault list and detail pages, which clear a copied secret from the clipboard after that time only if it still holds the secret.

#### Scenario: Invalid value
- **WHEN** staff submit 5000
- **THEN** it is rejected and the stored value is unchanged

#### Scenario: Non-staff
- **WHEN** a non-staff user posts a value
- **THEN** it is rejected
