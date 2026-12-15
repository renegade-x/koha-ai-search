# Coding standard

- **Style:** PEP 8, enforced by `ruff check` and `ruff format` (line length 100; config in `pyproject.toml`). Selected rule sets:
  - E/W: pycodestyle
  - F: pyflakes
  - I: import order
  - N: naming
  - B: bugbear
  - UP: pyupgrade
  - S: bandit security checks
  - BLE: no blind except
- **Naming:** `snake_case` for functions and variables, `PascalCase` for classes, `UPPER_CASE` for constants. Component names follow Assignment 2: SearchAdapter, RankFusion, VisibilityValidator, CatalogIndexer, ModelRegistry, SearchRun, and so on.
- **Types and docs:** every public function and class has type hints and a short docstring.
- **Errors:**
  - Errors are typed exceptions: ValidationError, ProviderError and its subclasses, StaleIndexError, ReviewError, ConfigError.
  - There are no bare `except`. The single broad `except Exception` (the sidecar write in `SearchAdapter._store_stage`) is marked `noqa: BLE001` with the reason "storage failure must not break search".
- **Layering:** `rules/` and `catalog/` never import `ai/`. Nothing outside `ai/providers/` and `app_factory.py` imports a concrete provider. Both rules are enforced by `tests/unit/test_import_boundaries.py`.
- **Secrets:** read only through `config.get_secret()` from environment variables. Logs pass through `RedactingFilter`.
- **Justified exceptions:** rule ignores are listed in `pyproject.toml` with their reasons:
  - the exception names fixed by the brief (N818);
  - fixed-argument subprocess calls in scripts (S603, S607);
  - seeded sampling (S311).

**Evidence:**
- `reports/lint_report_initial.txt`: the first run, on the draft code. It found 98 findings, 80 of them long lines, and 37 files needed formatting.
- `reports/lint_report.txt`: the final run.
