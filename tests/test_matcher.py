import pytest

from app import matcher as m
from app.matcher import Match, analyze, evidence_line, fit_score, read_job

JOB = """DevOps Engineer Intern

Requirements
- Experience with Python and Bash
- Hands-on with Docker and Kubernetes
- CI/CD using Jenkins
- Terraform is a plus

Preferred Qualifications
- AWS
- Prometheus or Grafana
"""

RESUME = """Alex Rivera
Skills: Python, Docker, GitHub Actions, AWS (EC2, IAM), Linux
- Built CI/CD pipelines in GitHub Actions that run pytest on every merge
- Containerized a Flask app with Docker
"""


def test_reads_required_and_preferred_sections():
    reqs = read_job(JOB)
    assert reqs.required == {"Python", "Bash", "Docker", "Kubernetes", "CI/CD", "Jenkins"}
    assert reqs.preferred == {"Terraform", "AWS", "Prometheus", "Grafana"}


def test_a_skill_required_anywhere_stays_required():
    reqs = read_job("Requirements\n- Python\nNice to have\n- Python and Go, Rust")
    assert "Python" in reqs.required and "Python" not in reqs.preferred
    assert reqs.preferred == {"Go", "Rust"}


def test_with_no_headings_everything_is_required_unless_marked():
    reqs = read_job("We use Java and Spring Boot. Kafka experience is a plus. Familiarity with Docker helps.")
    assert reqs.required == {"Java", "Spring Boot"}
    assert reqs.preferred == {"Docker"}


def test_matches_with_evidence_and_suggests_related_experience():
    a = analyze(JOB, RESUME)
    matched = {m.skill: m for m in a.matched}
    missing = {m.skill: m for m in a.missing}
    assert set(matched) == {"Python", "Docker", "CI/CD", "AWS"}
    assert matched["CI/CD"].evidence == "Built CI/CD pipelines in GitHub Actions that run pytest on every merge"
    assert matched["Python"].evidence == "Skills: Python, Docker, GitHub Actions, AWS (EC2, IAM), Linux"
    assert matched["Docker"].evidence == "Containerized a Flask app with Docker"
    assert missing["Jenkins"].related == ["GitHub Actions"]
    assert missing["Jenkins"].required is True
    assert missing["Kubernetes"].related == []


def test_scores_required_skills_twice_as_much():
    # required: 6 skills, 3 matched (Python, Docker, CI/CD); preferred: 4, 1 matched (AWS)
    assert analyze(JOB, RESUME).score == round(100 * (2 * 3 + 1) / (2 * 6 + 4))
    assert fit_score([Match("A", True)], []) == 100
    assert fit_score([], [Match("A", False)]) == 0


def test_explains_when_nothing_is_recognised():
    a = analyze("We want a rockstar ninja.", RESUME)
    assert a.score is None
    assert "No skills recognised in the job post" in a.notes[0]
    assert "No skills recognised in the resume" in analyze(JOB, "Hello").notes[-1]


def test_evidence_prefers_experience_over_the_skills_list():
    resume = "Skills: Python, Docker, AWS, Linux, Git\n- Containerized a Flask app with Docker"
    assert evidence_line("Docker", resume) == "Containerized a Flask app with Docker"
    assert evidence_line("AWS", resume) == "Skills: Python, Docker, AWS, Linux, Git"


def test_evidence_is_trimmed_and_cleaned():
    long_line = "- " + "Python " * 60
    line = evidence_line("Python", long_line)
    assert line.startswith("Python") and line.endswith("…") and len(line) <= 180
    long_list = "Skills: " + ", ".join(["Python"] + ["Go"] * 60)
    assert evidence_line("Python", long_list).endswith("…")
    assert evidence_line("Rust", RESUME) is None


def test_very_long_input_is_capped():
    a = analyze("Python\n" * 50_000, "Python\n" * 50_000)
    assert [m.skill for m in a.matched] == ["Python"]


# -- years of experience ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("5+ years of Python", 5),
        ("5 years experience", 5),
        ("5 years in a DevOps role", 5),
        ("3-5 years of Docker", 3),
        ("3 to 5 yrs of hands-on testing", 3),
        ("2–4 years with Kubernetes, preferred", 2),
        ("At least three years of experience", 3),
        ("Minimum of two years", 2),
        ("Experience with Python", None),
        ("Founded in 2019", None),
        ("A 10 year warranty", None),
        ("Our 25 years in business", 25),  # context words cannot tell this apart; a known limit
    ],
)
def test_read_years_finds_the_lowest_number_asked_for(sentence, expected):
    assert m.read_years(sentence) == expected


