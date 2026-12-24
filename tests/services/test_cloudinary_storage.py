from io import BytesIO

import pytest
from PIL import Image
from werkzeug.datastructures import FileStorage

from web.services import cloudinary_storage as storage


def image_file(
    filename="sample.png",
    image_format="PNG",
):
    stream = BytesIO()

    Image.new(
        "RGB",
        (12, 12),
        "white",
    ).save(
        stream,
        format=image_format,
    )

    stream.seek(0)

    return FileStorage(
        stream=stream,
        filename=filename,
    )


def test_validate_image_file_accepts_valid_image():
    uploaded = image_file()

    assert storage.validate_image_file(uploaded) is None
    assert uploaded.stream.tell() == 0


def test_validate_image_file_rejects_extension_content_mismatch():
    uploaded = image_file(
        filename="sample.jpg",
        image_format="PNG",
    )

    assert (
            "extension does not match"
            in storage.validate_image_file(uploaded)
    )


def test_validate_image_file_rejects_corrupt_bytes():
    uploaded = FileStorage(
        stream=BytesIO(b"not an image"),
        filename="broken.png",
    )

    assert storage.validate_image_file(uploaded) == (
        "Please select a valid image file."
    )


def test_validate_image_file_treats_missing_file_as_optional():
    assert storage.validate_image_file(None) is None
    assert storage.validate_image_file(
        FileStorage(filename=""),
    ) is None


def test_upload_returns_clear_error_when_cloudinary_is_disabled(app):
    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = False

        result, error = storage.upload_image_file(image_file())

    assert result is None
    assert error == "Image uploads are not configured."


def test_upload_returns_clear_error_when_file_is_missing(app):
    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        result, error = storage.upload_image_file(None)

    assert result is None
    assert error == "No image was provided."


def test_upload_calls_cloudinary_and_returns_required_metadata(
    app,
    monkeypatch,
):
    expected = {
        "secure_url": (
            "https://res.cloudinary.com/demo/image/upload/cafe.jpg"
        ),
        "public_id": "cafe-123",
        "asset_id": "asset-123",
    }

    calls = []

    def fake_upload(stream, **kwargs):
        calls.append(kwargs)
        assert stream.read(8)
        return expected

    monkeypatch.setattr(
        storage.uploader,
        "upload",
        fake_upload,
    )

    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        result, error = storage.upload_image_file(image_file())

    assert error is None
    assert result == expected
    assert calls[0]["resource_type"] == "image"
    assert calls[0]["overwrite"] is True
    assert calls[0]["invalidate"] is True


def test_upload_rejects_incomplete_cloudinary_response(
    app,
    monkeypatch,
):
    monkeypatch.setattr(
        storage.uploader,
        "upload",
        lambda *args, **kwargs: {
            "secure_url": "https://example.test/image.png",
        },
    )

    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        result, error = storage.upload_image_file(image_file())

    assert result is None
    assert error == (
        "The upload service returned an invalid response."
    )


def test_delete_is_noop_for_missing_public_id(app):
    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        assert storage.delete_image_file(None) is None
        assert storage.delete_image_file("") is None


def test_delete_returns_error_when_cloudinary_disabled(app):
    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = False

        assert storage.delete_image_file("cafe-123") == (
            "Cloudinary is not configured."
        )


def test_delete_calls_cloudinary(app, monkeypatch):
    calls = []

    monkeypatch.setattr(
        storage.uploader,
        "destroy",
        lambda public_id, **kwargs: calls.append((public_id, kwargs)),
    )

    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        assert storage.delete_image_file("cafe-123") is None

    assert calls[0][0] == "cafe-123"
    assert calls[0][1]["resource_type"] == "image"


def test_delete_treats_missing_cloudinary_asset_as_success(
    app,
    monkeypatch,
):
    from cloudinary.exceptions import NotFound

    def missing_asset(*args, **kwargs):
        raise NotFound("asset does not exist")

    monkeypatch.setattr(
        storage.uploader,
        "destroy",
        missing_asset,
    )

    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        assert storage.delete_image_file("already-deleted") is None


def test_upload_retries_temporary_cloudinary_errors(
    app,
    monkeypatch,
):

    attempts = []
    backoffs = []

    expected = {
        "secure_url": "https://example.test/image.jpg",
        "public_id": "image-123",
        "asset_id": "asset-123",
    }

    def fake_upload(*args, **kwargs):

        attempts.append(1)

        if len(attempts) < 3:

            error = storage.Error(
                "Temporary provider error",
            )

            error.http_code = 503

            raise error

        return expected

    monkeypatch.setattr(
        storage.uploader,
        "upload",
        fake_upload,
    )

    monkeypatch.setattr(
        storage,
        "_backoff",
        lambda attempt: backoffs.append(attempt),
    )

    with app.app_context():

        app.config["CLOUDINARY_ENABLED"] = True

        result, error = storage.upload_image_file(
            image_file(),
        )

    assert result == expected
    assert error is None

    assert len(attempts) == 3

    assert backoffs == [0, 1]


def test_upload_does_not_retry_permanent_cloudinary_errors(
    app,
    monkeypatch,
):

    attempts = []

    def rejected_upload(*args, **kwargs):
        attempts.append(1)

        error = storage.Error(
            "Invalid upload request",
        )

        error.http_code = 400

        raise error

    monkeypatch.setattr(
        storage.uploader,
        "upload",
        rejected_upload,
    )

    monkeypatch.setattr(
        storage,
        "_backoff",
        lambda attempt: pytest.fail(
            "Permanent errors must not trigger retries.",
        ),
    )

    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        result, error = storage.upload_image_file(
            image_file(),
        )

    assert result is None

    assert error == (
        "Could not upload the image. "
        "Please try again later."
    )

    assert len(attempts) == 1


def test_upload_stops_after_maximum_attempts(
    app,
    monkeypatch,
):

    attempts = []
    backoffs = []

    def permanently_unavailable(*args, **kwargs):
        attempts.append(1)

        error = storage.Error(
            "Service unavailable",
        )

        error.http_code = 503

        raise error

    monkeypatch.setattr(
        storage.uploader,
        "upload",
        permanently_unavailable,
    )

    monkeypatch.setattr(
        storage,
        "_backoff",
        lambda attempt: backoffs.append(attempt),
    )

    with app.app_context():
        app.config["CLOUDINARY_ENABLED"] = True

        result, error = storage.upload_image_file(
            image_file(),
        )

    assert result is None
    assert error is not None

    assert len(attempts) == storage.MAX_ATTEMPTS

    assert backoffs == [0, 1]
