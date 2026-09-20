//! Pairwise metric kernels — populated in Task 7.
//!
//! The full surface mirrors `PAIRWISE_METRICS` in
//! `neo_qa4raster/src/neo_qa4raster/io/schema.py`. This stub exists
//! so the module layout in `specs/SPEC-rust-core.md` § Project
//! Structure compiles from Task 5 onward.
//!
//! The canonical [`PairwiseMetric`] enum lives in
//! [`crate::dataset::schema`] (mirrored from the Python schema in
//! Task 6). It is re-exported here so callers can write
//! `metrics::pairwise::PairwiseMetric` for ergonomics.

pub use crate::dataset::schema::PairwiseMetric;
