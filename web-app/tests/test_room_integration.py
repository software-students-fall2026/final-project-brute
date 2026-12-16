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


@pytest.fixture
def signed_in_host(client):
    """Use the session that a successful create request would establish."""
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = "host"
        state["host_token"] = "host-token"
    return client


@pytest.fixture
def waiting_room():
    """Provide room data for a lobby render."""
    return {
        "room_code": "123456",
        "host_id": "host",
        "status": "waiting",
        "players": [{"player_id": "host", "nickname": "Taylor", "score": 0}],
        "round": {},
    }


@pytest.mark.parametrize("player_id", ["host", "guest"])
def test_lobby_refresh_button_targets_current_room(client, waiting_room, player_id):
    waiting_room["players"].append(
        {"player_id": "guest", "nickname": "Avery", "score": 0}
    )
    with client.session_transaction() as state:
        state["room_code"] = "123456"
        state["player_id"] = player_id

    with patch("app.fetch_room", return_value=waiting_room):
        response = client.get("/room/123456")

    assert response.status_code == 200
    assert b'<form method="get" action="/room/123456">' in response.data
    assert b">Refresh lobby</button>" in response.data
    assert response.headers["Refresh"] == "2"


@pytest.mark.parametrize("status", [404, 503])
def test_room_error_only_clears_session_if_room_is_missing(signed_in_host, status):
    message = "Could not load the room."

    with patch("app.fetch_room", side_effect=BackendError(message, status)):
        response = signed_in_host.get("/room/123456")

    assert response.status_code == status
    assert message in response.get_data(as_text=True)
    with signed_in_host.session_transaction() as state:
        if status == 404:
            assert "room_code" not in state
            assert "host_token" not in state
        else:
            assert state["room_code"] == "123456"
            assert state["host_token"] == "host-token"


def test_player_removed_from_room_loses_local_session(signed_in_host, waiting_room):
    waiting_room["players"] = [{"player_id": "guest", "nickname": "Avery", "score": 0}]

    with patch("app.fetch_room", return_value=waiting_room):
        response = signed_in_host.get("/room/123456")

    assert response.status_code == 403
    assert b"You are no longer in this room." in response.data
    with signed_in_host.session_transaction() as state:
        assert "player_id" not in state
        assert "host_token" not in state


@pytest.mark.parametrize(
    ("action", "operation", "form", "expected_arguments"),
    [
        ("start", "start_game", {}, ("123456", "host-token")),
        (
            "next",
            "advance_game_round",
            {"round_number": "1"},
            ("123456", 1, "host-token"),
        ),
        (
            "answer",
            "submit_game_response",
            {"answer": "0", "round_number": "1"},
            ("123456", 1, "host", "host-token", 0, "answer"),
        ),
    ],
)
def test_game_action_failure_is_shown_in_room(
    signed_in_host, waiting_room, action, operation, form, expected_arguments
):
    message = "Please try that again."

    with patch(
        f"app.{operation}", side_effect=BackendError(message, 503)
    ) as call, patch("app.fetch_room", return_value=waiting_room):
        response = signed_in_host.post(
            f"/room/123456/{action}", data=form, follow_redirects=True
        )

    call.assert_called_once_with(*expected_arguments)
    assert response.status_code == 200
    assert response.request.path == "/room/123456"
    assert message in response.get_data(as_text=True)
