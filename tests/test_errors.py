def test_missing_page_returns_custom_404(client):
    response = client.get("/this-page-does-not-exist")

    assert response.status_code == 404
    assert b"Page Not Found" in response.data
    assert b"Return to Caf\xc3\xa9s" in response.data


def test_wrong_http_method_returns_custom_405(client):
    response = client.post("/")

    assert response.status_code == 405
    assert b"Method Not Allowed" in response.data
    assert "GET" in response.headers["Allow"]


def test_other_registered_http_errors_use_their_custom_pages(
    app,
    client,
):
    from flask import abort

    status_codes = (400, 403, 413, 429)

    # Register all routes before the application handles a request.
    for status_code in status_codes:
        app.add_url_rule(
            f"/_test/http-{status_code}",
            endpoint=f"_test_http_{status_code}",
            view_func=lambda code=status_code: abort(code),
        )

    # Test each registered route.
    for status_code in status_codes:
        response = client.get(
            f"/_test/http-{status_code}",
        )

        assert response.status_code == status_code
        assert b"<html" in response.data


def test_internal_error_returns_generic_500(app, client):
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.get("/_test/internal-error")
    def internal_error():
        raise RuntimeError("Internal test exception")

    response = client.get("/_test/internal-error")

    assert response.status_code == 500
    assert b"Internal Server Error" in response.data
    assert b"Internal test exception" not in response.data
