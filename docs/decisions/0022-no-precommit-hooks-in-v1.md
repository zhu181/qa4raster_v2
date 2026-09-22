---
status: ACCEPTED
date: 2025-04-01
source-of-truth: specs/SPEC-dist.md Resolved Decisions #2 (OQ2 = A)
---

# ADR-0022: No pre-commit hooks in v1

## Context

Pre-commit hooks catch the same lint / format / test failures
that CI catches, but on the developer's machine before the
push. Two options:

1. **Pre-commit hooks + CI** — catch twice; first on the
   developer's machine, then in CI.
2. **CI only** — CI's lint jobs (clippy with `-D warnings`,
   ruff check, ruff format --check) catch everything; they
   run in CI rather than only on the developer's machine.

Pre-commit hooks have a cost: setup time on every clone,
maintenance burden (the `.pre-commit-config.yaml` has to
track the same toolchain versions CI uses), and "works on
my machine" noise (a developer's pre-commit can drift from
CI's).

The author is the only contributor (per
`docs/intent/next-qa4raster.md` § User). Pre-commit pays for
itself when there are multiple developers making conflicting
choices.

## Decision

No `.pre-commit-config.yaml` in v1. CI's lint jobs catch
everything a pre-commit hook would catch.

If/when the team grows past one or two contributors and
pre-commit starts paying for itself, a v2 follow-up adds
`.pre-commit-config.yaml` pinned to the same toolchain
versions as CI.

## Alternatives considered

### Pre-commit + CI

- Pros: catch issues earlier (on `git commit`, not on push).
- Cons: setup + maintenance cost; "works on my machine"
  noise; duplicate work with CI.
- Rejected: the single-contributor / small-team case doesn't
  justify the overhead.

### Pre-commit only

- Pros: even faster feedback than CI.
- Cons: a contributor who skips pre-commit (skip flag, broken
  install, etc.) silently bypasses the lint gate; CI as the
  only enforcement point is the safe baseline.
- Rejected: CI is the canonical lint gate; pre-commit is
  optional.

### No lint at all

- Pros: zero setup.
- Cons: the rest of the engineering quality bar breaks.
- Rejected: not on the table.

## Consequences

- **Positive:** zero per-clone setup; CI is the canonical
  lint gate; the lint pipeline is one place to maintain.
- **Positive:** contributors who skip pre-commit (broken
  install, --no-verify, etc.) don't bypass the gate.
- **Negative:** the lint feedback loop is "push to PR",
  not "commit locally". For a solo / small-team workflow,
  this is fine; for a multi-team workflow, the loop is slow.
- **Negative:** the toolchain drift between CI and local
  is on the developer's machine; a developer who runs
  rustfmt locally against a different version than CI sees
  noise. Mitigated by `rust-toolchain.toml` pinning.

## Cross-references

- `specs/SPEC-dist.md` Resolved Decisions #2.
- `.github/workflows/ci.yml` — the lint jobs (`lint-rust`,
  `lint-python`) that are the canonical lint gate.
- `rust-toolchain.toml` — pins the toolchain so local
  rustfmt / clippy match CI.