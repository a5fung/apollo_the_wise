"""`safe_err` - the ONE never-raises `Type: one-line message` formatter for log lines and alarms.
Users: ep_detector (#736 prev-close fill), broker/order_manager (`_safe_err` is this function),
broker/drawdown_breaker (the read-failure alarm)."""
from __future__ import annotations


def safe_err(exc: BaseException, cap: int = 200) -> str:
    """`Type: one-line message`, capped. NEVER raises - an exception whose own `__str__` raises
    must not take a log line down with it."""
    try:
        return f"{type(exc).__name__}: {' '.join(str(exc).split())[:cap]}"
    except Exception:  # loud-ok: reporting ANOTHER failure; a hostile __str__ degrades to the type name
        return f"{type(exc).__name__}: <unprintable>"
