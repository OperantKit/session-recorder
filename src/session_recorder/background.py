"""An :class:`~session_recorder.OklSink` that does not wait for the disk.

``OklSink`` returns once the line is in the file. On a busy disk that takes
up to seconds, and a program that reads responses and delivers reinforcers
in the same thread is late by as much. :class:`BackgroundOklSink` hands the
lines to a thread of its own instead.
"""

from __future__ import annotations

import atexit
import contextlib
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType

from .sink import OklSink


class BackgroundOklSink(OklSink):
    """Write the same file as :class:`OklSink`, from a thread of its own.

    No method waits for a write. A line is in the file shortly after the
    call, or after the disk takes writes again; a process that is killed
    loses the lines that were still waiting, which ``OklSink`` does not.

    When writing fails (a full disk, a volume that is gone), the lines are
    kept and written later, in order, and the caller is not interrupted.
    :meth:`close` must be called at the end: it waits for the last line and
    raises if some could not be written. The sink is a context manager that
    does so. A program that ends without it closes the sink on its way out,
    unless it is killed.

    Parameters
    ----------
    output_path:
        As in :class:`OklSink`. A path that cannot be opened is refused by
        :meth:`write_header`, in the caller's thread.
    on_failure:
        Called with the error when writing begins to fail.
    on_recovery:
        Called when everything that was kept has been written after that.
    retry_interval:
        Seconds between two attempts while writing fails.
    give_up_after:
        Seconds for which :meth:`close` goes on trying while writing fails.
        A write that does not return is waited for without a limit.

    Both callbacks run in the writing thread; what they raise is ignored.
    """

    def __init__(
        self,
        output_path: str | Path,
        *,
        on_failure: Callable[[Exception], None] | None = None,
        on_recovery: Callable[[], None] | None = None,
        retry_interval: float = 1.0,
        give_up_after: float = 5.0,
    ) -> None:
        super().__init__(output_path)
        self._on_failure = on_failure
        self._on_recovery = on_recovery
        self._retry_interval = retry_interval
        self._give_up_after = give_up_after
        self._changed = threading.Condition()  # guards the two below
        self._waiting: list[bytes] = []
        self._give_up_at: float | None = None  # set by close()
        self._unwritten: tuple[int, Exception] | None = None  # set as the thread ends
        self._thread: threading.Thread | None = None

    def __enter__(self) -> BackgroundOklSink:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Wait until every line is in the file; nothing is taken afterwards.

        Raises :class:`OSError` with the number of lines that could not be
        written, once. They are still in :attr:`lines`.
        """
        atexit.unregister(self.close)
        with self._changed:
            if self._give_up_at is None:
                self._give_up_at = time.monotonic() + self._give_up_after
            self._changed.notify()
        while self._thread is not None and self._thread.is_alive():
            self._thread.join(0.1)  # a limit, so that Ctrl-C works on Windows too
        if self._unwritten is None:
            return
        (count, error), self._unwritten = self._unwritten, None
        reason = getattr(error, "strerror", None) or str(error)
        lines = "1 line was" if count == 1 else f"{count} lines were"
        raise OSError(
            getattr(error, "errno", None),
            f"{reason}; {lines} not written",
            str(self.output_path),
        ) from error

    def _begin(self, text: str) -> None:
        with self.output_path.open("ab"):  # say now if that is not possible
            pass
        self._write(text)
        self._thread = threading.Thread(target=self._run, name="okl-writer", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    def _write(self, text: str) -> None:
        data = text.encode("utf-8")
        with self._changed:
            if self._give_up_at is not None:
                raise RuntimeError("BackgroundOklSink: the sink is closed")
            self._waiting.append(data)
            self._changed.notify()

    # --- the writing thread --------------------------------------------------

    def _run(self) -> None:
        rest = b""
        failing = False
        while True:
            with self._changed:
                while not (rest or self._waiting or self._give_up_at is not None):
                    self._changed.wait()
                rest += b"".join(self._waiting)
                self._waiting.clear()
            if not rest:
                return
            written, error = self._append_bytes(rest)
            rest = rest[written:]
            if error is not None:
                if not failing and self._on_failure is not None:
                    with contextlib.suppress(Exception):
                        self._on_failure(error)
                failing = True
                if not self._wait_to_retry():
                    with self._changed:
                        rest += b"".join(self._waiting)
                    if rest:
                        self._unwritten = (rest.count(b"\n"), error)
                    return
            elif failing:
                failing = False
                if self._on_recovery is not None:
                    with contextlib.suppress(Exception):
                        self._on_recovery()

    def _append_bytes(self, data: bytes) -> tuple[int, Exception | None]:
        """Append ``data`` and return how much of it is in the file.

        The file is unbuffered so that this is known when a write fails, and
        the next attempt goes on in the middle of a torn line.
        """
        written = 0
        try:
            with self.output_path.open("ab", buffering=0) as file:
                while written < len(data):
                    n = file.write(data[written:])
                    if not n:
                        raise OSError("the file takes no more bytes")
                    written += n
        except Exception as exc:  # the lines must outlive whatever it is
            return written, exc
        return written, None

    def _wait_to_retry(self) -> bool:
        """Wait for the next attempt; false if there is to be none."""
        retry_at = time.monotonic() + self._retry_interval
        with self._changed:
            while (now := time.monotonic()) < retry_at:
                if self._give_up_at is not None and now >= self._give_up_at:
                    break
                ends = retry_at if self._give_up_at is None else min(retry_at, self._give_up_at)
                self._changed.wait(ends - now)  # new lines wake it early
            return self._give_up_at is None or time.monotonic() < self._give_up_at
