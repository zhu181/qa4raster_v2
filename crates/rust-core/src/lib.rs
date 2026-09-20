//! `rust-core` — the compiled metric kernel and zarr streaming loop.
//!
//! Per `specs/SPEC-rust-core.md`, this crate owns the hot path over
//! chunked zarr data for soil-moisture cross-validation. The public
//! API surface is declared in [`api`] and consumed by `pyo3-bindings`.
//!
//! Module layout (all submodules are empty stubs in Task 5; each is
//! populated by its dedicated task per `tasks/todo.md`):
//!
//! - [`api`] — the stable surface `pyo3-bindings` wraps.
//! - [`dataset`] — typed zarr group handle + schema mirror.
//! - [`metrics`] — pairwise / tcol / stability / bootstrap kernels.
//! - [`stream`] — pixel-chunk streaming runner + job plan.
//! - [`output`] — atomic zarr result writer.
//! - [`error`] — `CoreError` returned by every fallible public API.

#![doc(test(attr(deny(warnings))))]

pub mod api;
pub mod dataset;
pub mod error;
pub mod metrics;
pub mod output;
pub mod stream;
