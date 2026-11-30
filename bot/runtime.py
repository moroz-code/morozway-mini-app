"""Process-local runtime flags for truthful readiness reporting."""

_polling_active = False


def set_polling_active(active: bool) -> None:
    global _polling_active
    _polling_active = bool(active)


def is_polling_active() -> bool:
    return _polling_active
