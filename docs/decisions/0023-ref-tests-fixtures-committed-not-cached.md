---
status: ACCEPTED
date: 2025-02-28
source-of-truth: specs/SPEC-ref-tests.md Resolved Decisions #2 (OQ2 = A)
---

# ADR-0023: `ref-tests` fixtures are committed, not cached

## Context

The integration gate (`ref-tests`) needs the same fixtures on
every CI run as every developer's machine. Three options:

1. **Generate fixtures in CI** — `scripts/build_fixtures.py`
   runs in the CI pipeline; fixtures are produced from a
   known seed.
2. **Generate fixtures on demand, cache them** — `pytest`
   discovers a fixture; a `conftest.py` produces it if
   missing.
3. **Commit fixtures to the repo** — `crates/ref-tests/
   fixtures/*.zarr/` is part of `git`.

Generation in CI keeps the repo small and ensures fixtures
are always fresh; but a flaky generation step fails CI in a
way that is hard to debug. Cache-on-demand is invisible —
fixtures appear from nowhere; reproducibility is at the mercy
of the generation script.

The fixtures are small (a few KB each per
`SPEC-ref-tests.md` § Resolved Decisions #3 — one bbox, one
year, every-other-day SMAP, ≈ 180 timesteps). The
`.gitignore` rule `*.zarr/` excludes binary zarr stores by
default; the project re-includes `crates/ref-tests/fixtures/
*.zarr/` because the fixtures are the integration gate.

## Decision

Reference fixtures are committed to the repo, not regenerated
in CI. `scripts/build_references.py` is a developer tool,
owned by the `ref-tests` module, run by humans when a metric
or fixture changes. It is **not** part of CI; CI consumes
the committed values.

Drift between `next_qa4raster` and the reference values is a
visible signal in `git log`, not a silent CI failure.

## Alternatives considered

### Generate in CI

- Pros: small repo; always fresh.
- Cons: generation is flaky-prone; failure mode is "CI is red
  and nobody knows why".
- Rejected: the cost of a flaky generation step outweighs
  the cost of a few KB of binary data in the repo.

### Generate on demand

- Pros: zero repo footprint; zero CI footprint.
- Cons: the generation script is on the critical path; if
  the generator drifts from the data shape, every developer
  sees a different failure.
- Rejected: too magical; the repo is the source of truth.

### Download fixtures from a separate artefact store

- Pros: separate lifecycle from the source repo.
- Cons: extra CI step; artefact-store availability is a new
  failure mode; the artefact store is now part of the
  dependency graph.
- Rejected: over-engineered for v1.

## Consequences

- **Positive:** CI is deterministic; "CI is red" means
  "the code changed, not the data changed".
- **Positive:** `git log crates/ref-tests/fixtures/` is the
  history of fixture changes — every fixture change is a
  commit, not a silent artefact.
- **Positive:** the fixtures are small (~5 KB per fixture);
  the repo footprint is negligible.
- **Negative:** the `.gitignore` rule `*.zarr/` has to be
  negated (`!crates/ref-tests/fixtures/*.zarr/`) for the
  fixtures to be committed. This is a deliberate
  contradiction with the general rule and is documented
  inline in `.gitignore` (per AGENTS.md "spec wins — flag the
  contradiction").
- **Negative:** every fixture change is a code review event;
  reviewers have to know what the fixture is for.

## Cross-references

- `specs/SPEC-ref-tests.md` Resolved Decisions #2.
- `crates/ref-tests/fixtures/` — the committed fixtures.
- `scripts/build_references.py` — the regeneration tool
  (developer-only).
- `.gitignore` — the `!crates/ref-tests/fixtures/*.zarr/`
  negation with the inline contradiction-flagging comment.
- AGENTS.md § "Never: Hand-edit zarr test fixtures" — the
  rule that regeneration must go through
  `scripts/build_references.py`, not hand-edit.