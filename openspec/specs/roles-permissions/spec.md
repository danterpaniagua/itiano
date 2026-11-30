# roles-permissions Specification

## Purpose
Describes user roles (stored on a per-user profile) and the view-layer permission rules for tickets.

## Requirements

### Requirement: Single role per user
Each user SHALL have exactly one role from `requester`, `agent`, `manager`, `admin`, stored in the user profile. A profile SHALL be created automatically when a user is created: `admin` for superusers, otherwise `requester`. A user without a profile or role has no permissions.

#### Scenario: New user default
- **WHEN** a non-superuser account is created
- **THEN** its profile role is `requester`

#### Scenario: New superuser
- **WHEN** a superuser account is created
- **THEN** its profile role is `admin`

### Requirement: Authentication required
All ticket views SHALL require login.

#### Scenario: Anonymous access
- **WHEN** an unauthenticated visitor requests a ticket URL
- **THEN** they are redirected to login

### Requirement: Ticket viewing
Agents, managers and admins SHALL be able to open any ticket detail page. Requesters SHALL only open tickets they requested; otherwise access is denied (403).

#### Scenario: Requester opens another's ticket
- **WHEN** a requester requests a ticket belonging to another user
- **THEN** a 403 is returned

### Requirement: Commenting permission
Managers and admins SHALL be able to comment on any ticket; agents only on tickets assigned to them; requesters only on their own tickets.

#### Scenario: Agent comments on unassigned ticket
- **WHEN** an agent comments on a ticket not assigned to them
- **THEN** access is denied

### Requirement: Editing permission
Staff users, managers and admins SHALL be able to edit any ticket (including tags); agents only tickets assigned to them; non-staff requesters SHALL NOT edit tickets.

#### Scenario: Requester edits own ticket
- **WHEN** a requester requests the edit page of their own ticket
- **THEN** access is denied

### Requirement: Transition permissions by role
Transition availability SHALL follow the matrix in the tickets capability, evaluated from the user's role and ticket ownership/assignment.

#### Scenario: Manager cancels
- **WHEN** a manager cancels an `in_progress` ticket
- **THEN** it becomes `cancelled`
