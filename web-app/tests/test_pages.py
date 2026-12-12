from flask import render_template

from app import app


def page_html(path):
    response = app.test_client().get(path)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_landing_links_to_both_flows():
    html = page_html("/")

    assert 'href="/create"' in html
    assert 'href="/join"' in html
    assert "/static/style.css" in html


def test_create_page_form():
    html = page_html("/create")

    assert 'action="/create"' in html
    assert 'name="nickname"' in html
    assert 'maxlength="20"' in html


def test_join_page_form():
    html = page_html("/join")

    assert 'action="/join"' in html
    assert 'name="room_code"' in html
    assert 'pattern="[0-9]{6}"' in html
    assert 'name="nickname"' in html


def test_stylesheet_is_served():
    assert app.test_client().get("/static/style.css").status_code == 200


def test_forms_render_error_message():
    with app.test_request_context():
        html = render_template("create.html", error="Nickname cannot be empty.")

    assert "Nickname cannot be empty." in html
