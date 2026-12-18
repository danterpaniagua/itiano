"""Who owns the In Progress time: the Jira Rank decides (v6.7.0).

Pure functions plus one loader: from the cut-over date on, among the stays still active after the parent-yields-to-child
rule, the ticket with the lowest Jira Rank owns the time. Before the cut-over, and for tickets whose rank is unknown, the
older rule applies (the most recently entered ticket, then the higher issue key). A ticket's rank at an instant is the Rank in
its latest stored event at or before it, carried over events that do not contain it.

Both copies of the Exclusive sweep (the time page in views.py, and `focus_map.owned_slices` used by the map and the tag
report) call `RankOrder.pick` for the owner and `RankOrder.change_instants` for extra break points, so they cannot drift.
Candidates are tuples `(start, end, issue_key, id)` in both sweeps.
"""
import bisect
import datetime as dt

from jira_integration import rank as jira_rank

UTC = dt.timezone.utc


def event_path():
    """The `events_for` projection path that carries the Rank (`issue__fields__<field id>`)."""
    return f'issue__fields__{jira_rank.rank_field()}'


def _old_rule(candidates):
    return max(candidates, key=lambda x: (x[0], x[2]))


class RankOrder:
    """`timelines` is {issue_key: [(at, rank), ...]} oldest first; `cutover` is an aware datetime or None (inactive)."""

    def __init__(self, timelines=None, cutover=None):
        self.timelines = timelines or {}
        self.cutover = cutover
        self._times = {key: [at for at, _ in line] for key, line in self.timelines.items()}

    @property
    def active(self):
        return self.cutover is not None

    def rank_at(self, key, instant):
        line = self.timelines.get(key)
        if not line:
            return ''
        i = bisect.bisect_right(self._times[key], instant) - 1
        return line[i][1] if i >= 0 else ''

    def change_instants(self, keys, lo, hi):
        """Instants strictly inside (lo, hi), on or after the cut-over, where one of `keys` changed rank."""
        if not self.active:
            return set()
        floor = max(lo, self.cutover)
        return {at for key in keys for at, _ in self.timelines.get(key, ()) if floor < at < hi}

    def pick(self, candidates, instant):
        """The owner among `candidates` at `instant`: lowest known rank from the cut-over on, else the old rule."""
        if not self.active or instant < self.cutover:
            return _old_rule(candidates)
        ranked = [(self.rank_at(x[2], instant), x) for x in candidates]
        known = [(rank, x) for rank, x in ranked if rank]
        if not known:
            return _old_rule(candidates)
        lowest = min(rank for rank, _ in known)
        return _old_rule([x for rank, x in known if rank == lowest])


def build_timelines(events, key_of, tickets, field_id=None):
    """{issue_key: [(received_at, rank)]}: every change of rank, oldest first.

    `events` come from `events_for(..., [event_path(), ...])`, `key_of` maps ticket id to issue key. A ticket's stored
    rank (kept current by the webhook and `jira_reconcile`) adds one last point when it is newer than the events and
    differs: that is how a rank Jira changed without sending an event is picked up.
    """
    field_id = field_id or jira_rank.rank_field()
    timelines = {}
    for event in sorted(events, key=lambda e: e.received_at):
        key = key_of.get(event.ticket_id)
        value = jira_rank.rank_from_fields(event.payload.get('issue', {}).get('fields', {}), field_id)
        if not key or not value:
            continue
        line = timelines.setdefault(key, [])
        if not line or line[-1][1] != value:
            line.append((event.received_at, value))
    for ticket in tickets:
        if ticket.rank and ticket.rank_updated_at:
            line = timelines.setdefault(ticket.issue_key, [])
            if (not line or (line[-1][1] != ticket.rank and ticket.rank_updated_at > line[-1][0])):
                line.append((ticket.rank_updated_at, ticket.rank))
    return timelines


def cutover_datetime(tz):
    """Midnight of the cut-over date in the viewer's timezone, in UTC; None when no valid cut-over is stored."""
    day = jira_rank.cutover_date()
    if day is None:
        return None
    return dt.datetime.combine(day, dt.time(), tzinfo=tz).astimezone(UTC)


def load(events, key_of, tickets, tz):
    """A RankOrder for these events and tickets, inactive when there is no valid cut-over."""
    cutover = cutover_datetime(tz)
    if cutover is None:
        return RankOrder()
    return RankOrder(build_timelines(events, key_of, tickets), cutover)
