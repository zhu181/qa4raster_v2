"""Make ``tests/preprocess`` a package for pytest's ``prepend`` import mode.

Task 42 — this directory holds ``test_integration.py``, whose basename
collides with ``tests/align/test_integration.py``. Without an
``__init__.py`` both files get the same top-level module name
``test_integration`` under the default ``prepend`` import mode, and
collecting the whole ``tests`` tree fails with
``import file mismatch``. The package marker gives every module here a
package-qualified name (``preprocess.test_integration``), which mirrors
the existing ``tests/analysis_reader/__init__.py`` precedent.
"""
