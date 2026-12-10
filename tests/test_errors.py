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


def test_internal_error_returns_generic_500(app, client):
    # Explicitly test production-style error handling.
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.get("/_test/internal-error")
    def internal_error():
        raise RuntimeError("Internal test exception")

    response = client.get("/_test/internal-error")

    assert response.status_code == 500
    assert b"Internal Server Error" in response.data
    assert b"Internal test exception" not in response.data
