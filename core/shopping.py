"""The shopping list: what the user wants, in their own words.

An entry is a short text such as "rice", "2 ghee" or "milk 1 l". Without a number it means one.
The names of the items come from the bill that the shop signed, never from the agent.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

UNITS = {"kg", "g", "gm", "gram", "l", "ml", "litre", "liter", "m", "w", "mah"}
# Common Hinglish words for things that shops name in English.
ENGLISH = {"chawal": "rice", "doodh": "milk", "cheeni": "sugar", "chini": "sugar",
           "namak": "salt", "chai": "tea", "tel": "oil", "pyaaz": "onion", "pyaz": "onion",
           "tamatar": "tomato", "dahi": "curd", "shahad": "honey", "aam": "mango", "daal": "dal",
           "sabun": "soap", "aata": "atta"}
COUNT = re.compile(r"^\s*(\d{1,3})\s*(?:x|×|\*)?\s+(?=\S)|\s+(?:x|×)\s*(\d{1,3})\s*$", re.I)


@dataclass(frozen=True)
class Wanted:
    text: str
    words: frozenset[str]
    quantity: int


def words(text: str) -> frozenset[str]:
    found = []
    for word in re.findall(r"\d+|[^\W\d_]+", text.lower()):
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-2] if word.endswith("oes") else word[:-1]
        found.append(ENGLISH.get(word, word))
    return frozenset(found)


@lru_cache(maxsize=1024)
def parse(entry: str) -> Wanted:
    text, quantity = entry.strip(), 1
    match = COUNT.search(text)
    if match:
        rest = (text[:match.start()] + text[match.end():]).strip()
        # "5 kg rice" is a size, not five packs.
        is_size = match.group(1) and rest.split()[0].lower().rstrip("s") in UNITS
        if rest and not is_size:
            text, quantity = rest, max(1, int(match.group(1) or match.group(2)))
    return Wanted(entry.strip(), words(text), quantity)


def split(text: str) -> list[str]:
    """Entries from what a person typed: commas, new lines, "and" or "aur"."""
    parts = re.split(r"[,;\n]|\s+(?:and|aur|&)\s+", text)
    return list(dict.fromkeys(part.strip() for part in parts if words(part)))


def unwanted(
    entries: tuple[str, ...], bought: tuple[tuple[str, int], ...], now: tuple[tuple[str, int], ...]
) -> list[str]:
    """What in this bill is not on the list, or is more than the list says.

    ``bought`` and ``now`` hold (item name, quantity). Earlier purchases count.
    """
    wanted = [parse(entry) for entry in entries]
    taken = dict.fromkeys(range(len(wanted)), 0)

    def place(name: str) -> int | None:
        have = words(name)
        return next((i for i, want in enumerate(wanted) if want.words and want.words <= have), None)

    for name, quantity in bought:
        if (index := place(name)) is not None:
            taken[index] += quantity
    problems = []
    for name, quantity in now:
        index = place(name)
        if index is None:
            problems.append(name)
            continue
        taken[index] += quantity
        if taken[index] > wanted[index].quantity:
            problems.append(f"{taken[index]} × {name}")
    return problems
