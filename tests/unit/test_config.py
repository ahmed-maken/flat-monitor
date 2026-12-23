from pathlib import Path

import pytest
from pydantic import ValidationError

from flat_monitor.config import Settings

_APP_ENV_VARS = (
    "MIN_ROOMS",
    "MAX_ROOMS",
    "MAX_KALT_EUR",
    "REQUIRE_WBS",
    "WBS_TIER",
    "SKIP_BESONDERER_WOHNBEDARF",
    "BERLIN_ONLY",
    "EXCLUDED_PLZ",
    "COMMUTE_DESTINATION",
    "DB_PATH",
    "POLL_MIN_SEC",
    "POLL_MAX_SEC",
    "LOG_LEVEL",
    "SLACK_WEBHOOK_URL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "EMAIL_FROM",
    "EMAIL_TO",
)


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Run each config test in an empty temp dir with no leaked shell env vars."""
    for key in _APP_ENV_VARS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_settings_loads_safe_defaults(isolated_env: Path) -> None:
    settings = Settings()

    assert settings.min_rooms == 2.0
    assert settings.max_rooms == 3.0
    assert settings.require_wbs is True
    assert settings.slack_enabled is False
    assert settings.email_enabled is False
    assert settings.to_filter_criteria().excluded_plz == frozenset()


def test_settings_reads_slack_and_email_and_masks_secrets(isolated_env: Path) -> None:
    (isolated_env / ".env").write_text(
        "\n".join(
            [
                "MAX_KALT_EUR=580.0",
                "EXCLUDED_PLZ=12623, 13587",
                "SLACK_WEBHOOK_URL=https://hooks.slack.com/services/T00/B00/SECRET_HOOK",
                "SMTP_HOST=smtp.gmail.com",
                "SMTP_PORT=587",
                "SMTP_USERNAME=alerts@example.com",
                "SMTP_PASSWORD=SUPER_SECRET_APP_PW",
                "EMAIL_TO=me@example.com",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings()
    criteria = settings.to_filter_criteria()

    assert criteria.max_kalt_eur == 580.0
    assert criteria.excluded_plz == frozenset({"12623", "13587"})
    assert settings.slack_enabled is True
    assert settings.email_enabled is True
    assert settings.resolved_email_from == "alerts@example.com"
    assert "SECRET_HOOK" not in repr(settings)
    assert "SUPER_SECRET_APP_PW" not in repr(settings)


@pytest.mark.parametrize(
    "env_lines",
    [
        ["MIN_ROOMS=4.0", "MAX_ROOMS=2.0"],
        ["POLL_MIN_SEC=200", "POLL_MAX_SEC=100"],
        ["EXCLUDED_PLZ=1262"],
        ["LOG_LEVEL=VERBOSE"],
        ["SLACK_WEBHOOK_URL=http://insecure.example.com/hook"],
        ["SMTP_PORT=99999"],
    ],
)
def test_settings_fails_fast_on_invalid_config(
    isolated_env: Path,
    env_lines: list[str],
) -> None:
    (isolated_env / ".env").write_text("\n".join(env_lines), encoding="utf-8")

    with pytest.raises(ValidationError):
        Settings()
