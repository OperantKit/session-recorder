# session-recorder

:jp: [日本語版 README](README.ja.md)

**The Python implementation of session records.**

It writes the events of a session as [OperantKitLog](https://github.com/OperantKit/OperantKitLog) (OKL) text and turns that text back into typed events. It defines the event types and `EventSink`, the contract of a sink. The record is the boundary between running a session and analyzing it.

## Guarantees

- **Written as it happens.** `OklSink.emit` returns after the line has been written to the file. If the program stops midway, the lines so far remain.
- **Never overwrites.** A file that already has content raises an exception instead of receiving a header. Existing records are not damaged.
- **Declaration first.** An event before the header, or of a type the header does not declare, cannot be written.
- **Incomplete lines are dropped.** A last line cut off while being written is discarded, and everything before it is read.
- **Conforms to the specification.** The package is tested against the [conformance suite](https://github.com/OperantKit/OperantKitLog/tree/main/spec/conformance) of OperantKitLog.

## Interface

```python
from session_recorder import OklSink, ReinforcerEndEvent, ReinforcerStartEvent, ResponseEvent, read_log

sink = OklSink("fr3.txt")
sink.write_header(session_name="demo", clock_type="VirtualClock", session_start=0.0,
                  metadata={"dsl": "FR 3"})
for i, t in enumerate([1.0, 2.0, 3.0], start=1):
    sink.emit(ResponseEvent(id=i, timestamp=t))
sink.emit(ReinforcerStartEvent(id=1, timestamp=3.0))
sink.emit(ReinforcerEndEvent(id=1, timestamp=6.0))  # a 3-s delivery

log = read_log("fr3.txt")
print(log.meta.metadata["dsl"], len(log.events))  # FR 3 5
```

The body of `fr3.txt` is as follows. From the left: the time in seconds, the type of event, and its columns.

```text
1.0	response	1	-	-
2.0	response	2	-	-
3.0	response	3	-	-
3.0	reinforcer_start	1	1.0	-
6.0	reinforcer_end	1	-
```

| Purpose | What to use |
|---|---|
| Marking phases | `write_phase_enter`, `write_phase_exit` |
| Presenting stimuli | `write_stimulus_on`, `write_stimulus_off` |
| Isolation from a slow disk | `BackgroundOklSink` |
| Reading a large record piece by piece | `iter_records` |
| Separating the session from habituation | `schedule_sections`, `phase_sections` |

`BackgroundOklSink` returns without waiting for the write. In exchange, a killed process loses the lines not yet written. [Writers and readers in detail](docs/en/api.md) · [Format](docs/en/format.md)

## Converting MED-PC data

Data files of MED-PC IV and V are converted to OKL. Every source event is either written as a line or counted as an unmapped code. None is lost in silence.

A MED-PC file does not say what its codes mean. Conversion needs a description that matches the program that wrote the file. Some are built in, and you can define your own. [Procedure](docs/en/medpc.md)

## Installation

Python 3.11 or newer is required. There are no other dependencies.

```bash
pip install operantkit-session-recorder
```

The import name is `session_recorder`.

## Scope

- It does not run sessions. The events come from whatever runs them.
- One file holds one session.
- Lines are handed to the operating system, without forcing them to the disk. Survival of a power loss is not guaranteed.

## Position

| Layer | Package |
|---|---|
| Specification of the record | [OperantKitLog](https://github.com/OperantKit/OperantKitLog) |
| Running sessions | [session-runner](https://github.com/OperantKit/session-runner) (pass an `OklSink` as `sink`) |
| **Reading and writing records** | **session-recorder**, [session-recorder-rs](https://github.com/OperantKit/session-recorder-rs) |
| Figures and analysis | [session-analyzer](https://github.com/OperantKit/session-analyzer) |

## Verification

```bash
pip install -e ".[test]"
pytest
```

## Documents

- [Notes for AI coding agents](AGENTS.md)

MIT License. [LICENSE](LICENSE)
