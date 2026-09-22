---
status: ACCEPTED
date: 2025-03-20
source-of-truth: specs/SPEC-analysis-reader.md § Tech Stack; tasks/todo.md — Task 17 Implementation Notes
---

# ADR-0028: `netCDF4` is an unconditional runtime dependency

## Context

`ResultReader.to_netcdf(path)` is part of the documented
public surface (`SPEC-analysis-reader.md` § Public Python
Surface). It writes a netCDF4 file from the result zarr.

`netCDF4` is a non-trivial Python dep — it links against
`libnetcdf` (a C library); the build / install cost is real.
Options:

1. **Optional dep** — declare `netCDF4` as an
   `[project.optional-dependencies]` extra. Users who want
   `to_netcdf` install `pip install next_qa4raster[netcdf]`.
2. **Unconditional dep** — declare `netCDF4` in
   `[project].dependencies`. Every install pays the cost.

`SPEC-analysis-reader.md` § Tech Stack names `xarray` and
`netCDF4` explicitly. `xarray` already pulls in
`netCDF4` as a hard dep for its `to_netcdf` method (it
imports `netCDF4` at module import time), so users of
`xarray` already pay the cost.

## Decision

`netCDF4` is an unconditional runtime dep, declared in
`[project].dependencies` in `pyproject.toml`. Users who don't
need `to_netcdf` still pay the cost; the cost is small
because `xarray` already requires it.

Per AGENTS.md § "Ask first: Adding a new dependency", the
choice was asked; the answer was unconditional runtime dep
(matches the documented `to_netcdf` public surface).

## Alternatives considered

### Optional dep with `pip install next_qa4raster[netcdf]`

- Pros: users who don't need `to_netcdf` don't pay the cost.
- Cons: `xarray` already pulls in `netCDF4`; the savings are
  illusory. Two install paths means two test paths; the
  optional path is under-tested by default.
- Rejected: no real savings; doubles the install surface.

### Implement `to_netcdf` via `xarray.Dataset.to_netcdf` only

- Pros: xarray is already a runtime dep.
- Cons: same effect — xarray pulls in `netCDF4`.
- Rejected: the cost is the same; the choice is just where
  to declare it.

### Skip `to_netcdf` from the public surface

- Pros: zero deps.
- Cons: removes a documented public surface element;
  downstream consumers who want netCDF output (for
  compatibility with `qa4sm-reader` and other netCDF
  tooling) have to roll their own.
- Rejected: the spec documents `to_netcdf`; the cost of
  removing it is higher than the cost of declaring `netCDF4`.

## Consequences

- **Positive:** the public surface matches the spec; users
  who install `next_qa4raster` get everything the spec
  promises.
- **Positive:** `xarray`'s import-time `netCDF4` requirement
  means the dep is already paid; declaring it in
  `pyproject.toml` is just being honest about it.
- **Positive:** no install-path branching in the test
  suite; the full suite runs on the default install.
- **Negative:** users who want a slim install (no
  netCDF4 support) have to fork or wait for a future
  optional-dep refactor.
- **Negative:** `libnetcdf`'s build / install cost is paid
  on every install; on Windows this is the most-painful
  part of the `next_qa4raster` install story. Mitigated by
  `cibuildwheel` + maturin's pre-built wheels for
  `netCDF4` on Windows + Linux.

## Cross-references

- `specs/SPEC-analysis-reader.md` § Tech Stack — the
  `xarray` + `netCDF4` declaration.
- `tasks/todo.md` Task 17 Implementation Notes — the
  decision and the user-acknowledgement.
- `pyproject.toml` `[project].dependencies` — the dep
  declaration.
- ADR-0021 — the `validate` subcommand that
  `to_netcdf` lives alongside.