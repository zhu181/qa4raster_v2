//! Dataset handle layer.
//!
//! Populated across Tasks 5–7:
//!
//! - [`reader`] — zarr-rs read of a single dataset (Task 7).
//! - [`schema`] — metric schema mirroring
//!   `neo_qa4raster/src/neo_qa4raster/io/schema.py` (Task 6).
//!
//! This file's job in Task 5 is to declare the empty submodule
//! layout and the [`DatasetStore`] handle stub that the streaming
//! runner will own.

pub mod reader;
pub mod schema;

/// Typed handle over an open dataset zarr group.
///
/// Holds the `time`/`lat`/`lon`/`gpi` arrays plus the named
/// variable. The streaming runner iterates over pixel indices
/// `(0..n_pixels)` and reads `(T,)` slices via [`Self::pixel_ts`].
#[derive(Debug)]
pub struct DatasetStore {
    // Populated in Task 7. Empty in Task 5.
    _private: (),
}
