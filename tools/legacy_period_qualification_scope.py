"""V48 scoped memoization of pure, repeated offline historical review proofs.

Never enables caching for normal V34–V47 qualification. The opt-in scope is
local to one call context, bound to specific source/queue objects, and checks
their complete canonical bytes at exit. Cached values are deep-copied both
when recorded and returned; no mutable public result is ever shared.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from hashlib import sha256

from tools.build_legacy_period_private_review_queue import canonical_bytes

_active: ContextVar[dict | None] = ContextVar("legacy_period_v48_scope", default=None)


def _sha(obj: object) -> str:
    return sha256(canonical_bytes(obj)).hexdigest()


@contextmanager
def qualification_scope(source: dict, queue: dict):
    scope = {"source": source, "queue": queue, "source_sha": _sha(source),
             "queue_sha": _sha(queue), "cache": {}}
    token = _active.set(scope)
    try:
        yield
    finally:
        _active.reset(token)
        if _sha(source) != scope["source_sha"] or _sha(queue) != scope["queue_sha"]:
            raise ValueError("BLOCKED=V48_FROZEN_INPUT_MUTATED")


def cached(kind: str, source: dict, queue: dict, key: tuple):
    scope = _active.get()
    if scope is None or scope["source"] is not source or scope["queue"] is not queue:
        return None
    value = scope["cache"].get((kind, key))
    return deepcopy(value) if value is not None else None


def remember(kind: str, source: dict, queue: dict, key: tuple, result: dict):
    scope = _active.get()
    if scope is not None and scope["source"] is source and scope["queue"] is queue:
        scope["cache"][(kind, key)] = deepcopy(result)
    return result
