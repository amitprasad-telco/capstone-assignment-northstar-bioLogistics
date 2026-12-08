class Refused(Exception):
    """A guardrail, control or approver said no. Carries the rules checked and who should take it instead."""

    def __init__(self, message, rules=None, route_to=None, data=None):
        super().__init__(message)
        self.rules, self.route_to, self.data = rules or [], route_to or [], data or {}
