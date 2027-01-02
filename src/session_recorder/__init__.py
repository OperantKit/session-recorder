"""OKL v1 persistence for OperantKit session events.

Defines the canonical OKL v1 wire format (see
:mod:`session_recorder.format`) and provides:

- :class:`OklSink` — implements :class:`session_recorder.EventSink` by
  writing an OKL v1 header then appending each event as a TSV body
  line.
- :class:`BackgroundOklSink` — writes the same file without making the
  caller wait for the disk.
- :func:`read_log` / :func:`iter_records` — read OKL v1 logs back into
  Python objects.
- :class:`SessionLog` / :class:`SessionMeta` / :class:`PhaseMarker` —
  typed views over a parsed log.
- :func:`schedule_sections` / :func:`phase_sections` — split a parsed log
  into the stretches in which a schedule was in effect, and into its
  phases.
- The record types (:class:`ResponseEvent`, :class:`ReinforcerStartEvent`,
  :class:`ReinforcerEndEvent`, :class:`StateChangeEvent`,
  :class:`ComponentChangeEvent`, :data:`SessionEvent`,
  :class:`SessionState`) and the :class:`EventSink` Protocol. This
  package does not depend on a session engine.

Driving a session is *not* this package's responsibility — see
``session-runner``. Hardware orchestration is *not* either — see
``experiment-io``.
"""

from __future__ import annotations

from .background import BackgroundOklSink
from .events import (
    ComponentChangeEvent,
    ReinforcerEndEvent,
    ReinforcerStartEvent,
    ResponseEvent,
    SessionEvent,
    SessionMeta,
    SessionState,
    StateChangeEvent,
)
from .format import (
    APPARATUS_CODEBOOK,
    CANONICAL_CODEBOOK,
    EVENT_TYPE_APPARATUS_DISCONNECTED,
    EVENT_TYPE_APPARATUS_RECONNECTED,
    EVENT_TYPE_APPARATUS_RESUMED,
    EVENT_TYPE_COMPONENT_CHANGE,
    EVENT_TYPE_PHASE_ENTER,
    EVENT_TYPE_PHASE_EXIT,
    EVENT_TYPE_REINFORCER_END,
    EVENT_TYPE_REINFORCER_START,
    EVENT_TYPE_REINFORCER_UNDELIVERED,
    EVENT_TYPE_RESPONSE,
    EVENT_TYPE_STATE_CHANGE,
    EVENT_TYPE_STIMULUS_OFF,
    EVENT_TYPE_STIMULUS_ON,
    EVENT_TYPE_SYNC_PULSE,
    HEADER_TERMINATOR,
    MAGIC,
    PHASE_RECORD_TYPES,
    STIMULUS_RECORD_TYPES,
    SYNC_PULSE_CODEBOOK,
    Field,
    ParsedHeader,
    ParsedRecord,
    encode_event,
    encode_phase_enter,
    encode_phase_exit,
    encode_stimulus_off,
    encode_stimulus_on,
    materialise,
    parse_event_line,
    parse_header,
    write_header,
)
from .protocol import EventSink
from .provenance import Provenance, installed_versions, provenance, read_provenance
from .reader import (
    OnUnknown,
    PhaseMarker,
    SessionLog,
    iter_records,
    read_log,
)
from .sections import PhaseSection, ScheduleSection, phase_sections, schedule_sections
from .sink import OklSink

try:
    from session_recorder._version import __version__
except ImportError:
    __version__ = "0.0.0+unknown"
__all__ = [
    "APPARATUS_CODEBOOK",
    "BackgroundOklSink",
    "CANONICAL_CODEBOOK",
    "ComponentChangeEvent",
    "EventSink",
    "ReinforcerEndEvent",
    "ReinforcerStartEvent",
    "ResponseEvent",
    "SessionEvent",
    "SessionState",
    "StateChangeEvent",
    "EVENT_TYPE_APPARATUS_DISCONNECTED",
    "EVENT_TYPE_APPARATUS_RECONNECTED",
    "EVENT_TYPE_APPARATUS_RESUMED",
    "EVENT_TYPE_COMPONENT_CHANGE",
    "EVENT_TYPE_PHASE_ENTER",
    "EVENT_TYPE_PHASE_EXIT",
    "EVENT_TYPE_REINFORCER_END",
    "EVENT_TYPE_REINFORCER_START",
    "EVENT_TYPE_REINFORCER_UNDELIVERED",
    "EVENT_TYPE_RESPONSE",
    "EVENT_TYPE_STATE_CHANGE",
    "EVENT_TYPE_STIMULUS_OFF",
    "EVENT_TYPE_STIMULUS_ON",
    "EVENT_TYPE_SYNC_PULSE",
    "Field",
    "HEADER_TERMINATOR",
    "MAGIC",
    "PHASE_RECORD_TYPES",
    "STIMULUS_RECORD_TYPES",
    "SYNC_PULSE_CODEBOOK",
    "OnUnknown",
    "OklSink",
    "ParsedHeader",
    "ParsedRecord",
    "PhaseMarker",
    "PhaseSection",
    "Provenance",
    "ScheduleSection",
    "SessionLog",
    "SessionMeta",
    "__version__",
    "encode_event",
    "encode_phase_enter",
    "encode_phase_exit",
    "encode_stimulus_off",
    "encode_stimulus_on",
    "installed_versions",
    "iter_records",
    "materialise",
    "parse_event_line",
    "parse_header",
    "phase_sections",
    "provenance",
    "read_log",
    "read_provenance",
    "schedule_sections",
    "write_header",
]
