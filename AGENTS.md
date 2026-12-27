# Working on the Weekly fork

This repository extends [pantherale0/pysainsburys](https://github.com/pantherale0/pysainsburys) for Weekly. Target `RJPercival/pysainsburys` for branches and pull requests. Retain the Apache 2.0 licence, contributor history and upstream attribution. Review upstream changes in a separate branch before merging.

## Code map

- `pysainsburys/__init__.py` exposes the async `Sainsburys` client.
- `auth.py` owns sessions and authentication. `api.py` dispatches the endpoints defined in `const.py`.
- Customer resources in `orders.py`, `basket.py`, `slots.py`, `favourites.py` and `nectar.py` use the typed models under `models/`. Keep account-specific UI and shopping policy in Weekly.
- Put tests in `tests/` and update `docs/` when behaviour changes.

## Boundaries

- Use offline fixtures and mocked transport for tests. Never commit account data, credentials, captured traffic or payment details. Never use a live order to test a write.
- Keep order reads separate from amendments, checkout and payment. A missing flag means unknown. Validate identity and handle ambiguous outcomes without replaying writes.
- Treat changes to workflows, dependencies and helper scripts as code requiring review. No external agent toolkit is required.

## Checks

Use Python 3.11 or later. Run these from the repository root.

```sh
uv sync --frozen
uv run --frozen pytest
uv run --frozen mypy pysainsburys
uvx ruff@0.16.5 check pysainsburys tests
uvx ruff@0.16.5 format --check pysainsburys tests
```

For documentation, run `uv sync --frozen --group docs` then `uv run --frozen --group docs mkdocs build --strict`. Use conventional commits and distinguish mocked checks from any live verification.
