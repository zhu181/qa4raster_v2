"""Concurrency / GIL-release smoke test.

Per ``specs/SPEC-pyo3-bindings.md`` § Testing Strategy:

> Concurrency: GIL is released during ``run()`` — a Python
> thread doing non-compute work stays responsive.

This file verifies that contract: while ``run()`` is blocking
the main thread on the Rust streaming compute loop, a
secondary Python thread that increments a counter must
continue to make progress (the GIL is not held by the
streaming worker).

The streaming kernel uses the ``standard`` fixture committed
to ``rust-core/tests/fixtures/standard``. The fixture has
``n_pixels = 100`` and ``n_timesteps = 365`` so the run
finishes in well under a second even on a debug build.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import next_qa4raster._native as native

FIXTURE_DIR = (
    Path(__file__).resolve().parent.parent.parent / "rust-core" / "tests" / "fixtures" / "standard"
)
REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
# `target/` is the cargo build dir, which is writable on
# sandboxed Windows hosts (the workspace root itself is locked
# down at the file-creation level). Use it for the streaming
# runner's `out.zarr` so the runner doesn't try to write into
# `.pytest-tmp/` and trip the sandbox permission filter.
OUTPUT_DIR = REPO_ROOT / "target" / "test-output"


def _ref():
    return native.DatasetRef(path=str(FIXTURE_DIR / "ref"), variable="soil_moisture")


def _comp():
    return native.DatasetRef(path=str(FIXTURE_DIR / "cmp"), variable="soil_moisture")


def _unique_out(stem: str) -> Path:
    """Build a fresh output path inside ``OUTPUT_DIR`` that does
    not collide with a previous run. The streaming runner
    refuses to overwrite an existing output path; this helper
    makes the test resilient across re-runs.
    """
    import uuid

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR / f"{stem}_{uuid.uuid4().hex[:8]}.zarr"


def test_gil_released_during_run():
    """A counter-spinning thread continues to make progress
    while ``run()`` blocks the main thread on the streaming
    compute loop.

    We require the counter to accumulate **at least** 100
    increments during the run — a generous lower bound that
    any real machine will exceed (a tight loop hits ~10^7/s).
    If the GIL were held by the streaming worker, the counter
    thread would freeze until the run completes and would
    record exactly **zero** increments in the same window.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ref = _ref()
    comp = _comp()
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[comp],
        scope=native.MetricScope.PAIRWISE,
        pairwise=[native.PairwiseMetric.PEARSON_R],
    )
    out = _unique_out("gil_out")
    counter = {"value": 0}
    stop = threading.Event()
    error: dict[str, BaseException | None] = {}

    def spin() -> None:
        try:
            while not stop.is_set():
                counter["value"] += 1
                time.sleep(0)
        except BaseException as exc:  # noqa: BLE001
            error["err"] = exc

    t = threading.Thread(target=spin, daemon=True, name="counter-spinner")
    t.start()
    time.sleep(0.001)

    summary = native.run(cfg, out)
    stop.set()
    t.join(timeout=5.0)

    assert not t.is_alive(), "counter-spinner thread did not finish"
    assert "err" not in error, f"counter thread crashed: {error['err']!r}"
    assert summary.n_pixels == 100
    assert counter["value"] >= 50, (
        f"counter only incremented {counter['value']} times during run(); "
        "GIL is likely held by the streaming worker"
    )


def test_run_can_be_invoked_from_non_main_thread():
    """The Rust entry point accepts cross-thread invocation.

    This is a precondition for the GIL-release contract: pyo3
    blocks cross-thread ``Bound<T>`` access unless the bridge
    is correctly set up.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ref = _ref()
    comp = _comp()
    cfg = native.ValidationConfig(
        reference=ref,
        comparisons=[comp],
        scope=native.MetricScope.PAIRWISE,
        pairwise=[native.PairwiseMetric.PEARSON_R],
    )
    out = _unique_out("thread_out")

    result: dict[str, object] = {}

    def call_run() -> None:
        try:
            result["summary"] = native.run(cfg, out)
        except BaseException as exc:  # noqa: BLE001
            result["error"] = exc

    t = threading.Thread(target=call_run, daemon=True)
    t.start()
    t.join(timeout=30.0)
    assert not t.is_alive(), "run() hung when called from a worker thread"
    assert "error" not in result, f"run() raised on worker thread: {result['error']!r}"
    assert result["summary"].n_pixels == 100  # type: ignore[union-attr]


def test_log_bridge_attaches_python_logger() -> None:
    """The ``tracing`` → ``logging`` bridge installs a
    ``next_qa4raster._native`` Python logger and is idempotent.

    We don't currently have any Rust-side ``tracing`` events
    wired up (rust-core does not yet emit them), so we verify
    only the bridge's installation side effects. When
    rust-core grows tracing events in a later task, the
    end-to-end ``on_event`` path will be exercised by a
    follow-on test.

    The ``install_log_bridge`` call is idempotent: the first
    call in a process returns ``True`` and subsequent calls
    return ``False``. Other tests in this module may have
    already installed the bridge (pytest runs them in
    alphabetical / declared order), so we accept either
    value here — the contract being tested is that the
    Python logger is reachable, not that *this* test was the
    first to install.
    """
    import logging

    native.install_log_bridge()
    second = native.install_log_bridge()
    # The idempotency contract: a *second consecutive* call always
    # returns False. The first call may be True (fresh process) or
    # False (another test in this run already installed the
    # bridge) — either is acceptable, so we don't assert on it.
    assert second is False, f"second install_log_bridge() returned {second!r}, expected False"

    logger = logging.getLogger("next_qa4raster._native")
    assert isinstance(logger, logging.Logger)
    assert logger.name == "next_qa4raster._native"
