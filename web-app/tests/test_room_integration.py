"""Tests for frontend multiplayer integration."""

from unittest.mock import patch

import pytest

from app import app
from backend_client import BackendError


@pytest.fixture
def client():
    """Create a Flask test client."""
    app.config.update(
        TESTING=True,
        SECRET_KEY="test-only-secret",
    )
    return app.test_client()


def test_create_game_success(client):
    room = {
        "room_code": "123456",
        "player_id": "p1",
        "nickname": "kiwiicyutii",
        "host_token": "test-host-token",
    }

    with patch("app.create_game", return_value=room):
        response = client.post(
            "/create",
            data={"nickname": "kiwiicyutii"},
        )

    assert response.status_code == 302
    assert response.location == "/room/123456"

    with client.session_transaction() as state:
        assert state["room_code"] == "123456"
        assert state["player_id"] == "p1"
        assert state["host_token"] == "test-host-token"


def test_create_game_rejects_empty_nickname(client):
    response = client.post("/create", data={"nickname": ""})

    assert response.status_code == 400


def test_create_game_backend_failure(client):
    with patch(
        "app.create_game",
        side_effect=BackendError("Server unavailable."),
    ):
        response = client.post(
            "/create",
            data={"nickname": "kiwiicyutii"},
        )

    assert response.status_code == 503


def test_join_game_success(client):
    player = {
        "player": {
            "player_id": "p2",
            "nickname": "Alex",
        }
    }

    with patch("app.join_game", return_value=player):
        response = client.post(
            "/join",
            data={
                "room_code": "123456",
                "nickname": "Alex",
            },
        )

    assert response.status_code == 302
    assert response.location == "/room/123456"

    with client.session_transaction() as state:
        assert state["player_id"] == "p2"
        assert state["room_code"] == "123456"


def test_join_game_rejects_invalid_pin(client):
    response = client.post(
        "/join",
        data={
            "room_code": "abc",
            "nickname": "Alex",
        },
    )

    assert response.status_code == 400


def test_join_game_rejects_empty_nickname(client):
    response = client.post(
        "/join",
        data={
            "room_code": "123456",
            "nickname": "",
        },
    )

    assert response.status_code == 400


def test_join_game_missing_room(client):
    with patch(
        "app.join_game",
        side_effect=BackendError("Room does not exist.", 404),
    ):
        response = client.post(
            "/join",
            data={
                "room_code": "123456",
                "nickname": "Alex",
            },
        )

    assert response.status_code == 404


def test_room_requires_session(client):
    response = client.get("/room/123456")

    assert response.status_code == 302
    assert response.location == "/join"


def test_room_displays_lobby(client):
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "p1"

    room = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "waiting",
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
            }
        ],
        "round": {},
    }

    with patch("app.fetch_room", return_value=room):
        response = client.get("/room/123456")

    assert response.status_code == 200
    assert b"kiwiicyutii" in response.data
    assert b"123456" in response.data


def test_waiting_lobby_refreshes_automatically(client):
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "p1"

    room = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "waiting",
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
            }
        ],
        "round": {},
    }

    with patch("app.fetch_room", return_value=room):
        response = client.get("/room/123456")

    assert response.status_code == 200
    assert response.headers["Refresh"] == "2"
    assert response.headers["Cache-Control"] == "no-store"


def test_active_game_does_not_refresh_automatically(client):
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "p1"

    room = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "answering",
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
            }
        ],
    }

    with patch("app.fetch_room", return_value=room), patch(
        "app.render_screen", return_value="Active game"
    ):
        response = client.get("/room/123456")

    assert response.status_code == 200
    assert "Refresh" not in response.headers


def test_lobby_displays_new_players(client):
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "p1"

    room = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "waiting",
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
            },
            {
                "player_id": "p2",
                "nickname": "Alex",
                "score": 0,
            },
        ],
        "round": {},
    }

    with patch("app.fetch_room", return_value=room):
        response = client.get("/room/123456")

    assert response.status_code == 200
    assert b"kiwiicyutii" in response.data
    assert b"Alex" in response.data
    assert b"Players (2)" in response.data


def test_response_requires_player_session(client):
    response = client.post(
        "/room/123456/answer",
        data={"answer": "0", "round_number": "1"},
    )

    assert response.status_code == 302
    assert response.location.endswith("/join")


def test_response_requires_player_credentials(client):
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "player1"

    response = client.post(
        "/room/123456/guess",
        data={"guess": "0", "round_number": "1"},
    )

    assert response.status_code == 302
    assert response.location.endswith("/room/123456")


def test_next_round_requires_player_session(client):
    response = client.post(
        "/room/123456/next",
        data={"round_number": "1"},
    )

    assert response.status_code == 302
    assert response.location.endswith("/join")


def test_next_round_requires_host_credentials(client):
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "player1"

    response = client.post(
        "/room/123456/next",
        data={"round_number": "1"},
    )

    assert response.status_code == 302
    assert response.location.endswith("/room/123456")


def test_completed_game_displays_final_winner(client):
    from app import render_screen

    room = {
        "room_code": "123456",
        "host_id": "player1",
        "status": "completed",
        "current_round": 10,
        "players": [
            {
                "player_id": "player1",
                "nickname": "kiwiicyutii",
                "score": 500,
            },
            {
                "player_id": "player2",
                "nickname": "Player2",
                "score": 300,
            },
        ],
        "round": {"hotseat_id": "player2"},
    }

    with client.application.test_request_context():
        html = render_screen(room, "player1")

    assert "Game Complete!" in html
    assert "Winner" in html
    assert "kiwiicyutii" in html
    assert "500 points" in html
    assert "Next Round" not in html
