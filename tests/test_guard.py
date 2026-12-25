import pytest

from app.guard import check_tip, screen
from app.llm import Tip

RESUME = """Skills: Python, Docker, GitHub Actions, AWS
- Built CI pipelines in GitHub Actions that run pytest on every merge
- Cut release testing time by 30% with automated regression suites
"""


def tip(original: str, suggestion: str) -> Tip:
    return Tip(original=original, suggestion=suggestion, reason="")


def test_allows_honest_rewording():
    t = tip(
        "Built CI pipelines in GitHub Actions that run pytest on every merge",
        "Automated CI/CD pipelines with GitHub Actions, running pytest on every merge",
    )
    assert check_tip(t, RESUME).ok


def test_allows_skills_the_resume_shows_elsewhere():
    t = tip(
        "Built CI pipelines in GitHub Actions that run pytest on every merge", "Built Docker-based CI in GitHub Actions"
    )
    assert check_tip(t, RESUME).ok


@pytest.mark.parametrize(
    ("original", "suggestion", "reason"),
    [
        ("Led a team of 40 engineers", "Led a large team", "not in your resume"),
        (
            "Built CI pipelines in GitHub Actions that run pytest on every merge",
            "Built CI pipelines in Jenkins and Kubernetes",
            "adds Jenkins, Kubernetes",
        ),
        (
            "Built CI pipelines in GitHub Actions that run pytest on every merge",
            "Built CI pipelines in GitHub Actions, cutting failures by 45%",
            "adds the number 45",
        ),
        (
            "Cut release testing time by 30% with automated regression suites",
            "Cut release testing time by 60% with automated regression suites",
            "adds the number 60",
        ),
        (
            "- Built CI pipelines in GitHub Actions that run pytest on every merge",
            "built CI pipelines in GitHub Actions that run pytest on every merge",
            "does not change anything",
        ),
    ],
)
def test_blocks_dishonest_or_useless_tips(original, suggestion, reason):
    verdict = check_tip(tip(original, suggestion), RESUME)
    assert not verdict.ok
    assert reason in verdict.reason


def test_keeps_numbers_already_in_the_line():
    t = tip(
        "Cut release testing time by 30% with automated regression suites",
        "Reduced release testing time 30% through automated regression testing",
    )
    assert check_tip(t, RESUME).ok


def test_screen_splits_kept_and_blocked():
    kept, blocked = screen(
        [
            tip("Skills: Python, Docker, GitHub Actions, AWS", "Skills: Python, Docker, GitHub Actions (CI/CD), AWS"),
            tip("Skills: Python, Docker, GitHub Actions, AWS", "Skills: Python, Go, Docker, AWS"),
        ],
        RESUME,
    )
    assert len(kept) == 1
    assert len(blocked) == 1 and "adds Go" in blocked[0].reason


# -- numbers written as words -----------------------------------------------------------

_NUMBERS_RESUME = "EXPERIENCE\nQA Engineer at Wipro\nMentored two new engineers\nFound 500 defects\n"


@pytest.mark.parametrize(
    "suggestion,expected",
    [
        ("Mentored fifteen new engineers", "15"),
        ("Mentored a dozen new engineers", "12"),
        ("Mentored twenty new engineers", "20"),
    ],
)
def test_a_number_spelled_out_cannot_be_inflated_either(suggestion, expected):
    """The guard blocked 500 becoming 5000 and allowed two becoming fifteen, which is the same
    lie with the digits spelled out."""
    verdict = check_tip(Tip(original="Mentored two new engineers", suggestion=suggestion), _NUMBERS_RESUME)
    assert not verdict.ok
    assert expected in verdict.reason


def test_spelling_a_number_differently_is_allowed():
    """ "two" to "2" changes nothing about the claim, and the guard used to refuse it."""
    assert check_tip(
        Tip(original="Mentored two new engineers", suggestion="Mentored 2 new engineers"), _NUMBERS_RESUME
    ).ok
    assert check_tip(Tip(original="Found 500 defects", suggestion="Found five hundred defects"), _NUMBERS_RESUME).ok


