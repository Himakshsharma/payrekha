"""Money is always an integer number of paise. This module only formats it."""


def format_inr(paise: int) -> str:
    """Format paise with Indian digit grouping: 12000000 -> ₹1,20,000."""
    sign = "-" if paise < 0 else ""
    rupees, rest = divmod(abs(paise), 100)
    digits = str(rupees)
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    text = ",".join([*groups, tail])
    return f"{sign}₹{text}" + (f".{rest:02d}" if rest else "")
