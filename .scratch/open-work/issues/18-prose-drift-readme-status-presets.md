# 18: Prose drift — README, STATUS, presets/README and SPEC-dist contradict the tree

**Found:** 2026-10-18, by auditing the code against the docs while building
`docs/next_qa4raster-design-figure.tex`. Not a migration from `tasks/todo.md` —
a new finding.

**This ticket is an enumeration, not a fix session.** Every item below was
found by reading the working tree. None has been corrected. They are listed so
the next agent does not have to rediscover them, and so the count is on the
record rather than in someone's head.

`AGENTS.md` records the general principle — `docs/STATUS.md:555-560`: "**A
status line is a claim, not a measurement.** … both this file and the ledger's
own header have been wrong about it. The test counts … had drifted by 72
tests." This ticket is that failure mode, itemised.

## A. Claims contradicted by the repo's own newer record

| # | Location | Says | Actually |
| --- | --- | --- | --- |
| A1 | `README.md:239-255` | ref-tests compares every metric against **`neo_qa4raster`'s PyTorch path**, citing ADR-0024 | ADR-0029 `:56-67, :77-79` supersedes both: the deprecated repo "is no longer ground truth" and its code references "are historical, not load-bearing" |
| A2 | `README.md:264-266` | "27 ADRs" | `docs/decisions/` holds **49** files, `0001`–`0050` |
| A3 | `README.md:110-120` | test counts 120 cargo / 130 / 43 / 29 | `docs/STATUS.md:352-373` re-measures 2026-10-17: ~160 cargo / 257 / 43 / 47 |
| A4 | `README.md:208-210` and `tasks/todo.md:9606` | **37** (shape, year) pairs, all validated | `docs/campaign-manifest.json` holds **41**; `docs/campaign-inventory.json` holds **56** rows. `tasks/todo.md:9618-9621` shows this exact number being "wrong before" |
| A5 | `docs/STATUS.md:369` vs `:440` | 684 convert tests / "all **545** tests in that suite pass" | one file, two numbers |
| A6 | `presets/README.md:110-112` | "SMAP years cannot be converted in one pass (34 GB and 50 GB predicted)" | `docs/performance-envelope.md:423` records this as **wrong** — it fits at ~24–28 GB |
| A7 | `presets/README.md:308-312` | the `MB/day` slice model is current | `docs/performance-envelope.md:428` records `92.7 MB/day` as **superseded** by the `936 + 74.2·T` peak model |
| A8 | `presets/README.md:249-259` | SMAP full-year peak **23.8 GB** (from a `PEAK_RSS_MB=23762.3` sample) | `docs/performance-envelope.md:167-174`: five years measured 24 503 / 27 519 / **28 083** / 26 577 / 27 833 MB. "Treat **28.1 GB as the working peak**" |
| A9 | `presets/README.md:326` | "run the year presets on a **≥64 GB** machine" | `docs/intent/full-archive-validation-campaign.md:12-14, 103-104` says the campaign target is a "single **32 GB / 8-core** workstation". Both may be right at different scopes; neither says which applies |

## B. Specs that predate the decisions they should reflect

| # | Location | Problem |
| --- | --- | --- |
| B1 | `specs/SPEC-dist.md:60` | "Three `pyproject.toml` files: root, `tools/convert/`, and one inside `crates/pyo3-bindings/`". `tools/archive/` (ADR-0045) is absent from that sentence **and** from the layout at `:68-107`. The module is missing from the spec entirely |
| B2 | `specs/SPEC-dist.md:395-399` | still describes `SPEC-analysis-reader.md` as an in-repo module, superseded by ADR-0050 |
| B3 | `specs/SPEC-dist.md:29-44`, `:339-355` | acceptance and success criteria describe a three-distribution world, and criterion 5 ("publishes wheels to TestPyPI") is unmet — `git tag --list` is **empty** |
| B4 | `docs/intent/next-qa4raster-analysis.md:82-84` | lists `pytesmo` among the analysis package's dependencies; the shipped `next_qa4raster_analysis/pyproject.toml` does **not** declare it |

