# flat-monitor — Agent Guidelines

- **Architecture:** Ports & Adapters (`domain/` has zero I/O imports; external integrations sit behind `typing.Protocol` in `adapters/`).
- **Additive changes only:** Never break or remove existing portals (`IbwAdapter`), notifiers (`Desktop`, `Slack`, `Email`), or `SqliteStateStore`.
- **Tooling:** Managed with `uv`. Always run `make format` and `make check` (`ruff` 88-char line limit, `mypy --strict`, offline `pytest -m "not live"`).
- **TDD:** Write failing tests first (fixtures + `respx` mocks for HTTP) before implementing production code.
- **Secrets & state:** Never read, modify, or commit `.env` or `data/*.db`.
