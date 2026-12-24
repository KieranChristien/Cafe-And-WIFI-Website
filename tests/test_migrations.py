from pathlib import Path

from flask_migrate import upgrade
from sqlalchemy import inspect

from web import create_app
from web.extensions import db
from web.models.cafe import CafeAttribute


def test_migrations_upgrade_empty_database(
    monkeypatch,
    tmp_path,
):

    # Prevent loading a developer's local environment.
    monkeypatch.setattr(
        "web.config.load_dotenv",
        lambda: None,
    )

    monkeypatch.setenv(
        "FLASK_KEY",
        "migration-test-secret",
    )

    monkeypatch.setenv(
        "DATABASE_URI",
        f"sqlite:///{tmp_path / 'migration_test.db'}",
    )

    monkeypatch.setenv(
        "TOMTOM_API_KEY",
        "migration-test-key",
    )

    monkeypatch.setenv(
        "FLASK_DEBUG",
        "false",
    )

    monkeypatch.setenv(
        "RATELIMIT_STORAGE_URI",
        "memory://",
    )

    for key in (
            "CLOUDINARY_NAME",
            "CLOUDINARY_KEY",
            "CLOUDINARY_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)

    app = create_app()

    migration_directory = (
        Path(__file__).resolve().parents[1]
        / "migrations"
    )

    with app.app_context():

        try:

            # Do not call db.create_all() here.
            # Alembic must build the schema from scratch.
            upgrade(
                directory=str(migration_directory),
                revision="head",
            )

            inspector = inspect(db.engine)

            tables = set(
                inspector.get_table_names(),
            )

            expected_tables = {
                "alembic_version",
                "cafe",
                "cafe_attribute",
                "cafe_attributes",
                "cafe_opening_hour",
                "cafe_photo",
                "cafe_review",
            }

            assert expected_tables.issubset(tables)

            # Check that migration seed data also exists.
            attribute_count = db.session.scalar(
                db.select(
                    db.func.count(CafeAttribute.id),
                ),
            )

            assert attribute_count > 0

        finally:

            db.session.remove()
            db.engine.dispose()
