from app import app, server_error


def test_unknown_page_shows_custom_404():
    response = app.test_client().get("/no-such-page")
    html = response.get_data(as_text=True)

    assert response.status_code == 404
    assert "Page not found" in html
    assert '<p class="error-code">404</p>' in html
    assert 'href="/join"' in html


def test_unknown_static_file_uses_same_page():
    response = app.test_client().get("/static/missing.css")

    assert response.status_code == 404
    assert "Page not found" in response.get_data(as_text=True)


def test_server_error_page():
    with app.test_request_context():
        html, status = server_error(RuntimeError("boom"))

    assert status == 500
    assert "Something went wrong" in html
    assert "boom" not in html
    assert 'href="/"' in html