def test_years_are_listed_per_skill_and_kept_out_of_the_score():
    job = "Requirements\n- 5+ years of Python and Docker\n- At least three years leading teams\n"
    analysis = m.analyze(job, "Python and Docker every day.")
    assert [(y.years, y.skill, y.required) for y in analysis.years] == [
        (5, "Docker", True),
        (5, "Python", True),
        (3, None, True),
    ]
    assert analysis.years[0].label() == "5+ years of Docker"
    assert analysis.years[2].label() == "3+ years of experience"
    # Both skills still matched, so the score is full: years are judged by the person.
    assert analysis.score == 100
    assert any("years of experience" in note for note in analysis.notes)


def test_a_years_line_that_says_preferred_is_not_required():
    reqs = m.read_job("Kubernetes is a plus, 2-4 years with it preferred")
    assert [(y.years, y.skill, y.required) for y in reqs.years] == [(2, "Kubernetes", False)]


def test_no_years_in_the_post_means_no_note():
    analysis = m.analyze("We use Python.", "Python every day.")
    assert analysis.years == []
    assert not any("years of experience" in note for note in analysis.notes)


@pytest.mark.parametrize(
    "sentence, kind",
    [
        ("We are unable to sponsor visas for this position.", "Work authorization"),
        ("Must be a US citizen.", "Work authorization"),
        ("US citizens only, no exceptions.", "Work authorization"),
        ("No visa sponsorship is available.", "Work authorization"),
        ("Active TS/SCI clearance required.", "Security clearance"),
        ("You must hold a security clearance.", "Security clearance"),
        ("Bachelor's degree required in Computer Science.", "Degree"),
        ("Required: BS in engineering or equivalent.", "Degree"),
        ("This role is 100% onsite in Austin.", "On site"),
        ("You must be able to work onsite.", "On site"),
        ("4 days per week in the office.", "On site"),
        ("5 days/week in our New York or San Francisco office.", "On site"),
        ("4 days/week in person with 1 day remote.", "On site"),
        ("Able to work full time, in person, in Chicago starting in January 2027.", "On site"),
        ("This role is in office, full-time.", "On site"),
        ("Hybrid: 2 days/week onsite.", "On site"),
        ("This is an on-site role.", "On site"),
        ("A valid driver's license is required.", "Driving"),
    ],
)
def test_hard_requirements_are_recognised(sentence, kind):
    found = m.read_gates(sentence)
    assert [g.kind for g in found] == [kind]
    assert found[0].sentence == sentence
    assert found[0].advice


@pytest.mark.parametrize(
    "sentence",
    [
        "We sponsor visas and relocation.",
        "A degree is nice to have.",
        "This role is fully remote.",
        "Clearance is not needed for this team.",
        "You will drive our testing strategy.",
        # "in person" and a days-per-week count both show up in lines that are not a location rule.
        "Interviews are conducted in person.",
        "We meet in person twice a year for an offsite.",
        "You will present in person to customers occasionally.",
        "Our team is distributed across 5 offices.",
        "5 days of paid volunteering a week.",
    ],
)
def test_ordinary_lines_are_not_hard_requirements(sentence):
    assert m.read_gates(sentence) == []


def test_each_kind_is_reported_once_in_the_order_it_is_defined():
    job = (
        "Must be able to work onsite.\n"
        "Bachelor's degree required.\n"
        "We cannot sponsor visas.\n"
        "No visa sponsorship is available for this role.\n"
    )
    found = m.read_gates(job)
    assert [g.kind for g in found] == ["Work authorization", "Degree", "On site"]
    # The first sentence that said it is the one quoted.
    assert found[0].sentence == "We cannot sponsor visas."


def test_hard_requirements_reach_the_report_without_touching_the_score():
    job = "Requirements\n- Python\n- We cannot sponsor visas for this role.\n"
    analysis = m.analyze(job, "Python every day.")
    assert [g.kind for g in analysis.gates] == ["Work authorization"]
    assert analysis.score == 100
    assert any("no rewording can satisfy" in note for note in analysis.notes)


