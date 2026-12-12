"""UTF-8 console output for Lean source on Windows cp1252 runners."""

from __future__ import annotations

import sys


def configure_stdio() -> None:
    """Switch standard streams to UTF-8 when the host console allows it.

    Lean benchmarks contain characters such as ``¬``, ``∀``, and ``≠``.
    A Windows runner whose console is cp1252 raises ``UnicodeEncodeError``
    if those characters are printed. Reconfiguring is a no-op when the
    stream has no ``reconfigure`` method or refuses the change.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue


def stdout_is_utf8() -> bool:
    """Return True when stdout can carry non-ASCII Lean source unchanged."""
    encoding = (getattr(sys.stdout, "encoding", None) or "").lower().replace("-", "")
    return encoding in {"utf8", "utf_8"}


def encode_for_stdio(text: str, encoding: str | None = None) -> str:
    """Encode ``text`` so a later ``print`` cannot raise ``UnicodeEncodeError``."""
    chosen = encoding or getattr(sys.stdout, "encoding", None) or "utf-8"
    return text.encode(chosen, errors="backslashreplace").decode(chosen, errors="replace")


def emit(text: str = "") -> None:
    """Print one line, falling back to ASCII escapes if UTF-8 is unavailable."""
    configure_stdio()
    print(encode_for_stdio(text), flush=True)
