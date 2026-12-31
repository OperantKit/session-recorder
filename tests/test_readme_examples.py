"""Execute every ```python block in the READMEs and docs pages and compare what it prints with its comments.

Blocks of one page run in order in a shared namespace (later blocks reuse the
imports of earlier ones) inside a temporary directory (examples write files).

The READMEs of the OperantKitLog specification, which show this package reading
a conformance file, are executed the same way from the root of that repo. They
are skipped if OperantKitLog is not checked out next to this repo.
"""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
READMES = ("README.md", "README.ja.md")
PAGES = tuple(
    f"docs/{lang}/{page}.md" for lang in ("en", "ja") for page in ("medpc",)
)
_BLOCK = re.compile(r"```python\n(.*?)```", re.DOTALL)


def _spec_repo() -> Path | None:
    """Locate the ``OperantKitLog`` checkout by walking up from this test file."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "OperantKitLog"
        if (candidate / "spec" / "conformance").is_dir():
            return candidate
    return None


_SPEC_REPO = _spec_repo()


def _blocks(page: Path) -> list[str]:
    return _BLOCK.findall(page.read_text(encoding="utf-8"))


def _documented_output(code: str) -> list[str]:
    """Output lines a README block documents in the comments of its ``print`` lines."""

    def clean(comment: str) -> str:
        return comment.split(" — ")[0].rstrip()  # drop a trailing " — note"

    expected: list[str] = []
    lines = code.splitlines()
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("print("):
            continue
        _, same_line, comment = line.partition("  # ")
        if same_line:  # print(x)  # X
            expected.append(clean(comment))
            continue
        for nxt in lines[i + 1 :]:  # comment lines directly below the print
            if nxt.startswith("#  ") and expected:  # "#" + 2 spaces: continues the line above
                expected[-1] += " " + clean(nxt[1:].strip())
            elif nxt.startswith("# "):
                expected.append(clean(nxt[2:]))
            else:
                break
    return expected


def _check_examples(page: Path) -> None:
    """Run the blocks of ``page`` in the current directory and compare the output."""
    blocks = _blocks(page)
    assert blocks
    expected = [line for block in blocks for line in _documented_output(block)]
    assert expected, f"{page} documents no output"
    namespace: dict[str, object] = {}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        for index, block in enumerate(blocks):
            exec(compile(block, f"{page.name}#{index}", "exec"), namespace)
    assert out.getvalue().splitlines() == expected


@pytest.mark.parametrize("name", READMES + PAGES)
def test_readme_examples_run(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _check_examples(ROOT / name)


@pytest.mark.skipif(_SPEC_REPO is None, reason="OperantKitLog is not next to this repo")
@pytest.mark.parametrize("name", READMES)
def test_spec_repo_readme_examples_run(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _SPEC_REPO is not None
    monkeypatch.chdir(_SPEC_REPO)
    _check_examples(_SPEC_REPO / name)
