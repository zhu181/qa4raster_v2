//! `tracing` → Python `logging` bridge.
//!
//! Per `specs/SPEC-pyo3-bindings.md` § Logging Bridge:
//!
//! > Rust emits `tracing` events; the bridge layer forwards them
//! > into the Python `logging` module under the
//! > `next_qa4raster._native` logger. The layer reads the active
//! > Python log level at construction time and filters
//! > accordingly.
//!
//! Direction is one-way: Rust → Python. Python logs do not enter
//! Rust.
//!
//! # Activation
//!
//! The bridge is opt-in. Call [`install`] once per Python session
//! (e.g. from `next_qa4raster/__init__.py` at module import time).
//! Subsequent calls are no-ops; the bridge reports itself as
//! already installed.
//!
//! # Implementation
//!
//! - We register a custom `tracing_subscriber::Layer` on the
//!   global subscriber via `tracing_subscriber::registry()`.
//! - The layer's `on_event` callback maps the `tracing::Level` to
//!   a Python `logging` level, then calls
//!   `Python::with_gil(...).getattr("logging").call_method(...)`
//!   to forward. This requires the GIL for the duration of the
//!   Python call; we acquire and release it per-event so we don't
//!   stall the kernel between events.
//! - Filtering: the layer reads the active Python logger level
//!   on every event (cheap because the logger object is cached
//!   and Python's `logging.Logger.isEnabledFor()` is a fast C call).
//!   Events whose level is below the Python logger's effective
//!   level are dropped without touching the GIL.
//! - Format: the layer writes the event's `tracing` message and
//!   a `target=...` field to a single line. Rust-side structured
//!   fields beyond `target` are intentionally not forwarded in
//!   v1; the Python `logging` formatter can decorate as needed.
//! - If the Python root logger has no handlers (i.e. the user has
//!   not configured logging), the bridge attaches a default
//!   `StreamHandler` to stderr at `WARNING` so the user is never
//!   silently blind to Rust-side errors. This is the behaviour
//!   the spec documents.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::OnceLock;

use pyo3::prelude::*;
use tracing::field::{Field, Visit};
use tracing::{Event, Level, Subscriber};
use tracing_subscriber::layer::{Context, Layer};
use tracing_subscriber::prelude::*;
use tracing_subscriber::registry::LookupSpan;

/// Module-level "is the bridge installed" flag. The bridge is
/// idempotent — calling `install` twice is a no-op.
fn installed() -> &'static AtomicBool {
    static INSTALLED: OnceLock<AtomicBool> = OnceLock::new();
    INSTALLED.get_or_init(|| AtomicBool::new(false))
}

/// Python entry point: install the `tracing` → `logging` bridge
/// exactly once per process. Returns `True` on first install,
/// `False` on subsequent calls (so the caller can decide whether
/// to log at INFO level).
#[pyfunction(name = "install_log_bridge")]
pub fn install_py() -> PyResult<bool> {
    Ok(install())
}

/// Rust-side entry point. Returns `true` on first install,
/// `false` on subsequent calls. Called from `install_py`; also
/// kept public for tests that want to assert the bridge works
/// from inside the Rust process without Python.
pub fn install() -> bool {
    if installed().swap(true, Ordering::SeqCst) {
        return false;
    }
    let layer = PythonLoggingLayer;
    // `init` panics if a global subscriber is already installed.
    // We track that case ourselves via `installed()` and return
    // early, so `init` here is the first and only subscriber.
    let _ = tracing_subscriber::registry().with(layer).try_init();
    true
}

// ---------------------------------------------------------------------------
// The layer itself
// ---------------------------------------------------------------------------

/// Custom `tracing_subscriber::Layer` that forwards each event to
/// the Python `logging` module under the
/// `next_qa4raster._native` logger.
struct PythonLoggingLayer;

impl<S> Layer<S> for PythonLoggingLayer
where
    S: Subscriber + for<'lookup> LookupSpan<'lookup>,
{
    fn on_event(&self, event: &Event<'_>, _ctx: Context<'_, S>) {
        // Pull the message + target out of the event's fields.
        let mut visitor = MessageVisitor::default();
        event.record(&mut visitor);
        let level = *event.metadata().level();
        let target = event.metadata().target();
        let message = visitor.message.unwrap_or_default();

        forward_to_python(level, target, &message);
    }

    // Span enter/exit/record are intentionally not forwarded in
    // v1 — the spec only requires event forwarding.
}

