from unittest.mock import patch

import pytest

from app import app, render_screen
from backend_client import BackendError, leave_game

ROOM = {
    "room_code": "482913",
    "host_id": "p1",
    "status": "waiting",
    "current_round": 0,
    "players": [
        {"player_id": "p1", "nickname": "Asri", "score": 0},
        {"player_id": "p2", "nickname": "Nishika", "score": 0},
    ],
}


@pytest.fixture(name="client")
def client_fixture():
    app.config.update(TESTING=True, SECRET_KEY="test-only-secret")
    return app.test_client()


def sign_in(client, player_id, host=False):
    with client.session_transaction() as state:
        state["room_code"] = "482913"
        state["player_id"] = player_id
        if host:
            state["host_token"] = "host-token"
        else:
            state["player_token"] = "player-token"


def test_lobby_shows_invite_link_and_copy_button():
    with app.test_request_context(base_url="http://hotseat.test"):
        html = render_screen(ROOM, "p2")

    assert 'value="http://hotseat.test/join?pin=482913"' in html
    assert 'data-copy="invite-link"' in html
    assert "/static/copy.js" in html


def test_only_guests_see_leave_button():
    with app.test_request_context():
        guest = render_screen(ROOM, "p2")
        host = render_screen(ROOM, "p1")

    assert 'action="/room/482913/leave"' in guest
    assert "Leave game" not in host


def test_join_link_prefills_pin(client):
    html = client.get("/join?pin=482913").get_data(as_text=True)

    assert 'value="482913"' in html


def test_join_ignores_bad_pin(client):
    for pin in ["12ab56", "1234567", "<b>"]:
        html = client.get(f"/join?pin={pin}").get_data(as_text=True)
        assert 'value=""' in html


def test_leave_clears_session_and_goes_home(client):
    sign_in(client, "p2")

    with patch("app.leave_game") as leave:
        response = client.post("/room/482913/leave")

    leave.assert_called_once_with("482913", "p2")
    assert response.status_code == 302
    assert response.location == "/"
    with client.session_transaction() as state:
        assert "player_id" not in state
        assert state["_flashes"] == [("message", "You left the game.")]


def test_host_cannot_leave(client):
    sign_in(client, "p1", host=True)

    with patch("app.leave_game") as leave:
        response = client.post("/room/482913/leave")

    leave.assert_not_called()
    assert response.location == "/room/482913"


def test_leave_backend_failure_keeps_player_in_lobby(client):
    sign_in(client, "p2")

    with patch("app.leave_game", side_effect=BackendError("Room does not exist.")):
        response = client.post("/room/482913/leave")

    assert response.location == "/room/482913"
    with client.session_transaction() as state:
        assert state["player_id"] == "p2"


def test_leave_without_session_redirects_to_join(client):
    response = client.post("/room/482913/leave")

    assert response.location == "/join"


def test_leave_game_sends_delete():
    with patch(
        "backend_client.backend_request", return_value={"status": "left"}
    ) as call:
        result = leave_game("482913", "p2")

    call.assert_called_once_with("DELETE", "/rooms/482913/players/p2")
    assert result == {"status": "left"}
