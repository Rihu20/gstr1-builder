# Contributing to gstr1-builder

Thank you for helping! This project is beginner-friendly. If you are new to open
source, start with [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md).

## Setup

```bash
git clone https://github.com/Rihu20/gstr1-builder.git
cd gstr1-builder
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Ground rules

1. **No hardcoded tax law.** Every rate, threshold, due date, state code or schema
   version lives in a file under `src/*/data/` with a `source` and a
   `last_verified` date. If you change a value, update both fields and cite the
   official CBIC / CBDT / GSTN notification or circular in your PR.
2. **Tests for everything.** Every bug fix gets a test that fails before the fix.
3. **Keep it simple.** Plain functions, type hints, docstrings. Avoid new
   dependencies unless really needed.
4. **Small PRs.** One change per pull request is easiest to review.

## Pull request checklist

- [ ] `pytest` passes locally
- [ ] New/changed behaviour has tests
- [ ] Data changes cite an official source and update `last_verified`
- [ ] `CHANGELOG.md` updated under "Unreleased"

## Reporting a wrong rate or rule

Open an issue using the "Bug report" template and link the official source
(notification number, date, and URL). Tax correctness reports are our highest
priority.
