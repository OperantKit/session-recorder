"""``BackgroundOklSink``: a slow or failing disk does not hold up the caller."""

from __future__ import annotations

import errno
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from session_recorder import BackgroundOklSink, EventSink, OklSink, ResponseEvent, read_log

STALL_S = 0.5


class Disk:
    """Stands in for the disk below ``Path.open`` of one file."""

    def __init__(self, path: Path, real_open) -> None:
        self.path = path
        self.stall = 0.0
        self.error: OSError | None = None
        self.room: int | None = None  # bytes that still fit
        self.tries = 0
        self._real_open = real_open

    def open(self, path: Path, mode: str = "r", *args, **kwargs):
        file = self._real_open(path, mode, *args, **kwargs)
        return _File(self, file) if path == self.path and "a" in mode else file


class _File:
    def __init__(self, disk: Disk, file) -> None:
        self._disk, self._file = disk, file

    def __enter__(self) -> _File:
        return self

    def __exit__(self, *_: object) -> None:
        self._file.close()

    def write(self, data) -> int:
        disk = self._disk
        disk.tries += 1
        time.sleep(disk.stall)
        if disk.error is not None:
            raise disk.error
        if disk.room is not None:
            if disk.room == 0:
                raise OSError(errno.ENOSPC, "No space left on device")
            data = data[: disk.room]
            disk.room -= len(data)
        return self._file.write(data)


@pytest.fixture
def disk(tmp_log: Path, monkeypatch: pytest.MonkeyPatch) -> Disk:
    found = Disk(tmp_log, Path.open)
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: found.open(self, *a, **k))
    return found


def _begin(sink: OklSink) -> None:
    sink.write_header(session_name="s", clock_type="monotonic", session_start=0.0)


def _respond(sink: OklSink, n: int, first: int = 1) -> None:
    for i in range(first, first + n):
        sink.emit(ResponseEvent(id=i, timestamp=float(i)))


def _ids(path: Path) -> list[int]:
    return [e.id for e in read_log(path, on_unknown="error").events]


def _until(condition, timeout: float = 5.0) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def test_is_an_event_sink(tmp_log: Path) -> None:
    with BackgroundOklSink(tmp_log) as sink:
        assert isinstance(sink, EventSink)


def test_the_file_is_the_one_oklsink_writes(tmp_path: Path) -> None:
    plain = OklSink(tmp_path / "plain.txt")
    background = BackgroundOklSink(tmp_path / "background.txt")
    for sink in (plain, background):
        _begin(sink)
        sink.write_phase_enter(timestamp=0.0, label="基線", context={"a": 1})
        _respond(sink, 100)
        sink.write_phase_exit(timestamp=101.0, label="基線")
    background.close()
    assert background.output_path.read_bytes() == plain.output_path.read_bytes()
    assert background.lines == plain.lines


def test_a_disk_that_stalls_does_not_hold_up_the_caller(tmp_log: Path, disk: Disk) -> None:
    disk.stall = STALL_S
    sink = BackgroundOklSink(tmp_log)
    started = time.monotonic()
    _begin(sink)
    _respond(sink, 50)
    assert time.monotonic() - started < STALL_S / 2
    sink.close()  # waits for the disk
    assert _ids(tmp_log) == list(range(1, 51))


def test_lines_reach_the_file_without_close(tmp_log: Path) -> None:
    sink = BackgroundOklSink(tmp_log)
    _begin(sink)
    _respond(sink, 3)
    _until(lambda: tmp_log.read_text().count("\tresponse\t") == 3)
    sink.close()


def test_a_path_that_cannot_be_opened_is_refused_at_the_header(tmp_path: Path) -> None:
    gone = tmp_path / "gone"
    with BackgroundOklSink(gone / "x.txt") as sink, pytest.raises(FileNotFoundError):
        gone.rmdir()
        _begin(sink)
    taken = tmp_path / "taken.txt"
    taken.write_text("x")
    with BackgroundOklSink(taken) as sink, pytest.raises(RuntimeError, match="non-empty"):
        _begin(sink)
    assert taken.read_text() == "x"


def test_lines_are_kept_while_the_disk_is_full(tmp_log: Path, disk: Disk) -> None:
    failures: list[Exception] = []
    recovered = threading.Event()
    sink = BackgroundOklSink(
        tmp_log, on_failure=failures.append, on_recovery=recovered.set, retry_interval=0.01
    )
    _begin(sink)
    _respond(sink, 5)
    _until(lambda: tmp_log.read_text().count("\tresponse\t") == 5)
    disk.room = 7  # the next line is torn
    _respond(sink, 5, first=6)
    _until(lambda: disk.tries > 20)
    assert not recovered.is_set()
    assert [e.errno for e in failures] == [errno.ENOSPC]  # told once
    disk.room = None
    assert recovered.wait(5)
    _respond(sink, 5, first=11)
    sink.close()
    assert _ids(tmp_log) == list(range(1, 16))


def test_close_raises_when_lines_could_not_be_written(tmp_log: Path, disk: Disk) -> None:
    sink = BackgroundOklSink(tmp_log, retry_interval=0.02, give_up_after=0.0)
    _begin(sink)
    _respond(sink, 2)
    _until(lambda: tmp_log.read_text().count("\tresponse\t") == 2)
    disk.error = OSError(errno.EIO, "Input/output error")
    _respond(sink, 3, first=3)
    _until(lambda: disk.tries > 5)
    _respond(sink, 2, first=6)  # these come while writing fails
    with pytest.raises(OSError, match="5 lines were not written") as caught:
        sink.close()
    assert caught.value.errno == errno.EIO
    sink.close()  # said once
    assert _ids(tmp_log) == [1, 2]
    assert sum("\tresponse\t" in line for line in sink.lines) == 7  # still at hand


def test_a_callback_that_fails_loses_no_line(tmp_log: Path, disk: Disk) -> None:
    def fail(_: Exception) -> None:
        raise ValueError("I/O operation on closed file")

    sink = BackgroundOklSink(tmp_log, on_failure=fail, retry_interval=0.01)
    disk.error = OSError(errno.EIO, "Input/output error")
    _begin(sink)
    _respond(sink, 2)
    _until(lambda: disk.tries > 3)
    disk.error = None
    sink.close()
    assert _ids(tmp_log) == [1, 2]


def test_nothing_is_taken_after_close(tmp_log: Path) -> None:
    sink = BackgroundOklSink(tmp_log)
    _begin(sink)
    sink.close()
    before = sink.lines
    with pytest.raises(RuntimeError, match="closed"):
        _respond(sink, 1)
    assert sink.lines == before


@pytest.mark.parametrize(
    "ending",
    ["", "sink.close()", "raise RuntimeError", "raise KeyboardInterrupt", "raise SystemExit(3)"],
)
def test_every_line_is_in_the_file_however_the_program_ends(tmp_log: Path, ending: str) -> None:
    program = textwrap.dedent(
        f"""
        import time
        from pathlib import Path
        from session_recorder import BackgroundOklSink, ResponseEvent
        real = Path.open
        def slow(self, *args, **kwargs):
            time.sleep(0.2)
            return real(self, *args, **kwargs)
        sink = BackgroundOklSink({str(tmp_log)!r})
        sink.write_header(session_name="s", clock_type="monotonic", session_start=0.0)
        Path.open = slow
        for i in range(1, 201):
            sink.emit(ResponseEvent(id=i, timestamp=float(i)))
        {ending}
        """
    )
    subprocess.run([sys.executable, "-c", program], capture_output=True, timeout=30)
    assert _ids(tmp_log) == list(range(1, 201))
