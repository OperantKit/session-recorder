# Writing and reading logs

:jp: [日本語版](../ja/api.md)

- **`OklSink`** writes the header once, at the start of an empty file, then one line per event. It refuses a second header and events before the header. `write_phase_enter` / `write_phase_exit` mark habituation, baseline, extinction, or test phases inside one log; pass `ended_by` at the end to keep what ended the phase (`"experimenter"`, `"time"`, `"responses"`, `"reinforcers"`), read back as `PhaseMarker.ended_by`. `write_stimulus_on` / `write_stimulus_off` record the onset and offset of a stimulus without naming the role it plays in any theory (for example the CS and the US of a delay-conditioning trial). `write_apparatus_disconnected`, `write_apparatus_reconnected`, `write_apparatus_resumed` and `write_reinforcer_undelivered` record when the port to an apparatus was gone and which reinforcers did not go out; the types are extensions, declared by passing `codebook=APPARATUS_CODEBOOK` to `write_header` ([how to read such a log](format.md#extension-the-port-to-the-apparatus)). `write_custom` writes one line of any other type the header declares, for example the `sync_pulse` of `SYNC_PULSE_CODEBOOK` ([sync pulses](format.md#extension-sync-pulses)). `OklSink` implements the `EventSink` protocol defined in this package, so any OperantKit program that emits session events can write through it.
- **`BackgroundOklSink`** writes the same file from a thread of its own, for a program that reads responses and delivers reinforcers in one loop: a busy disk can hold up a single write for hundreds of milliseconds, and with `OklSink` the loop waits as long. When a write fails (a full disk), the lines are kept and written once that is possible again, and `on_failure` / `on_recovery` are told. Use it as a context manager or call `close()`, which waits for the last line and raises if some could not be written. A process that is killed loses the lines that were still waiting.
- **`read_log` / `iter_records`** read a log back as typed events (`ResponseEvent`, `ReinforcerStartEvent`, ...). Stimulus presentations and the lines about the port stay in `raw_records`. A line whose type the header does not declare raises `KeyError`; pass `on_unknown="warn"` or `"skip"` to skip such lines. A path that does not exist raises `FileNotFoundError`; an empty file reads as a log with no events.
- **`session_recorder.format`** is the source-of-truth serialiser between `SessionEvent` and the OKL v1 wire format.
- **`session_recorder.medpc`** converts MED-PC IV / V data files (FORMAT 1 Annotated, FORMAT 4 Stripped with Variable Identification) to OKL logs.
- **[Format reference](format.md):** session-recorder owns the canonical wire format for session event persistence; this page is its language-agnostic schema reference.

## Separating the session from habituation

A log can hold a habituation period before the session, or a period after it. The responses in those periods are ordinary `response` lines, so counting every response in the file mixes them with the responses made under the schedule. `schedule_sections` returns only the stretches in which a schedule was in effect, and `phase_sections` returns each phase with its own events:

```python
from session_recorder import (
    OklSink,
    ResponseEvent,
    SessionState,
    StateChangeEvent,
    phase_sections,
    read_log,
    schedule_sections,
)

sink = OklSink("habituation.txt")
sink.write_header(session_name="demo", clock_type="VirtualClock", session_start=0.0)
sink.write_phase_enter(timestamp=0.0, label="habituation")
sink.emit(ResponseEvent(id=1, timestamp=12.5))
sink.write_phase_exit(timestamp=60.0, label="habituation", ended_by="time")
sink.write_phase_enter(timestamp=60.0, label="training")
sink.emit(StateChangeEvent(SessionState.IDLE, SessionState.RUNNING, 60.0))
for i, t in enumerate([61.0, 63.0, 64.0], start=2):
    sink.emit(ResponseEvent(id=i, timestamp=t))
sink.emit(StateChangeEvent(SessionState.RUNNING, SessionState.FINISHED, 65.0))
sink.write_phase_exit(timestamp=65.0, label="training", ended_by="responses")

log = read_log("habituation.txt")
for s in schedule_sections(log):
    responses = [e.timestamp for e in s.events if isinstance(e, ResponseEvent)]
    print(s.start_time, s.end_time, responses)
# 60.0 65.0 [61.0, 63.0, 64.0]
print([(p.label, p.end_time - p.start_time, p.has_schedule) for p in phase_sections(log)])
# [('habituation', 60.0, False), ('training', 5.0, True)]
```

Each section carries its `events` and `raw_records`. `end_time` is `None` while a session or a phase has not ended. A log with several runs of a schedule gives one section per run; compute inter-response times within a section, not across two. A log without any `state_change` line, like the one in the [README](../../README.md), does not say when the schedule was in effect: it comes back whole, as one section whose `start_time` and `end_time` are `None`. The full rules are in the [format reference](format.md#sections-of-a-log).
