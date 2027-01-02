"""Versions and seeds in the header (OperantKitLog spec/header.md 5.1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from session_recorder import (
    OklSink,
    Provenance,
    installed_versions,
    provenance,
    read_log,
    read_provenance,
)


def _round_trip(path: Path, metadata: dict) -> dict:
    sink = OklSink(path)
    sink.write_header(
        session_name="s", clock_type="ManualClock", session_start=0.0, metadata=metadata
    )
    return read_log(path).meta.metadata


def test_written_names_and_values(tmp_path: Path) -> None:
    entries = provenance(
        {"b-pkg": "2.0", "a_pkg": "1.0rc1", "absent": None}, seed=0, schedule_seed=7
    )
    assert entries == {
        "seed": 0,
        "schedule_seed": 7,
        "version.a_pkg": "1.0rc1",
        "version.b-pkg": "2.0",
    }
    log = tmp_path / "log.okl"
    read = _round_trip(log, {"dsl": "VI 10-s", **entries})
    assert '#   version.a_pkg = "1.0rc1"\n' in log.read_text(encoding="utf-8")
    assert read_provenance(read) == Provenance({"a_pkg": "1.0rc1", "b-pkg": "2.0"}, 0, 7)


def test_absent_facts_stay_absent(tmp_path: Path) -> None:
    assert provenance() == {}
    assert read_provenance(_round_trip(tmp_path / "old.okl", {"dsl": "FR 3"})) == Provenance()


def test_values_of_another_type_count_as_absent() -> None:
    assert read_provenance({"seed": "1", "schedule_seed": True, "version.x": 2}) == Provenance()


def test_versions_of_a_package_and_of_what_it_requires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, version, requires in (
        (
            "Root_Pkg",
            "1.0",
            ["needed.pkg>=2; python_version>'3'", "missing", 'only-extra; extra == "x"'],
        ),
        ("needed-pkg", "2.1", ["root-pkg"]),
        ("only-extra", "9", []),
    ):
        info = tmp_path / f"{name.replace('-', '_')}-{version}.dist-info"
        info.mkdir()
        lines = [f"Name: {name}", f"Version: {version}", *(f"Requires-Dist: {r}" for r in requires)]
        (info / "METADATA").write_text("Metadata-Version: 2.1\n" + "\n".join(lines) + "\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    found = installed_versions("root.pkg")
    assert found == {"missing": None, "needed-pkg": "2.1", "root-pkg": "1.0"}
    assert provenance(found) == {"version.needed-pkg": "2.1", "version.root-pkg": "1.0"}
