# password-strength-policy Specification

## Purpose
Rates the strength of vault passwords when they are stored, checks them against a policy staff can configure, and tracks a renewal deadline for passwords below the policy, without ever blocking a save.

## Requirements

### Requirement: Score before storing
The system SHALL compute a strength score from 0 (very weak) to 4 (strong) on the server before a password is stored: on create, on edit when a new password is submitted, and on KeePass import. Editing with the password field left blank MUST keep the existing score. Only the integer score is stored, and the password or the score inputs MUST NOT be logged.

#### Scenario: Create scores the password
- **WHEN** a user creates a password credential with a new password
- **THEN** the stored credential has a score between 0 and 4

#### Scenario: Blank password keeps the score
- **WHEN** a user edits a credential and leaves the password field blank
- **THEN** its score is unchanged

#### Scenario: Import scores the password
- **WHEN** a KeePass entry with a password is imported
- **THEN** the resulting credential has a score

### Requirement: Which secrets are scored
The system SHALL score the main secret field of password, secret and API key credentials. SSH keys and certificates MUST NOT be scored. Credentials created before this feature SHALL stay unscored until their password is next changed.

#### Scenario: SSH key not scored
- **WHEN** an SSH key credential is saved
- **THEN** it has no score

#### Scenario: Existing credential unscored
- **WHEN** a credential created before this feature is listed
- **THEN** it is shown as unscored

### Requirement: Score labels
The system SHALL name the scores very weak (0), weak (1), fair (2), good (3) and strong (4) wherever a score is shown.

#### Scenario: Label for score 3
- **WHEN** a credential has score 3
- **THEN** its badge reads "Good"

### Requirement: Staff password policy
Staff SHALL set the password policy at `/settings/vault/password-policy/`: minimum length (default 8), minimum uppercase letters (default 1), minimum numbers (default 1), minimum special characters (default 1) and renewal period in days (default 30, 0 meaning no deadline). Invalid values MUST be rejected, an invalid stored value SHALL fall back to its default, and non-staff MUST NOT change the policy.

#### Scenario: Defaults
- **WHEN** no policy was ever saved
- **THEN** the policy is 8 characters, 1 uppercase, 1 number, 1 special character and 30 days

#### Scenario: Invalid value
- **WHEN** staff submit a negative minimum length
- **THEN** it is rejected and the stored policy is unchanged

#### Scenario: Non-staff
- **WHEN** a non-staff user posts a policy
- **THEN** it is rejected

### Requirement: Warn-only policy and renewal deadline
A password below the policy SHALL still be saved. The credential SHALL be flagged as below the policy and given a renewal date equal to the save time plus the renewal period, or none when the period is 0. Saving a password that meets the policy SHALL clear the flag and the date. Imports MUST follow the same rule and MUST NOT reject any entry.

#### Scenario: Weak password saved with deadline
- **WHEN** a user saves the password "abc" with a 30-day period
- **THEN** the credential is saved, flagged, and its renewal date is 30 days ahead

#### Scenario: Compliant password clears the flag
- **WHEN** the user later saves a password that meets the policy
- **THEN** the flag and the renewal date are cleared

#### Scenario: No deadline when the period is 0
- **WHEN** the renewal period is 0 and a below-policy password is saved
- **THEN** it is flagged and has no renewal date

#### Scenario: Import never rejects
- **WHEN** an imported entry has a password below the policy
- **THEN** it is imported, flagged and given a renewal date

### Requirement: Past renewal shown in red
A credential whose renewal date has passed SHALL be shown in red in the list (table row and mobile card) and on its detail page, with the date. A flagged credential whose date has not passed SHALL show the date as a warning without red.

#### Scenario: Past due
- **WHEN** a credential's renewal date is yesterday
- **THEN** its list row and detail page are shown in red

#### Scenario: Not yet due
- **WHEN** a credential is flagged and its renewal date is in the future
- **THEN** it shows a warning with the date and is not red

### Requirement: Rescore on demand
A logged-in user SHALL be able to rescore the credentials they may edit, by a POST action in the vault. For each password, secret and API key credential the system SHALL decrypt the secret in memory, compute its score, and apply the current policy. Credentials that cannot be decrypted SHALL be skipped and reported, and the action MUST NOT log secrets or create changelog entries.

#### Scenario: Unscored credential gets a score
- **WHEN** a user rescores their credentials and one was created before scoring existed
- **THEN** it now has a score and is flagged only if below the current policy

#### Scenario: Tightened policy
- **WHEN** staff raise the minimum length and a user rescores
- **THEN** their credentials shorter than the new minimum are flagged with a renewal date

#### Scenario: Existing deadline kept
- **WHEN** a flagged credential is rescored and is still below the policy
- **THEN** its renewal date is unchanged

#### Scenario: Not editable credentials skipped
- **WHEN** the user cannot edit one of the visible credentials
- **THEN** it is not rescored

#### Scenario: GET rejected
- **WHEN** a GET is sent to the rescore endpoint
- **THEN** the request is rejected as method not allowed

### Requirement: Rescore flags and deadlines
When rescoring, a credential now meeting the policy SHALL lose its flag and renewal date, a credential newly below it SHALL be flagged and given a renewal date from now, and a credential already flagged SHALL keep its existing renewal date.

#### Scenario: Now compliant
- **WHEN** a flagged credential is rescored and now meets the policy
- **THEN** its flag and renewal date are cleared

#### Scenario: Newly below the policy
- **WHEN** a credential that was compliant is rescored under a stricter policy
- **THEN** it is flagged and its renewal date is the renewal period from now
