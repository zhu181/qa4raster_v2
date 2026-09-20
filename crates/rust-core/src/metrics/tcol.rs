//! Triple collocation (tcol) kernels — populated in Task 7.
//!
//! Computes SNR / err_std / beta for the (reference, comparison_a,
//! comparison_b) triple per pixel, matching `TCOL_METRICS` in
//! `neo_qa4raster/src/neo_qa4raster/io/schema.py`.
//!
//! The canonical [`TcolMetric`] enum lives in
//! [`crate::dataset::schema`] (mirrored in Task 6) and is re-exported
//! here.

pub use crate::dataset::schema::TcolMetric;
