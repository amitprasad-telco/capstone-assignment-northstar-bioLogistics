"""Pretend HR / ops staff directory: roles, authority limits, availability, and the cover rota.

Availability comes from the staff export. The cover rota (who covers for whom, from when, until when) is seeded
from MEMO-2026-11 and answered against the system date, so an expired cover is never returned.
"""
from .audit import service
from .base import System, name_search, require_str
from .errors import NotFound


class StaffDirectory(System):
    SYSTEM = "staff_directory"

    @service("READ")
    def get_staff(self, staff_id):
        return self._get(self._data.staff, staff_id, "staff")

    @service("READ")
    def list_staff(self, role=None, hub=None, availability_status=None):
        return [s for s in self._data.staff.values()
                if (role is None or s["role"] == role)
                and (hub is None or s["primary_hub"] == hub)
                and (availability_status is None or s["availability_status"] == availability_status)]

    @service("READ")
    def search_staff(self, text):
        """Directory search box (by full name)."""
        return name_search(list(self._data.staff.values()), "full_name", text)

    @service("READ")
    def list_covers(self):
        """Cover arrangements in effect today (system date within from_date..until_date)."""
        today = self._session.today()
        return [c for c in self._data.cover if c["from_date"] <= today <= c["until_date"]]

    @service("READ")
    def get_cover(self, staff_id):
        """Who covers this person today. NotFound when there is no cover in effect."""
        staff_id = require_str("staff_id", staff_id)
        self._get(self._data.staff, staff_id, "staff")
        today = self._session.today()
        for c in self._data.cover:
            if c["staff_id"] == staff_id and c["from_date"] <= today <= c["until_date"]:
                return c
        raise NotFound(f"no cover in effect for {staff_id} on {today}")