def test_a_comma_does_not_make_a_number_new():
    assert check_tip(Tip(original="Found 1,500 defects", suggestion="Logged 1500 defects"), "Found 1,500 defects\n").ok


def test_five_hundred_is_not_mistaken_for_five():
    """ "five hundred" must not read as both 5 and 100 and let 5000 through on a technicality."""
    verdict = check_tip(
        Tip(original="Found five hundred defects", suggestion="Found 5000 defects"), "Found five hundred defects\n"
    )
    assert not verdict.ok


# -- a tip has to quote a line, not a word out of one -----------------------------------

_FRAGMENT_RESUME = "EXPERIENCE\nQA Engineer at Wipro, where I tested booking systems\nMentored two new engineers\n"


@pytest.mark.parametrize(
    "original,suggestion",
    [
        ("QA", "Senior QA architect leading the practice"),
        ("Wipro", "Wipro, where I ran the department"),
        ("Engineer", "Engineering manager for the booking team"),
    ],
)
def test_a_tip_cannot_build_a_claim_out_of_a_two_word_quote(original, suggestion):
    """Quoting a fragment passed every later check: the characters really are in the resume, and
    nothing invented was a catalogued skill or a digit. The seniority was invented all the same."""
    verdict = check_tip(Tip(original=original, suggestion=suggestion), _FRAGMENT_RESUME)
    assert not verdict.ok
    assert "not in your resume" in verdict.reason


def test_a_short_bullet_that_is_a_whole_line_is_still_fine():
    """The length floor applies only to the substring fallback, never to a real line."""
    assert check_tip(Tip(original="Led QA", suggestion="Ran QA"), "Led QA\nOther work\n").ok


def test_a_rewrapped_line_still_matches():
    """What the substring fallback is actually for."""
    assert check_tip(
        Tip(
            original="QA Engineer at Wipro, where I tested booking systems",
            suggestion="Tested booking systems as a QA Engineer at Wipro",
        ),
        _FRAGMENT_RESUME,
    ).ok


# -- reading compound numerals ----------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected",
    [
        ("two engineers", {"2"}),
        ("five hundred defects", {"500"}),
        ("twenty-five people", {"25"}),
        ("two thousand users", {"2000"}),
        ("five hundred and twenty tickets", {"520"}),
        ("a hundred releases", {"100"}),  # a scale word with no number before it
        ("three million rows", {"3000000"}),
        ("two teams and three services", {"2", "3"}),
        ("no numbers here", set()),
        ("1,500 bugs and twelve engineers", {"1500", "12"}),
        ("hundreds of defects", set()),  # vague, not a count
        ("mentored two", {"2"}),  # the text ends mid-number
    ],
)
def test_numbers_are_read_the_same_however_they_are_written(text, expected):
    from app.guard import _numbers

    assert _numbers(text) == expected


@pytest.mark.parametrize(
    ("original", "suggestion"),
    [
        ("Saved $500 in licence costs a year", "Cut licence costs by $500K a year"),
        ("Handled 20 tickets per day for the team", "Resolved 20M tickets per day for the team"),
        ("Processed 2 rows of settings by hand", "Processed 2 million rows of settings"),
        ("Improved 5 reports for the sales team", "Made sales reporting 5x faster"),
        ("Fixed 30 defects before the release", "Cut defects by 30% before the release"),
    ],
)
def test_the_same_digits_cannot_carry_a_bigger_claim(original, suggestion):
    """The guard compared digits, so $500 becoming $500K looked like no change at all."""
    verdict = check_tip(tip(original, suggestion), original)
    assert not verdict.ok
    assert "adds the number" in verdict.reason


@pytest.mark.parametrize(
    ("original", "suggestion"),
    [
        ("Saved $500K in licence costs", "Cut licence costs by $500,000"),
        ("Processed 1,000,000 rows a night", "Loaded 1 million rows a night"),
        ("Processed 3.5 million rows a night", "Loaded 3.5M rows a night"),
        ("Cut release time by 30 percent", "Reduced release time by 30%"),
    ],
)
def test_the_same_amount_written_another_way_is_allowed(original, suggestion):
    assert check_tip(tip(original, suggestion), original).ok
