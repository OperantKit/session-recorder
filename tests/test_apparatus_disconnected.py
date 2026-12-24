"""The extension types of a log written from an apparatus on a port: when the
port failed, when it was back, and which reinforcers did not go out."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from session_recorder import (
    APPARATUS_CODEBOOK,
    CANONICAL_CODEBOOK,
    EVENT_TYPE_APPARATUS_DISCONNECTED,
    EVENT_TYPE_APPARATUS_RECONNECTED,
    EVENT_TYPE_APPARATUS_RESUMED,
    EVENT_TYPE_REINFORCER_UNDELIVERED,
    OklSink,
    ResponseEvent,
    read_log,
)

TYPES = [
    EVENT_TYPE_APPARATUS_DISCONNECTED,
    EVENT_TYPE_APPARATUS_RECONNECTED,
    EVENT_TYPE_APPARATUS_RESUMED,
    EVENT_TYPE_REINFORCER_UNDELIVERED,
]

WRITERS: dict[str, Callable[[OklSink], None]] = {
    EVENT_TYPE_APPARATUS_DISCONNECTED: lambda sink: sink.write_apparatus_disconnected(
        timestamp=2.0, operation="read", host_time=2.0, cause="gone", connection="both"
    ),
    EVENT_TYPE_APPARATUS_RECONNECTED: lambda sink: sink.write_apparatus_reconnected(
        timestamp=4.5, connection="both", host_time=4.5, outage=2.5
    ),
    EVENT_TYPE_APPARATUS_RESUMED: lambda sink: sink.write_apparatus_resumed(
        timestamp=5.0, device_time=0.5
    ),
    EVENT_TYPE_REINFORCER_UNDELIVERED: lambda sink: sink.write_reinforcer_undelivered(
        timestamp=3.0, id=7, reason="disconnected"
    ),
}


def _sink(path: Path, **header: object) -> OklSink:
    sink = OklSink(path)
    sink.write_header(
        session_name="s",
        clock_type="monotonic",
        session_start=0.0,
        **header,  # type: ignore[arg-type]
    )
    return sink


def test_they_extend_the_canonical_codebook() -> None:
    extra = [k for k in APPARATUS_CODEBOOK if k not in CANONICAL_CODEBOOK]
    assert extra == TYPES
    assert {k: APPARATUS_CODEBOOK[k] for k in CANONICAL_CODEBOOK} == CANONICAL_CODEBOOK
    # The OKL grammar allows letters, digits and "_" in a type name.
    assert all(name.isidentifier() for name in TYPES)


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path, codebook=APPARATUS_CODEBOOK)
    header_lines = len(sink.lines)
    sink.write_apparatus_disconnected(
        timestamp=2.0,
        operation="write",
        host_time=2.5,
        device_time=7.0,
        cause="write failed:\t[Errno 6]\nDevice not configured",
        connection="reinforcers",
    )
    sink.write_reinforcer_undelivered(timestamp=2.0, id=3, operandum=0, reason="write_failed")
    sink.write_apparatus_reconnected(
        timestamp=4.5, connection="reinforcers", host_time=5.0, outage=2.5
    )
    sink.emit(ResponseEvent(id=1, timestamp=6.0, operandum=0, device_time=0.5))
    sink.write_apparatus_resumed(
        timestamp=6.0, device_time=0.5, device_restarted=True, lost_lines=4
    )

    assert sink.lines[header_lines:] == [
        "2.0\tapparatus_disconnected\twrite\t2.5\t7.0\t"
        "write failed:\\t[Errno 6]\\nDevice not configured\treinforcers",
        "2.0\treinforcer_undelivered\t3\t0\twrite_failed",
        "4.5\tapparatus_reconnected\treinforcers\t5.0\t2.5",
        "6.0\tresponse\t1\t0\t0.5",
        "6.0\tapparatus_resumed\t0.5\ttrue\t4",
    ]
    log = read_log(path, on_unknown="error")
    assert [type(e).__name__ for e in log.events] == ["ResponseEvent"]
    records = {r.type: r for r in log.raw_records}
    assert records[EVENT_TYPE_APPARATUS_DISCONNECTED].args == {
        "operation": "write",
        "host_time": 2.5,
        "device_time": 7.0,
        "cause": "write failed:\t[Errno 6]\nDevice not configured",
        "connection": "reinforcers",
    }
    assert records[EVENT_TYPE_APPARATUS_RECONNECTED].args["outage"] == 2.5
    assert records[EVENT_TYPE_APPARATUS_RESUMED].args == {
        "device_time": 0.5,
        "device_restarted": True,
        "lost_lines": 4,
    }


def test_what_is_not_known_is_absent(tmp_path: Path) -> None:
    sink = _sink(tmp_path / "s.txt", codebook=APPARATUS_CODEBOOK)
    for write in WRITERS.values():
        write(sink)
    assert sink.lines[-4:] == [
        "2.0\tapparatus_disconnected\tread\t2.0\t-\tgone\tboth",
        "4.5\tapparatus_reconnected\tboth\t4.5\t2.5",
        "5.0\tapparatus_resumed\t0.5\t-\t-",
        "3.0\treinforcer_undelivered\t7\t-\tdisconnected",
    ]


def test_each_line_is_on_disk_when_the_call_returns(tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path, codebook=APPARATUS_CODEBOOK)
    for name, write in WRITERS.items():
        write(sink)
        last = path.read_text(encoding="utf-8").splitlines()[-1]
        assert last.split("\t")[1] == name


@pytest.mark.parametrize("name", TYPES)
def test_a_header_that_does_not_declare_it_refuses_the_line(tmp_path: Path, name: str) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path)
    before = path.read_bytes()

    with pytest.raises(ValueError, match=name):
        WRITERS[name](sink)
    assert path.read_bytes() == before
    assert name.encode() not in before


@pytest.mark.parametrize("name", TYPES)
def test_header_first(tmp_path: Path, name: str) -> None:
    with pytest.raises(RuntimeError, match="write_header"):
        WRITERS[name](OklSink(tmp_path / "s.txt"))


@pytest.mark.parametrize("name", ["docs/en/format.md", "docs/ja/format.md"])
def test_documented_declarations_match_the_writer(name: str, tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path, codebook=APPARATUS_CODEBOOK)
    declared = [line for line in sink.lines if line[1:].split(":")[0].strip() in TYPES]
    assert len(declared) == len(TYPES)
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    assert set(declared) <= set(text.splitlines())
