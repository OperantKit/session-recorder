"""OKL v1 :class:`~session_recorder.EventSink` implementation.

:class:`OklSink` accepts :class:`~session_recorder.SessionEvent`
instances via :meth:`emit` and serialises each to a single TSV body
line using the OKL v1 wire format defined in
:mod:`session_recorder.format`. Files are opened append-mode and
flushed per event so every line that reaches disk is durable across
crashes.

The header (magic line + session metadata + event codebook) must be
written exactly once via :meth:`write_header` *before* the first
``emit()``. Phase markers and stimulus presentations are emitted via
dedicated helpers since they are not :class:`SessionEvent` instances.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Any

from .events import SessionEvent, SessionMeta
from .format import (
    APPARATUS_CODEBOOK,
    CANONICAL_CODEBOOK,
    EVENT_TYPE_APPARATUS_DISCONNECTED,
    EVENT_TYPE_APPARATUS_RECONNECTED,
    EVENT_TYPE_APPARATUS_RESUMED,
    EVENT_TYPE_REINFORCER_UNDELIVERED,
    Field,
    encode_event,
    encode_phase_enter,
    encode_phase_exit,
    encode_record,
    encode_stimulus_off,
    encode_stimulus_on,
    write_header,
)


class OklSink:
    """OKL v1 file sink.

    Implements the :class:`session_recorder.EventSink` Protocol: any
    caller that wants to fan out events to a file simply hands an
    :class:`OklSink` to the producer.

    Parameters
    ----------
    output_path:
        Destination ``.txt`` file. Parent directories are created on
        demand when the sink is constructed.
    """

    def __init__(self, output_path: str | Path) -> None:
        self.output_path = Path(output_path)
        parent = self.output_path.parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        self._lines: list[str] = []
        self._header_written = False
        self._codebook: dict[str, tuple[Field, ...]] = {}

    @property
    def lines(self) -> list[str]:
        """In-memory mirror of every line this sink wrote (no trailing
        newlines), in emission order. Returns a fresh copy."""
        return list(self._lines)

    def write_header(
        self,
        *,
        session_name: str,
        clock_type: str,
        session_start: float,
        subject_id: str | None = None,
        replication_index: int | None = None,
        experiment_name: str | None = None,
        protocol_id: str | None = None,
        task_file_hash: str | None = None,
        wall_clock_start: datetime | None = None,
        notes: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        codebook: dict[str, tuple[Field, ...]] | None = None,
    ) -> None:
        """Write the OKL v1 magic + header + codebook + terminator.

        Must be called exactly once per file, before any
        :meth:`emit`-ted body line. Refuses to write into a file that
        already has any content on disk (the header MUST be at byte 0
        per the OKL v1 spec). The keyword-only fields mirror
        :class:`session_recorder.SessionMeta`; see also
        :meth:`write_header_from_meta` for a one-shot variant.

        ``codebook`` replaces :data:`CANONICAL_CODEBOOK` in the header;
        it must contain the canonical types. Pass
        :data:`APPARATUS_CODEBOOK` for a log that is to say when the port
        to the apparatus was gone (:meth:`write_apparatus_disconnected`
        and the three methods after it), and one that declares a type of
        your own to write its lines with :meth:`write_custom`.
        """
        if self._header_written:
            raise RuntimeError("OKL v1 header already written")
        if self.output_path.exists() and self.output_path.stat().st_size > 0:
            raise RuntimeError(
                f"OKL v1 header must be at byte 0; {self.output_path} is non-empty. "
                "Write to a fresh path or truncate before re-running."
            )
        header = StringIO()
        write_header(
            header,
            session_name=session_name,
            clock_type=clock_type,
            session_start=session_start,
            subject_id=subject_id,
            replication_index=replication_index,
            experiment_name=experiment_name,
            protocol_id=protocol_id,
            task_file_hash=task_file_hash,
            wall_clock_start=wall_clock_start,
            notes=notes,
            metadata=metadata,
            codebook=codebook,
        )
        self._begin(header.getvalue())
        self._lines.extend(header.getvalue().splitlines())
        self._codebook = dict(codebook or CANONICAL_CODEBOOK)
        self._header_written = True

    def write_header_from_meta(self, meta: SessionMeta) -> None:
        """Write the OKL v1 header from a :class:`SessionMeta` object."""
        self.write_header(
            session_name=meta.session_name,
            clock_type=meta.clock_type,
            session_start=meta.timestamp,
            subject_id=meta.subject_id,
            replication_index=meta.replication_index,
            experiment_name=meta.experiment_name,
            protocol_id=meta.protocol_id,
            task_file_hash=meta.task_file_hash,
            wall_clock_start=meta.wall_clock_start,
            notes=list(meta.notes) if meta.notes else None,
            metadata=dict(meta.metadata) if meta.metadata else None,
        )

    def emit(self, event: SessionEvent) -> None:
        """Serialise ``event`` and append it as one OKL v1 body line."""
        self._require_header()
        self._append(encode_event(event))

    def write_phase_enter(
        self,
        *,
        timestamp: float,
        label: str,
        context: dict[str, Any] | None = None,
    ) -> None:
        """Append a ``phase_enter`` body line."""
        self._require_header()
        self._append(encode_phase_enter(timestamp=timestamp, label=label, context=context))

    def write_phase_exit(
        self, *, timestamp: float, label: str, ended_by: str | None = None
    ) -> None:
        """Append a ``phase_exit`` body line.

        ``ended_by`` is what ended the phase: ``"experimenter"`` (an
        operation by the person running the session), ``"time"``,
        ``"responses"`` or ``"reinforcers"`` (a duration or count set in
        advance was reached), or another word for a reason outside these.
        """
        self._require_header()
        self._append(encode_phase_exit(timestamp=timestamp, label=label, ended_by=ended_by))

    def write_stimulus_on(self, *, timestamp: float, stimulus: str) -> None:
        """Append a ``stimulus_on`` body line (onset of a stimulus
        presentation, named without a theory's role)."""
        self._require_header()
        self._append(encode_stimulus_on(timestamp=timestamp, stimulus=stimulus))

    def write_stimulus_off(self, *, timestamp: float, stimulus: str) -> None:
        """Append a ``stimulus_off`` body line (offset of a stimulus
        presentation)."""
        self._require_header()
        self._append(encode_stimulus_off(timestamp=timestamp, stimulus=stimulus))

    def write_custom(self, *, timestamp: float, type: str, args: Mapping[str, Any]) -> None:
        """Append one body line of a type that is not canonical.

        ``type`` must be declared in the ``codebook`` given to
        :meth:`write_header`, and ``args`` holds its fields by name; an
        optional field may be left out. Raises :class:`ValueError` for a
        type the header does not declare, for a canonical type (those have
        :meth:`emit` and methods of their own) and for a name that is not a
        field of the type. Nothing is written then.
        """
        self._require_header()
        if type in CANONICAL_CODEBOOK:
            raise ValueError(f"{type!r} is a canonical type; write_custom is for the others")
        fields = self._codebook.get(type)
        if fields is None:
            raise ValueError(
                f"the header does not declare {type!r}; add it to the codebook of write_header"
            )
        names = {field.name for field in fields}
        for name in args:
            if name not in names:
                raise ValueError(f"{type!r} has no field {name!r}")
        self._append(encode_record(timestamp, type, dict(args), self._codebook))

    def write_apparatus_disconnected(
        self,
        *,
        timestamp: float,
        operation: str,
        host_time: float,
        cause: str,
        connection: str,
        device_time: float | None = None,
    ) -> None:
        """Append an ``apparatus_disconnected`` body line: the port to the
        apparatus failed.

        ``timestamp`` is on the log's own clock. ``operation`` is what
        failed (``"read"`` or ``"write"``). ``host_time`` is the host clock
        when the failure was seen, and ``device_time`` the last time stamped
        by the apparatus that reached the host. ``connection`` says what the
        port carried: ``"responses"``, ``"reinforcers"`` or ``"both"``.

        This and the other lines about the port raise :class:`ValueError`
        unless the header was written with :data:`APPARATUS_CODEBOOK`.
        """
        self._append_apparatus(
            timestamp,
            EVENT_TYPE_APPARATUS_DISCONNECTED,
            operation=operation,
            host_time=host_time,
            device_time=device_time,
            cause=cause,
            connection=connection,
        )

    def write_apparatus_reconnected(
        self, *, timestamp: float, connection: str, host_time: float, outage: float
    ) -> None:
        """Append an ``apparatus_reconnected`` body line: the port that
        carried ``connection`` is open again, ``outage`` seconds of the host
        clock after its ``apparatus_disconnected``."""
        self._append_apparatus(
            timestamp,
            EVENT_TYPE_APPARATUS_RECONNECTED,
            connection=connection,
            host_time=host_time,
            outage=outage,
        )

    def write_apparatus_resumed(
        self,
        *,
        timestamp: float,
        device_time: float,
        device_restarted: bool | None = None,
        lost_lines: int | None = None,
    ) -> None:
        """Append an ``apparatus_resumed`` body line: the first thing the
        apparatus sent after a reconnection has arrived, stamped
        ``device_time`` by its clock. Leave out what is not known."""
        self._append_apparatus(
            timestamp,
            EVENT_TYPE_APPARATUS_RESUMED,
            device_time=device_time,
            device_restarted=device_restarted,
            lost_lines=lost_lines,
        )

    def write_reinforcer_undelivered(
        self, *, timestamp: float, id: int, reason: str, operandum: int | None = None
    ) -> None:
        """Append a ``reinforcer_undelivered`` body line: the command for the
        reinforcer whose ``reinforcer_start`` has this ``id`` did not go out.

        ``reason`` is ``"disconnected"`` when the port was already gone, and
        ``"write_failed"`` when sending the command is what failed, in which
        case it may still have reached the apparatus."""
        self._append_apparatus(
            timestamp,
            EVENT_TYPE_REINFORCER_UNDELIVERED,
            id=id,
            operandum=operandum,
            reason=reason,
        )

    def _append_apparatus(self, timestamp: float, kind: str, **args: Any) -> None:
        self._require_header()
        if self._codebook.get(kind) != APPARATUS_CODEBOOK[kind]:
            raise ValueError(
                f"the header does not declare {kind!r}; "
                "pass codebook=APPARATUS_CODEBOOK to write_header"
            )
        self._append(encode_record(timestamp, kind, args, APPARATUS_CODEBOOK))

    def _require_header(self) -> None:
        if not self._header_written:
            raise RuntimeError(
                "OklSink: write_header(...) must be called before emit() or any other write_*()"
            )

    def _append(self, line: str) -> None:
        self._write(line + "\n")
        self._lines.append(line)

    def _begin(self, text: str) -> None:
        """Write the header."""
        self._write(text)

    def _write(self, text: str) -> None:
        """Append ``text``, whole lines, to the file."""
        with self.output_path.open("a", encoding="utf-8", newline="") as f:
            f.write(text)
