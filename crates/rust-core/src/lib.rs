//! `rust-core` — the compiled metric kernel and zarr streaming loop.
//!
//! Per `specs/SPEC-rust-core.md`, this crate owns the hot path over
//! chunked zarr data for soil-moisture cross-validation. The public
//! API surface is declared in `api.rs` and consumed by `pyo3-bindings`.
//!
//! This file is intentionally empty for Task 2 (Cargo workspace
//! scaffold). Submodules (`dataset/`, `metrics/`, `stream/`,
//! `output/`) and the `api` module are populated in Task 5.
