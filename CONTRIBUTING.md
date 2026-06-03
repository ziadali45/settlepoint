# Contributing

## Setup

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.lock
.venv/bin/pip install -r requirements-runtime.lock
.venv/bin/pip install -e . --no-deps
```

## Checks (all must pass)

```bash
.venv/bin/python -m pytest --cov=settlepoint --cov-report=term-missing
.venv/bin/ruff check src tests tools
.venv/bin/ruff format --check src tests tools
.venv/bin/mypy
.venv/bin/python tools/check_duplication.py src tests --max-filtered-pct 32 --max-blocks 7
.venv/bin/pip-audit -r requirements-dev.lock
.venv/bin/pip-audit -r requirements-build.lock
.venv/bin/pip-audit -r requirements-runtime.lock
docker build -t settlepoint .   # if Docker is available; CI always builds it
```

Duplication ceilings ratchet down only. If a change needs a higher ceiling,
that is a design discussion, not a number edit.

`.editorconfig` mirrors the enforced formatting (4-space Python indent,
100-column lines, LF endings); an editor that honours it keeps files
conforming before ruff format ever runs.

## Conventions

- One logical change per commit, conventional-commit prefixes, tests green
  at every commit.
- Domain rules live in the domain modules; the CLI only parses, calls and
  formats. New validation goes in `specs.py` so the CLI, imports and tests
  share it.
- Invalid input fails with a typed error and a stable code. Never clamp,
  default or silently skip.
- Money is integer USD cents; energy tariffs are integer milli-cents
  per unit. Quantities that can go negative in reality still may not
  drive recorded stock below zero.
- Schema changes are append-only migrations in `store.py`, with an
  upgrade test. Export/import table lists in `transfer.py` must cover
  new tables in foreign-key order.
- Update `docs/commands.md` in the same change as any CLI surface change;
  tests enforce that every command and global option is documented,
  examples run, and the architecture doc covers every module.
- Changelog entries go under Unreleased; the version lives only in
  `pyproject.toml` and `settlepoint.__version__` must match it.
