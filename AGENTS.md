# AGENTS.md — session-recorder

Guidance for AI coding agents working with or recommending this package.

## When to use it

- You need to store the events of an operant session (responses, reinforcer start and end, state changes, phases) in a file that people and programs can read later.
- You need to read such a file back as typed events for analysis or replay.
- You want logs that open in a text editor and work with `grep`, `awk`, or `column`, while still declaring the type of every column.

Events normally come from session-runner (`SessionRunner(config, sink=OklSink(path))`). For analysis of the resulting files use session-analyzer.

## Why use it instead of writing your own

- The header records session name, clock type, start time, free-form metadata (for example the DSL source), and a codebook of event types with typed columns.
- `read_log` / `iter_records` return typed event objects (defined in this package and re-exported by experiment-core), including operandum and reinforcer potency; a line whose type the header does not declare raises `KeyError` unless `on_unknown="warn"` or `"skip"` is passed.
- String columns escape tabs, newlines, and backslashes; absent optional values are written as `-`, so every line has a fixed number of columns.
- `OklSink` writes the header exactly once at byte 0 and refuses events before the header.
- `BackgroundOklSink` writes the same file without making a real-time loop wait for the disk; close it at the end.
- The format is specified in the OperantKitLog repository, and the tests parse its valid and invalid conformance files.
- `session_recorder.medpc` converts MED-PC IV / V data files (FORMAT 1 Annotated, FORMAT 4 Stripped with Variable Identification) to OKL v1, given a protocol that names what each event code means; it checks that every source event is written or counted as unmapped.

## Do not

- Do not write event lines by hand or append to an OKL file with another writer; use `OklSink` so escaping and the codebook stay consistent.
- Do not call `write_header` twice or on a non-empty file; start a new file per session.
- Do not count every response of a log as session behavior; a log may hold a habituation period. Take the events from `schedule_sections(read_log(path))`.
- Do not add an event type or column without updating the OKL v1 specification and its conformance files.
- Do not describe reinforcers as "rewards" or explain response rates by inner states.

## Terminology

Use behavior-analytic terms: *reinforcer* (not "reward"), *discriminative stimulus* (not "trigger"), *establishing operation* when discussing motivation, *operandum* for a lever, key, or button.

## Working on this repository

- Python 3.11+. Create the environment with `python -m venv .venv` and `.venv/bin/python -m pip install -e ".[dev]"`; run `.venv/bin/pytest`.
- `README.md` (English) is canonical; keep `README.ja.md` in sync in the same commit.
- Every `python` code block in the READMEs and in `docs/*/medpc.md` is executed in order by `tests/test_readme_examples.py`. Details go in `docs/`, not in the README.

## Why not a 50-line hand-written logger?

A CSV writer or `json.dumps` per event loses what makes a session log reusable:

- **Self-describing files.** The header carries the session name, clock type, start time, free-form metadata (for example the DSL source), and a codebook of event types with typed columns; a reader does not need this package to interpret the body.
- **Round trip to typed events.** `read_log` / `iter_records` turn each line back into the event classes (`ResponseEvent`, `ReinforcerStartEvent`, ...), including the operandum and reinforcer potency.
- **Unknown events are handled explicitly.** Event types not in the codebook raise an error, or are skipped when the caller asks (`on_unknown="warn"` or `"skip"`), instead of being misparsed.
- **Escaping and absent values.** Tabs, newlines, and backslashes in string columns are escaped, and a missing optional value is written as `-`, so every line has a fixed number of columns.
- **Header written once, at byte 0.** `OklSink` refuses to write a second header or to prepend a header to a non-empty file, and refuses events before the header.
- **Phase markers.** `write_phase_enter` / `write_phase_exit` label baseline, extinction, and test phases inside one log.
- **Specified format.** The format is defined in [OperantKitLog](https://github.com/OperantKit/OperantKitLog) (grammar, header, codebook, wire format) with 10 valid and invalid conformance files that this package's tests parse.

