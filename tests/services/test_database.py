from flask import get_flashed_messages

import pytest

from web.extensions import db
from web.models.cafe import Cafe
from web.services.database import commit_session


def test_commit_session_commits_and_flashes_success(app):
    with app.test_request_context("/"):
        cafe = Cafe(
            name="Saved Café",
            img_url="https://example.test/cafe.jpg",
            location="Cape Town",
            seats="10-20",
        )

        db.session.add(cafe)

        assert commit_session(
            success_message="Saved successfully.",
        ) is True

        assert get_flashed_messages(with_categories=True) == [
            ("success", "Saved successfully."),
        ]


def test_commit_session_rolls_back_integrity_error_and_flashes_safe_message(
    app,
):
    with app.test_request_context("/"):
        invalid = Cafe(
            name="Invalid Café",
            img_url="https://example.test/cafe.jpg",
            location="Cape Town",
            seats="10-20",
            coffee_price=-1,
        )

        db.session.add(invalid)

        assert commit_session(
            success_message="Should not be shown.",
            error_message="Save failed.",
            integrity_error_message=(
                "The submitted data conflicts with the database."
            ),
            debug_message="Test integrity failure.",
        ) is False

        messages = get_flashed_messages(with_categories=True)

        assert messages == [
            (
                "errors",
                "The submitted data conflicts with the database.",
            ),
        ]

        assert db.session.scalar(
            db.select(db.func.count(Cafe.id)),
        ) == 0


def test_commit_session_does_not_flash_without_request_context(app):
    with app.app_context():
        cafe = Cafe(
            name="Saved without request",
            img_url="https://example.test/cafe.jpg",
            location="Cape Town",
            seats="10-20",
        )

        db.session.add(cafe)

        assert commit_session(
            success_message="Saved",
        ) is True


def test_commit_session_does_not_swallow_programming_errors(
    app,
    monkeypatch,
):
    with app.app_context():
        def fail_flush():
            raise ValueError("programming error")

        monkeypatch.setattr(
            db.session,
            "flush",
            fail_flush,
        )

        with pytest.raises(
                ValueError,
                match="programming error",
        ):
            commit_session()

        monkeypatch.undo()
        db.session.rollback()


def test_commit_session_rolls_back_sqlalchemy_error_and_flashes_generic_message(
    app,
    monkeypatch,
):
    from sqlalchemy.exc import OperationalError

    with app.test_request_context("/"):
        def fail_flush():
            raise OperationalError(
                "INSERT",
                {},
                RuntimeError("database unavailable"),
            )

        monkeypatch.setattr(
            db.session,
            "flush",
            fail_flush,
        )

        assert commit_session(
            error_message="Unable to save safely.",
            debug_message="Expected test database failure.",
        ) is False

        assert get_flashed_messages(with_categories=True) == [
            ("errors", "Unable to save safely."),
        ]