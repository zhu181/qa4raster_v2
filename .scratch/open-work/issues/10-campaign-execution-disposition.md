# 10: Full campaign execution — disposition call

**Migrated from:** `tasks/todo.md` L9581, "Task 88: Full campaign execution across every shape and year [IN-PROGRESS]"

**What to decide:** the campaign is complete and the runner can express it, but the campaign has never been *run* through that runner. Decide whether a ~30 h re-run is worth it, or whether the stores plus the verified plan are enough.

**Blocked by:** None.

**Status:** ready-for-human

**Specs:** `specs/SPEC-convert.md`, `specs/SPEC-analysis-reader.md`
**ADRs:** ADR-0050

## Manifest: 37/37 planned (shape, year) pairs present and validated

`scripts/campaign_manifest.py` writes `docs/campaign-manifest.json`:

| shape | years | convert + result | notes |
|---|---|---|---|
| ① NSMC vs ISMN | 2010–2023 | 14/14 | 2024 dropped (363/365) |
| ② SMAP vs ISMN | 2017–2021 | 5/5 | |
| ③ SMAP vs FY-3B | 2017 | 1/1 | supporting intercomparison |
| ④ FY-3B vs ISMN | 2011–2018 | 8/8 | |
| ④ FY-3C vs ISMN | 2014, 2016, 2017, 2019 | 4/4 | |
| ④ FY-3D vs ISMN | 2018, 2019, 2020, 2022, 2023 | 5/5 | 2021 is the only hole |

Total convert footprint ≈ 42 GB (NSMC 1.5–2.0 GB/yr, SMAP 0.8–0.9, FY-3
2.0–2.3).

> **This was first written up as 32/32. It is 37.** 14+5+1+8+4+5 = 37. The
> error was arithmetic in the write-up, not in the manifest. Corrected rather
> than quietly edited, because the same paragraph is the evidence for "every
> planned pair is present".

## What `-Mode campaign` established

`presets/run_full_archive.ps1` gained `-Mode campaign -Product <p>`, making
one invocation per product cover every planned year: convert at
`SliceDays 365`, merge, then validate each year's config.

Verified **without** spending the 30 h:

- `-Mode campaign -Product <p> -PlanOnly` for all five products prints the
  plan, and it matches the manifest's year lists exactly.
- **All 36 planned validate configs resolve on disk, 0 missing.** 36 and not
  37 because shape ③ is a single sat × sat store with no per-year series, and
  is therefore outside the campaign loop *by construction* rather than by
  omission.
- An existing result store is **skipped, never deleted** — the kernel
  refuses to overwrite output and `--overwrite` does not cover it, so the
  runner is resumable without destroying anything.
- The convert loop is narrowed to the planned years. Without that, the
  `-StartYear`/`-EndYear` walk would have swept in the partial archive years
  the campaign deliberately drops.

## What this does **not** establish

> The campaign mode has not been *run* end to end, because that is ~30 h of
> converting that has already been done. What is established is that the
> runner can express the campaign and that the plan matches the manifest.
> **The stores themselves still came from the sibling drivers**
> (`run_fy3_years.ps1`, `run_nsmc_years.ps1`, `run_smap_years.ps1`, …).

So the acceptance criterion — the campaign is *driven from*
`run_full_archive.ps1` rather than hand-invoked — is **not met**. That is the
disposition call.

## ⚠ A caveat in the ledger is now stale

The ledger records: *"`presets/run_full_archive.ps1` is **gitignored** —
`presets/*` is untracked except `presets/README.md`, so the `-Mode campaign`
implementation lives only in this working tree and is *not* in `git log`."*

**This is no longer true.** ADR-0048 tracked `presets/`, and `.gitignore`
now says so explicitly:

> `presets/ is TRACKED, as device-specific settings. This used to be
> excluded. […] They are tracked on a dedicated branch,
> `device-specific-presets`, and `presets/DEVICE-SPECIFIC.md` states the
> device-specificity in the tree itself.`

Verify `run_full_archive.ps1` is on `device-specific-presets` before
deciding. If it is, the durability half of this ticket is closed and the
question reduces to the 30 h.

## The manifest cried wolf — worth keeping in mind

**Two store-name globs in the first version were wrong** (`smap_{year}` and
`ismn_vs_nsmc_smap_{year}` used for shape ①) and it reported 14 shape ①/②
pairs as missing. The data was there; the manifest was wrong. A manifest that
cries wolf is worse than none. The manifest prints a status per pair — `ok`,
`converted, NOT validated`, `validated, convert store gone`, `MISSING` — so
an absent store is never silently absent. Re-run it before trusting it.

## Comments
