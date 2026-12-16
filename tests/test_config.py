import pytest

from web import config


def test_get_required_env_strips_whitespace(monkeypatch):
    monkeypatch.setenv("REQUIRED_SETTING", "  value  ")

    assert config.get_required_env("REQUIRED_SETTING") == "value"


def test_get_required_env_rejects_missing_or_blank(monkeypatch):
    monkeypatch.delenv(
        "REQUIRED_SETTING",
        raising=False,
    )

    with pytest.raises(RuntimeError, match="REQUIRED_SETTING"):
        config.get_required_env("REQUIRED_SETTING")

    monkeypatch.setenv("REQUIRED_SETTING", "   ")

    with pytest.raises(RuntimeError, match="REQUIRED_SETTING"):
        config.get_required_env("REQUIRED_SETTING")


def test_get_optional_env_uses_default_for_missing_or_blank(monkeypatch):
    monkeypatch.delenv(
        "OPTIONAL_SETTING",
        raising=False,
    )

    assert config.get_optional_env(
        "OPTIONAL_SETTING",
        "fallback",
    ) == "fallback"

    monkeypatch.setenv("OPTIONAL_SETTING", "  ")

    assert config.get_optional_env(
        "OPTIONAL_SETTING",
        "fallback",
    ) == "fallback"

    monkeypatch.setenv(
        "OPTIONAL_SETTING",
        " configured ",
    )

    assert config.get_optional_env(
        "OPTIONAL_SETTING",
        "fallback",
    ) == "configured"


def test_get_env_group_accepts_all_or_none(monkeypatch):
    for key in ("GROUP_A", "GROUP_B"):
        monkeypatch.delenv(key, raising=False)

    assert config.get_env_group(
        "GROUP_A",
        "GROUP_B",
    ) == {
               "GROUP_A": None,
               "GROUP_B": None,
           }

    monkeypatch.setenv("GROUP_A", "a")
    monkeypatch.setenv("GROUP_B", "b")

    assert config.get_env_group(
        "GROUP_A",
        "GROUP_B",
    ) == {
               "GROUP_A": "a",
               "GROUP_B": "b",
           }


def test_get_env_group_rejects_partial_and_required_empty_groups(
    monkeypatch,
):
    monkeypatch.setenv("GROUP_A", "a")
    monkeypatch.delenv("GROUP_B", raising=False)

    with pytest.raises(
            RuntimeError,
            match="Incomplete environment configuration",
    ):
        config.get_env_group("GROUP_A", "GROUP_B")

    monkeypatch.delenv("GROUP_A", raising=False)

    with pytest.raises(
            RuntimeError,
            match="Missing required environment variables",
    ):
        config.get_env_group(
            "GROUP_A",
            "GROUP_B",
            required=True,
        )


@pytest.mark.parametrize(
    "value",
    ["1", "true", "TRUE", "yes", "on"],
)
def test_get_env_bool_accepts_true_values(monkeypatch, value):
    monkeypatch.setenv("BOOLEAN_SETTING", value)

    assert config.get_env_bool("BOOLEAN_SETTING") is True


@pytest.mark.parametrize(
    "value",
    ["0", "false", "FALSE", "no", "off"],
)
def test_get_env_bool_accepts_false_values(monkeypatch, value):
    monkeypatch.setenv("BOOLEAN_SETTING", value)

    assert config.get_env_bool(
        "BOOLEAN_SETTING",
        default=True,
    ) is False


def test_get_env_bool_uses_default_and_rejects_invalid(monkeypatch):
    monkeypatch.delenv(
        "BOOLEAN_SETTING",
        raising=False,
    )

    assert config.get_env_bool(
        "BOOLEAN_SETTING",
        default=True,
    ) is True

    monkeypatch.setenv("BOOLEAN_SETTING", "sometimes")

    with pytest.raises(
            RuntimeError,
            match="must be a boolean",
    ):
        config.get_env_bool("BOOLEAN_SETTING")


def test_load_config_sets_security_and_cloudinary_defaults(monkeypatch):
    monkeypatch.setattr(
        config,
        "load_dotenv",
        lambda: None,
    )

    monkeypatch.setenv("FLASK_KEY", "secret")
    monkeypatch.setenv(
        "DATABASE_URI",
        "sqlite:///:memory:",
    )
    monkeypatch.setenv("TOMTOM_API_KEY", "tomtom-key")
    monkeypatch.setenv("FLASK_DEBUG", "false")

    monkeypatch.delenv(
        "SESSION_COOKIE_SECURE",
        raising=False,
    )

    for key in (
            "CLOUDINARY_NAME",
            "CLOUDINARY_KEY",
            "CLOUDINARY_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)

    loaded = config.load_config()

    assert loaded["SECRET_KEY"] == "secret"
    assert loaded["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert loaded["SESSION_COOKIE_HTTPONLY"] is True
    assert loaded["SESSION_COOKIE_SECURE"] is True
    assert loaded["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert loaded["CLOUDINARY_ENABLED"] is False


def test_load_config_rejects_partial_cloudinary_configuration(monkeypatch):
    monkeypatch.setattr(
        config,
        "load_dotenv",
        lambda: None,
    )

    monkeypatch.setenv("FLASK_KEY", "secret")
    monkeypatch.setenv(
        "DATABASE_URI",
        "sqlite:///:memory:",
    )
    monkeypatch.setenv("TOMTOM_API_KEY", "tomtom-key")

    monkeypatch.setenv("CLOUDINARY_NAME", "cloud")
    monkeypatch.delenv("CLOUDINARY_KEY", raising=False)
    monkeypatch.delenv("CLOUDINARY_SECRET", raising=False)

    with pytest.raises(
            RuntimeError,
            match="Incomplete environment configuration",
    ):
        config.load_config()