## C. Packaging and licence facts with no repository record

| # | Finding |
| --- | --- |
| C1 | **No `LICENSE` file is committed**, though all five manifests declare MIT and `specs/SPEC-dist.md:72` lists `LICENSE` in the intended layout. `README.md:311-314` admits it: "TBD" |
| C2 | **No third-party licence audit exists** — no `NOTICE`, no `THIRD-PARTY-LICENSES`, no REUSE manifest. Clearance for the ~61 resolved Python packages and ~182 Rust crates is **not checkable from the repo**. Relevant because `shapely` is LGPL-2.1 and `llvmlite`/`scipy` carry third-party notices |
| C3 | `uv.lock` resolves against `https://pypi.tuna.tsinghua.edu.cn/simple/` — a **device-specific mirror**, contradicting `specs/SPEC-dist.md:62` ("Lockfiles … committed → **Reproducible installs**") |
| C4 | the `figures` extra (`pyproject.toml:81-92`: matplotlib, scikit-learn, pyproj) is **absent from `uv.lock`**, which declares `provides-extras = ["dev"]`. `matplotlib` appears nowhere in the lockfile, yet is installed in `.venv` — so the environment came from a resolution the repo does not record |

## D. The maintenance-cost claim that does not exist

The repo contains **no quantified statement** that this design reduces
maintenance cost. Searched `docs/`, `specs/`, `tasks/`, `CHANGELOG.md` for
`maintenance cost|single canonical|canonical path|one implementation|fewer
implementations`: the only hit is `specs/SPEC-dist.md:323`, and it is an
argument *against* adding a CI job.

Three hedged positives exist and none is a measurement:
`docs/decisions/0029-…md:153-156` ("the clean-machine build/test/lint story
becomes **plausible**"), `docs/decisions/0002-…md:94-96` ("a single source of
truth — **no second-language drift**"), `docs/decisions/0050-…md:25-29` (the
cost is "**release coupling**", not compute).

Two counterweights worth recording before anyone writes the claim:

- **Deprecation is incomplete.** `docs/intent/deprecate-neo_qa4raster.md:93-96`:
  other formats "still require a separate `neo_qa4raster` install".
- **`local_qa4sm` has no deprecation record at all** — no ADR, no intent doc.
  `AGENTS.md` and `README.md:7-8` only call it "superseded".
- **The split added surface.** `docs/decisions/0050-…md:216-220`: a result
  store "no longer contains `.q4r/ismn_aggregates.json`" — a user-visible
  output change — and `:229-231` records the old import path breaking "with
  **no deprecation message**".

**Status:** ready-for-agent — this is mechanical prose correction against
artefacts that exist in the tree. No design decision is required, so it does
not bind to the "Ask first" list.

## Acceptance criteria

- [ ] A1–A9 each corrected or annotated with a "superseded by <path>" pointer
- [ ] B1–B3 corrected in `SPEC-dist.md`, with its Changelog updated per
      `AGENTS.md` ("Update the spec before changing the code")
- [ ] B4 reconciled — either the intent doc or the shipped manifest is wrong
- [ ] C1 committed: an MIT `LICENSE` file
- [ ] C2 either a third-party licence audit or an explicit statement that
      clearance is not repo-verifiable
- [ ] C3 / C4 resolved: lockfile regenerated without the device mirror and
      with the `figures` extra present
- [ ] D: decide whether the repo wants a maintenance-cost claim at all. If
      not, record that decision so the next agent stops looking for one

**Note on scope:** this ticket deliberately does **not** touch
`specs/SPEC-rust-core.md`, ADR-0010 or ADR-0011. Those are tickets 14, 15 and
16, and per `AGENTS.md` a spec change is not bundled into an unrelated sweep.

**Blocked by:** nothing.
