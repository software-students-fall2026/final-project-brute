"""HTTP client for communicating with the Hotseat backend."""

import os

import requests


class BackendError(Exception):
    """Represent a failed backend request."""

    def __init__(self, message, status_code=503):
        super().__init__(message)
        self.status_code = status_code


def backend_request(method, path, payload=None, headers=None):
    """Send a request to the backend service."""
    base_url = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")

    try:
        response = requests.request(
            method,
            f"{base_url}{path}",
            json=payload,
            headers=headers,
            timeout=5,
        )
    except requests.RequestException as error:
        raise BackendError("Game server is unavailable. Please try again.") from error

    try:
        data = response.json()
    except ValueError as error:
        raise BackendError("Invalid response from the game server.") from error

    if not isinstance(data, dict):
        raise BackendError("Invalid game server response.")

    if not response.ok:
        raise BackendError(
            data.get("error", "The request failed."),
            response.status_code,
        )

    return data


def create_game(nickname):
    """Create a multiplayer game room."""
    return backend_request(
        "POST",
        "/rooms",
        {"nickname": nickname},
    )


def join_game(room_code, nickname):
    """Register a player in an existing room."""
    return backend_request(
        "POST",
        f"/rooms/{room_code}/players",
        {"nickname": nickname},
    )


def fetch_room(room_code):
    """Retrieve current multiplayer room information."""
    return backend_request(
        "GET",
        f"/rooms/{room_code}",
    )


def start_game(room_code, host_token):
    """Request the start of a multiplayer game."""
    return backend_request(
        "POST",
        f"/rooms/{room_code}/start",
        headers={
            "Authorization": f"Bearer {host_token}",
        },
    )


def submit_game_response(room_code, round_number, player_id, token, choice, action):
    """Submit a player's answer or guess to the backend."""
    return backend_request(
        "POST",
        f"/rooms/{room_code}/rounds/{round_number}/{action}",
        {"player_id": player_id, "choice": choice},
        headers={"Authorization": f"Bearer {token}"},
    )


def advance_game_round(room_code, round_number, host_token):
    """Advance the current game using host credentials."""
    return backend_request(
        "POST",
        f"/rooms/{room_code}/rounds/advance",
        {"round_number": round_number},
        headers={"Authorization": f"Bearer {host_token}"},
    )


def leave_game(room_code, player_id):
    """Remove a player from a room before the game starts."""
    return backend_request(
        "DELETE",
        f"/rooms/{room_code}/players/{player_id}",
    )
