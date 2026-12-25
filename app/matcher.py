"""Compare a job description with a resume, without any AI: the part that always works."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import history
from .skills import find_skills, mentions, related

MAX_TEXT = 20_000

_PREFERRED_HEADING = re.compile(
    r"^\s*(?:#+\s*)?(?:preferred|nice[- ]to[- ]have|bonus|desired|good to have|pluses|extra credit)\b", re.I
)
_REQUIRED_HEADING = re.compile(
    r"^\s*(?:#+\s*)?(?:requirements?|required|qualifications|minimum qualifications|basic qualifications|"
    r"must[- ]haves?|what you(?:'|’)ll need|what you bring|you have|who you are|skills|responsibilities|"
    r"what you(?:'|’)ll do)\b",
    re.I,
)
# A requirement line that says it is optional, even inside a "Requirements" list.
_PREFERRED_LINE = re.compile(
    r"\b(?:preferred|a plus|nice to have|bonus|ideally|desired|is helpful|familiarity)\b", re.I
)
_SENTENCE = re.compile(r"(?<=[.;!?])\s+")
# "5+ years", "3-5 years of experience", "at least two years". Years are the requirement people
# are screened out on most often, and a skill match alone says nothing about them.
# The gap between a number and the word "years": spaces and plus signs, taken possessively so
# the engine never tries a different split of them. Written as \s*(?:\+|plus)?\s* it had two
# runs of optional whitespace either side of an optional token, which is a quadratic number of
# ways to divide one run of spaces. "5" followed by 20,000 spaces, which is inside MAX_TEXT,
# took seven seconds of CPU; CodeQL calls this a polynomial regular expression on uncontrolled
# data and it is right. A possessive class matches the run once and never reconsiders.
_GAP = r"[\s+]*+"
_YEARS = re.compile(
    rf"(?:(?P<low>\d{{1,2}}){_GAP}(?:plus[\s]*+)?(?:-|–|to){_GAP}(?P<high>\d{{1,2}})|(?P<one>\d{{1,2}}))"
    rf"{_GAP}(?:plus[\s]*+)?(?:yrs?|years?)\b",
    re.I,
)
_WORD_YEARS = re.compile(
    r"\b(?:at least|minimum(?: of)?|min\.?)\s+(?P<word>one|two|three|four|five|six|seven|eight|nine|ten)"
    r"\s+(?:yrs?|years?)\b",
    re.I,
)
# What has to follow the number for it to be a requirement. Without this, "a 10 year warranty"
# and "our 25 years in business" would be read as asking for experience.
_YEARS_CONTEXT = re.compile(r"^\W*(?:of|in|with|experience|exp\b|working|hands[- ]on|building|as\b)", re.I)
_WORD_NUMBERS = {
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
}


# Every way of saying no to sponsoring. The first version needed the word "sponsor" to come straight
# after the refusal and to stop there, so "unable to sponsor" was found while "unable to provide
# sponsorship", "will not sponsor" and "cannot offer visa sponsorship" were not. The words allowed in
# between are listed rather than left open, so that "we do not charge for sponsored lunches" stays out.
_REFUSES = (
    r"(?:do(?:es)? not|don't|doesn't|cannot|can not|can't|will not|won't|unable to|"
    r"not (?:currently )?(?:able|willing|in a position) to)"
)
_BETWEEN = (
    r"(?:\s+(?:currently|be able to|provide|offer|support|consider|any|new|a|the|"
    r"employment|work|immigration|visas?|H-?1B))"
)
_NO_SPONSOR = (
    rf"{_REFUSES}{_BETWEEN}{{0,5}}\s+sponsor(?:s|ship)?|"
    r"(?:not|in)\s?eligible for (?:\w+ ){0,3}sponsorship|"
    r"sponsorship (?:is |will )?not (?:be )?(?:currently )?(?:available|offered|provided)|"
    r"without (?:\w+ ){0,6}sponsorship|"
    r"(?:do|does|will|must) not (?:now )?(?:\w+ ){0,5}(?:require|need) (?:\w+ ){0,3}sponsorship"
)


# Requirements no rewording of a resume can satisfy. Finding these early saves an application:
# they are the reason a strong match still gets rejected.
GATES: tuple[tuple[str, str, str], ...] = (
    (
        "Work authorization",
        r"\b(?:must be (?:a )?(?:US|U\.S\.) (?:citizen|person)|US citizenship required|"
        rf"citizens? only|no (?:visa )?sponsorship|{_NO_SPONSOR}|green card holders?)\b",
        "Check this before applying: it rules out some work authorizations.",
    ),
    (
        "Security clearance",
        r"\b(?:security clearance|(?:active|current)\s+(?:TS/SCI|Secret|Top Secret)|"
        r"TS/SCI|public trust clearance|ability to obtain a clearance)\b",
        "A clearance usually needs citizenship and takes months to get.",
    ),
    (
        "Degree",
        r"\b(?:(?:bachelor(?:'s|s)?|master(?:'s|s)?|BS|BA|MS|PhD)\s*(?:degree)?\s*"
        r"(?:is\s+)?required|required[:,]?\s*(?:bachelor|master|BS|BA|MS|PhD)|degree required)\b",
        "Say where your degree is from and when it finishes.",
    ),
    (
        # Posts say this a dozen ways. "5 days/week in our New York office" and "work full time,
        # in person, in Chicago" are both an on-site requirement, and both were missed when this
        # only looked for "N days per week in the office". The days-per-week branch needs an
        # office word later in the same sentence, so "5 days of paid leave a week" stays out, and
        # "in person" needs a working verb or a place beside it, so "interviews are in person" does
        # too.
        "On site",
        r"(?:on-?site only|100%\s*on-?site|fully\s*on-?site|no remote|remote is not|"
        r"must (?:be able to )?(?:work |report )?(?:on-?site|in(?:-| )office)|"
        r"\d\s*days?\s*(?:/|per|a)\s*week\b(?=[^.]*\b(?:office|on-?site|in[- ]person|in[- ]office)\b)|"
        r"\b(?:role|position|job|work)\s+is\s+(?:fully\s+|100%\s+)?(?:in[- ]office|in[- ]person|on-?site)\b|"
        r"\b(?:is|are)\s+(?:an?\s+)?(?:fully\s+)?(?:in[- ]office|on-?site)\s+(?:role|position|job)\b|"
        r"\bwork\b[^.]{0,30}\bin[- ]person\b|"
        r"\bin[- ]person\b[^.]{0,20}\bin\s+[A-Z][a-z]+|"
        r"\b(?:based|located)\s+(?:in[- ]office|on-?site)\b|"
        r"^\s*in[- ]office\b)",
        "Check the commute, or whether you can relocate.",
    ),
    (
        "Driving",
        r"\b(?:valid driver(?:'s|s)? licen[cs]e|must be able to drive|clean driving record)\b",
        "You need a licence valid where the job is.",
    ),
)


@dataclass(frozen=True)
class Gate:
    """A hard requirement found in the post, with the sentence it came from."""

    kind: str
    advice: str
    sentence: str


@dataclass(frozen=True)
class YearsRequirement:
    """A "N years of X" line from the job post, kept with the sentence it came from."""

    years: int
    skill: str | None  # None when the post says "N years of experience" with no skill named
    required: bool
    sentence: str

    def label(self) -> str:
        what = f" of {self.skill}" if self.skill else " of experience"
        return f"{self.years}+ years{what}"

    def verdict(self, resume_years: float | None) -> str | None:
        """What the resume's own dates say about this line, or None when they cannot say.

        Only a requirement with no skill named can be answered this way. A resume's dates say how
        long someone has worked, not how much of that was spent on Kubernetes, and quietly
        treating the two as the same is exactly the kind of flattering guess this tool exists to
        avoid.
        """
        if resume_years is None:
            return None
        if self.skill:
            return (
                f"Your resume shows {resume_years} years of work in total. It cannot say how much "
                f"of that was {self.skill}, so this one is still yours to judge."
            )
        if resume_years >= self.years:
            return f"Your resume shows {resume_years} years, which clears this."
        short = round(self.years - resume_years, 1)
        return f"Your resume shows {resume_years} years, which is {short} short of this."


@dataclass
class Requirements:
    required: set[str] = field(default_factory=set)
    preferred: set[str] = field(default_factory=set)
    years: list[YearsRequirement] = field(default_factory=list)
    gates: list[Gate] = field(default_factory=list)


def _years_matches(sentence: str) -> list[tuple[int, int]]:
    """Every "N years" in a sentence that reads as a requirement, as (years, where it starts)."""
    found = []
    for match in _YEARS.finditer(sentence):
        if _YEARS_CONTEXT.match(sentence[match.end() : match.end() + 30]):
            found.append((int(match.group("low") or match.group("one")), match.start()))
    if not found:
        worded = _WORD_YEARS.search(sentence)
        if worded:
            found.append((_WORD_NUMBERS[worded.group("word").lower()], worded.start()))
    return found


def read_years(sentence: str) -> int | None:
    """The smallest number of years a sentence asks for, or None. A range takes its low end,
    because "3-5 years" screens on 3."""
    years = [n for n, _ in _years_matches(sentence)]
    return min(years, default=None)


def years_by_skill(sentence: str) -> list[tuple[int, set[str]]]:
    """Each "N years" in the sentence, with only the skills that belong to it.

    A sentence can carry more than one requirement: "5 years of Python and 3 years of Go". Reading
    one number and handing it to every skill in the sentence made Go look like a five year ask,
    and overstating a requirement on a tool built to stop people talking themselves out of
    applying is the wrong way to be wrong.

    The sentence is cut at each number, so every skill is scored against the figure it follows.
    Text before the first number goes with that first number, because "Docker and Kubernetes, 3+
    years of hands-on experience" puts the skills in front.
    """
    matches = _years_matches(sentence)
    if not matches:
        return []
    bounds = [start for _, start in matches[1:]] + [len(sentence)]
    starts = [0] + [start for _, start in matches[1:]]
    return [
        (years, find_skills(sentence[a:b], named_outright=True))
        for (years, _), a, b in zip(matches, starts, bounds, strict=True)
    ]


# Job boards and Word set apostrophes as curly quotes, and the patterns above are written with the
# straight one, so "valid driver\u2019s license" and "we can\u2019t sponsor" were invisible to them.
_STRAIGHT = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})

_GATES = tuple((kind, re.compile(pattern, re.I), advice) for kind, pattern, advice in GATES)


def read_gates(job: str) -> list[Gate]:
    """Hard requirements in a job post, at most one per kind, with the sentence that said it."""
    found: dict[str, Gate] = {}
    for line in job[:MAX_TEXT].splitlines():
        for sentence in _SENTENCE.split(line):
            text = " ".join(sentence.split()).strip(" \t•-*·")
            plain = text.translate(_STRAIGHT)  # to search only: the sentence is shown as it was written
            for kind, pattern, advice in _GATES:
                if kind not in found and pattern.search(plain):
                    found[kind] = Gate(kind, advice, text[:180])
    return [found[kind] for kind, _, _ in _GATES if kind in found]


# How far a resume's own claim may sit above the dates in it before it is worth mentioning. Under
# a year is rounding, a job listed without dates, or work that predates the history shown.
CLAIM_GAP_YEARS = 1.0


def claimed_years(resume: str) -> int | None:
    """The largest "N years" the resume says about itself, or None when it says none.

    Every figure in a sentence counts, not just one of them. This went through read_years, which
    reports the smallest, so "3 years of Go and 10 years of Java" was read as a three year claim.
    The check this feeds asks whether the resume claims more than its own dates support, and a
    reader with a calendar will land on the largest number on the page, not the smallest.
    """
    found = [
        years
        for line in resume.splitlines()
        for sentence in _SENTENCE.split(line)
        for years, _ in _years_matches(sentence)
    ]
    return max(found, default=None)


def read_job(job: str) -> Requirements:
    """Which catalogued skills a job post asks for, split into required and nice-to-have."""
    reqs = Requirements()
    section = "required"
    for line in job[:MAX_TEXT].splitlines():
        heading_like = len(line.strip()) <= 60
        if heading_like and _PREFERRED_HEADING.match(line):
            section = "preferred"
        elif heading_like and _REQUIRED_HEADING.match(line):
            section = "required"
        # Judge each sentence on its own: "We use Java. Docker is a plus." makes only Docker optional.
        for sentence in _SENTENCE.split(line):
            found = find_skills(sentence, named_outright=True)
            if not found:
                continue
            optional = section == "preferred" or _PREFERRED_LINE.search(sentence)
            (reqs.preferred if optional else reqs.required).update(found)
    # Keyed by what the requirement is, so a post that states the same one twice, in its
    # requirements list and again in its blurb, is reported once.
    found_years: dict[tuple[int, str | None], YearsRequirement] = {}
    for line in job[:MAX_TEXT].splitlines():
        for sentence in _SENTENCE.split(line):
            optional = bool(_PREFERRED_LINE.search(sentence))
            text = " ".join(sentence.split()).strip(" \t•-*·")
            for years, near in years_by_skill(sentence):
                # A floor of zero is not a floor. "0-1 years as a software engineer" and "0 to 2
                # years" are entry-level markers, and listing them as "0+ years" under what you
                # must clear was noise on exactly the postings most worth applying to.
                if not years:
                    continue
                for skill in sorted(near, key=str.lower) or [None]:
                    already = found_years.get((years, skill))
                    # Stated as required anywhere beats stated as preferred, as with the skills above.
                    if already is None or (not already.required and not optional):
                        found_years[(years, skill)] = YearsRequirement(years, skill, not optional, text[:180])
    reqs.years = list(found_years.values())
    reqs.gates = read_gates(job)
    reqs.preferred -= reqs.required  # asked for anywhere as required wins
    return reqs


@dataclass
class Match:
    skill: str
    required: bool
    evidence: str | None = None  # the resume line that shows it
    related: list[str] = field(default_factory=list)  # for a missing skill: what you have that is similar


# Under this many recognised skills, the percentage says more about the catalogue than about the
# fit: one required skill matched reads as 100%, which is the most flattering number on the page
# and the least earned. A post can be real and still land here, because it describes the work in
# prose instead of listing tools.
THIN_EVIDENCE = 3


@dataclass
class Analysis:
    score: int | None  # 0-100, or None when the job post names no skills we recognise
    matched: list[Match]
    missing: list[Match]
    resume_skills: set[str]
    notes: list[str] = field(default_factory=list)
    years: list[YearsRequirement] = field(default_factory=list)  # "N years" lines, not scored
    gates: list[Gate] = field(default_factory=list)  # hard requirements, not scored
    # Characters of each input that were past MAX_TEXT and never read.
    job_unread: int = 0
    resume_unread: int = 0
    # Years of work the resume's own date ranges add up to, or None when none could be read.
    resume_years: float | None = None
    resume_spans: tuple[str, ...] = ()
    # Date ranges written with years only, which cannot be counted but must not be ignored.
    resume_dates_unread: tuple[str, ...] = ()

    @property
    def years_partial(self) -> bool:
        """True when the counted total is a floor rather than a sum.

        Two things cause it. The resume was cut off at MAX_TEXT, so dates may exist past the end.
        Or some of its ranges are written with years only, "2016 - 2023", which this cannot count
        without guessing a month. Either way the total is short by an unknown amount, so it is
        reported and not used to answer anything.
        """
        return bool(self.resume_unread or self.resume_dates_unread) and self.resume_years is not None

    @property
    def years_to_compare(self) -> float | None:
        """The total a requirement may be judged against, or None when it cannot be trusted.

        A truncated resume gives a total that is a floor rather than a sum, and comparing a floor
        against "5+ years" produces a confident "1.7 short of this" that may be false. The total
        is still reported; it is just not used to answer anything.
        """
        return None if self.years_partial else self.resume_years

    @property
    def skills_compared(self) -> int:
        """How many of the post's skills the score is actually based on."""
        return len(self.matched) + len(self.missing)

    @property
    def thin(self) -> bool:
        """True when there is a score but too little behind it to read as a measurement."""
        return self.score is not None and self.skills_compared < THIN_EVIDENCE


