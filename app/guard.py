"""The honesty guard: AI wording tips may only rephrase what the resume already says."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .llm import Tip
from .skills import find_skills

# A figure with whatever changes its size attached: "1,500", "3.5", "$500K", "2 million", "30%", "5x".
# Only the digits used to be compared, so "Saved $500" could come back as "Saved $500K", and "5
# reports" as "5x faster", with the guard seeing the same 500 and the same 5.
_NUMBER = re.compile(
    r"(?P<digits>\d[\d,]*(?:\.\d+)?)"
    r"(?:(?P<suffix>k|m|mm|b|bn|x)(?![A-Za-z0-9])|\s?(?P<percent>%|percent\b)|"
    r"[ -](?P<word>hundred|thousand|million|billion)\b)?",
    re.I,
)
_SUFFIXES = {"k": 1000, "m": 1_000_000, "mm": 1_000_000, "b": 1_000_000_000, "bn": 1_000_000_000}
_BULLET = re.compile(r"^[\s•\-*·]+")

# Numbers written as words. The guard blocked "500" becoming "5000" and waved through "two"
# becoming "fifteen", which is the same lie with the digits spelled out. Reducing both spellings
# to one token also stops it refusing "two" becoming "2", which changes nothing about the claim.
_ONES = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "dozen": 12,
}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}
_NUMBER_WORD = re.compile(r"[a-z]+", re.I)


def _worded_numbers(text: str) -> set[int]:
    """Every quantity written in words, with compounds read as one number.

    "five hundred" is 500, not a 5 and a 100 sitting next to each other. Getting that wrong made
    the guard refuse "500" rewritten as "five hundred", which is the same claim.
    """
    found: set[int] = set()
    run_total = run_part = 0
    in_run = False
    for word in _NUMBER_WORD.findall(text.replace("-", " ")):
        key = word.lower()
        if key in _ONES:
            run_part += _ONES[key]
            in_run = True
        elif key in _SCALES:
            # No "and in_run" here: "a hundred releases" is a hundred. Only the exact singular
            # counts, so the vague "hundreds of defects" stays unread rather than becoming 100.
            in_run = True
            scale = _SCALES[key]
            if scale == 100:
                run_part = max(run_part, 1) * 100
            else:
                run_total += max(run_part, 1) * scale
                run_part = 0
        elif key in ("and",) and in_run:
            continue
        else:
            if in_run:
                found.add(run_total + run_part)
            run_total = run_part = 0
            in_run = False
    if in_run:
        found.add(run_total + run_part)
    return found


def _numbers(text: str) -> set[str]:
    """Every quantity in the text, with words and digits reduced to the same token."""
    found = {_figure(match) for match in _NUMBER.finditer(text)}
    # Taken out before the words are read, or the "million" in "2 million" would count again alone.
    return found | {str(n) for n in _worded_numbers(_NUMBER.sub(" . ", text))}


def _figure(match: re.Match[str]) -> str:
    """One written figure as a plain number, keeping the unit when it makes a different claim."""
    value = Decimal(match["digits"].replace(",", ""))
    suffix = (match["suffix"] or "").lower()
    value *= _SUFFIXES.get(suffix, 1) * _SCALES.get((match["word"] or "").lower(), 1)
    text = f"{value.normalize():f}"
    if match["percent"]:
        return f"{text}%"
    return f"{text}x" if suffix == "x" else text


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", _BULLET.sub("", text)).strip().lower()


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""


# A tip is meant to rewrite a line. The substring fallback below exists for a line the reader
# re-wrapped or re-indented, not for a word lifted out of one: quoting "QA" and suggesting
# "Senior QA architect leading the practice" passed every later check, because the two characters
# really are in the resume and nothing invented was a catalogued skill or a digit. Below this
# many characters, a quote is a fragment and has to match a line exactly.
MIN_QUOTE = 20


def check_tip(tip: Tip, resume: str) -> Verdict:
    original, suggestion = tip.original.strip(), tip.suggestion.strip()
    resume_lines = {_normal(line) for line in resume.splitlines() if line.strip()}
    quote = _normal(original)
    if quote not in resume_lines and not (len(quote) >= MIN_QUOTE and quote in _normal(resume)):
        return Verdict(False, "quotes a line that is not in your resume")
    if _normal(suggestion) == _normal(original):
        return Verdict(False, "does not change anything")
    added_skills = sorted(find_skills(suggestion) - find_skills(resume))
    if added_skills:
        return Verdict(False, f"adds {', '.join(added_skills)}, which your resume does not show")
    added_numbers = sorted(_numbers(suggestion) - _numbers(original), key=lambda n: (len(n), n))
    if added_numbers:
        return Verdict(False, f"adds the number {', '.join(added_numbers)}, which is not in your original line")
    return Verdict(True)


@dataclass(frozen=True)
class Blocked:
    tip: Tip
    reason: str


def screen(tips: list[Tip], resume: str) -> tuple[list[Tip], list[Blocked]]:
    """Split model suggestions into ones that are safe to show and ones the guard stopped."""
    kept: list[Tip] = []
    blocked: list[Blocked] = []
    for tip in tips:
        verdict = check_tip(tip, resume)
        if verdict.ok:
            kept.append(tip)
        else:
            blocked.append(Blocked(tip, verdict.reason))
    return kept, blocked
