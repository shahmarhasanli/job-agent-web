"""Numbers in a text, written the same way so they can be compared."""

import re

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def plain(number: str) -> str:
    """12,000 and 12000 are one."""
    return re.sub(r"[.,](?=\d{3}\b)", "", number).replace(",", ".")


def plain_numbers(text: str) -> list[str]:
    return [plain(n) for n in NUMBER.findall(text)]
