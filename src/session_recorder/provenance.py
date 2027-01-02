"""Header metadata that says which software and which seeds made a log.

The names are those of OperantKitLog ``spec/header.md`` section 5.1.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from importlib import metadata as installed
from typing import Any

__all__ = ["Provenance", "installed_versions", "provenance", "read_provenance"]

_VERSION = "version."
_SEED = "seed"
_SCHEDULE_SEED = "schedule_seed"
_REQUIREMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class Provenance:
    """What a log says about its origin. An absent fact is ``None`` or missing."""

    versions: dict[str, str] = field(default_factory=dict)
    seed: int | None = None
    schedule_seed: int | None = None


def installed_versions(*packages: str) -> dict[str, str | None]:
    """Return the versions of ``packages`` and of all that they require.

    The names are those of the distributions, in lower case with ``-``. The
    optional extras of a package are not followed: name the packages that they
    bring. One that is not installed has the version ``None``.
    """
    versions: dict[str, str | None] = {}
    pending = list(packages)
    while pending:
        name = re.sub(r"[-_.]+", "-", pending.pop()).lower()
        if name in versions:
            continue
        try:
            distribution = installed.distribution(name)
        except installed.PackageNotFoundError:
            versions[name] = None
            continue
        versions[name] = distribution.version
        pending.extend(_required(distribution))
    return dict(sorted(versions.items()))


def _required(distribution: installed.Distribution) -> Iterator[str]:
    for requirement in distribution.requires or ():
        match = _REQUIREMENT_NAME.match(requirement)
        if match and "extra ==" not in requirement:
            yield match.group()


def provenance(
    versions: Mapping[str, str | None] | None = None,
    *,
    seed: int | None = None,
    schedule_seed: int | None = None,
) -> dict[str, str | int]:
    """Return the ``metadata`` entries for the given versions and seeds.

    ``versions`` maps the name of a distribution to its version; a ``None``
    version (not installed) is left out. Pass a seed only when the session
    draws from it.
    """
    entries: dict[str, str | int] = {}
    if seed is not None:
        entries[_SEED] = seed
    if schedule_seed is not None:
        entries[_SCHEDULE_SEED] = schedule_seed
    for name, version in sorted((versions or {}).items()):
        if version is not None:
            entries[_VERSION + name] = version
    return entries


def read_provenance(metadata: Mapping[str, Any]) -> Provenance:
    """Return what the ``metadata`` of a log says.

    Nothing is filled in; a value of another type than the format gives
    counts as absent.
    """
    return Provenance(
        versions={
            key[len(_VERSION) :]: value
            for key, value in metadata.items()
            if key.startswith(_VERSION) and isinstance(value, str)
        },
        seed=_integer(metadata.get(_SEED)),
        schedule_seed=_integer(metadata.get(_SCHEDULE_SEED)),
    )


def _integer(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
