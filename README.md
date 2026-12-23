# flat-monitor

[![CI](https://github.com/ahmed-maken/flat-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmed-maken/flat-monitor/actions/workflows/ci.yml)
[![Live Contract Check](https://github.com/ahmed-maken/flat-monitor/actions/workflows/live-contract.yml/badge.svg)](https://github.com/ahmed-maken/flat-monitor/actions/workflows/live-contract.yml)
[![Scheduled Flat Monitor](https://github.com/ahmed-maken/flat-monitor/actions/workflows/monitor.yml/badge.svg)](https://github.com/ahmed-maken/flat-monitor/actions/workflows/monitor.yml)
![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue)
![Managed with uv](https://img.shields.io/badge/uv-locked-purple)
![Typed with mypy](https://img.shields.io/badge/mypy-strict-informational)
![Linted with ruff](https://img.shields.io/badge/ruff-checked-brightgreen)

An automated, production-grade Berlin apartment listing monitor engineered with **Clean Architecture**, **Test-Driven Development (TDD)**, and **MLOps observability** practices.

It polls public housing listings, validates extracted records through strict Pydantic data contracts, lazily enriches unseen candidate matches from landlord exposé pages, detects upstream DOM/schema drift, deduplicates and audits every listing in SQLite, and dispatches instant alerts via **Linux Desktop**, **Slack**, and **Email (SMTP)**.

---

## Key Engineering Highlights

* **Ports & Adapters (Hexagonal) Architecture:** Pure business logic (`domain/`) has zero dependency on HTTP clients, HTML parsers, databases, or notification APIs. All external boundaries sit behind `typing.Protocol` interfaces (`PortalAdapter`, `ListingEnricher`, `StateStore`, `Notifier`).
* **Strict Data Contracts & Fail-Fast Config:** Every scraped listing is validated into an immutable (`frozen=True`) Pydantic v2 model; environment settings are validated at startup via `pydantic-settings`, with credentials wrapped in `SecretStr`.
* **Lazy Detail-Page Enrichment:** Overview cards on aggregator portals often omit landlord-specific restrictions (such as *mit besonderem Wohnbedarf* or WBS 100-only clauses). `HttpDetailEnricher` fetches and strips the full exposé page only for unseen listings that pass the initial card filter, re-evaluating rules before any alert is sent.
* **Schema-Drift & Observability:** Every poll emits structured JSON telemetry via `structlog` (`run_id`, latency, counts, per-field null rates) and flags `schema_drift_detected` if a portal returns `0` cards or `>50%` missing core metrics.
* **Fault Isolation & ACID Deduplication:** Failures in one portal, detail fetch, or notification channel never block others. Listings and filter verdicts are persisted atomically in SQLite (WAL mode, `0600` file permissions) with `UNIQUE(url)` idempotency.
* **Dual-Layer Deployment & CI/CD:** Fast, 100% offline unit and integration tests (static HTML snapshots + `respx` HTTP mocking) gate every PR alongside `ruff`, `mypy --strict`, and `pip-audit`. Separate GitHub Actions workflows run weekday live contract checks and 24/7 scheduled cloud polling alongside optional local `systemd` 2-minute polling.

---

## Architecture Overview

```text
                       ┌──────────────────────┐
                       │   PortalAdapter(s)   │  (HTTP via httpx + BeautifulSoup)
                       │  e.g. IbwAdapter     │
                       └──────────┬───────────┘
                                  │ list[Listing] (validated Pydantic contracts)
                                  ▼
                       ┌──────────────────────┐
                       │   MonitorPipeline    │
                       │  1. Null-rate / Drift│───► structlog JSON telemetry (stderr)
                       │  2. Deduplicate      │◄──► SqliteStateStore (WAL + audit log)
                       │  3. Initial Filter   │───► domain/filters.py (pure & deterministic)
                       │  4. Lazy Enrich &    │◄──► HttpDetailEnricher (exposé check on
                       │     Re-Evaluate      │     unseen candidate matches only)
                       │  5. Dispatch Alerts  │
                       └──────────┬───────────┘
                                  │ Verified new matches only
                  ┌───────────────┼───────────────┐
                  ▼               ▼               ▼
           DesktopNotifier  SlackNotifier   EmailNotifier
            (notify-send)  (Incoming Hook)  (SMTP TLS/SSL)
```

### Repository Structure

```text
flat-monitor/
├── .github/workflows/
│   ├── ci.yml                     # PR & push gate: ruff, mypy, offline pytest, pip-audit
│   ├── live-contract.yml          # Weekday live HTML schema-drift check
│   └── monitor.yml                # Scheduled cloud polling with SQLite cache + Slack/Email
├── src/flat_monitor/
│   ├── config.py                  # Validated pydantic-settings + SecretStr config
│   ├── observability.py           # structlog JSON setup + PortalRunMetrics / drift logic
│   ├── pipeline.py                # Fault-isolated fetch -> enrich -> filter -> notify -> persist
│   ├── cli.py                     # Console entrypoint (--debug, --init, --once, loop)
│   ├── domain/
│   │   ├── models.py              # Frozen Pydantic models: Listing, FilterCriteria, FilterDecision
│   │   ├── parsing.py             # German number parsing, metric extraction, negated WBS handling
│   │   └── filters.py             # Pure deterministic WBS, room, rent, and PLZ evaluation
│   └── adapters/
│       ├── portals/
│       │   ├── base.py            # PortalAdapter Protocol & PortalFetchError
│       │   ├── ibw.py             # inberlinwohnen.de HTML parser & HTTP adapter
│       │   └── enricher.py        # Lazy landlord exposé fetcher & HTML text extractor
│       ├── storage/
│       │   ├── base.py            # StateStore Protocol
│       │   └── sqlite_store.py    # Transactional SQLite ledger (WAL, 0600 permissions)
│       └── notifiers/
│           ├── base.py            # Notifier Protocol, summary & transit URL helpers
│           ├── desktop.py         # Terminal + notify-send alerts
│           ├── slack.py           # Slack Incoming Webhook Block Kit alerts
│           └── email_smtp.py      # Multipart plain-text + HTML SMTP alerts (587/465)
├── tests/
│   ├── fixtures/                  # Static HTML snapshots for offline parser tests
│   ├── unit/                      # Domain parsing, contracts, filters, config, HTML parser
│   ├── integration/               # Mocked HTTP (respx), enricher, SMTP, SQLite, pipeline tests
│   └── contract/                  # @pytest.mark.live schema verification against live portals
├── .env.example                   # Documented configuration template
├── .pre-commit-config.yaml        # Local Git hooks synced to uv.lock tool versions
├── Makefile                       # Standardized check, format, test, and live-test targets
├── pyproject.toml                 # Package metadata, console script, ruff, mypy, pytest config
└── uv.lock                        # Reproducible dependency lockfile
```

---

## Quick Start

### Prerequisites

* **Python 3.13+**
* **[uv](https://docs.astral.sh/uv/)** package manager

### 1. Install Dependencies

```bash
git clone git@github.com:ahmed-maken/flat-monitor.git
cd flat-monitor
uv sync --locked --dev
```

### 2. Configure `.env`

Copy the template and adjust your search rules and optional alert channels (`.env` is gitignored):

```bash
cp .env.example .env
chmod 600 .env
```

| Variable | Default | Description |
| --- | --- | --- |
| `MIN_ROOMS` / `MAX_ROOMS` | `2.0` / `3.0` | Room count bounds |
| `MAX_KALT_EUR` | `700.0` | Maximum cold rent (*Kaltmiete*) in EUR |
| `REQUIRE_WBS` | `true` | Require WBS eligibility (ignores `"WBS: nicht erforderlich"` negations) |
| `WBS_TIER` | `140` | Household WBS tier (skips WBS 100-only / WFB 2019 when `> 100`) |
| `SKIP_BESONDERER_WOHNBEDARF` | `true` | Exclude listings requiring *besonderer Wohnbedarf* (all German inflections) |
| `BERLIN_ONLY` | `true` | Restrict to Berlin postcodes (`10*`, `12*`, `13*`, `14*`) |
| `EXCLUDED_PLZ` | *(empty)* | Comma-separated 5-digit postcodes to ignore |
| `COMMUTE_DESTINATION` | `Berlin Alexanderplatz` | Destination used for one-click transit links in alerts |
| `DB_PATH` | `data/flat_monitor.db` | Local SQLite state and audit ledger path |
| `POLL_MIN_SEC` / `POLL_MAX_SEC` | `90` / `140` | Randomized sleep window in continuous loop mode |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, or `ERROR` |
| `SLACK_WEBHOOK_URL` | *(empty)* | Optional Slack Incoming Webhook (`https://...`) |
| `SMTP_HOST` / `SMTP_PORT` | *(empty)* / `587` | Optional SMTP server (`587` STARTTLS or `465` implicit SSL) |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | *(empty)* | SMTP login and App Password (stored as `SecretStr`) |
| `EMAIL_FROM` / `EMAIL_TO` | *(empty)* | Sender (defaults to `SMTP_USERNAME`) and alert recipient |

---

## Usage

```bash
# Inspect live parsed cards and filter verdicts without saving or alerting
uv run flat-monitor --debug

# Seed SQLite with currently live listings so run 1 does not trigger old alerts
uv run flat-monitor --init

# Run a single poll cycle and exit (recommended for systemd timers & CI cron)
uv run flat-monitor --once

# Run continuously in the foreground with randomized jitter
uv run flat-monitor
```

### Structured Telemetry Output (`stderr`)

Each poll emits machine-readable JSON logs suitable for `journalctl` or log aggregators:

```json
{"run_id": "98fad8fa", "portal": "IBW", "fetched": 10, "new_listings": 0, "matches": 0, "notified": 0, "null_rate_rooms": 0.0, "null_rate_kalt": 0.0, "latency_ms": 1007.2, "schema_drift": false, "error": null, "event": "portal_poll_complete", "level": "info", "timestamp": "2026-12-23T04:10:35.605195Z"}
```

---

## Production Deployment

You can run `flat-monitor` locally for low-latency 2-minute polling, in GitHub Actions for always-on cloud coverage while your machine is off, or both together.

### 1. Local Low-Latency Polling (`systemd --user`)

Install a rootless `systemd --user` service and timer to poll every 2 minutes on weekdays (`07:00–18:30`) with randomized jitter:

**`~/.config/systemd/user/flat-monitor.service`**
```ini
[Unit]
Description=Flat Monitor poll check

[Service]
Type=oneshot
WorkingDirectory=/path/to/flat-monitor
ExecStart=/path/to/uv run flat-monitor --once
```

**`~/.config/systemd/user/flat-monitor.timer`**
```ini
[Unit]
Description=Poll apartment listings every 2 minutes on weekdays

[Timer]
OnCalendar=Mon..Fri *-*-* 07..17:00/2:00
OnCalendar=Mon..Fri *-*-* 18:00..30/2:00
RandomizedDelaySec=25
Persistent=true

[Install]
WantedBy=timers.target
```

Enable and monitor:

```bash
systemctl --user daemon-reload
systemctl --user enable --now flat-monitor.timer
systemctl --user list-timers flat-monitor.timer
journalctl --user -u flat-monitor.service -f
```

### 2. 24/7 Cloud Polling (GitHub Actions)

`.github/workflows/monitor.yml` runs `uv run flat-monitor --once` every 5 minutes on weekdays (`05:00–17:55 UTC`) using a rolling `actions/cache` key to persist `data/flat_monitor.db` between runs. On a cache miss or first run, it automatically seeds the database with `--init` so old listings never spam alerts.

Configure credentials and search filters under **Settings → Secrets and variables → Actions**:

* **Repository Secrets** *(masked in logs)*:
  * `SLACK_WEBHOOK_URL` *(optional — enables Slack alerts)*
  * `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_TO` *(optional — enables SMTP email alerts)*
* **Repository Variables** *(optional overrides; unset values use defaults)*:
  * `MIN_ROOMS`, `MAX_ROOMS`, `MAX_KALT_EUR`, `REQUIRE_WBS`, `WBS_TIER`, `SKIP_BESONDERER_WOHNBEDARF`, `BERLIN_ONLY`, `EXCLUDED_PLZ`, `COMMUTE_DESTINATION`, `SMTP_HOST`, `SMTP_PORT`

> **Privacy note for public repositories:** Workflow stdout logs are publicly readable on public repos. Keep `COMMUTE_DESTINATION` set to a generic city hub (such as `Berlin Alexanderplatz`) rather than a personal address. Note also that GitHub pauses scheduled workflows on public repos after 60 consecutive days without commits.

---

## Development & Quality Gates

Install local `pre-commit` hooks once after cloning:

```bash
uv run pre-commit install
```

Standard `Makefile` targets:

```bash
make check       # Run ruff lint, ruff format check, mypy --strict, and offline pytest
make format      # Auto-fix lint issues and format code with ruff
make test        # Run fast offline unit & integration tests (-m "not live")
make test-live   # Run live contract checks against external portals (-m live)
```

### Extending with a New Housing Portal

1. Save a static HTML or JSON fixture under `tests/fixtures/`.
2. Write unit tests for a pure parser function and `respx` integration tests for HTTP failure modes (`429`, `500`, timeouts).
3. Implement a new class in `src/flat_monitor/adapters/portals/` satisfying the `PortalAdapter` protocol (`name` property + `fetch_listings() -> list[Listing]`).
4. Register the adapter in `src/flat_monitor/cli.py` — no changes needed in `domain/` or `pipeline.py`.