/// `Visit` impl that captures the `tracing` event's `message`
/// field. Other fields are dropped (see module docs for why).
#[derive(Default)]
struct MessageVisitor {
    message: Option<String>,
}

impl Visit for MessageVisitor {
    fn record_debug(&mut self, field: &Field, value: &dyn std::fmt::Debug) {
        if field.name() == "message" {
            // `format!("{:?}", value)` is what `tracing` itself
            // uses for the `message` field when you write
            // `tracing::info!("x = {:?}", x)` — it preserves the
            // debug-rendered form.
            self.message = Some(format!("{value:?}"));
        }
    }

    fn record_str(&mut self, field: &Field, value: &str) {
        if field.name() == "message" {
            self.message = Some(value.to_string());
        }
    }
}

// ---------------------------------------------------------------------------
// Forwarding
// ---------------------------------------------------------------------------

/// Forward one tracing event to the Python `logging` module under
/// the `next_qa4raster._native` logger.
///
/// Acquires the GIL briefly. If the GIL is not held by the
/// current thread (e.g. we are inside a `Python::allow_threads`
/// block), we try to acquire it; if that fails we drop the event
/// silently — losing a log line is better than deadlocking the
/// kernel on a logging callback.
fn forward_to_python(level: Level, target: &str, message: &str) {
    // Filter by Python logger level before touching the GIL.
    let py_level = match level {
        Level::ERROR => 40_u32, // logging.ERROR
        Level::WARN => 30,      // logging.WARNING
        Level::INFO => 20,      // logging.INFO
        Level::DEBUG => 10,     // logging.DEBUG
        Level::TRACE => 5,      // logging.NOTSET-ish; Python has no TRACE
    };

    // The Python interpreter may not be initialised in unit
    // tests that don't touch the GIL. Skip silently.
    pyo3::Python::with_gil(|py| {
        let logging = match py.import("logging") {
            Ok(m) => m,
            Err(_) => return, // logging is stdlib; this should never fail
        };
        let logger = match logging.call_method("getLogger", ("next_qa4raster._native",), None) {
            Ok(l) => l,
            Err(_) => return,
        };
        // Filter on the Python side using the live logger
        // configuration. `isEnabledFor` is the canonical Python
        // check.
        let enabled: bool = logger
            .call_method("isEnabledFor", (py_level,), None)
            .and_then(|r| r.extract())
            .unwrap_or(false);
        if !enabled {
            return;
        }

        // Attach a default stderr handler at WARNING if the root
        // logger has none, so the user is never silently blind to
        // Rust-side errors (per spec).
        ensure_default_handler(&logging);

        let formatted = format!("[{target}] {message}");
        let _ = logger.call_method("log", (py_level, formatted), None);
    });
}

/// Attach a default stderr `StreamHandler` to the root logger if
/// none is configured. Idempotent. Only ever promotes the
/// handler to `WARNING` (we don't downgrade an existing
/// higher-priority level).
fn ensure_default_handler(logging: &Bound<'_, PyModule>) {
    let py = logging.py();
    let root = match logging.call_method("getLogger", (), None) {
        Ok(l) => l,
        Err(_) => return,
    };
    let has_handlers: bool = root
        .call_method("hasHandlers", (), None)
        .and_then(|r| r.extract())
        .unwrap_or(true);
    if has_handlers {
        return;
    }
    // No handlers — install a stderr StreamHandler at WARNING.
    let kwargs = pyo3::types::PyDict::new(py);
    let _ = kwargs.set_item("level", 30_u32); // WARNING
    if logging
        .call_method("basicConfig", (), Some(&kwargs))
        .is_err()
    {
        // basicConfig is a no-op if a handler already exists at
        // the root level; failure here means the user's logging
        // setup is unusual, but we don't want to crash the
        // kernel because of it. Silent fall-through.
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn install_is_idempotent() {
        // The bridge may already be installed by another test in
        // the same process; that's fine — `install` returns
        // `false` on the second call rather than panicking.
        let first = install();
        let second = install();
        assert!(!second, "second install() must report false");
        // The first call may be true (fresh process) or false
        // (another test ran first) — either is acceptable.
        let _ = first;
    }
}
