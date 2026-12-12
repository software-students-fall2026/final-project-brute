from flask import render_template

from app import app


def get_page(path):
    response = app.test_client().get(path)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_homepage_links_to_create_and_join():
    html = get_page("/")

    assert 'href="/create"' in html
    assert 'href="/join"' in html


def test_create_form_posts_nickname():
    html = get_page("/create")

    assert 'action="/create"' in html
    assert 'name="nickname"' in html
    assert 'maxlength="20"' in html


def test_join_form_asks_for_six_digit_pin():
    html = get_page("/join")

    assert 'action="/join"' in html
    assert 'name="room_code"' in html
    assert 'pattern="[0-9]{6}"' in html
    assert 'name="nickname"' in html


def test_pages_load_stylesheet():
    html = get_page("/")

    assert "/static/style.css" in html
    assert app.test_client().get("/static/style.css").status_code == 200


def test_form_shows_error_message():
    with app.test_request_context():
        html = render_template("join.html", error="Room not found.")

    assert "Room not found." in html
