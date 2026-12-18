# Spec Delta

## Purpose

Chooses which In Progress ticket owns the time from the order the user keeps in Jira (the Rank), so the working ticket is the one at the top of the board instead of the one that entered most recently.

## ADDED Requirements

### Requirement: Owner chosen by Jira Rank
In exclusive mode, among a user's In Progress tickets at an instant on or after the cut-over, the ticket with the lowest Jira Rank SHALL own the In Progress time and the others SHALL be paused. A ticket with an active In Progress subtask of the same user SHALL still yield to it before ranks are compared, and when the owner leaves In Progress the next lowest rank SHALL resume.

#### Scenario: Top of the board works
- **WHEN** tickets 2476 and 2504 are In Progress and 2476 has the lower Rank
- **THEN** 2476 owns the time and 2504 is paused

#### Scenario: Reordered in Jira
- **WHEN** the user drags 2504 above 2476 in Jira and the event arrives
- **THEN** from that moment 2504 owns the time and 2476 is paused

#### Scenario: Owner leaves
- **WHEN** the owner moves out of In Progress and two others remain
- **THEN** the one with the lower Rank of those two owns the time

#### Scenario: Parent yields first
- **WHEN** a parent has the lowest Rank but its subtask of the same user is In Progress
- **THEN** the parent yields to the subtask

### Requirement: Entering In Progress keeps its Rank
A ticket entering In Progress SHALL keep its current Rank, so it can take any position among the others, and the system MUST NOT move it to the top or bottom on entry.

#### Scenario: Enters in the middle
- **WHEN** a ticket with a Rank between two In Progress tickets enters In Progress
- **THEN** it owns no time while the lower-ranked one is In Progress and the higher-ranked one stays paused

### Requirement: Rank over time
A ticket's Rank at an instant SHALL be the Rank in its latest stored Jira event at or before that instant, carried forward over events that do not contain it, and a Rank change SHALL take effect at the time its event was received. A ticket whose Rank is unknown SHALL count after every ranked ticket, and unknown-rank tickets SHALL be ordered by the earlier rule (latest entry, then higher issue key).

#### Scenario: Event without Rank
- **WHEN** a ticket's latest event has no Rank value
- **THEN** its previous known Rank still applies

#### Scenario: Unknown Rank
- **WHEN** a ticket has never had a Rank stored
- **THEN** it ranks after every ranked ticket

### Requirement: Cut-over date
The rank order SHALL apply only to instants on or after a cut-over date; earlier instants SHALL keep the rule that the most recently entered ticket wins. The cut-over SHALL be a stored setting that staff can change, set to the day the feature is installed, and when no valid cut-over exists the rank order MUST NOT apply.

#### Scenario: Time before the cut-over
- **WHEN** a report covers a day before the cut-over
- **THEN** its owner and totals are the same as before this change

#### Scenario: Range across the cut-over
- **WHEN** a report covers the cut-over day
- **THEN** instants before the cut-over use the old rule and later instants use the Rank

### Requirement: Same owner everywhere
The Today panel on /time/current/, the Time Report totals, the In Progress map (exclusive view) and the tag report SHALL decide the owner with the same rule, and Overlap mode SHALL be unchanged.

#### Scenario: Consistent totals
- **WHEN** the same day is viewed on the time page, the map and the tag report
- **THEN** each reports the same In Progress time for each ticket

#### Scenario: Overlap mode
- **WHEN** a user views Overlap mode
- **THEN** every In Progress ticket keeps its own full time as before

### Requirement: Stored rank follows Jira
The system SHALL keep each ticket's latest known Rank, updated from webhook events that contain it and from the reconcile command, and the reconcile command SHALL record a Rank that differs from the one the events imply, effective from the time it was fetched.

#### Scenario: Webhook with Rank
- **WHEN** an event for a ticket arrives with a Rank value
- **THEN** the ticket's stored Rank is that value

#### Scenario: Silent rebalance
- **WHEN** reconcile fetches a Rank that differs from the stored one
- **THEN** the new Rank is stored and applies from that time

### Requirement: Staff rank settings
Staff SHALL be able to set, in the Jira settings area, the Jira field id that holds the Rank (default `customfield_10019`) and the cut-over date. Invalid values MUST be rejected, an invalid stored value SHALL be ignored (the field id falling back to the default and the rank order not applying without a valid cut-over), and non-staff MUST NOT change them.

#### Scenario: Change the field id
- **WHEN** staff set a different custom field id
- **THEN** the Rank is read from that field in events stored from then on and in rank timelines built afterwards

#### Scenario: Invalid cut-over
- **WHEN** staff submit a date that is not valid
- **THEN** it is rejected and the stored value is unchanged

#### Scenario: Non-staff
- **WHEN** a non-staff user posts the settings
- **THEN** they are rejected

### Requirement: Order hint on the time page
/time/current/ SHALL show a short read-only note, whenever Exclusive mode is on and the rank order is in effect, that the order of In Progress tickets follows the Jira board, and the app MUST NOT offer a way to reorder them.

#### Scenario: Hint shown
- **WHEN** a user opens /time/current/ in Exclusive mode after the cut-over
- **THEN** the note about the Jira board order is shown

#### Scenario: Overlap mode
- **WHEN** the page is in Overlap mode
- **THEN** the note is not shown
