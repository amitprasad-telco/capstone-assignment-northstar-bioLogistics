"""Shared helpers for the pretend systems: record lookup and the basic type checks a legacy API performs."""
import re

from .errors import InvalidRequest, NotFound


class System:
    SYSTEM = "system"

    def __init__(self, session, snapshot):
        self._session = session
        self._data = snapshot

    @staticmethod
    def _get(table, key, label):
        if not isinstance(key, str) or not key.strip():
            raise InvalidRequest(f"{label} id is required")
        if key not in table:
            raise NotFound(f"{label} {key} not found")
        return table[key]


def require_str(name, value, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f"{name} must be a non-empty string")
    return value.strip()


def require_number(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidRequest(f"{name} must be a number")
    return float(value)


def require_int(name, value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRequest(f"{name} must be an integer")
    return value


def require_bool(name, value):
    if not isinstance(value, bool):
        raise InvalidRequest(f"{name} must be true or false")
    return value


def name_search(records, field, text, limit=20):
    """A system search box: records whose `field` contains any word of `text` (2+ characters)."""
    words = [w for w in re.findall(r"[a-z0-9]+", require_str("text", text).lower()) if len(w) > 1]
    hits = [r for r in records if any(w in r[field].lower() for w in words)]
    return hits[:limit]
