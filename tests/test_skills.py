import pytest

from app.skills import SKILLS, find_skills, group_of, mentions, related, term_in_text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Python, C++, C#, .NET and Node.js", {"Python", "C++", "C#", ".NET", "Node.js"}),
        ("CI/CD in GitHub Actions; k8s; Postgres", {"CI/CD", "GitHub Actions", "Git", "Kubernetes", "PostgreSQL"}),
        ("Languages: Go, Rust, R", {"Go", "Rust", "R"}),
        ("Go (Golang) and R programming", {"Go", "R"}),
        ("Skills: Excel, React, Helm, Spring Boot", {"Excel", "React", "Helm", "Spring Boot"}),
    ],
)
def test_finds_skills_however_they_are_written(text, expected):
    assert find_skills(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "A go-getter who will react quickly, excel at teamwork, and take the helm.",
        # Known limit: a capitalised word at the start of a sentence ("Rust-free hinges.") looks exactly
        # like the skill, so these examples use the words the way they normally appear mid-sentence.
        "Spring 2026 internship. Add 500 ml of water. Our ad team uses rust-free hinges.",
        "Let's go. R&D budget. Kubernetes node pools need a node.",
    ],
)
def test_ignores_ordinary_words_that_look_like_skills(text):
    assert not (
        {"Go", "React", "Excel", "Helm", "Spring Boot", "R", "Rust", "Node.js", "Machine learning"} & find_skills(text)
    )


def test_every_skill_has_a_unique_name_and_a_group():
    names = [s.name for s in SKILLS]
    assert len(names) == len(set(names))
    assert all(s.group for s in SKILLS)
    assert all(find_skills(s.name) >= {s.name} or s.regex for s in SKILLS)


def test_mentions_and_unknown_terms():
    assert mentions("Kubernetes", "We run K8s")
    assert mentions("PagerDuty", "On-call with PagerDuty")  # not catalogued: plain word search
    assert not mentions("PagerDuty", "on-call rotation")
    assert not term_in_text("   ", "anything")
    assert term_in_text("SOX compliance", "Experience with SOX compliance testing")


def test_related_skills_share_a_purpose():
    assert related("Jenkins", {"GitHub Actions", "GitLab CI", "Python"}) == ["GitHub Actions", "GitLab CI"]
    assert related("Jenkins", {"Python"}) == []
    assert related("Not A Skill", {"Python"}) == []
    assert group_of("Not A Skill") is None


# -- a skill inside a longer skill's name -----------------------------------------------


@pytest.mark.parametrize(
    "text,expected",
    [
        ("GitHub Actions", {"GitHub Actions"}),
        ("GitLab CI", {"GitLab CI"}),
        ("Azure DevOps", {"Azure DevOps"}),
        ("Azure Pipelines", {"Azure Pipelines"}),
        ("Experience with GitHub Actions and Docker", {"GitHub Actions", "Docker"}),
    ],
)
def test_a_post_asking_for_github_actions_has_not_asked_for_git(text, expected):
    """ "GitHub" is an alias of Git, so a post asking only for GitHub Actions registered two
    requirements. That inflates what the score divides by and hides the warning about posts with
    too few recognised skills to be worth a percentage."""
    assert find_skills(text, named_outright=True) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("GitHub Actions", {"GitHub Actions", "Git"}),
        ("Azure DevOps", {"Azure DevOps", "Azure"}),
    ],
)
def test_a_resume_saying_github_actions_does_show_git(text, expected):
    """The other half of the same call. Dropping Git here would mark it missing against a post
    that asks for Git, which argues someone out of applying over a skill they plainly have."""
    assert find_skills(text) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Git, Docker, GitHub Actions", {"Git", "Docker", "GitHub Actions"}),
        ("Skills: Git and Azure", {"Git", "Azure"}),
        ("Azure Pipelines on Azure", {"Azure Pipelines", "Azure"}),
    ],
)
def test_a_skill_named_in_its_own_right_still_counts(text, expected):
    """Only a mention inside a longer one is dropped, never the skill itself."""
    assert find_skills(text, named_outright=True) == expected


def test_the_thin_evidence_warning_is_not_hidden_by_a_phantom_skill():
    """Two real skills read as three, which is the threshold, so the warning stayed quiet."""
    from app.matcher import analyze

    analysis = analyze("Requirements: GitHub Actions and Docker", "Skills: GitHub Actions, Docker")
    assert analysis.skills_compared == 2
    assert analysis.thin
    assert any("2 skills in this post were recognised" in note for note in analysis.notes)


def test_finding_skills_stays_fast_on_a_full_length_resume():
    """The first version of this compared every pair of matches and took 1.2 seconds on a
    20,000 character input, which is a visible wait and a cheap way to tie up the server."""
    import time

    from app.matcher import MAX_TEXT

    text = ("Built CI pipelines in GitHub Actions with Docker, Terraform and AWS at scale. " * 400)[:MAX_TEXT]
    start = time.perf_counter()
    find_skills(text, named_outright=True)
    assert time.perf_counter() - start < 0.5


# -- lambda the keyword is not Lambda the AWS service -----------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Comfortable with lambda expressions and streams in Java",
        "Used lambda functions and list comprehensions in Python",
        "Prefers a lambda over a named function here",
    ],
)
def test_the_lambda_keyword_is_not_an_aws_service(text):
    """A Java post saying "lambda expressions" listed AWS Lambda as a skill the reader lacked,
    for a service the post never mentioned."""
    assert "Lambda" not in find_skills(text, named_outright=True)


@pytest.mark.parametrize(
    "text",
    ["Experience with AWS Lambda and S3", "Deployed a Lambda behind API Gateway", "Skills: Lambda, EC2, S3"],
)
def test_the_aws_service_is_still_recognised(text):
    assert "Lambda" in find_skills(text, named_outright=True)


def test_a_java_post_does_not_report_a_missing_aws_service():
    from app.matcher import analyze

    analysis = analyze("Requirements: Java, lambda expressions and streams", "Skills: Java, Python")
    assert [m.skill for m in analysis.missing] == []
