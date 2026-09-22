---
status: ACCEPTED
date: 2025-01-15
source-of-truth: specs/SPEC-dist.md Resolved Decisions #1 (OQ1 = A)
---

# ADR-0007: Trusted publishing from day one

## Context

PyPI publishing requires a credential in the CI runner. Two
options:

1. **Long-lived API token** — generate a PyPI API token, store
   it as a GitHub Actions secret, pass it to
   `pypa/gh-action-pypi-publish` as the `password:` input.
2. **Trusted publishing (OIDC)** — PyPI trusts a GitHub repo
   + workflow + environment triple; the GitHub Actions job
   requests an OIDC token from GitHub, presents it to PyPI,
   PyPI validates and issues a short-lived upload credential.
   No long-lived secret stored anywhere.

Trusted publishing is the modern best practice (PyPI has
recommended it since 2022; every major project on PyPI has
migrated or is migrating). Long-lived tokens are a recurring
supply-chain target: they sit in secret storage forever, every
secret leak audit flags them, and rotating them is a manual
ritual.

The risk in option 2 is that PyPI may not accept the OIDC
publisher setup the first time — there's a one-time setup step
in the PyPI web UI for each project that pins the trusted
publisher to a specific repo + workflow + environment.

## Decision

`release.yml` uses `pypa/gh-action-pypi-publish` with a
trusted-publisher OIDC token. No API tokens in CI secrets.

The PyPI project is configured to accept OIDC from this GitHub
repo as part of the v1 release preparation. This is a manual
owner-side step (PyPI web UI); it must happen before the first
`v*.*.*` tag is pushed.

The `publish-pypi` job has `id-token: write` permission
restricted to that job only (not a global write permission),
matching the upstream action's security recommendation.

## Alternatives considered

### Long-lived API token in GitHub Actions secret

- Pros: simplest mental model; well-understood failure mode.
- Cons: long-lived secret; supply-chain target; rotation is a
  manual ritual; a leak of the GitHub Actions secret exposes
  PyPI upload for the lifetime of the token.
- Rejected: deferred to a fallback if trusted publishing setup
  is rejected by PyPI on the first attempt; v2 adds API-token
  rotation policy if so. Not the v1 default.

### Manual release from a developer's machine

- Pros: no CI credential at all.
- Cons: release is a manual ritual; loses the lock-and-cut
  pattern of "tag → CI builds + publishes"; one developer's
  laptop becomes the source of truth for the artifact.
- Rejected: `release.yml` should be reproducible from any
  machine; manual release doesn't meet the bar.

## Consequences

- **Positive:** no long-lived PyPI credential lives anywhere.
  Rotating the publish capability is "remove the PyPI trusted
  publisher" — a one-click UI operation.
- **Positive:** `release.yml` is reproducible from any machine
  that can push a tag; the artifact is built by CI, not by a
  developer's local toolchain.
- **Positive:** GitHub Actions SHA-pinning of the publish
  action (`pypa/gh-action-pypi-publish@dc37677b2e1c63e2034f94d8a5b11f265b73ba33`
  at implementation time) gives a single supply-chain audit
  point.
- **Negative:** the first release has a manual owner-side step
  (PyPI web UI trusted publisher configuration). The failure
  mode is loud (`pypa/gh-action-pypi-publish` raises
  `EnvironmentProtectionRule`-style errors when OIDC isn't
  configured), so it cannot ship silently broken.
- **Negative:** every workflow action is pinned by SHA, not by
  tag. Dependabot / Renovate is a follow-up to keep the SHAs
  current — out of scope for v1.

## Cross-references

- `specs/SPEC-dist.md` Resolved Decisions #1.
- `specs/SPEC-dist.md` § Versioning and Release — the
  `v0.1.0` example command path.
- `.github/workflows/release.yml` — implementation.
- `tasks/todo.md` — Task 19 Implementation Notes on the
  manual owner-side PyPI setup.
- PyPI docs on trusted publishing: https://docs.pypi.org/trusted-publishers/
  (external — referenced, not relied upon).