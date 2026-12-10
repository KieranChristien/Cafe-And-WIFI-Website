import os

from dotenv import load_dotenv


# --------------------------------------------------
# Environment validation
# --------------------------------------------------

def get_required_env(name: str) -> str:
    """Get a required environment variable."""

    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not configured."
        )

    return value


def get_optional_env(
        name: str,
        default: str | None = None,
) -> str | None:
    """Get an optional environment variable."""

    value = os.environ.get(name, "").strip()

    return value or default


def get_env_group(
        *names: str,
        required: bool = False,
) -> dict[str, str | None]:
    """
    Validate a group of related environment variables.

    If any variable is configured, all must be configured.
    If required=True, all must be configured.
    """

    values = {
        name: get_optional_env(name)
        for name in names
    }

    configured = [
        bool(value)
        for value in values.values()
    ]

    if required and not all(configured):
        missing = [
            name
            for name, value in values.items()
            if not value
        ]

        raise RuntimeError(
            "Missing required environment variables: "
            + ", ".join(missing)
        )

    if any(configured) and not all(configured):
        missing = [
            name
            for name, value in values.items()
            if not value
        ]

        raise RuntimeError(
            "Incomplete environment configuration. "
            "The following variables are missing: "
            + ", ".join(missing)
        )

    return values


def get_env_bool(
        name: str,
        default: bool = False,
) -> bool:
    """Parse an environment variable as a boolean."""

    value = get_optional_env(name)

    if value is None:
        return default

    value = value.lower()

    if value in {"1", "true", "yes", "on"}:
        return True

    if value in {"0", "false", "no", "off"}:
        return False

    raise RuntimeError(
        f"Environment variable '{name}' must be a boolean."
    )


# --------------------------------------------------
# Application configuration
# --------------------------------------------------

def load_config() -> dict[str, object]:
    """Load application configuration."""

    load_dotenv()

    debug = get_env_bool("FLASK_DEBUG")

    cloudinary_configs = get_env_group(
        "CLOUDINARY_NAME",
        "CLOUDINARY_KEY",
        "CLOUDINARY_SECRET",
    )

    return {
        # Flask
        "SECRET_KEY": get_required_env("FLASK_KEY"),
        "DEBUG": debug,

        # Database
        "SQLALCHEMY_DATABASE_URI": get_required_env("DATABASE_URI"),
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,

        # File upload limits
        "MAX_CONTENT_LENGTH": 106 * 1024 * 1024,

        # Rate limiting
        "RATELIMIT_STORAGE_URI": get_optional_env(
            "RATELIMIT_STORAGE_URI",
            "memory://"
        ),
        "RATELIMIT_SWALLOW_ERRORS": False,

        # Session security
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SECURE": get_env_bool(
            "SESSION_COOKIE_SECURE",
            default=not debug,
        ),
        "SESSION_COOKIE_SAMESITE": "Lax",

        # External services
        "TOMTOM_API_KEY": get_required_env("TOMTOM_API_KEY"),

        # Cloudinary
        "CLOUDINARY_NAME": cloudinary_configs["CLOUDINARY_NAME"],
        "CLOUDINARY_KEY": cloudinary_configs["CLOUDINARY_KEY"],
        "CLOUDINARY_SECRET": cloudinary_configs["CLOUDINARY_SECRET"],
        "CLOUDINARY_ENABLED": bool(cloudinary_configs["CLOUDINARY_NAME"]),
    }
