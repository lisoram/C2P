"""
The reply against this message's facts, before it is shown:

- every number in it is in a fact (`number`); ".25", "0.25" and "0,25" are one number;
- every item id in it (d3, t1, f2) is in a fact (`item_id`);
- a number in a sentence that names items belongs to one of them, or to the whole drawing
  (`pairing`); in a sentence that names none, after no sentence that did, it must not be able
  to belong to two different items (`ambiguous`);
- it does not claim to have changed or saved anything (`claim`): only Accept changes data;
- it is not too long (`too_long`).

An item's id is not a number: the 3 of "d3" is never a value. What is not checked: signs
(+ / -), units, and any statement made without a number or an id.

Unlike the plan chat's check (chat_wording.check) no word is banned: "feed" and "speed" are
terms this assistant has to explain.
"""

import re
from collections.abc import Callable, Iterable

from app.services.assistant import core
from app.services.assistant.core import Fact, Problem

MAX_CHARS = 1500  # the longest reply kept in the chat's history

NUMBER = re.compile(r"\d+(?:[.,]\d+)?|(?<!\d)[.,]\d+")
NUMBER_WORDS = {
    "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
}  # fmt: skip
# "one" is left out: it is mostly not a count ("one of them", "which one")
CLAIM = re.compile(
    r"\bI(?:['’]ve| have)?\s+"
    r"(?:changed|updated|saved|applied|added|removed|deleted|confirmed|fixed)\b"
    r"|\b(?:has|have)\s+been\s+(?:changed|updated|saved|applied|added|removed|deleted|fixed|set)\b",
    re.IGNORECASE,
)
# wording that reads as done, when this message only proposed it (without a proposal the
# same words can simply describe the data)
AS_DONE = re.compile(
    r"\b(?:is|are)\s+now\b|\bnow\s+(?:has|have|is|are|reads|shows)\b|\b(?:is|are)\s+set\s+to\b",
    re.IGNORECASE,
)
PROPOSED = "Proposed, not saved:"  # how a proposal's facts start


def number(token: str) -> str:
    """One way of writing a number: ".25" and "0,250" are "0.25", "30.0" is "30"."""
    whole, _, part = token.replace(",", ".").partition(".")
    whole = whole.lstrip("0") or "0"
    part = part.rstrip("0")
    return f"{whole}.{part}" if part else whole


class Ids:
    """The item ids of the drawing on screen, and how to find them in a sentence. A word that
    looks like one of its ids (same letters, any number) counts as an id, so "d99" is read as
    an item that does not exist, not as the number 99."""

    def __init__(self, known: Iterable[str]) -> None:
        self.known = {str(i) for i in known}
        stems = {m.group(1) for i in self.known if (m := re.fullmatch(r"(.*?)\d+", i))}
        stems = sorted((s for s in stems if s), key=len, reverse=True)
        self.pattern = (
            re.compile(r"(?<![\w.-])(?:" + "|".join(map(re.escape, stems)) + r")\d+(?![\w]|\.\d)")
            if stems
            else None
        )

    def found(self, text: str) -> set[str]:
        return set(self.pattern.findall(text)) if self.pattern else set()

    def numbers(self, text: str) -> set[str]:
        """The numbers of the text, ids left out."""
        rest = self.pattern.sub(" ", text) if self.pattern else text
        return {number(n) for n in NUMBER.findall(rest)}


def check(text: str, facts: list[Fact], ids: Ids) -> list[Problem]:
    problems: list[Problem] = []
    if len(text) > MAX_CHARS:
        problems.append(Problem("too_long", str(len(text))))
    proposed = any(f.text.startswith(PROPOSED) for f in facts)
    if m := CLAIM.search(text) or (proposed and AS_DONE.search(text)):
        problems.append(Problem("claim", m.group(0).lower()))

    # which items each number belongs to (None: the whole drawing)
    owners: dict[str, set[str | None]] = {}
    seen_ids: set[str] = set()
    words: set[str] = set()
    for f in facts:
        about = ids.found(f.text) | ({f.anchor} if f.anchor else set())
        seen_ids |= about
        words |= {w.lower() for w in re.findall(r"[A-Za-z]+", f.text)}
        for n in ids.numbers(f.text):
            owners.setdefault(n, set()).update(about or {None})

    for item in sorted(ids.found(text) - seen_ids):
        problems.append(Problem("item_id", item))

    last: set[str] = set()
    for sentence in core.sentences(text):
        named = ids.found(sentence) or last
        last = named
        for n in sorted(ids.numbers(sentence)):
            own = owners.get(n)
            if own is None:
                problems.append(Problem("number", n))
            elif None in own:
                continue
            elif named and not own & named:
                problems.append(Problem("pairing", f"{n} @ {', '.join(sorted(named))}"))
            elif not named and len(own) > 1:
                problems.append(Problem("ambiguous", n))

    for w in sorted({w.lower() for w in re.findall(r"[A-Za-z]+", text)} & NUMBER_WORDS.keys()):
        if NUMBER_WORDS[w] not in owners and w not in words:
            problems.append(Problem("number", w))
    return problems


def checker(known_ids: Iterable[str]) -> Callable[[str, list[Fact]], list[Problem]]:
    ids = Ids(known_ids)
    return lambda text, facts: check(text, facts, ids)
