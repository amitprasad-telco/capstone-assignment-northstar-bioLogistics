"""Errors the back-office systems raise. They describe system failures, never business-rule decisions."""


class BackOfficeError(Exception):
    code = "BACKOFFICE_ERROR"


class NotFound(BackOfficeError, KeyError):
    code = "NOT_FOUND"

    def __str__(self):
        return self.args[0] if self.args else "not found"


class InvalidRequest(BackOfficeError, ValueError):
    code = "INVALID_REQUEST"


class PermissionDenied(BackOfficeError, PermissionError):
    code = "PERMISSION_DENIED"
