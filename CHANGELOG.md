# Changelog

All notable changes to Honest Fit are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Years requirements are now answered from the resume rather than handed back. Date ranges are read in the
  forms resumes use (spelled or numeric months, open-ended "Present"), overlapping spans are merged so a
  month is counted once, and a requirement that names no skill gets a verdict with the shortfall as a
  number. A requirement that names a skill is deliberately not answered: a date range says when a job ran,
  not what was in it. `resume_years`, `resume_spans` and `resume_years_partial` are in the JSON.
- A resume claiming more years than its own dates support is pointed out, with both numbers. A gap under a
  year is treated as rounding and passes without comment.
- Text uploads are read as UTF-16 (what Notepad calls "Unicode"), UTF-8 with or without a byte order mark,
  or cp1252, instead of UTF-8 only. A `.txt` saved by a word processor was being refused as an unsupported
  file type, and a UTF-8 mark was left glued to the first letter of the name.
- A score built on one or two recognised skills is now labelled "hint only" beside the number, and a note says
  how many comparisons it rests on. A post that describes the work in prose rather than listing tools could
  otherwise show 100% from a single match, which was the most flattering number on the page and the least
  earned. `skills_compared` and `thin` are in the JSON API for callers that show the score.

### Fixed
- A job post could close the fence that marks it as data. Removing "</job_post>" from "</job_</job_post>post>" left a
  working "</job_post>" behind, and other spellings of the tag were not removed at all.
- The honesty guard compared digits and ignored what followed them, so "$500" could be rewritten as "$500K", "20" as
  "20M" and "5 reports" as "5x". Amounts are now compared at full size, which also stops "1,000,000" and "1 million"
  from being treated as different.
- Any word with a month's letters in it was read as that month, so "Marketing 2020 - Present" counted as a job from
  March 2020 and added years of experience the resume had not dated.
- Hard requirements written with a curly apostrophe were missed, which is how job boards write them: "valid
  driver’s license" and "we can’t sponsor".
- Most ways of refusing sponsorship were missed. "Unable to sponsor" was found, but "unable to provide
  sponsorship", "will not sponsor", "cannot offer visa sponsorship" and "not eligible for sponsorship" were not, so
  a post that rules out visa holders came back with no hard requirements.
- A date range in the future was counted as experience, so a typed year or an incoming role bought years of seniority. Ranges starting after this month are dropped and ones merely ending later are clipped to now.
- A truncated resume no longer gets a years verdict. Its total is a floor rather than a sum, and comparing a floor to "6+ years" produced a confident shortfall that could be the opposite of true.
- "0-1 years as a software engineer" was reported as a requirement for "0+ years of experience". A floor of
  zero screens nobody out, so entry-level ranges no longer appear under years of experience, and a post whose
  only years line is one of them no longer carries the years note.
- A years requirement stated twice in one post, once in the requirements list and again in the blurb, was
  listed twice. Identical requirements are now reported once, and required beats preferred when a post says
  both.
- A job post or resume longer than 20,000 characters was cut silently, and anything past the cut was reported
  as absent rather than unread. A 36,000 character post with "Must be a US citizen" near the end came back with
  no hard requirements at all. Both inputs now say how many characters went unread, and the JSON carries
  `job_unread` and `resume_unread`.
- The on-site hard requirement was only found when a post wrote "N days per week in the office". Real posts say
  "5 days/week in our New York office", "4 days/week in person", "work full time, in person, in Chicago" and
  "In office", and all of those were missed, which is the one gate an applicant most needs to see. Thirteen
  phrasings are now recognised, and nine lines that merely mention an office or being in person are still not
  treated as a location rule.

### Security
- pypdf raised to 6.21.4 and opentelemetry-api to 1.45.2 ahead of the two-week cooldown.
  pypdf 6.21.3 and 6.21.4 fix seven denial-of-service advisories (CVE-2026-119203 to -119209) in which a
  crafted PDF burns memory or time, which is exactly what an uploaded resume is.

## [0.2.0] - 2026-10-28

### Added
- Upload a resume as a PDF, Word .docx, or text file (up to 2 MB). The extracted text fills the resume box so
  you can check it before analyzing. `POST /api/resume-text` returns the same text as JSON.
- Upload safety: type detection by contents, size and page limits, zip-bomb and XML-attack protection with
  defusedxml, and parsing in a separate process with time and memory limits.
- A second Atheris fuzz target for the upload readers, and a property test that any bytes give text or a
  friendly error.

### Fixed
- A malformed PDF with an unknown compression filter raised an unhandled error in the in-process reader.
  Found by the new fuzz target within two minutes; any parser failure now becomes a clear message.

### Security
- pypdf raised to 6.21.2 ahead of the two-week cooldown for six denial-of-service advisories.

## [0.1.0] - 2026-10-28

### Added
- Keyword analysis that works with no AI: a catalogue of about 170 skills with their aliases, required versus
  nice-to-have detection, evidence lines from the resume, related experience for missing skills, and a fit score.
- Local AI with Ollama (default model `llama3.2:3b`): extra requirements the catalogue missed, and wording tips.
- The honesty guard, which blocks tips that quote lines not in the resume, add skills, or add numbers.
- Web page and JSON API (`POST /api/analyze`), with strict security headers and no accessibility violations.
- Docker image (non-root, read-only) and a compose file that runs the app with Ollama.
- CI with tests, property-based fuzzing, a 95% coverage gate, and security scanning.

### Security
- certifi raised to 2026.10.19 (PYSEC-2026-4320) and filelock to 4.2.1 or later in CI tools, ahead of the
  two-week dependency cooldown.

[0.2.0]: https://github.com/Abhirup-code/Honest_Fit/releases/tag/v0.2.0
[0.1.0]: https://github.com/Abhirup-code/Honest_Fit/releases/tag/v0.1.0
