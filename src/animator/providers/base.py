"""Free-first provider selection.

Every stage (script, tts, visual, image) declares a preference order in
config.yaml. We walk that order and pick the first provider that reports it is
`available()` — i.e. its API key is set, or it's a free provider that needs
nothing. This is how "always try free first, fall back to paid" is enforced in
one place.
"""

from __future__ import annotations

import logging
from typing import Protocol, Sequence, TypeVar

log = logging.getLogger("animator")


class Provider(Protocol):
    name: str

    def available(self) -> bool:
        ...


P = TypeVar("P", bound=Provider)


def select(stage: str, candidates: dict[str, P], order: Sequence[str]) -> P:
    """Return the first available provider in `order`, or raise."""
    tried = []
    for key in order:
        prov = candidates.get(key)
        if prov is None:
            continue
        tried.append(key)
        if prov.available():
            log.info("[%s] using provider: %s", stage, prov.name)
            return prov
        log.debug("[%s] skipping unavailable provider: %s", stage, key)
    raise RuntimeError(
        f"No available provider for stage '{stage}'. Tried: {tried or list(candidates)}"
    )
