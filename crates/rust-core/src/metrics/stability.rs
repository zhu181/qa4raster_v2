//! Stability kernels (Theil-Sen slopes) — populated in Task 7.
//!
//! Matches `STABILITY_METRICS` in
//! `neo_qa4raster/src/neo_qa4raster/io/schema.py`.
//!
//! The canonical [`StabilityMetric`] enum lives in
//! [`crate::dataset::schema`] (mirrored in Task 6) and is re-exported
//! here. Stability metric names carry a `bulk|` prefix (per the Python
//! schema); the enum variants are bare and [`StabilityMetric::metric_name`]
//! returns the full prefixed key.

pub use crate::dataset::schema::StabilityMetric;