def test_a_long_sentence_is_shortened_for_the_page():
    job = "We cannot sponsor visas " + "x" * 300 + "."
    assert len(m.read_gates(job)[0].sentence) == 180


def test_a_score_from_one_skill_is_marked_as_a_hint():
    a = m.analyze("Requirements\nExperience with JIRA.", "I used JIRA daily.")
    assert a.score == 100
    assert a.skills_compared == 1
    assert a.thin
    assert any("1 skill in this post was recognised" in n for n in a.notes)
    assert any("hint at best" in n for n in a.notes)


def test_a_score_from_enough_skills_is_not_marked():
    job = "Requirements\nPython, Docker and AWS.\nKubernetes is required."
    a = m.analyze(job, "Python and Docker.")
    assert a.skills_compared >= m.THIN_EVIDENCE
    assert not a.thin
    assert not any("hint at best" in n for n in a.notes)


def test_no_recognised_skills_is_not_called_thin_because_there_is_no_score():
    a = m.analyze("We want a thoughtful person.", "I am thoughtful.")
    assert a.score is None
    assert not a.thin
    assert any("no score" in n for n in a.notes)


def test_the_thin_note_uses_plural_wording_for_two_skills():
    a = m.analyze("Requirements\nPython and Docker.", "Python and Docker.")
    assert a.skills_compared == 2
    assert any("2 skills in this post were recognised" in n for n in a.notes)


def test_a_job_post_past_the_limit_says_what_was_not_read():
    job = "Requirements\nPython, Docker and AWS.\n" + ("filler\n" * 3000) + "Must be a US citizen.\n"
    a = m.analyze(job, "Python")
    assert a.job_unread == len(job) - m.MAX_TEXT
    assert any("characters of the job post were read" in n for n in a.notes)
    # The point of the note: the gate below the cut was never seen.
    assert [g.kind for g in a.gates] == []


def test_a_resume_past_the_limit_says_so_separately():
    a = m.analyze("Requirements\nPython, Docker and AWS.", "Python\n" + "x" * 25_000)
    assert a.resume_unread == len("Python\n") + 25_000 - m.MAX_TEXT
    assert any("characters of your resume were read" in n for n in a.notes)
    assert not any("job post were read" in n for n in a.notes)


def test_ordinary_lengths_say_nothing_about_truncation():
    a = m.analyze("Requirements\nPython, Docker and AWS.", "Python and Docker.")
    assert (a.job_unread, a.resume_unread) == (0, 0)
    assert not any("were read" in n for n in a.notes)


@pytest.mark.parametrize(
    "sentence",
    [
        "0-1 years as a software engineer",
        "0 to 2 years of experience",
        "0+ years of experience required",
    ],
)
def test_a_floor_of_zero_years_is_not_a_requirement(sentence):
    reqs = m.read_job(f"Requirements\n{sentence}")
    assert reqs.years == []


def test_the_same_years_requirement_stated_twice_is_reported_once():
    job = "Requirements\n5+ years of Python experience.\nAbout you\n5+ years of Python experience."
    assert [(y.years, y.skill) for y in m.read_job(job).years] == [(5, "Python")]


def test_required_wins_when_the_same_years_line_appears_both_ways():
    job = "Preferred\n3 years of Docker experience is a plus.\nRequirements\n3 years of Docker experience."
    years = m.read_job(job).years
    assert [(y.years, y.skill, y.required) for y in years] == [(3, "Docker", True)]


def test_different_year_counts_for_one_skill_are_both_kept():
    job = "Requirements\n5 years of Python experience.\n2 years of Python experience in a team."
    assert sorted(y.years for y in m.read_job(job).years) == [2, 5]


def test_an_entry_level_post_gets_no_years_note():
    job = "Requirements\n0-1 years as a software engineer.\nPython, Docker and AWS."
    analysis = m.analyze(job, "Python and Docker.")
    assert analysis.years == []
    assert not any("years of experience" in note for note in analysis.notes)


RESUME_WITH_DATES = """
Senior Engineer      Dec 2024 to Aug 2025
Engineer             Jul 2021 to Nov 2024
Intern               Jun 2020 to Jul 2020
"""


def test_the_resume_dates_are_added_up():
    a = m.analyze("Requirements\nPython, Docker and AWS.", RESUME_WITH_DATES)
    assert a.resume_years == 4.3  # 52 months of calendar, not 2 + 41 + 9
    assert len(a.resume_spans) == 2  # the two senior roles run straight on


