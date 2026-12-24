"""Tests for schedule_sections / phase_sections."""

from __future__ import annotations

from pathlib import Path

import pytest

from session_recorder import (
    APPARATUS_CODEBOOK,
    OklSink,
    PhaseMarker,
    ReinforcerEndEvent,
    ReinforcerStartEvent,
    ResponseEvent,
    SessionLog,
    SessionMeta,
    SessionState,
    StateChangeEvent,
    phase_sections,
    read_log,
    schedule_sections,
)

IDLE = SessionState.IDLE
RUNNING = SessionState.RUNNING
REINFORCING = SessionState.REINFORCING
PAUSED = SessionState.PAUSED
FINISHED = SessionState.FINISHED

pytestmark = pytest.mark.unit


def _sink(path: Path, **header: object) -> OklSink:
    sink = OklSink(path)
    sink.write_header(session_name="s", clock_type="ManualClock", session_start=0.0, **header)
    return sink


def _change(sink: OklSink, before: SessionState, after: SessionState, t: float) -> None:
    sink.emit(StateChangeEvent(before, after, t))


def _count(section: object, kind: type) -> int:
    return sum(isinstance(e, kind) for e in section.events)  # type: ignore[attr-defined]


def _response_times(section: object) -> list[float]:
    return [e.timestamp for e in section.events if isinstance(e, ResponseEvent)]  # type: ignore[attr-defined]


