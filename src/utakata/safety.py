"""The one way text from a repository (a path, a name, a message) reaches a terminal or a report."""

import unicodedata

MAX_SHOWN = 200
_BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}


def _escape(char: str) -> str:
    code = ord(char)
    if code < 0x100:
        return f"\\x{code:02x}"
    return f"\\u{code:04x}" if code < 0x10000 else f"\\U{code:08x}"


def clean(text: str, limit: int = MAX_SHOWN) -> str:
    """Escape control, format and bidi characters and shorten long text."""
    out = []
    for char in text:
        category = unicodedata.category(char)
        if category in {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"} or ord(char) in _BIDI:
            out.append(_escape(char))
        else:
            out.append(char)
    shown = "".join(out)
    if len(shown) > limit:
        return shown[: limit - 1] + "…"
    return shown