def test_a_plain_years_requirement_is_answered():
    a = m.analyze("Requirements\nA minimum of 3 years of experience.", RESUME_WITH_DATES)
    [years] = a.years
    assert years.verdict(a.resume_years) == "Your resume shows 4.3 years, which clears this."


def test_a_years_requirement_the_resume_falls_short_of_says_by_how_much():
    a = m.analyze("Requirements\nA minimum of 6 years of experience.", RESUME_WITH_DATES)
    [years] = a.years
    assert years.verdict(a.resume_years) == "Your resume shows 4.3 years, which is 1.7 short of this."


def test_a_skill_specific_requirement_is_not_answered_by_total_experience():
    a = m.analyze("Requirements\n3+ years of Python experience.", RESUME_WITH_DATES)
    [years] = a.years
    verdict = years.verdict(a.resume_years)
    assert "cannot say how much of that was Python" in verdict
    assert "yours to judge" in verdict


def test_a_resume_with_no_dates_answers_nothing():
    a = m.analyze("Requirements\n5+ years of experience.", "I am good at computers.")
    assert a.resume_years is None
    assert a.resume_spans == ()
    assert a.years[0].verdict(a.resume_years) is None


def test_the_spans_are_reported_so_the_arithmetic_can_be_checked():
    a = m.analyze("Requirements\nPython.", RESUME_WITH_DATES)
    assert "Jun 2020 to Jul 2020" in a.resume_spans
    assert any("Jul 2021 to Nov 2024" in s and "Dec 2024 to Aug 2025" in s for s in a.resume_spans)


def test_a_truncated_resume_does_not_get_a_years_verdict():
    resume = RESUME_WITH_DATES + "\n" + ("filler " * 4000)
    a = m.analyze("Requirements\nA minimum of 6 years of experience.", resume)
    assert a.resume_unread > 0
    assert a.resume_years == 4.3  # still reported
    assert a.years_partial
    assert a.years_to_compare is None  # but not used to answer anything
    assert a.years[0].verdict(a.years_to_compare) is None
    assert any("is a floor, not a total" in n for n in a.notes)


def test_a_whole_resume_is_compared_normally():
    a = m.analyze("Requirements\nA minimum of 6 years of experience.", RESUME_WITH_DATES)
    assert not a.years_partial
    assert a.years_to_compare == 4.3
    assert not any("is a floor" in n for n in a.notes)


def test_no_floor_note_when_the_post_asks_for_no_years():
    resume = RESUME_WITH_DATES + "\n" + ("filler " * 4000)
    a = m.analyze("Requirements\nPython, Docker and AWS.", resume)
    assert a.years_partial
    assert not any("is a floor" in n for n in a.notes)


JOB_WITH_SKILLS = "Requirements\nPython, Docker and AWS."


def test_a_claim_the_dates_do_not_support_is_pointed_out():
    resume = "IT engineer with 8+ years of experience.\nEngineer  Jul 2021 to Nov 2024"
    a = m.analyze(JOB_WITH_SKILLS, resume)
    note = next(n for n in a.notes if "add up to" in n)
    assert "says 8+ years" in note
    assert "add up to 3.4" in note


def test_a_claim_the_dates_support_is_left_alone():
    resume = "IT engineer with 4+ years.\nEngineer  Jul 2021 to Nov 2024\nSenior  Dec 2024 to Aug 2025"
    a = m.analyze(JOB_WITH_SKILLS, resume)
    assert not any("add up to" in n for n in a.notes)


def test_a_small_gap_is_not_worth_mentioning():
    # 41 months is 3.4 years. A resume saying "4+ years" is rounding, not overclaiming.
    resume = "4+ years of experience.\nEngineer  Jul 2021 to Nov 2024"
    a = m.analyze(JOB_WITH_SKILLS, resume)
    assert not any("add up to" in n for n in a.notes)


def test_no_claim_means_nothing_to_check():
    a = m.analyze(JOB_WITH_SKILLS, "Engineer  Jul 2021 to Nov 2024")
    assert not any("add up to" in n for n in a.notes)


def test_no_dates_means_nothing_to_check_against():
    a = m.analyze(JOB_WITH_SKILLS, "IT engineer with 8+ years of experience.")
    assert a.resume_years is None
    assert not any("add up to" in n for n in a.notes)


