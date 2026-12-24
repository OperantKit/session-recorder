"""Split a log that has been read into the sections an analysis counts over.

A log may hold more than the session proper: a habituation period before
it, a post-session period after it. Responses in those periods are
ordinary ``response`` lines, so counting every response in the file mixes
them with the responses made under the schedule.

- :func:`schedule_sections` returns the stretches in which a schedule was
  in effect, as the OKL v1 codebook defines them ("Phases without a
  schedule"): from a change to ``RUNNING`` to the next change to
  ``FINISHED`` or ``IDLE``. Reinforcer delivery (``REINFORCING``) and a
  pause (``PAUSED``) lie inside the stretch.
- :func:`phase_sections` returns the stretches enclosed by
  ``phase_enter`` and ``phase_exit``.

Both split by the order of the lines, not by their times: where one phase
ends and the next begins, several lines carry the same time.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

from .events import SessionEvent, SessionState
from .format import EVENT_TYPE_STATE_CHANGE, ParsedRecord
from .reader import SessionLog, _has_session_event

_STARTS = SessionState.RUNNING.name
_STOPS = (SessionState.FINISHED.name, SessionState.IDLE.name)


@dataclass(frozen=True)
class ScheduleSection:
    """A stretch of a log in which a schedule was in effect.

    Attributes
    ----------
    start_time : float or None
        Time of the change to ``RUNNING``. ``None`` if the log records no
        ``state_change``, so that it does not say when the schedule started.
    end_time : float or None
        Time of the change to ``FINISHED`` or ``IDLE``. ``None`` if the
        log has no such line (yet).
    events : list[SessionEvent]
        The events of the stretch in file order, including the state
        changes that start and end it.
    raw_records : list[ParsedRecord]
        The same stretch of :attr:`SessionLog.raw_records`, which also
        holds stimulus presentations and extension types.
    """

    start_time: float | None
    end_time: float | None
    events: list[SessionEvent]
    raw_records: list[ParsedRecord]


@dataclass(frozen=True)
class PhaseSection:
    """A phase of a log and what was recorded in it.

    Attributes
    ----------
    label : str
    start_time : float
        Time of the ``phase_enter`` line.
    end_time : float or None
        Time of the ``phase_exit`` line. ``None`` if the phase was not
        closed; it then runs to the end of the log.
    ended_by : str or None
        As in :attr:`PhaseMarker.ended_by`.
    context : dict[str, str]
        As in :attr:`PhaseMarker.context`.
    has_schedule : bool or None
        Whether a schedule was in effect during any part of the phase.
        ``None`` if the log records no ``state_change``, so that it does
        not say.
    events : list[SessionEvent]
        The events of the phase in file order.
    raw_records : list[ParsedRecord]
        The same stretch of :attr:`SessionLog.raw_records`.
    """

    label: str
    start_time: float
    end_time: float | None
    ended_by: str | None
    context: dict[str, str]
    has_schedule: bool | None
    events: list[SessionEvent]
    raw_records: list[ParsedRecord]


def schedule_sections(log: SessionLog) -> list[ScheduleSection]:
    """Return the stretches of ``log`` in which a schedule was in effect, in file order.

    - Each run from ``RUNNING`` to ``FINISHED`` or ``IDLE`` is one section.
      A log may hold several (for example one per phase). Compute
      inter-response times and post-reinforcement pauses within a section,
      not across two.
    - A session that has not finished (a log being written, or one cut
      short) gives a last section with ``end_time=None``.
    - A log without any ``state_change`` line does not say when a schedule
      was in effect. The whole log is returned as one section with
      ``start_time=None`` and ``end_time=None``. This includes a log being
      written whose session has not started yet.
    - A log with ``state_change`` lines but no change to ``RUNNING`` gives
      an empty list.

    ``log`` must come from :func:`read_log`; :class:`ValueError` otherwise.
    """
    event_index = _event_index(log)
    ranges = _schedule_ranges(log)
    if ranges is None:
        return [ScheduleSection(None, None, list(log.events), list(log.raw_records))]
    sections: list[ScheduleSection] = []
    for first, stop in ranges:
        events, records = _cut(log, event_index, first, stop)
        end_time = None if stop is None else records[-1].timestamp
        sections.append(ScheduleSection(records[0].timestamp, end_time, events, records))
    return sections


def phase_sections(log: SessionLog) -> list[PhaseSection]:
    """Return the phases of ``log`` in the order they were entered.

    - A ``phase_exit`` closes the most recent open ``phase_enter`` of the
      same label. Phases may therefore overlap, and an event then belongs
      to each phase that encloses it.
    - A phase that is not closed runs to the end of the log, with
      ``end_time=None``, even if another phase is entered after it.
    - A ``phase_exit`` that closes nothing gives no section.
    - Events outside every phase are in no section. A log without phase
      lines gives an empty list.

    ``log`` must come from :func:`read_log`; :class:`ValueError` otherwise.
    """
    event_index = _event_index(log)
    ranges = _schedule_ranges(log)

    exit_of: dict[int, int] = {}  # index of the enter marker -> index of its exit marker
    open_enters: list[int] = []
    for i, marker in enumerate(log.phase_markers):
        if marker.position is None:
            raise ValueError("phase marker without a position: the log was not made by read_log")
        if marker.kind == "enter":
            open_enters.append(i)
            continue
        for enter in reversed(open_enters):
            if log.phase_markers[enter].label == marker.label:
                exit_of[enter] = i
                open_enters.remove(enter)
                break

    sections: list[PhaseSection] = []
    for i, enter_marker in enumerate(log.phase_markers):
        if enter_marker.kind != "enter":
            continue
        first = enter_marker.position
        assert first is not None  # checked above
        exit_marker = log.phase_markers[exit_of[i]] if i in exit_of else None
        stop = None if exit_marker is None else exit_marker.position
        events, records = _cut(log, event_index, first, stop)
        sections.append(
            PhaseSection(
                label=enter_marker.label,
                start_time=enter_marker.timestamp,
                end_time=None if exit_marker is None else exit_marker.timestamp,
                ended_by=None if exit_marker is None else exit_marker.ended_by,
                context=dict(enter_marker.context),
                has_schedule=(
                    None if ranges is None else any(_overlap((first, stop), r) for r in ranges)
                ),
                events=events,
                raw_records=records,
            )
        )
    return sections


# A range of ``raw_records``: the first index and the one after the last,
# or ``None`` for a range that is still open at the end of the log.
_Range = tuple[int, int | None]


def _schedule_ranges(log: SessionLog) -> list[_Range] | None:
    """Ranges in which a schedule is in effect; ``None`` without ``state_change``."""
    ranges: list[_Range] = []
    start: int | None = None
    recorded = False
    for i, record in enumerate(log.raw_records):
        if record.type != EVENT_TYPE_STATE_CHANGE:
            continue
        recorded = True
        to = record.args["to"]
        if start is None and to == _STARTS:
            start = i
        elif start is not None and to in _STOPS:
            ranges.append((start, i + 1))
            start = None
    if start is not None:
        ranges.append((start, None))
    return ranges if recorded else None


def _overlap(a: _Range, b: _Range) -> bool:
    return (a[1] is None or b[0] < a[1]) and (b[1] is None or a[0] < b[1])


def _event_index(log: SessionLog) -> list[int]:
    """Index in ``raw_records`` of each of ``log.events``."""
    index = [i for i, record in enumerate(log.raw_records) if _has_session_event(record.type)]
    if len(index) != len(log.events):
        raise ValueError("events and raw_records do not match: the log was not made by read_log")
    return index


def _cut(
    log: SessionLog, event_index: list[int], first: int, stop: int | None
) -> tuple[list[SessionEvent], list[ParsedRecord]]:
    last = len(log.raw_records) if stop is None else stop
    events = log.events[bisect_left(event_index, first) : bisect_left(event_index, last)]
    return events, log.raw_records[first:last]


__all__ = ["PhaseSection", "ScheduleSection", "phase_sections", "schedule_sections"]
