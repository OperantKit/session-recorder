# OKL v1 — OperantKitLog v1

This document is the canonical specification of the wire format that
`session-recorder` writes and reads. It is **language-agnostic**: any
implementation (Python / Rust / TypeScript / ...) that produces or
consumes session logs must conform to this schema byte-for-byte.

## Why a new format

The previous wire format (JSONL) was inherited from the first
implementation and was never compared against alternatives. OKL v1 is
the result of a from-scratch redesign that targets three audiences in
one file:

- **Bench researchers** opening output in Notepad / `less` / `grep`
  during a wet-lab run.
- **Pipeline authors** writing Python / Rust readers for downstream
  analysis (`session-analyzer`, `aba-advisor`, `session-visualizer`, ...).
- **HIL benchmark engineers** appending ms-resolution events from a hot
  path with crash-safe semantics.

OKL v1 wins against JSONL on **human readability**, **bare-tool
opening** (Windows clean-install Notepad opens `.txt` out of the box),
and **schema evolution + self-description** (the codebook is embedded
in the file header), at the cost of slightly higher per-line redundancy
that gzip recovers.

## File layout

A session log is a **UTF-8 text file** with the `.txt` extension. The
file consists of three parts in order:

1. **Magic line** — exactly `# OKL v1` followed by `\n`.
2. **Header block** — one or more `#`-prefixed lines, terminated by a
   single `# ---` line.
3. **Body** — one TAB-separated event line per record.

Newlines are **LF (`\n`)** when written. Readers must additionally
accept CRLF (`\r\n`) and SHOULD strip any trailing `\r` before
parsing. There is **no BOM**: writers MUST NOT emit one and readers
MUST reject a file whose first line begins with `U+FEFF` with an
explicit error rather than the generic "magic mismatch".

## Header

The header carries:

- `# session_name = "<basic-string>"` — required producer label.
- `# clock_type = "<basic-string>"` — required clock identifier.
- `# session_start = <number>` — required session-start timestamp
  (seconds in the producer's clock).
- Optional top-level keys (mirror `session_recorder.SessionMeta`):
  - `# subject_id = "<str>"`
  - `# replication_index = <int>`
  - `# experiment_name = "<str>"`
  - `# protocol_id = "<str>"`
  - `# task_file_hash = "<str>"`
  - `# wall_clock_start = "<ISO-8601 datetime>"` — recommended timezone-aware.
- Optional `# notes:` block, followed by `#   "<note>"` lines —
  free-form post-hoc annotations recorded by the experimenter.
- Optional `# meta:` block, followed by `#   <key> = <value>` lines.
  Free-form metadata. Keys may contain dots for namespacing
  (e.g. `subject.weight_g = 320`). Three names have a fixed meaning:
  `version.<package>` (the version of a package that took part),
  `seed` and `schedule_seed`. `session_recorder.provenance` builds them
  (`installed_versions` gives the versions of a package and of all that it requires),
  and `read_provenance` reads them; a fact that the file does not state
  is `None` or missing, never filled in.
- Required `# events:` block, followed by `#   <type-name>          : <field>...` lines
  declaring the **codebook**: which event types this file may contain
  and what the positional payload columns mean for each.

A reader that encounters an **unknown** top-level key MUST preserve it
under `metadata` (so the file round-trips) and SHOULD emit a warning
once. This is forward-compatible: spec extensions can add new keys
without breaking older readers.

Header values use TOML basic-string / number / bool literals:

- `"text"` — UTF-8 string with `\` `\"` `\n` `\r` `\t` escapes.
- `42` — integer.
- `3.14` / `1e6` — float.
- `true` / `false` — bool.

### Codebook field syntax

Each entry in `# events:` has the form

```
<type-name>          : <field>:<ty>[?] <field>:<ty>[?] ...
```

where `<ty>` is one of `int`, `float`, `str`, `bool` and a `?` suffix
declares the field optional. Optional fields, when absent, are written
as a single `-` in the body.

### Canonical codebook

Writers MUST emit at least the following types in the codebook (extras
are permitted):

```
# events:
#   response          : id:int operandum:int? device_time:float?
#   reinforcer_start  : id:int potency:float operandum:int?
#   reinforcer_end    : id:int operandum:int?
#   state_change      : from:str to:str
#   component_change  : from:str to:str
#   phase_enter       : label:str name:str? time:str? location:str? cue:str?
#   phase_exit        : label:str ended_by:str?
#   stimulus_on       : stimulus:str
#   stimulus_off      : stimulus:str
```

The line's `timestamp` is session time. `response.device_time` is the time
the apparatus stamped on the response with its own clock, kept as a record
(`-` when the source has no clock of its own). Readers take the columns from
the file's own codebook, so a log whose header declares `response` without
`device_time` still reads, with `device_time` absent.

`phase_exit.ended_by` is what ended the phase: `experimenter` (an operation
by the person running the session), `time`, `responses` or `reinforcers` (a
duration or count set in advance was reached), or another word for a reason
outside these. It is `-` when the producer does not record it. A log whose
header declares `phase_exit` without `ended_by` still reads, with `ended_by`
absent.

### Extension: the port to the apparatus

A log written from an apparatus on a port may also declare the extension
types below, which are not canonical. They say when the port was gone and
what was lost by it. The session goes on in the meantime: whether it
finished is told by its last lines, as in any other log, and not by these.

```
#   apparatus_disconnected: operation:str host_time:float device_time:float? cause:str connection:str
#   apparatus_reconnected: connection:str host_time:float outage:float
#   apparatus_resumed : device_time:float device_restarted:bool? lost_lines:int?
#   reinforcer_undelivered: id:int operandum:int? reason:str
```

| Type | Written when |
|---|---|
| `apparatus_disconnected` | The port failed |
| `apparatus_reconnected` | The port was opened again |
| `apparatus_resumed` | The first response after a reconnection arrived; the line follows that `response` |
| `reinforcer_undelivered` | The command for a reinforcer did not go out; the line follows its `reinforcer_start` |

Each line is written when it happens, so it is in the file even if the
program is killed later.

| Field | Meaning |
|---|---|
| `connection` | What the port carried: `responses`, `reinforcers`, or `both` |
| `operation` | What failed: `read` or `write` |
| `host_time` | The host clock when the line was written, in seconds |
| `device_time` | The apparatus's own clock: in `apparatus_disconnected` the last time that reached the host (`-` when there was none), in `apparatus_resumed` the first time after the reconnection |
| `cause` | The error the port raised |
| `outage` | Seconds from the `apparatus_disconnected` line of the same `connection`, on the host clock |
| `device_restarted` | Whether the apparatus's clock started again during the outage (`-` when that cannot be told) |
| `lost_lines` | How many lines the apparatus sent that did not arrive, from the numbers it gives them (`-` when it gives none or they are not read) |
| `id`, `operandum` | Those of the `reinforcer_start` |
| `reason` | `disconnected`: the port was already gone, and nothing was sent. `write_failed`: sending the command is what failed, so it may still have reached the apparatus |

**Reading a log with an outage.**

- From an `apparatus_disconnected` line whose `connection` is `responses` or
  `both` to the `apparatus_reconnected` line of the same `connection`,
  responses were not recorded. No response in that interval does not mean
  that the subject did not respond. Leave the interval out of a response
  rate, both its responses and its time, and leave out the interresponse
  time that spans it. Without an `apparatus_reconnected` line the interval
  lasts until the end of the log.
- An apparatus may keep the responses made during the outage and send them
  afterwards. Their `timestamp` is then when they arrived; `device_time`
  tells when they were made.
- When `connection` is `reinforcers`, the responses were recorded as usual.
- A reinforcer with a `reinforcer_undelivered` line has its
  `reinforcer_start` and `reinforcer_end` like any other and counts toward
  the session's exit condition, but the subject did not get it (with
  `write_failed`: may not have).
