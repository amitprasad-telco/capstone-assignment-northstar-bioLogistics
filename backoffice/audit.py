"""Audit trail kept by the back office itself: every service call and every change, with who made it."""
import copy
import functools
import inspect
from datetime import timedelta

from .errors import BackOfficeError, InvalidRequest


class Session:
    """Who is signed in, the system clock, and the shared audit trail."""

    def __init__(self, user, clock):
        self.user = user
        self._clock = clock
        self._tick = 0
        self.calls = []
        self.changes = []

    def now(self):
        self._tick += 1
        return (self._clock + timedelta(seconds=self._tick)).isoformat()

    def today(self):
        return self._clock.date().isoformat()

    @property
    def user_id(self):
        return self.user["staff_id"]

    def record_change(self, system, op, **details):
        entry = {"seq": len(self.changes) + 1, "at": self.now(), "system": system, "op": op,
                 "by": self.user_id, **details}
        self.changes.append(entry)
        return entry


def service(kind):
    """Marks a public back-office service. Logs the call, returns a copy so callers never hold live state."""

    def wrap(fn):
        @functools.wraps(fn)
        def inner(self, *args, **kwargs):
            session = self._session
            entry = {"seq": len(session.calls) + 1, "at": session.now(), "system": self.SYSTEM,
                     "service": fn.__name__, "kind": kind, "by": session.user_id,
                     "args": copy.deepcopy(kwargs if not args else {"_args": list(args), **kwargs}), "ok": True}
            session.calls.append(entry)
            try:
                try:
                    signature.bind(self, *args, **kwargs)
                except TypeError as e:
                    raise InvalidRequest(f"{fn.__name__}: {e}") from None
                return copy.deepcopy(fn(self, *args, **kwargs))
            except BackOfficeError as e:
                entry.update(ok=False, error=e.code, message=str(e))
                raise

        signature = inspect.signature(fn)
        inner.service_kind = kind
        return inner

    return wrap
