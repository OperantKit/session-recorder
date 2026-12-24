"""Read OKL v1 session logs back into Python objects.

The reader is the canonical inverse of
:class:`session_recorder.sink.OklSink`. Downstream packages
(``session-analyzer``, ``aba-advisor``, ``session-visualizer``, ...)
consume session data through these helpers rather than re-parsing OKL
v1 by hand.

A record whose type the file's codebook does not declare makes the file
invalid, so by default it raises :class:`KeyError`. Set
``on_unknown="warn"`` to skip such records with one warning per type, or
``on_unknown="skip"`` to drop them silently.
"""

from __future__ import annotations

import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .events import SessionEvent, SessionMeta
from .format import (
    CANONICAL_CODEBOOK,
    EVENT_TYPE_PHASE_ENTER,
    EVENT_TYPE_PHASE_EXIT,
    STIMULUS_RECORD_TYPES,
    Field,
    ParsedRecord,
    materialise,
    parse_event_line,
    parse_header,
)

OnUnknown = Literal["warn", "error", "skip"]


@dataclass(frozen=True)
class PhaseMarker:
    """One phase boundary (enter or exit).

    Attributes
    ----------
    kind : ``"enter"`` or ``"exit"``
    timestamp : float
    label : str
        Human-readable phase label (e.g. ``"Acquisition"``).
    context : dict[str, str]
        Foundations-of-context coordinates. Possible keys: ``name``,
        ``time``, ``location``, ``cue``. Empty for ``exit`` markers and
        for phases without associated context.
    ended_by : str or None
        What ended the phase (``"experimenter"``, ``"time"``,
        ``"responses"``, ``"reinforcers"``, or a word of the writer's
        own). ``None`` for ``enter`` markers and where the log does not
        say.
    position : int or None
        Number of :attr:`SessionLog.raw_records` before the marker in the
        file. Set by :func:`read_log`; not part of equality.
    """

    kind: str
    timestamp: float
    label: str
    context: dict[str, str]
    ended_by: str | None = None
    position: int | None = field(default=None, compare=False)


@dataclass(frozen=True)
class SessionLog:
    """All records read from an OKL v1 session log.

    Attributes
    ----------
    meta:
        The parsed header. Always present in OKL v1.
    events:
        Every :class:`~session_recorder.SessionEvent` in emission
        order. Records of extension types (declared in the codebook but
        not canonical) are not included.
    raw_records:
        Every body record (excluding phase markers and unknown skipped
        records) as a :class:`~session_recorder.format.ParsedRecord`,
        in emission order, including extension types.
    phase_markers:
        Every ``phase_enter`` / ``phase_exit`` record in emission
        order.
    unknown_types:
        Set of event types that were encountered but not declared in
        the codebook; reported only when ``on_unknown="warn"``.
    """

    meta: SessionMeta
    events: list[SessionEvent]
    raw_records: list[ParsedRecord]
    phase_markers: list[PhaseMarker]
    unknown_types: frozenset[str] = field(default_factory=frozenset)


def _has_session_event(type_name: str) -> bool:
    """Whether records of this type appear in :attr:`SessionLog.events`."""
    return type_name in CANONICAL_CODEBOOK and type_name not in STIMULUS_RECORD_TYPES


def _phase_context(parsed: ParsedRecord) -> dict[str, str]:
    out: dict[str, str] = {}
    for key in ("name", "time", "location", "cue"):
        value = parsed.args.get(key)
        if value is not None:
            out[key] = str(value)
    return out


def iter_records(
    path: str | Path,
    *,
    on_unknown: OnUnknown = "error",
) -> Iterator[ParsedRecord]:
    """Yield :class:`ParsedRecord` instances for every body line.

    The header is consumed transparently; consumers that need it should
    call :func:`read_log` instead.

    Lines whose type is not declared in the file's own codebook are
    handled per ``on_unknown``:

    - ``"error"`` (default): raise :class:`KeyError`.
    - ``"warn"``: emit a :class:`UserWarning` once per type and skip the
      record.
    - ``"skip"``: silently skip.

    A path that does not exist raises :class:`FileNotFoundError` when the
    first record is requested. A zero-byte or whitespace-only file yields
    no records.
    """
    if on_unknown not in ("warn", "skip", "error"):
        raise ValueError(f"on_unknown must be 'warn'|'skip'|'error', got {on_unknown!r}")

    p = Path(path)
    if _is_empty_file(p):
        return

    body_lines = _read_framed_lines(p)
    if not body_lines:
        return
    parsed_header, header_consumed = parse_header(iter(body_lines))
    codebook = parsed_header.codebook
    warned: set[str] = set()
    for line in body_lines[header_consumed:]:
        stripped = line.rstrip("\r\n").rstrip("\r")
        if not stripped or not stripped.strip():
            continue
        try:
            yield parse_event_line(stripped, codebook)
        except KeyError as e:
            type_name = e.args[0] if e.args else "?"
            if on_unknown == "error":
                raise KeyError(
                    f"unknown event type {type_name!r} (not declared in codebook)"
                ) from None
            if on_unknown == "warn" and type_name not in warned:
                warned.add(type_name)
                warnings.warn(
                    f"OKL v1 reader: skipping unknown event type {type_name!r}",
                    UserWarning,
                    stacklevel=2,
                )
            continue


