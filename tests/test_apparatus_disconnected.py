"""The extension type ``apparatus_disconnected``: the log ends because the
apparatus went away, not because the session finished."""

from __future__ import annotations

from pathlib import Path

import pytest

from session_recorder import (
    APPARATUS_CODEBOOK,
    CANONICAL_CODEBOOK,
    EVENT_TYPE_APPARATUS_DISCONNECTED,
    OklSink,
    ResponseEvent,
    read_log,
)


def _sink(path: Path, **header: object) -> OklSink:
    sink = OklSink(path)
    sink.write_header(
        session_name="s",
        clock_type="monotonic",
        session_start=0.0,
        **header,  # type: ignore[arg-type]
    )
    return sink


def test_it_is_an_extension_of_the_canonical_codebook() -> None:
    extra = {k: v for k, v in APPARATUS_CODEBOOK.items() if k not in CANONICAL_CODEBOOK}
    assert set(extra) == {EVENT_TYPE_APPARATUS_DISCONNECTED}
    assert {k: APPARATUS_CODEBOOK[k] for k in CANONICAL_CODEBOOK} == CANONICAL_CODEBOOK
    # The OKL grammar allows letters, digits and "_" in a type name.
    assert EVENT_TYPE_APPARATUS_DISCONNECTED.isidentifier()


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path, codebook=APPARATUS_CODEBOOK)
    sink.emit(ResponseEvent(id=1, timestamp=1.0, operandum=0, device_time=7.0))
    sink.write_apparatus_disconnected(
        timestamp=2.0,
        operation="write",
        host_time=2.5,
        device_time=7.0,
        cause="write failed:\t[Errno 6]\nDevice not configured",
    )

    assert sink.lines[-1] == (
        "2.0\tapparatus_disconnected\twrite\t2.5\t7.0\t"
        "write failed:\\t[Errno 6]\\nDevice not configured"
    )
    log = read_log(path, on_unknown="error")
    assert [type(e).__name__ for e in log.events] == ["ResponseEvent"]
    last = log.raw_records[-1]
    assert (last.timestamp, last.type) == (2.0, EVENT_TYPE_APPARATUS_DISCONNECTED)
    assert last.args == {
        "operation": "write",
        "host_time": 2.5,
        "device_time": 7.0,
        "cause": "write failed:\t[Errno 6]\nDevice not configured",
    }


def test_device_time_is_absent_when_nothing_arrived(tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path, codebook=APPARATUS_CODEBOOK)
    sink.write_apparatus_disconnected(timestamp=2.0, operation="read", host_time=2.0, cause="gone")

    assert sink.lines[-1] == "2.0\tapparatus_disconnected\tread\t2.0\t-\tgone"
    assert read_log(path).raw_records[-1].args["device_time"] is None


def test_a_header_that_does_not_declare_it_refuses_the_line(tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    sink = _sink(path)
    before = path.read_bytes()

    with pytest.raises(ValueError, match="apparatus_disconnected"):
        sink.write_apparatus_disconnected(
            timestamp=2.0, operation="read", host_time=2.0, cause="gone"
        )
    assert path.read_bytes() == before
    assert b"apparatus_disconnected" not in before


def test_header_first(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="write_header"):
        OklSink(tmp_path / "s.txt").write_apparatus_disconnected(
            timestamp=2.0, operation="read", host_time=2.0, cause="gone"
        )


@pytest.mark.parametrize("name", ["docs/en/format.md", "docs/ja/format.md"])
def test_documented_declaration_matches_the_writer(name: str, tmp_path: Path) -> None:
    path = tmp_path / "s.txt"
    _sink(path, codebook=APPARATUS_CODEBOOK)
    (declared,) = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if EVENT_TYPE_APPARATUS_DISCONNECTED in line
    ]
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    assert declared in text.splitlines()
