"""Exact numeric tokens shared by bank templates. Currency is matched separately."""

import re

_GROUPS = "|".join(rf"(?:{space}[0-9]{{3}}){{1,4}}" for space in " \u00a0\u202f")
# No capture groups: templates embed this fragment in their own expressions.
NUMBER = (
    r"(?:[1-9][0-9]{0,2}(?:,[0-9]{3}){1,4}(?:\.[0-9]{1,2})?|"
    r"[1-9][0-9]{0,2}(?:\.[0-9]{3}){1,4}(?:,[0-9]{1,2})?|"
    rf"[1-9][0-9]{{0,2}}(?:{_GROUPS})(?:[.,][0-9]{{1,2}})?|"
    r"(?:0|[1-9][0-9]{0,15})(?:[.,][0-9]{1,2})?)"
)


def canonical(raw: str, *, grouping: str | None = None, limit: int = 15) -> str:
    """Validate before removing separators; never round or infer a lone grouping mark."""
    if not re.fullmatch(NUMBER, raw):
        raise ValueError("invalid amount")
    fraction = re.search(r"[.,]([0-9]{1,2})$", raw)
    whole = raw[: fraction.start()] if fraction else raw
    marks = [c for c in whole if not c.isdigit()]
    if not fraction and len(marks) == 1 and marks[0] in ".," and marks[0] != grouping:
        raise ValueError("ambiguous amount")
    digits = whole.replace(marks[0], "") if marks else whole
    cents = fraction[1].ljust(2, "0") if fraction else "00"
    if len(digits) > limit or (digits == "0" and cents == "00"):
        raise ValueError("invalid amount")
    return f"{digits}.{cents}"


def compact(text: str) -> str:
    """Flatten layout whitespace without rewriting potential numeric group separators."""
    return re.sub(
        r"(?<=[0-9])(\s+)(?=[0-9]{3}(?![0-9]))|\s+", lambda m: m[1] or " ", text
    ).strip()