def test_a_truncated_resume_is_not_accused_of_overclaiming():
    # The total is a floor, so the gap is not evidence of anything.
    resume = "8+ years of experience.\nEngineer  Jul 2021 to Nov 2024\n" + ("filler " * 4000)
    a = m.analyze(JOB_WITH_SKILLS, resume)
    assert a.years_partial
    assert not any("add up to" in n for n in a.notes)


def test_the_largest_claim_in_the_resume_is_the_one_checked():
    assert m.claimed_years("2 years here. 8+ years of experience. 3 years there.") == 8
    assert m.claimed_years("No numbers at all.") is None


# -- more than one years requirement in one sentence ------------------------------------


def test_each_years_figure_keeps_its_own_skills():
    """One number was read per sentence and handed to every skill in it, so the Go requirement
    below came out as five years. Overstating a requirement is the wrong way for this tool to be
    wrong: it talks people out of applying."""
    reqs = m.read_job("5 years of Python and 3 years of Go")
    assert sorted((y.years, y.skill) for y in reqs.years) == [(3, "Go"), (5, "Python")]


def test_a_general_requirement_survives_a_specific_one_beside_it():
    """This one lost both facts: the 7 year general requirement vanished and AWS was reported as
    needing 7 rather than 2."""
    reqs = m.read_job("Requirements: 7+ years of experience, including 2 years of AWS")
    assert sorted((y.years, y.skill) for y in reqs.years) == [(2, "AWS"), (7, None)]


def test_one_figure_still_covers_every_skill_beside_it():
    """The split must not break the ordinary case of one number and several skills."""
    reqs = m.read_job("5+ years of Python and Docker")
    assert sorted((y.years, y.skill) for y in reqs.years) == [(5, "Docker"), (5, "Python")]


def test_skills_named_before_the_number_still_count():
    reqs = m.read_job("Docker and Kubernetes, 3+ years of hands-on experience")
    assert sorted((y.years, y.skill) for y in reqs.years) == [(3, "Docker"), (3, "Kubernetes")]


def test_read_years_reports_the_smallest_when_a_sentence_holds_several():
    """Its docstring always said "smallest"; it returned whichever came first."""
    assert m.read_years("5 years of Python and 3 years of Go") == 3
    assert m.read_years("3 years of Python and 5 years of Go") == 3


def test_the_claim_check_reads_the_largest_number_on_the_page():
    """It went through read_years, which reports the smallest in a sentence, so a resume saying
    "3 years of Go and 10 years of Java" was treated as claiming three. A reader with a calendar
    will challenge the ten."""
    assert m.claimed_years("Senior engineer with 3 years of Go and 10 years of Java.") == 10
    assert m.claimed_years("10 years of Java. 3 years of Go.") == 10
    assert m.claimed_years("No numbers here at all.") is None


def test_an_overstated_claim_is_still_caught_when_it_is_not_the_first_number():
    """End to end: the resume's dates cover about two years, and it claims ten further along the
    same sentence. The note has to fire on the ten."""
    resume = "Engineer, 2 years of Go and 10 years of Java.\nAcme, Jan 2024 - Jan 2026\n"
    analysis = m.analyze("Requirements: Java", resume)
    assert any("says 10+ years" in note for note in analysis.notes)


# -- date ranges the reader cannot count ------------------------------------------------


def test_a_resume_mixing_dated_and_year_only_jobs_does_not_get_a_false_shortfall():
    """Two of these three jobs are written "2016 - 2023", which history cannot count without
    guessing a month. The total came out as 3.0 years and the tool told someone with twelve
    years of experience they were 7.0 short. That is the most discouraging thing it can say and
    it was wrong."""
    resume = (
        "Senior Engineer, Acme. Jan 2024 - Present\n"
        "Engineer, Globex. 2016 - 2023\n"
        "Junior Engineer, Initech. 2014 - 2016\n"
    )
    analysis = m.analyze("Requirements: 10+ years of experience", resume)

    assert analysis.resume_dates_unread == ("2016 - 2023", "2014 - 2016")
    assert analysis.years_partial
    assert analysis.years_to_compare is None
    assert analysis.years[0].verdict(analysis.years_to_compare) is None
    assert any("written with years only" in note for note in analysis.notes)


