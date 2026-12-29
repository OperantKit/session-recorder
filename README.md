# session-recorder

:jp: [日本語版 README](README.ja.md)

session-recorder saves the events of an operant session (responses, reinforcer deliveries, state changes, phases) to a plain-text log file and reads such files back into Python. It is for anyone who runs sessions with [OperantKit](https://github.com/OperantKit) and wants a session record that people and programs can both read. In OperantKit it sits between the program that runs a session ([session-runner](https://github.com/OperantKit/session-runner)) and the analysis ([session-analyzer](https://github.com/OperantKit/session-analyzer)).

- **One file per session that you can read in a text editor.** A short header, then one tab-separated line per event.
- **The file describes itself.** The header names the session, the clock, any notes, and declares every event type with typed columns.
- **Old MED-PC data can join in.** MED-PC IV / V data files convert to the same format.

The log format is called OKL (OperantKitLog). Its specification is in the [OperantKitLog](https://github.com/OperantKit/OperantKitLog) repository; notes for AI coding agents are in [AGENTS.md](AGENTS.md).

## Installation


Python 3.11 or newer. Install from PyPI. The distribution is named `operantkit-session-recorder`; the import name is `session_recorder`. It has no dependencies, OperantKit or third-party:

```bash
pip install operantkit-session-recorder
```

Writing or reading a log does not pull in a session engine: the record types and the `EventSink` protocol are defined here, and [experiment-core](https://github.com/OperantKit/experiment-core) re-exports them under the same names.

## Example

Write a short FR 3 session (one reinforcer after the third response) to a log file and read it back:

```python
from session_recorder import OklSink, ReinforcerEndEvent, ReinforcerStartEvent, ResponseEvent, read_log

sink = OklSink("fr3.txt")
sink.write_header(session_name="demo", clock_type="VirtualClock", session_start=0.0,
                  metadata={"dsl": "FR 3"})
for i, t in enumerate([1.0, 2.0, 3.0], start=1):
    sink.emit(ResponseEvent(id=i, timestamp=t))
sink.emit(ReinforcerStartEvent(id=1, timestamp=3.0))
sink.emit(ReinforcerEndEvent(id=1, timestamp=6.0))  # 3-s reinforcer access

log = read_log("fr3.txt")
print(log.meta.session_name, log.meta.metadata, [type(e).__name__ for e in log.events])
# demo {'dsl': 'FR 3'} ['ResponseEvent', 'ResponseEvent', 'ResponseEvent', 'ReinforcerStartEvent', 'ReinforcerEndEvent']
```

The file `fr3.txt` it writes:

```text
# OKL v1
# session_name = "demo"
# clock_type = "VirtualClock"
# session_start = 0.0
# meta:
#   dsl = "FR 3"
# events:
#   response          : id:int operandum:int? device_time:float?
#   reinforcer_start  : id:int potency:float operandum:int?
#   reinforcer_end    : id:int operandum:int?
#   state_change      : from:str to:str
#   component_change  : from:str to:str
#   phase_enter       : label:str name:str? time:str? location:str? cue:str?
#   phase_exit        : label:str
# ---
1.0	response	1	-	-
2.0	response	2	-	-
3.0	response	3	-	-
3.0	reinforcer_start	1	1.0	-
6.0	reinforcer_end	1	-
```

Each body line is a time in seconds, the event type, and the columns the header declares for it; `-` marks an empty optional column (here, no operandum, the lever or key the response was made on, and no `device_time`, the time the apparatus itself stamped on the response; the first column is always session time). Standard tools work on it directly:

```bash
grep -v '^#' fr3.txt | awk -F'\t' '$2 == "response"' | wc -l   # 3
```

In a real session the events come from [session-runner](https://github.com/OperantKit/session-runner): pass an `OklSink` as its `sink`.

## What is inside

- **`OklSink`** writes the header once, at the start of an empty file, then one line per event. It refuses a second header and events before the header. `write_phase_enter` / `write_phase_exit` mark baseline, extinction, or test phases inside one log. `write_stimulus_on` / `write_stimulus_off` record the onset and offset of a stimulus without naming the role it plays in any theory (for example the CS and the US of a delay-conditioning trial). `write_apparatus_disconnected`, `write_apparatus_reconnected`, `write_apparatus_resumed` and `write_reinforcer_undelivered` record when the port to an apparatus was gone and which reinforcers did not go out; the types are extensions, declared by passing `codebook=APPARATUS_CODEBOOK` to `write_header` ([how to read such a log](docs/en/format.md#extension-the-port-to-the-apparatus)). `write_custom` writes one line of any other type the header declares, for example the `sync_pulse` of `SYNC_PULSE_CODEBOOK` ([sync pulses](docs/en/format.md#extension-sync-pulses)). `OklSink` implements the `EventSink` protocol defined in this package, so any OperantKit program that emits session events can write through it.
- **`BackgroundOklSink`** writes the same file from a thread of its own, for a program that reads responses and delivers reinforcers in one loop: a busy disk can hold up a single write for hundreds of milliseconds, and with `OklSink` the loop waits as long. When a write fails (a full disk), the lines are kept and written once that is possible again, and `on_failure` / `on_recovery` are told. Use it as a context manager or call `close()`, which waits for the last line and raises if some could not be written. A process that is killed loses the lines that were still waiting.
- **`read_log` / `iter_records`** read a log back as typed events (`ResponseEvent`, `ReinforcerStartEvent`, ...). Stimulus presentations and the lines about the port stay in `raw_records`. Event types missing from the header are warned about, skipped, or raised as errors (`on_unknown="warn" | "skip" | "error"`). A path that does not exist raises `FileNotFoundError`; an empty file reads as a log with no events.
- **`session_recorder.format`** is the source-of-truth serialiser between `SessionEvent` and the OKL v1 wire format.
- **`session_recorder.medpc`** converts MED-PC IV / V data files (FORMAT 1 Annotated, FORMAT 4 Stripped with Variable Identification) to OKL logs.
- **[Format reference](docs/en/format.md):** session-recorder owns the canonical wire format for session event persistence; this page is its language-agnostic schema reference.

### Converting MED-PC data

A MED-PC data file does not say what its event codes mean; the MSN program that wrote it does. `medpc_to_okl` therefore takes a protocol, one of `session_recorder.medpc.PROTOCOLS`. The four built-in protocols (`bernardy-vdrl`, `bernardy-training`, `sosa-inh`, `mccutcheon-prpr`) cover the published programs of three public datasets (Bernardy, 2025; McCutcheon, 2022; Sosa et al., 2026). Annotated files are matched to a protocol by their `MSN:` line; FORMAT 4 files carry no program name and need `protocol=`.

```python
from pathlib import Path

from session_recorder import read_log
from session_recorder.medpc import medpc_to_okl, read_medpc

Path("JL4.txt").write_text(  # a MED-PC FORMAT 1 (Annotated) file
    "Start Date: 08/19/24\nEnd Date: 08/19/24\nSubject: JL4\nExperiment: VDRL\n"
    "Group: 1\nBox: 4\nStart Time:  9:51:02\nEnd Time: 11:08:00\nMSN: Training\n"
    "A:\n     0:  0.000  270000.000  60.000  3.000  30.000\n"
    "C:\n     0:  0.111  2742.200  5763.400  27000.999\n"
)
for i, session in enumerate(read_medpc("JL4.txt")):
    result = medpc_to_okl(session, f"session_{i}.txt")  # protocol guessed from MSN
    assert result.primary + sum(result.unmapped.values()) == result.source_events

log = read_log("session_0.txt")
print(log.meta.metadata["schedule.spec_dsl"], [type(e).__name__ for e in log.events])
# VI 30s ['StateChangeEvent', 'ResponseEvent', 'ReinforcerStartEvent', 'StateChangeEvent']
```

Every source event becomes one line or is counted as unmapped (`medpc.unmapped_codes` in the header); lines the converter adds, such as a session start the file does not record, are counted in `medpc.synthesised_lines`. To read another MSN program, write a function that turns a `MedPcSession` into a `Converted` and register it as a `Protocol`.

## Limitations

- Python only. Readers in other languages have to be written against the [OperantKitLog](https://github.com/OperantKit/OperantKitLog) specification.
- One session per file; OKL does not concatenate sessions in one file.
- The MED-PC importer reads only programs with a protocol. Food-cup entries and exits from those programs are written as the extension types `head_entry` / `head_exit`; `read_log` keeps them in `raw_records`, not in `events`.

## Development

```bash
git clone https://github.com/OperantKit/session-recorder && cd session-recorder
python -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m pip install pytest pytest-cov
.venv/bin/pytest
```

Every `python` block in this README and `README.ja.md` is run by `tests/test_readme_examples.py`.

## References

- Bernardy, J. L. (2025). *Supplemental material: Feedback function and performance on variable differential reinforcement of low rates: Tempus urgit vel abundat?* [Data set]. Harvard Dataverse. https://doi.org/10.7910/DVN/BXVB2F
- McCutcheon, J. (2022). *Progressive ratio in protein-restricted vs. non-restricted rats* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.5409201
- Sosa, R., Mata-Luévanos, J., Tapia-de-Jesús, A., Saavedra, P., & Buenrostro-Jáuregui, M. (2026). *Longitudinal association between different indices of behavioral inhibition* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.19164959

## License

MIT. See [LICENSE](LICENSE).
