//! Output zarr writer — populated in Task 7.
//!
//! [`writer`] performs the actual zarr-rs writes. Per
//! SPEC-rust-core.md § "Always", output is written atomically
//! (temp dir + rename) so a mid-write crash never leaves a
//! half-written store.
pub mod writer;
