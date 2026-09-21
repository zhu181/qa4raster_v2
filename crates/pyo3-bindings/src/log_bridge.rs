//! `tracing` → Python `logging` bridge.
//!
//! Task 10 (pyo3-bindings scaffold) leaves this as a stub. Task 11
//! installs the custom `tracing_subscriber::Layer` that forwards
//! Rust log events into the `next_qa4raster._native` logger, per
//! `specs/SPEC-pyo3-bindings.md` § Logging Bridge.
//!
//! Direction is one-way (Rust → Python). Python logs do not enter
//! Rust.

#![allow(dead_code)] // Scaffold — populated in Task 11.