- A command that was sent just before the port failed can be lost without a
  `reinforcer_undelivered` line, because the host sees no error.

The line's `timestamp` is on the log's own clock, like every other line. In
a log whose clock is the apparatus's (`clock_type = "device"`), that of
`apparatus_disconnected` is the last time that reached the host, because the
host cannot read that clock after the failure.

### Extension: sync pulses

A log of a session whose apparatus also sent sync pulses to other recording
devices (physiology, photometry, cameras) may declare one more extension
type. Each device records the pulses with its own clock, and the two lists
of times are what its clock is mapped to the apparatus's with.

```
#   sync_pulse        : id:int device_time:float?
```

| Field | Meaning |
|---|---|
| `id` | The number the sender gave the pulse, from 1. A number left out is a pulse that was sent but whose line did not arrive. The numbers begin again when the apparatus restarts |
| `device_time` | The onset of the pulse on the clock of the apparatus that sent it (`-` when it has none). Map with this column, not with `timestamp`: in a log on the host's clock, `timestamp` is when the line arrived |

A log without pulses does not declare the type.

## Body

Body lines are pure TSV — no JSON, no quoting, no escaping beyond TSV
conventions. Each line has at least two columns: `timestamp` and `type`,
followed by the per-type payload columns declared in the codebook in
the **same order**.

```
<timestamp>\t<type>\t<col1>\t<col2>\t...
```

Strings are TSV-escaped:

