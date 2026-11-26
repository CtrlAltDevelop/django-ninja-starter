"""Every refusal this app makes, with the HTTP status it carries."""


class FlagError(Exception):
    """Something a caller asked for that this app will not do."""

    status = 400


class FlagNotFound(FlagError, LookupError):
    status = 404


class StaffOnly(FlagError):
    status = 403