def _habituation_training_post(path: Path) -> None:
    """Habituation (12 responses), FR 5 ending at 5 reinforcers, post-session (2 responses)."""
    sink = _sink(path)
    n = 0

    def respond(t: float) -> None:
        nonlocal n
        n += 1
        sink.emit(ResponseEvent(id=n, timestamp=t))

    sink.write_phase_enter(timestamp=0.0, label="habituation")
    for i in range(12):
        respond(2.5 + 5 * i)
    sink.write_phase_exit(timestamp=60.0, label="habituation", ended_by="experimenter")
    sink.write_phase_enter(timestamp=60.0, label="training")
    _change(sink, IDLE, RUNNING, 60.0)
    for i in range(1, 26):
        t = 60.0 + 2 * i
        respond(t)
        if i % 5 == 0:
            sink.emit(ReinforcerStartEvent(id=i // 5, timestamp=t))
            _change(sink, RUNNING, REINFORCING, t)
            sink.emit(ReinforcerEndEvent(id=i // 5, timestamp=t + 1))
            _change(sink, REINFORCING, RUNNING, t + 1)
    _change(sink, RUNNING, FINISHED, 111.0)
    sink.write_phase_exit(timestamp=111.0, label="training", ended_by="reinforcers")
    sink.write_phase_enter(timestamp=111.0, label="post")
    respond(130.0)
    respond(150.0)
    sink.write_phase_exit(timestamp=170.0, label="post", ended_by="time")


def test_schedule_section_leaves_out_habituation_and_post_session(tmp_log: Path) -> None:
    _habituation_training_post(tmp_log)
    (section,) = schedule_sections(read_log(tmp_log))
    assert (section.start_time, section.end_time) == (60.0, 111.0)
    assert _count(section, ResponseEvent) == 25
    assert _count(section, ReinforcerStartEvent) == 5
    assert _response_times(section)[0] == 62.0


def test_schedule_section_includes_the_state_changes_that_bound_it(tmp_log: Path) -> None:
    _habituation_training_post(tmp_log)
    (section,) = schedule_sections(read_log(tmp_log))
    assert section.events[0] == StateChangeEvent(IDLE, RUNNING, 60.0)
    assert section.events[-1] == StateChangeEvent(RUNNING, FINISHED, 111.0)


def test_phase_sections_hold_their_own_events(tmp_log: Path) -> None:
    _habituation_training_post(tmp_log)
    phases = phase_sections(read_log(tmp_log))
    assert [
        (p.label, p.start_time, p.end_time, p.ended_by, p.has_schedule, _count(p, ResponseEvent))
        for p in phases
    ] == [
        ("habituation", 0.0, 60.0, "experimenter", False, 12),
        ("training", 60.0, 111.0, "reinforcers", True, 25),
        ("post", 111.0, 170.0, "time", False, 2),
    ]
    assert [_count(p, ReinforcerStartEvent) for p in phases] == [0, 5, 0]


def test_lines_at_the_same_time_are_split_by_their_order(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.write_phase_enter(timestamp=0.0, label="before")
    sink.emit(ResponseEvent(id=1, timestamp=10.0))
    sink.write_phase_exit(timestamp=10.0, label="before")
    sink.write_phase_enter(timestamp=10.0, label="session")
    _change(sink, IDLE, RUNNING, 10.0)
    sink.emit(ResponseEvent(id=2, timestamp=10.0))
    _change(sink, RUNNING, FINISHED, 10.0)
    sink.write_phase_exit(timestamp=10.0, label="session")
    sink.emit(ResponseEvent(id=3, timestamp=10.0))

    log = read_log(tmp_log)

    def ids(section: object) -> list[int]:
        return [e.id for e in section.events if isinstance(e, ResponseEvent)]  # type: ignore[attr-defined]

    assert [ids(s) for s in schedule_sections(log)] == [[2]]
    assert [ids(p) for p in phase_sections(log)] == [[1], [2]]


def test_log_without_state_change_is_one_schedule_section(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.write_phase_enter(timestamp=0.0, label="A")
    sink.emit(ResponseEvent(id=1, timestamp=1.0))
    sink.write_phase_exit(timestamp=5.0, label="A")
    sink.emit(ResponseEvent(id=2, timestamp=6.0))

    log = read_log(tmp_log)
    (section,) = schedule_sections(log)
    assert section.events == log.events
    assert (section.start_time, section.end_time) == (None, None)
    (phase,) = phase_sections(log)
    assert phase.has_schedule is None
    assert _response_times(phase) == [1.0]


def test_log_without_phase_lines(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.emit(ResponseEvent(id=1, timestamp=1.0))
    _change(sink, IDLE, RUNNING, 2.0)
    sink.emit(ResponseEvent(id=2, timestamp=3.0))
    _change(sink, RUNNING, FINISHED, 4.0)
    sink.emit(ResponseEvent(id=3, timestamp=5.0))

    log = read_log(tmp_log)
    assert phase_sections(log) == []
    (section,) = schedule_sections(log)
    assert _response_times(section) == [3.0]


@pytest.mark.parametrize("stop", [FINISHED, IDLE])
def test_each_run_of_the_schedule_is_a_section(tmp_log: Path, stop: SessionState) -> None:
    sink = _sink(tmp_log)
    for start in (0.0, 100.0):
        _change(sink, IDLE, RUNNING, start)
        sink.emit(ResponseEvent(id=1, timestamp=start + 1))
        _change(sink, RUNNING, stop, start + 10)
        sink.emit(ResponseEvent(id=2, timestamp=start + 50))

    sections = schedule_sections(read_log(tmp_log))
    assert [(s.start_time, s.end_time) for s in sections] == [(0.0, 10.0), (100.0, 110.0)]
    assert [_response_times(s) for s in sections] == [[1.0], [101.0]]


def test_a_pause_does_not_end_the_section(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    _change(sink, IDLE, RUNNING, 0.0)
    _change(sink, RUNNING, PAUSED, 5.0)
    sink.emit(ResponseEvent(id=1, timestamp=6.0))
    _change(sink, PAUSED, RUNNING, 7.0)
    _change(sink, RUNNING, FINISHED, 9.0)
    (section,) = schedule_sections(read_log(tmp_log))
    assert (section.start_time, section.end_time) == (0.0, 9.0)
    assert _response_times(section) == [6.0]


def test_unfinished_session_and_open_phase_have_no_end(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.write_phase_enter(timestamp=0.0, label="training", context={"name": "A"})
    _change(sink, IDLE, RUNNING, 0.0)
    sink.emit(ResponseEvent(id=1, timestamp=1.0))

    log = read_log(tmp_log)
    (section,) = schedule_sections(log)
    assert (section.start_time, section.end_time) == (0.0, None)
    assert _response_times(section) == [1.0]
    (phase,) = phase_sections(log)
    assert (phase.end_time, phase.ended_by, phase.has_schedule) == (None, None, True)
    assert phase.context == {"name": "A"}
    assert _response_times(phase) == [1.0]


def test_state_changes_that_never_reach_running_give_no_section(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.emit(ResponseEvent(id=1, timestamp=1.0))
    _change(sink, IDLE, FINISHED, 2.0)
    assert schedule_sections(read_log(tmp_log)) == []


def test_exit_pairs_with_the_most_recent_enter_of_its_label(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.write_phase_exit(timestamp=0.0, label="A")  # no enter: no section
    sink.write_phase_enter(timestamp=0.0, label="A")
    sink.emit(ResponseEvent(id=1, timestamp=1.0))
    sink.write_phase_enter(timestamp=2.0, label="B")
    sink.emit(ResponseEvent(id=2, timestamp=3.0))
    sink.write_phase_exit(timestamp=4.0, label="A")
    sink.emit(ResponseEvent(id=3, timestamp=5.0))
    sink.write_phase_exit(timestamp=6.0, label="B")
    sink.write_phase_enter(timestamp=6.0, label="A")
    sink.write_phase_exit(timestamp=7.0, label="A")

    phases = phase_sections(read_log(tmp_log))
    assert [(p.label, p.start_time, p.end_time, _response_times(p)) for p in phases] == [
        ("A", 0.0, 4.0, [1.0, 3.0]),
        ("B", 2.0, 6.0, [3.0, 5.0]),
        ("A", 6.0, 7.0, []),
    ]


def test_exit_closes_the_later_of_two_open_phases_with_one_label(tmp_log: Path) -> None:
    sink = _sink(tmp_log)
    sink.write_phase_enter(timestamp=0.0, label="A")
    sink.write_phase_enter(timestamp=1.0, label="A")
    sink.write_phase_exit(timestamp=2.0, label="A")
    phases = phase_sections(read_log(tmp_log))
    assert [(p.start_time, p.end_time) for p in phases] == [(0.0, None), (1.0, 2.0)]


def test_records_outside_the_event_types_are_kept(tmp_log: Path) -> None:
    sink = _sink(tmp_log, codebook=APPARATUS_CODEBOOK)
    sink.write_stimulus_on(timestamp=0.0, stimulus="light")
    sink.write_phase_enter(timestamp=1.0, label="training")
    _change(sink, IDLE, RUNNING, 1.0)
    sink.write_stimulus_on(timestamp=2.0, stimulus="tone")
    sink.emit(ResponseEvent(id=1, timestamp=3.0))
    sink.write_apparatus_disconnected(
        timestamp=4.0,
        operation="read",
        connection="both",
        host_time=4.0,
        device_time=None,
        cause="gone",
    )

    log = read_log(tmp_log)
    (section,) = schedule_sections(log)
    (phase,) = phase_sections(log)
    types = ["state_change", "stimulus_on", "response", "apparatus_disconnected"]
    assert [r.type for r in section.raw_records] == types
    assert [r.type for r in phase.raw_records] == types
    assert section.events == phase.events == log.events
    assert section.end_time is None


def test_empty_file(tmp_log: Path) -> None:
    tmp_log.write_text("", encoding="utf-8")
    log = read_log(tmp_log)
    assert phase_sections(log) == []
    (section,) = schedule_sections(log)
    assert section.events == []


def test_markers_not_made_by_read_log_are_refused() -> None:
    log = SessionLog(
        meta=SessionMeta(timestamp=0.0, clock_type="", session_name="s"),
        events=[],
        raw_records=[],
        phase_markers=[PhaseMarker(kind="enter", timestamp=0.0, label="A", context={})],
    )
    with pytest.raises(ValueError, match="read_log"):
        phase_sections(log)
