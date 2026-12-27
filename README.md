# flat-monitor

[![CI](https://github.com/ahmed-maken/flat-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmed-maken/flat-monitor/actions/workflows/ci.yml)
[![Live Contract Check](https://github.com/ahmed-maken/flat-monitor/actions/workflows/live-contract.yml/badge.svg)](https://github.com/ahmed-maken/flat-monitor/actions/workflows/live-contract.yml)
[![Scheduled Flat Monitor](https://github.com/ahmed-maken/flat-monitor/actions/workflows/monitor.yml/badge.svg)](https://github.com/ahmed-maken/flat-monitor/actions/workflows/monitor.yml)
![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue)
![Managed with uv](https://img.shields.io/badge/uv-locked-purple)
![Typed with mypy](https://img.shields.io/badge/mypy-strict-informational)
![Linted with ruff](https://img.shields.io/badge/ruff-checked-brightgreen)

An automated, multi-portal Berlin apartment listing monitor engineered with **Ports & Adapters (Hexagonal) Architecture**, **Test-Driven Development (TDD)**, and **observability-first** practices.

It polls Berlin housing portals across both server-rendered HTML pages and token-authenticated JSON APIs, validates extracted records into strict Pydantic data contracts, lazily inspects landlord exposé pages when needed, detects upstream DOM/API schema drift, deduplicates every listing atomically in SQLite, and dispatches instant alerts via **Linux Desktop**, **Slack**, and **Email (SMTP)**.

### In Plain English

* **What it does:** Continuously watches three major Berlin housing portals (`inberlinwohnen.de`, `vonovia.de`, and `grandcityproperty.de`) and sends an instant notification the moment an apartment matching your rent, room count, postcode, and WBS criteria appears.
* **How it works:** On a Mon–Sun schedule (locally via `systemd` and/or in the cloud via GitHub Actions), each portal adapter fetches current listings into a shared, validated format. A pure rule engine filters candidates, checks the full listing page only when details might be hidden, remembers every URL in SQLite so you are never alerted twice, and forwards genuine matches to Desktop, Slack, or Email.
* **Why it matters:** Affordable Berlin apartments often close applications within minutes. Automating multi-portal checks with fault isolation and detail-page verification eliminates manual refreshing and false-positive noise.

---

## Supported Portals

All three portals are registered in `PORTAL_REGISTRY` (`src/flat_monitor/cli.py`) and enabled by default when `--sources` is omitted:

| Source (`--sources`) | Adapter Class | Target & Mechanism |
| --- | --- | --- |
| `ibw` | `IbwAdapter` | `inberlinwohnen.de/wohnungsfinder` — server-rendered HTML cards aggregating Berlin's 6 municipal housing companies (*degewo, Gewobag, HOWOGE, STADT UND LAND, WBM, GESOBAU*). |
| `vonovia` | `VonoviaAdapter` | `vonovia.de` JSON search API — fetches a short-lived search token from `/api/real-estate/search-token`, sends `X-VON-Search-Token` to `/api/real-estate/list`, caches `(token, expires_at)` with `time.monotonic()` (60s safety buffer), and performs a single automatic refresh + retry on HTTP `401`. |
| `gcp` | `GcpAdapter` | `grandcityproperty.de` Berlin HTML listings — normalizes `m<sup>2</sup>` markup before parsing, anchors monthly rent extraction to `/ pro Monat` (immune to promo voucher headlines), deduplicates trailing-whitespace URLs keeping the richest card container, and filters strictly to `/berlin/` city slugs by default. |

---

## Key Engineering Highlights

* **Ports & Adapters (Hexagonal) Architecture:** Pure domain logic (`domain/`) has zero dependency on HTTP clients, HTML parsers, databases, or notification APIs. External boundaries sit behind `typing.Protocol` interfaces (`PortalAdapter`, `ListingEnricher`, `StateStore`, `Notifier`).
* **Strict Data Contracts & Fail-Fast Config:** Every parsed listing is validated into an immutable (`frozen=True`) Pydantic v2 `Listing` model; runtime settings are validated at startup via `pydantic-settings` with credentials wrapped in `SecretStr`.
* **Fault Isolation & ACID Deduplication:** A network or schema failure on one portal logs `portal_fetch_failed` and never blocks the remaining portals; detail-fetch and notifier failures are likewise isolated. Seen URLs and filter verdicts are persisted atomically in SQLite (WAL mode, `0600` file permissions) with `UNIQUE(url)` idempotency.
* **Two-Path Lazy Detail-Page Enrichment (`HttpDetailEnricher`):**
  1. **Disqualifier verification:** Re-checks card-level matches against exposé HTML to catch detail-only restrictions (such as *mit besonderem Wohnbedarf* or WBS 100-only clauses), logging `detail_enrichment_filtered`.
  2. **Exposé-only WBS discovery:** For portals that omit WBS tags on overview cards (`VonoviaAdapter`, `GcpAdapter`), fetches the exposé page *only* when a listing fails solely for `"no WBS tag"`, has no card-level `"wbs"` mention, and passes all other criteria (`rooms`, `kalt_eur`, `berlin_only`, `excluded_plz`) — never fetching overpriced or explicitly WBS-negated cards — and logs `detail_enrichment_matched` if WBS eligibility is confirmed.
* **Schema-Drift & Structured Telemetry:** Every poll emits JSON logs via `structlog` (`run_id`, latency, counts, per-field null rates) and flags `schema_drift_detected` if a portal returns `0` listings or `>50%` missing core fields.

---

## Architecture Overview

```text
          ┌────────────────────────────────────────────────────────┐
          │                  PortalAdapter(s)                      │
          │  IbwAdapter (HTML) │ VonoviaAdapter (JSON) │ GcpAdapter│
          └───────────────────────────┬────────────────────────────┘
                                      │ list[Listing] (frozen Pydantic contracts)
                                      ▼
                       ┌──────────────────────────────┐
                       │       MonitorPipeline        │
                       │  1. Fault-isolated fetch     │───► portal_fetch_failed (isolated)
                       │  2. Null-rate / Drift check  │───► structlog JSON telemetry (stderr)
                       │  3. Deduplicate              │◄──► SqliteStateStore (WAL + audit log)
                       │  4. Initial Filter           │───► domain/filters.py (pure rules)
                       │  5. Lazy Detail Enrich &     │◄──► HttpDetailEnricher (disqualifiers
                       │     Re-Evaluate              │     & exposé-only WBS discovery)
                       │  6. Dispatch Alerts          │
                       └──────────────┬───────────────┘
                                      │ Verified new matches only
                  ┌───────────────────┼───────────────────┐
                  ▼                   ▼                   ▼
           DesktopNotifier     SlackNotifier       EmailNotifier
            (notify-send)     (Incoming Hook)     (SMTP TLS/SSL)
```

### Repository Structure

```text
flat-monitor/
├── .github/workflows/
│   ├── ci.yml                     # PR & push gate: ruff, mypy --strict, offline pytest, pip-audit
│   ├── live-contract.yml          # Daily weekday live contract checks across ibw, vonovia, gcp
│   └── monitor.yml                # Mon-Sun scheduled cloud polling with SQLite cache + Slack/Email
├── src/flat_monitor/
│   ├── config.py                  # Validated pydantic-settings + SecretStr config
│   ├── observability.py           # structlog JSON setup + PortalRunMetrics / drift detection
│   ├── pipeline.py                # Fault-isolated fetch -> enrich -> filter -> notify -> persist
│   ├── cli.py                     # PORTAL_REGISTRY & entrypoint (--sources, --debug, --init, --once)
│   ├── domain/
│   │   ├── models.py              # Frozen Pydantic models: Listing, FilterCriteria, FilterDecision
│   │   ├── parsing.py             # German number parsing, metric extraction, negated WBS handling
│   │   └── filters.py             # Pure deterministic WBS, room, rent, and PLZ evaluation
│   └── adapters/
│       ├── portals/
│       │   ├── base.py            # PortalAdapter Protocol & PortalFetchError
│       │   ├── ibw.py             # inberlinwohnen.de HTML parser & HTTP adapter
│       │   ├── vonovia.py         # vonovia.de token-cached JSON API parser & HTTP adapter
│       │   ├── gcp.py             # grandcityproperty.de Berlin HTML parser & HTTP adapter
│       │   └── enricher.py        # Lazy landlord exposé fetcher, text extractor & WBS detector
│       ├── storage/
│       │   ├── base.py            # StateStore Protocol
│       │   └── sqlite_store.py    # Transactional SQLite ledger (WAL, 0600 permissions)
│       └── notifiers/
│           ├── base.py            # Notifier Protocol, summary & transit URL helpers
│           ├── desktop.py         # Terminal + notify-send alerts
│           ├── slack.py           # Slack Incoming Webhook Block Kit alerts
│           └── email_smtp.py      # Multipart plain-text + HTML SMTP alerts (587/465)
├── tests/
│   ├── fixtures/                  # Static HTML & JSON snapshots (ibw, vonovia, gcp)
│   ├── unit/                      # Domain parsing/filters, config, CLI, and pure portal parsers
│   ├── integration/               # respx HTTP mocks, enricher, SMTP, SQLite, pipeline tests
│   └── contract/                  # @pytest.mark.live schema checks (ibw, vonovia, gcp)
├── .env.example                   # Documented configuration template
├── .pre-commit-config.yaml        # Local Git hooks synced to uv.lock tool versions
├── Makefile                       # Standardized check, format, test, and test-live targets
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

## CLI Usage & `--sources` Flag

By default, omitting `--sources` runs all registered portals (`ibw,vonovia,gcp`). Passing an unknown source name exits cleanly with a parser error listing available sources.

```bash
# Inspect live parsed cards and filter verdicts across all 3 portals (no save/alert)
uv run flat-monitor --debug

# Debug specific portals only
uv run flat-monitor --debug --sources ibw,vonovia
uv run flat-monitor --debug --sources gcp

# Seed SQLite with currently live listings so run 1 does not trigger old alerts
uv run flat-monitor --init

# Run a single poll cycle and exit (recommended for systemd timers & GitHub Actions)
uv run flat-monitor --once

# Run continuously in the foreground with randomized jitter
uv run flat-monitor
```

### Structured Telemetry Output (`stderr`)

Each poll emits machine-readable JSON logs suitable for `journalctl` or log aggregators:

```json
{"run_id": "98fad8fa", "portal": "VONOVIA", "fetched": 22, "new_listings": 2, "matches": 1, "notified": 1, "null_rate_rooms": 0.0, "null_rate_kalt": 0.0, "latency_ms": 612.4, "schema_drift": false, "error": null, "event": "portal_poll_complete", "level": "info", "timestamp": "2026-12-27T08:10:05.120411Z"}
```

---

## Scheduling & Operations (Local + Cloud)

Local `systemd --user` timers and GitHub Actions share a synchronized **Mon–Sun** polling cadence (higher frequency during peak daytime listing hours, lighter coverage in the evening).

### 1. Local Polling (`systemd --user`)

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
Description=Poll apartment listings Mon-Sun (10 min daytime, 30 min evening)

[Timer]
OnCalendar=Mon..Sun *-*-* 05..16:00/10:00
OnCalendar=Mon..Sun *-*-* 17..23:00/30:00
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

### 2. Cloud Polling & Drift Checks (GitHub Actions)

* **Scheduled polling (`.github/workflows/monitor.yml`):** Runs `uv run flat-monitor --once` Mon–Sun every **10 minutes** from `04:00–15:50 UTC` (`05:00–16:50 CET` / `06:00–17:50 CEST`) and every **30 minutes** from `16:00–22:30 UTC` (`17:00–23:30 CET` / `18:00–00:30 CEST`). Persists `data/flat_monitor.db` across runs via rolling `actions/cache` keys, and automatically runs `--init` on a first run or cache miss so old listings never spam alerts.
* **Daily live schema verification (`.github/workflows/live-contract.yml`):** Runs all three `@pytest.mark.live` contract tests (`ibw`, `vonovia`, `gcp`) on a daily weekday schedule (`06:30 UTC`, Mon–Fri, plus manual `workflow_dispatch`) to catch upstream HTML markup or JSON API drift early.

Configure credentials and search filters under **Settings → Secrets and variables → Actions**:

* **Repository Secrets** *(masked in logs)*:
  * `SLACK_WEBHOOK_URL` *(optional — enables Slack alerts)*
  * `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_TO` *(optional — enables SMTP email alerts)*
* **Repository Variables** *(optional overrides; unset values use defaults)*:
  * `MIN_ROOMS`, `MAX_ROOMS`, `MAX_KALT_EUR`, `REQUIRE_WBS`, `WBS_TIER`, `SKIP_BESONDERER_WOHNBEDARF`, `BERLIN_ONLY`, `EXCLUDED_PLZ`, `COMMUTE_DESTINATION`, `SMTP_HOST`, `SMTP_PORT`

> **Privacy note for public repositories:** Workflow stdout logs are publicly readable on public repos. Keep `COMMUTE_DESTINATION` set to a generic city hub (such as `Berlin Alexanderplatz`) rather than a personal address. Note also that GitHub pauses scheduled workflows on public repos after 60 consecutive days without commits.

---

## Testing & Quality Gates

The test suite follows a dual test pyramid:

* **Offline CI suite (`tests/unit/` + `tests/integration/`):** Fast, deterministic unit tests for domain logic, CLI parsing, and pure portal parsers paired with `respx`-mocked HTTP adapter, enricher, SQLite, and notifier integration tests backed by static HTML/JSON fixtures.
* **Live contract suite (`tests/contract/`):** `@pytest.mark.live` checks (`test_ibw_live.py`, `test_vonovia_live.py`, `test_gcp_live.py`) excluded from offline CI (`-m "not live"`) and executed on demand or via `.github/workflows/live-contract.yml`.

Install local `pre-commit` hooks once after cloning:

```bash
uv run pre-commit install
```

Standard `Makefile` targets:

```bash
make format      # Auto-fix lint issues and format code with ruff
make check       # Run ruff lint, ruff format check, mypy --strict, and offline pytest
make test        # Run fast offline unit & integration tests (-m "not live")
make test-live   # Run live contract checks against ibw, vonovia, and gcp (-m live)
```

### Extending with a New Housing Portal

1. Implement a new adapter class in `src/flat_monitor/adapters/portals/` satisfying the `PortalAdapter` protocol (`name` property + `fetch_listings() -> list[Listing]`) with a pure parser function.
2. Add a synthetic, anonymized HTML or JSON fixture under `tests/fixtures/`.
3. Write unit parser tests, `respx` integration tests (covering `429`/`500`/`503`/timeouts and auth retries if applicable), and a `@pytest.mark.live` contract test under `tests/contract/`.
4. Register the new adapter in `PORTAL_REGISTRY` in `src/flat_monitor/cli.py` — no changes needed in `domain/` or `pipeline.py`.