_SKILLS_LIST = re.compile(r"^(?:technical\s+)?(?:skills|tools|technologies|tech stack|languages)\b", re.I)


def _is_skills_list(line: str) -> bool:
    return bool(_SKILLS_LIST.match(line)) or line.count(",") >= 4


def evidence_line(skill: str, resume: str) -> str | None:
    """The resume line that best shows the skill: an experience bullet before a bare skills list."""
    fallback = None
    for raw in resume.splitlines():
        line = raw.strip(" \t•-*·")
        if not line or not mentions(skill, line):
            continue
        if not _is_skills_list(line):
            return line if len(line) <= 180 else line[:177].rstrip() + "…"
        fallback = fallback or line
    if fallback and len(fallback) > 180:
        return fallback[:177].rstrip() + "…"
    return fallback


def fit_score(matched: list[Match], missing: list[Match]) -> int | None:
    """Required skills count twice as much as nice-to-haves."""
    weight = lambda m: 2 if m.required else 1  # noqa: E731
    total = sum(map(weight, matched + missing))
    if total == 0:
        return None
    return round(100 * sum(map(weight, matched)) / total)


def analyze(job: str, resume: str) -> Analysis:
    # What is cut here is simply not looked at, so it has to be said out loud. A gate sitting past
    # the limit, which is where boilerplate and legal text live, would otherwise go unreported and
    # the post would look clear.
    job_unread, resume_unread = max(len(job) - MAX_TEXT, 0), max(len(resume) - MAX_TEXT, 0)
    job, resume = job[:MAX_TEXT], resume[:MAX_TEXT]
    reqs = read_job(job)
    have = find_skills(resume)
    matched: list[Match] = []
    missing: list[Match] = []
    for required, skills in ((True, reqs.required), (False, reqs.preferred)):
        for skill in sorted(skills, key=str.lower):
            if skill in have:
                matched.append(Match(skill, required, evidence_line(skill, resume)))
            else:
                missing.append(Match(skill, required, related=related(skill, have)))
    notes = []
    if not reqs.required and not reqs.preferred:
        notes.append("No skills recognised in the job post, so there is no score. Paste the full requirements section.")
    if not have:
        notes.append("No skills recognised in the resume. Paste it as plain text, including your skills section.")
    if reqs.gates:
        notes.append(
            "This post has requirements no rewording can satisfy, listed below. "
            "Read those first: they decide whether applying is worth it."
        )
    if reqs.years:
        notes.append(
            "This post asks for years of experience. They are listed separately and are not part "
            "of the score, because a skill match says nothing about them."
        )
    if job_unread:
        notes.append(
            f"Only the first {MAX_TEXT:,} characters of the job post were read, and {job_unread:,} were not. "
            "Anything after that point, hard requirements included, has not been checked. "
            "Paste the requirements section on its own."
        )
    if resume_unread:
        notes.append(
            f"Only the first {MAX_TEXT:,} characters of your resume were read, and {resume_unread:,} were not. "
            "Skills further down may be missing from the match."
        )
    spans = history.read_spans(resume)
    undated = tuple(history.unreadable_ranges(resume, spans))
    result = Analysis(
        fit_score(matched, missing),
        matched,
        missing,
        have,
        notes,
        reqs.years,
        reqs.gates,
        job_unread,
        resume_unread,
        history.total_years(spans) if spans else None,
        tuple(span.text for span in history.merge(spans)),
        undated,
    )
    claimed = claimed_years(resume)
    counted = result.years_to_compare
    if claimed and counted is not None and claimed - counted >= CLAIM_GAP_YEARS:
        notes.append(
            f"Your resume says {claimed}+ years, but the date ranges in it add up to {counted}. "
            "A reader with a calendar can do the same arithmetic, so it is worth either showing the "
            "missing dates or revisiting the claim."
        )
    if result.years_partial and result.years:
        why = (
            "the end of it was not read"
            if result.resume_unread
            else f"{'a date range is' if len(undated) == 1 else 'some date ranges are'} written with years "
            f"only ({', '.join(undated[:3])}), which cannot be counted without guessing a month"
        )
        notes.append(
            f"The {result.resume_years} years counted from your resume is a floor, not a total, because "
            f"{why}. The years requirements below are left for you to judge."
        )
    elif undated and not spans:
        notes.append(
            f"The date ranges in your resume ({', '.join(undated[:3])}) are written with years only, so "
            'no total could be counted. Adding months, as in "Jan 2016 - Mar 2023", lets this answer '
            "the years requirements instead of listing them."
        )
    if result.thin:
        count = result.skills_compared
        one = count == 1
        notes.append(
            f"Only {count} skill{'' if one else 's'} in this post {'was' if one else 'were'} recognised, so "
            f"{result.score}% rests on {count} comparison{'' if one else 's'} and is a hint at best. "
            "Paste the full requirements section, or read the lists below instead of the number."
        )
    return result