def test_a_fully_dated_resume_still_answers_the_requirement():
    """The guard must only fire on ranges that really were skipped."""
    resume = "Engineer, Acme. Jan 2016 - Jan 2024\n"
    analysis = m.analyze("Requirements: 5+ years of experience", resume)

    assert analysis.resume_dates_unread == ()
    assert not analysis.years_partial
    assert "clears this" in analysis.years[0].verdict(analysis.years_to_compare)


def test_a_resume_dated_only_in_years_says_so_rather_than_nothing():
    """No span at all, so there is no floor to report. The reader should still learn why."""
    analysis = m.analyze("Requirements: 5+ years of experience", "Engineer, Globex. 2016 - 2023\n")

    assert analysis.resume_years is None
    assert any("written with years only" in note for note in analysis.notes)
    assert any("Jan 2016 - Mar 2023" in note for note in analysis.notes)


def test_slashed_dates_are_not_mistaken_for_year_only_ranges():
    analysis = m.analyze("Requirements: 2+ years of experience", "Acme, 01/2020 - 03/2024\n")
    assert analysis.resume_dates_unread == ()
    assert "clears this" in analysis.years[0].verdict(analysis.years_to_compare)


# -- the years pattern on hostile input -------------------------------------------------


def test_the_years_pattern_does_not_blow_up_on_a_long_run_of_spaces():
    """It was written \\s*(?:\\+|plus)?\\s*, two runs of optional whitespace either side of an
    optional token, which gives the engine a quadratic number of ways to divide one run of
    spaces. "5" followed by 20,000 spaces, which fits inside MAX_TEXT, cost about seven seconds
    of CPU per request. CodeQL calls it a polynomial regular expression on uncontrolled data."""
    import time

    hostile = "5" + " " * (m.MAX_TEXT - 1)
    start = time.perf_counter()
    m.read_years(hostile)
    assert time.perf_counter() - start < 0.1


def test_a_whole_analysis_of_hostile_input_stays_quick():
    import time

    hostile = "5" + " " * (m.MAX_TEXT - 1)
    start = time.perf_counter()
    m.analyze(hostile, hostile)
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize(
    "sentence,expected",
    [
        ("5 to 7 years of experience", 5),
        ("5 plus years of experience", 5),
        ("10+ years of hands-on work", 10),
        ("a 10 year warranty", None),
    ],
)
def test_the_rewritten_pattern_reads_the_same_sentences(sentence, expected):
    """The possessive rewrite must not change what counts as a requirement."""
    assert m.read_years(sentence) == expected


@pytest.mark.parametrize(
    "sentence",
    [
        "We are unable to provide sponsorship.",
        "We cannot offer visa sponsorship.",
        "We will not sponsor visas.",
        "The company will not provide employment visa sponsorship for this role.",
        "We do not currently offer H-1B sponsorship.",
        "This role is not eligible for visa sponsorship.",
        "This position is ineligible for sponsorship.",
        "Visa sponsorship is not available.",
        "Sponsorship will not be provided.",
        "Must be authorized to work in the US without the need for visa sponsorship.",
        "Candidates must not now or in the future require sponsorship.",
    ],
)
def test_the_ways_a_post_says_it_will_not_sponsor(sentence):
    """Every one of these was missed. It is the line that decides an application for anyone on a
    visa, and the report came back looking clear."""
    assert [g.kind for g in m.read_gates(sentence)] == ["Work authorization"]


@pytest.mark.parametrize(
    "sentence",
    [
        "Visa sponsorship is available.",
        "We will sponsor visas for strong candidates.",
        "This role is eligible for visa sponsorship.",
        "You will work with our sponsorship team on events.",
        "We do not charge for sponsored lunches.",
        "Open to candidates with OPT and CPT.",
    ],
)
def test_a_post_that_does_sponsor_is_not_flagged(sentence):
    assert m.read_gates(sentence) == []


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Valid driver\u2019s license needed.", "Driving"),
        ("We can\u2019t sponsor visas.", "Work authorization"),
        ("Master\u2019s required.", "Degree"),
    ],
)
def test_a_curly_apostrophe_does_not_hide_a_gate(sentence, kind):
    """What a job board actually gives you when you copy from it."""
    found = m.read_gates(sentence)
    assert [g.kind for g in found] == [kind]
    assert found[0].sentence == sentence, "shown the way the post wrote it"