def read_log(
    path: str | Path,
    *,
    on_unknown: OnUnknown = "error",
) -> SessionLog:
    """Read an entire OKL v1 session log into a :class:`SessionLog`.

    A path that does not exist raises :class:`FileNotFoundError`. A
    zero-byte or whitespace-only file reads as a log with no events.
    Lines of an undeclared type are handled per ``on_unknown``, as in
    :func:`iter_records`.
    """
    if on_unknown not in ("warn", "skip", "error"):
        raise ValueError(f"on_unknown must be 'warn'|'skip'|'error', got {on_unknown!r}")

    p = Path(path)
    if _is_empty_file(p):
        meta = SessionMeta(
            timestamp=0.0,
            clock_type="",
            session_name="",
        )
        return SessionLog(
            meta=meta,
            events=[],
            raw_records=[],
            phase_markers=[],
            unknown_types=frozenset(),
        )

    body_lines = _read_framed_lines(p)
    header, header_consumed = parse_header(iter(body_lines))

    events: list[SessionEvent] = []
    raw_records: list[ParsedRecord] = []
    phase_markers: list[PhaseMarker] = []
    warned: set[str] = set()
    unknown: set[str] = set()

    for line in body_lines[header_consumed:]:
        stripped = line.rstrip("\r\n").rstrip("\r")
        if not stripped or not stripped.strip():
            continue
        try:
            rec = parse_event_line(stripped, header.codebook)
        except KeyError as e:
            type_name = e.args[0] if e.args else "?"
            unknown.add(type_name)
            if on_unknown == "error":
                raise KeyError(
                    f"unknown event type {type_name!r} (not declared in codebook)"
                ) from None
            if on_unknown == "warn" and type_name not in warned:
                warned.add(type_name)
                warnings.warn(
                    f"OKL v1 reader: skipping unknown event type {type_name!r}",
                    UserWarning,
                    stacklevel=2,
                )
            continue

        if rec.type == EVENT_TYPE_PHASE_ENTER:
            phase_markers.append(
                PhaseMarker(
                    kind="enter",
                    timestamp=rec.timestamp,
                    label=str(rec.args["label"]),
                    context=_phase_context(rec),
                    position=len(raw_records),
                )
            )
        elif rec.type == EVENT_TYPE_PHASE_EXIT:
            phase_markers.append(
                PhaseMarker(
                    kind="exit",
                    timestamp=rec.timestamp,
                    label=str(rec.args["label"]),
                    context={},
                    ended_by=rec.args.get("ended_by"),
                    position=len(raw_records),
                )
            )
        else:
            raw_records.append(rec)
            # Types declared in the codebook but outside the canonical set
            # ("extras are permitted") have no SessionEvent counterpart;
            # they stay available through ``raw_records`` only.
            if _has_session_event(rec.type):
                events.append(materialise(rec))

    meta = header.session_meta()
    return SessionLog(
        meta=meta,
        events=events,
        raw_records=raw_records,
        phase_markers=phase_markers,
        unknown_types=frozenset(unknown),
    )


def _read_framed_lines(p: Path) -> list[str]:
    """Return the file's content split into fully-framed lines.

    The OKL v1 spec mandates that readers treat a trailing line without
    a terminating ``\\n`` as a torn write and discard it. We implement
    that here by reading the raw bytes and slicing off any tail after
    the last LF.
    """
    raw = p.read_bytes()
    if not raw:
        return []
    last_lf = raw.rfind(b"\n")
    if last_lf == -1:
        # No complete line at all
        return []
    framed = raw[: last_lf + 1].decode("utf-8")
    # splitlines() on text honors any line terminator; we then re-strip
    # later in the body loop.
    return framed.splitlines()


def _iter_lines(f: Any) -> Iterator[str]:
    """Yield raw lines from a text file, accepting both LF and CRLF."""
    yield from f


def _is_empty_file(p: Path) -> bool:
    """Return True if ``p`` is zero-byte or contains only whitespace.

    Raises :class:`FileNotFoundError` if ``p`` does not exist.

    OKL v1 readers treat such files as logs with no header and no
    events (a defensible relaxation for CLIs that may pre-create
    output files before the producer starts writing).
    """
    if p.stat().st_size == 0:
        return True
    return p.read_text(encoding="utf-8").strip() == ""


__all__ = [
    "OnUnknown",
    "PhaseMarker",
    "SessionLog",
    "SessionMeta",
    "iter_records",
    "read_log",
]


# Keep Field re-exported here for downstream codebook introspection.
_ = Field
