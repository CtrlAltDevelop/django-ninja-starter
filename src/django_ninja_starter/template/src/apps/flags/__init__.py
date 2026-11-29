"""Feature flags: a global switch, per-user overrides and a percentage rollout.

    from apps.flags import is_enabled
    if is_enabled("new-checkout", request.user): ...

Imported lazily, as ``apps.club.track`` is, so another app may call this
unconditionally: it answers ``False`` when the flags app is not installed.
"""

from typing import Any

__all__ = ["is_enabled"]


def is_enabled(key: str, user: Any = None) -> bool:
    """Whether ``key`` is on for ``user``. See :func:`apps.flags.services.is_enabled`."""
    from django.apps import apps

    if not apps.is_installed("apps.flags"):
        return False
    from apps.flags.services import is_enabled as _is_enabled

    return _is_enabled(key, user)
