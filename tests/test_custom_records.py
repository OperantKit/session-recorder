"""Lines of types the file declares itself: ``write_custom`` and ``sync_pulse``."""

from __future__ import annotations

from pathlib import Path

import pytest

from session_recorder import (
    CANONICAL_CODEBOOK,
    EVENT_TYPE_SYNC_PULSE,
    SYNC_PULSE_CODEBOOK,
    BackgroundOklSink,
    Field,
    OklSink,
    ResponseEvent,
    read_log,
)

ROOT = Path(__file__).resolve().parent.parent


def _sink(path: Path, codebook: dict[str, tuple[Field, ...]] | None = None) -> OklSink:
    sink = OklSink(path)
    sink.write_header(
        session_name="s", clock_type="monotonic", session_start=0.0, codebook=codebook
    )
    return sink


def test_the_codebook_adds_sync_pulse_and_nothing_else() -> None:
    assert EVENT_TYPE_SYNC_PULSE == "sync_pulse"
    assert {
        **CANONICAL_CODEBOOK,
        "sync_pulse": (Field("id", "int", False), Field("device_time", "float", True)),
    } == SYNC_PULSE_CODEBOOK
    assert "sync_pulse" not in CANONICAL_CODEBOOK


@pytest.mark.parametrize("sink_type", [OklSink, BackgroundOklSink])
def test_sync_pulses_round_trip(tmp_path: Path, sink_type: type[OklSink]) -> None:
    path = tmp_path / "s.txt"
    sink = sink_type(path)
    sink.write_header(
        session_name="s",
        clock_type="monotonic",
        session_start=0.0,
        codebook=SYNC_PULSE_CODEBOOK,
    )
    sink.write_custom(timestamp=5.25, type="sync_pulse", args={"id": 1, "device_time": 5.247})
    sink.emit(ResponseEvent(id=1, timestamp=6.0, operandum=0))
    sink.write_custom(timestamp=9.5, type="sync_pulse", args={"id": 2})
    if isinstance(sink, BackgroundOklSink):
        sink.close()

    assert path.read_text(encoding="utf-8").splitlines()[-3:] == [
        "5.25\tsync_pulse\t1\t5.247",
        "6.0\tresponse\t1\t0\t-",
        "9.5\tsync_pulse\t2\t-",
    ]
    log = read_log(path, on_unknown="error")
    assert [type(e).__name__ for e in log.events] == ["ResponseEvent"]
    assert [(r.timestamp, r.args) for r in log.raw_records if r.type == "sync_pulse"] == [
        (5.25, {"id": 1, "device_time": 5.247}),
        (9.5, {"id": 2, "device_time": None}),
    ]


def test_any_declared_type_can_be_written(tmp_path: Path) -> None:
    codebook = {**CANONICAL_CODEBOOK, "head_entry": (Field("port", "str", False),)}
    sink = _sink(tmp_path / "s.txt", codebook)
    sink.write_custom(timestamp=1.0, type="head_entry", args={"port": "left\tmagazine"})
    assert sink.lines[-1] == "1.0\thead_entry\tleft\\tmagazine"


@pytest.mark.parametrize(
    ("record", "message"),
    [
        ({"type": "head_entry", "args": {}}, "does not declare 'head_entry'"),
        ({"type": "response", "args": {"id": 1}}, "'response' is a canonical type"),
        ({"type": "sync_pulse", "args": {"id": 1, "time": 2.0}}, "no field 'time'"),
        ({"type": "sync_pulse", "args": {"device_time": 2.0}}, "id"),
    ],
)
def test_a_line_the_header_does_not_describe_is_refused(
    tmp_path: Path, record: dict[str, object], message: str
) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path, SYNC_PULSE_CODEBOOK)
    before = path.read_bytes()
    with pytest.raises(ValueError, match=message):
        sink.write_custom(timestamp=1.0, **record)  # type: ignore[arg-type]
    assert path.read_bytes() == before


def test_header_first(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="write_header"):
        OklSink(tmp_path / "s.txt").write_custom(timestamp=1.0, type="sync_pulse", args={"id": 1})


def test_a_log_without_sync_pulses_does_not_name_them(tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    _sink(path)
    assert "sync_pulse" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["docs/en/format.md", "docs/ja/format.md"])
def test_documented_declaration_matches_the_writer(name: str, tmp_path: Path) -> None:
    sink = _sink(tmp_path / "s.txt", SYNC_PULSE_CODEBOOK)
    (declared,) = (line for line in sink.lines if "sync_pulse" in line)
    assert declared in (ROOT / name).read_text(encoding="utf-8").splitlines()
