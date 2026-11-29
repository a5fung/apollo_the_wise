"""One never-raises `Type: one-line message` formatter for log lines (hoisted 2026-11-28 from the
#736 prev-close fill's `_safe_exc`, which copied broker/order_manager.py::_safe_err)."""
from __future__ import annotations


def safe_err(exc: BaseException, cap: int = 200) -> str:
    """`Type: one-line message`, capped. NEVER raises - an exception whose own `__str__` raises
    must not take a log line down with it."""
    try:
        return f"{type(exc).__name__}: {' '.join(str(exc).split())[:cap]}"
    except Exception:  # loud-ok: reporting ANOTHER failure; a hostile __str__ degrades to the type name
        return f"{type(exc).__name__}: <unprintable>"
