# Design

## Context

The Exclusive owner is decided in two copies of the same sweep: `DailyReportView._exclusive_ip_slices` in `timetracking/views.py` (time page and Time Report) and `focus_map.owned_slices` (the In Progress map and the tag report). Both walk In Progress stays over time, drop a parent that has an active subtask of the same user, then pick `max(candidates, key=(entered_at, issue_key))`. Every Jira webhook event is stored whole in `JiraEvent.payload`, and a check of the stored data found the Rank in `issue.fields.customfield_10019` (a LexoRank string such as `0|i0002v:`) in most events, with a re-rank arriving as a `jira:issue_updated` event that carries the new value. Reports read events through the bulk helper `jira_integration.event_data.events_for`, which projects only the payload paths it needs (MongoDB: few queries). See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- One owner-selection rule, written once and called by both sweeps.
- No new Jira API call on the live path, and no per-ticket queries.
- Existing numbers unchanged before the cut-over and whenever no rank is known.

**Non-Goals:**
- Any UI to reorder, writing ranks to Jira, cross-project ranking, rewriting past time.

## Decisions

**D1. A pure module for rank timelines and owner choice.**
`timetracking/rank_order.py` has no DB access. `rank_timelines(events, rank_path, ticket_ranks)` turns events (oldest first) into `{issue_key: [(at, rank), ...]}`, keeping only changes and carrying the previous value over events without one; `rank_at(timeline, instant)` is a bisect; `change_instants(timelines, keys, lo, hi)` lists the instants a rank changed; `pick_owner(candidates, instant, ranks, cutover)` returns the owner. Both sweeps call `pick_owner` instead of their inline `max(...)`.
Alternative: edit the two sweeps in place. Rejected: the same rule would live in two places again.

**D2. Owner rule.**
Candidates are the stays left after the existing parent-yields filter. At an instant before the cut-over (or with no cut-over) the choice is exactly today's `max((start, key))`. From the cut-over on, the lowest rank string wins; a candidate without a known rank sorts after every ranked one, and unknowns are ordered by today's `max((start, key))`. Ranks are compared as plain strings (the bucket prefix compares first). Because unknown ranks reduce to today's rule, data with no rank at all gives identical results.

**D3. Rank changes become sweep points.**
A re-rank mid-slice can change the owner, so each sweep adds the rank-change instants (at or after the cut-over, inside the sweep window, for tickets with an active stay) to its list of break points, and decides the owner per slice at the slice start.

**D4. Where the rank comes from.**
The report, map and tag-report loaders add the rank path to the `events_for` projection (`issue__fields__<rank field>`), so no new query is made. `JiraTicket` gets `rank` (char, blank) and `rank_updated_at` (nullable datetime): the webhook sets them when an event carries a rank that differs from the stored one, and `jira_reconcile` sets them from the live issue when the fetched rank differs from what the ticket's events imply. A timeline gets one final point `(rank_updated_at, rank)` when it differs from the last event-derived value, which is how a silent rebalance is picked up.

**D5. Settings and cut-over.**
Two `AppSetting` keys: `jira_rank_field` (default `customfield_10019`, must match `customfield_<digits>`) and `jira_rank_cutover` (an ISO date). The cut-over is interpreted as midnight of that date in the viewer's schedule timezone. A data migration in `jira_integration` writes `jira_rank_cutover` with the day it is applied when none exists, so the rule starts on the deploy day; staff can edit both in the Jira settings page (`settings_hub/views/jira.py`). An invalid or missing cut-over means the rank order does not apply.

**D6. Page hint.**
`DailyReportView` passes a boolean (Exclusive mode and a valid cut-over in the past or today) and the Today panel shows one line of muted text. No control is added.

## Risks / Trade-offs

- [The two sweeps drift apart] -> both call `pick_owner` and `change_instants`, and one test builds the same fixture through the time page, the map and the tag report and compares the numbers.
- [Jira rebalances ranks without events] -> the reconcile step stores the fetched rank, effective from when it ran; between rebalance and reconcile, order may lag. Schedule `jira_reconcile` (already documented).
- [A ticket's earlier ranks are unknown] -> counted last; the old tie-break applies among such tickets, so nothing becomes worse than today.
- [LexoRank buckets rotate during a rebalance] -> comparing the full string can briefly misorder tickets across buckets; accepted and rare.
- [Cut-over set by migration on deploy day] -> the first full day under the new rule is the deploy day; staff can move the date.
- [Rank field id differs in another Jira site] -> configurable, with a clear validation message.
- [Events lacking the rank field] -> carried forward from the previous known value.

## Migration Plan

One migration adds the two `JiraTicket` fields (blank/null, no rewrite of events); a second data migration sets the cut-over setting if absent. Rollback is dropping the fields and the setting; reports then use the old rule everywhere. Existing events are not modified.
