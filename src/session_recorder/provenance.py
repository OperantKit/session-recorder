"""Header metadata that says which software and which seeds made a log.

The names are those of OperantKitLog ``spec/header.md`` section 5.1.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Provenance", "provenance", "read_provenance"]

_VERSION = "version."
_SEED = "seed"
_SCHEDULE_SEED = "schedule_seed"


@dataclass(frozen=True)
class Provenance:
    """What a log says about its origin. An absent fact is ``None`` or missing."""

    versions: dict[str, str] = field(default_factory=dict)
    seed: int | None = None
    schedule_seed: int | None = None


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
