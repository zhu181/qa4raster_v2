"""Test package marker for the root suite.

Makes ``tests`` an explicit **regular** package instead of an implicit
namespace package.

What went wrong without it: ``import tests`` was resolving to the *wrong*
tree during collection, so modules in ``tests/align/`` died with
``ModuleNotFoundError: No module named 'tests.align'``. The cause was a
regular ``tests`` package that outranked the root suite's namespace
portion, and it arrived from an unexpected direction -- installing the
per-metric reference package (``crates/ref-tests/references/``) built a
malformed wheel whose flat layout put ``tests/`` at the *archive root*,
dropping a top-level ``tests`` package (plus ``__init__.py`` and the five
ref modules) straight into ``site-packages/``. That wheel is fixed
(Task 55); this marker is the guard that keeps the failure from coming
back if anything else ever lands a ``tests`` package on ``sys.path``. A
regular package outranks a namespace portion, so with this file the root
suite always wins.

Note: for a while the reference suite also carried its own
``tests/__init__.py`` "marker file so pytest treats tests/ as part of the
package". That marker was removed in the same change: once
``crates/ref-tests/references/`` stopped being a package, pytest named
those modules ``tests.test_tcol`` etc. and they collided with this
package. They are now collected as plain top-level modules.

Do not delete it. It is not shipped: ``tests`` is in neither the wheel
nor the sdist (``[tool.maturin] python-source = "src"``).
"""
