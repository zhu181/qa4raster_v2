//! Streaming runner over pixel chunks — populated in Task 7.
//!
//! The [`plan`] submodule defines the job graph
//! `(dataset_pair, metric) → PixelJob`; this submodule owns the
//! rayon-driven parallel iterator that materialises metric values
//! without ever holding the full `(T, N)` tensor in memory.
pub mod plan;
