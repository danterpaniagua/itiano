# Design

## Context

Four places read `date_from` / `date_to` on their own: `DailyReportView` (Current), `resolve_range` (shared by the Time
Report and the map), the ticket timeline, and the auto report anchor parser. They disagree on formats (ISO only vs
`dd/mmm/yyyy` + ISO) and on bad input (repair vs warning + week). See proposal.md for the motivation.

## Goals / Non-Goals

**Goals:**
- One module owns parsing, the repair rules and the ISO text; every page calls it.
- One template partial owns the From / To pickers and the Apply button.

**Non-Goals:**
- Changing the Today / Week / Month windows, page defaults, or the prompt text format.

## Decisions

- **`timetracking/date_range.py`** with `parse_date`, `resolve_dates(from, to, today) -> (from, to, from_ok)` and
  `format_date` (the old `dd/mmm/yyyy` text, kept for prompts and settings). `map_views.parse_map_date` and
  `format_map_date` stay as aliases so settings, auto reports and existing imports keep working.
  Alternative considered: keep each view's own parsing and only change the template; rejected because the pages would
  drift again.
- **Repair, not report.** `/time/current/` is the reference: bad From -> today (range "today"), bad or reversed To -> From.
  The report and map lose their warning. `resolve_range` now returns five values (no error).
- **Template partial `_date_range_inputs.html`** (inputs and Apply only); each page keeps its own form and wrapper
  (the Current page keeps its phone "Filters" fold). Context names are `custom_date_from` / `custom_date_to`
  everywhere, holding ISO strings that are empty unless the range is custom.
- **No ASCII preview.** The control is the one `/time/current/` already shows, in the same place and size, so the pages
  only become consistent; no new layout.

## Risks / Trade-offs

- Existing bookmarks with `dd/mmm/yyyy` keep working (still parsed); links the app generates switch to ISO.
- Ambiguity: `03-04-26` is read as day-month-year (Argentina), never month-day. Documented in the spec.
- Dropping the warning hides typos: a typo in From silently shows today. Accepted because it matches Current.