| Literal       | On the wire |
|---------------|-------------|
| `\` (backslash) | `\\`      |
| `\t` (tab)    | `\t`        |
| `\n` (newline)| `\n`        |
| `\r`          | `\r`        |
| `-` (alone)   | `\-`        |

The bare token `-` in any column means "absent" and is permitted only
where the codebook declares the field optional. To write a literal
single-character `-`, the producer escapes it as `\-`.

A reader encountering an **undefined** escape sequence (e.g. `\q`) MUST
preserve it verbatim (i.e. emit `\q` as the two-character output). This
forward-compat hedge lets future spec versions add escapes without
breaking older readers; producers MUST NOT rely on this leniency to
smuggle non-canonical encodings.

### Examples

```
# OKL v1
# session_name = "demo"
# clock_type = "ManualClock"
# session_start = 0.0
# subject_id = "rat-001"
# experiment_name = "fr_baseline"
# wall_clock_start = "2026-04-27T14:03:11+09:00"
# notes:
#   "operator note"
# meta:
#   dsl = "FR3"
# events:
#   response          : id:int operandum:int? device_time:float?
#   reinforcer_start  : id:int potency:float operandum:int?
#   reinforcer_end    : id:int operandum:int?
#   state_change      : from:str to:str
#   component_change  : from:str to:str
#   phase_enter       : label:str name:str? time:str? location:str? cue:str?
#   phase_exit        : label:str ended_by:str?
#   stimulus_on       : stimulus:str
#   stimulus_off      : stimulus:str
# ---
0.0	state_change	IDLE	RUNNING
0.523	response	1	0	-
1.014	response	2	0	-
1.502	response	3	0	-
1.502	reinforcer_start	1	1.0	0
2.002	reinforcer_end	1	0
```

`column -t -s $'\t' < session.txt` produces a perfectly aligned table.
`grep '^[0-9]' session.txt | awk -F'\t' '$2=="response"' | wc -l`
returns the response count without preprocessing.

## Sections of a log

A log may hold phases without a schedule, such as a habituation period
before the session. By the codebook of the specification, in a log that
records `state_change` no schedule is in effect before the first change to
`RUNNING`, nor from a change to `FINISHED` or `IDLE` until the next change to
`RUNNING`. The Python reader splits a parsed log accordingly:

- `schedule_sections(log)` returns the stretches in which a schedule was in
  effect. `REINFORCING` and `PAUSED` lie inside a stretch.
- `phase_sections(log)` returns the phases, with `label`, `context`,
  `ended_by`, and `has_schedule` (whether a schedule was in effect during any
  part of the phase).

Each section has `start_time`, `end_time`, and its `events` and
`raw_records`. Sections are split by the **order of the lines**, not by time:
at a boundary, `phase_exit`, `phase_enter`, and `state_change` often carry the
same timestamp. The two `state_change` lines that start and end a schedule
section are part of it.

| Log | Result |
|---|---|
| No `state_change` line | `schedule_sections` returns the whole log as one section with `start_time` and `end_time` absent (`None`); `has_schedule` is `None`. A log being written whose session has not started yet reads the same way |
| `state_change` lines, but no change to `RUNNING` | No schedule section |
| Several runs of a schedule | One schedule section per run |
| Session not finished | The last schedule section has no `end_time` |
| No phase lines | `phase_sections` returns an empty list |
| Phase not closed | It runs to the end of the log and has no `end_time`, even if another phase is entered after it |
| Phases that overlap | `phase_exit` closes the most recent open `phase_enter` of the same label; an event belongs to every phase that encloses it |
| `phase_exit` that closes nothing | No section |

## Crash safety

The writer appends one body line at a time and flushes per write. A
crash mid-write leaves a torn final line that lacks a terminating `\n`.
Readers MUST treat the prefix up to the last fully-framed line as
canonical and ignore the torn fragment.

`BackgroundOklSink` appends the lines that have come up since its last
write together, from another thread. A process that is killed loses the
lines that were still waiting, and the file ends before them; the rule for
readers is the same.

## Schema evolution

### Adding a new event type

Producers add a new entry to the `# events:` codebook. The declaration
is enough for a reader to parse the lines of a type it does not know.
A line whose type is not declared makes the file invalid: the reference
reader raises on it by default, and skips it only when asked
(`on_unknown="warn"` or `"skip"`).

### Removing or renaming a type

This is a breaking change. Bump the magic to a future major version
when it happens; readers MUST refuse to parse a file whose magic
declares a higher major than they understand.

### Adding a column to an existing type

Adding an optional column (`?`) at the end is not breaking: readers take
the columns from the file's own codebook, so older readers count them
correctly and older files read with the column absent. Adding a required
column, or changing the order of the columns, is breaking.

## Conformance

A round-trip test for any reader implementation: write each event type
through `OklSink`, parse the resulting file, and check that the
resulting in-memory event objects compare equal to the originals. The
Python reference implementation's
`tests/test_format.py::test_*_round_trip` exercises this.

Additionally, conforming readers MUST:

- Accept both LF and CRLF line endings.
- Skip blank body lines.
- Reject files whose first line is not exactly `# OKL v1`.
- Reject lines whose `type` is not declared in the codebook, unless the
  caller asks to skip them.
- Treat a torn final line (missing `\n`) as discardable.

## Filename convention

Producers SHOULD use the `.txt` extension. Suggested base name:
`<session_name>.<YYYYMMDD>.txt` or `<subject_id>.<session_name>.txt`.
Multiple sessions go in multiple files; OKL v1 does not support
in-file session concatenation.
