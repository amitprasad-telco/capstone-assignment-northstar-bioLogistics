"""Pretend Zendesk portal + shared Ops mailbox. Ticket and email text is customer-written and unverified."""
from .audit import service
from .base import System


class Inbox(System):
    SYSTEM = "inbox"

    @service("READ")
    def list_tickets(self):
        return [{"ticket_id": t["ticket_id"], "timestamp": t["timestamp"], "channel": t["channel"],
                 "subject": t["subject"]} for t in self._data.tickets.values()]

    @service("READ")
    def get_ticket(self, ticket_id):
        return self._get(self._data.tickets, ticket_id, "ticket")

    @service("READ")
    def list_emails(self):
        return [{"file_name": e["file_name"], "from": e["from"], "subject": e["subject"]}
                for e in self._data.emails.values()]

    @service("READ")
    def get_email(self, file_name):
        return self._get(self._data.emails, file_name, "email")
