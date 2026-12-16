"""Verify API behavior when MongoDB is unavailable."""

from unittest.mock import patch

import pytest
from pymongo.errors import PyMongoError

from app import app


@pytest.mark.parametrize(
    "method, endpoint, payload",
    [
        (
            "POST",
            "/rooms/123456/players",
            {"nickname": "kiwiicyutii"},
        ),
        (
            "DELETE",
            "/rooms/123456/players/player1",
            None,
        ),
        (
            "POST",
            "/rooms/123456/start",
            {},
        ),
        (
            "POST",
            "/rooms/123456/rounds/1/answer",
            {"player_id": "player1", "choice": 0},
        ),
        (
            "POST",
            "/rooms/123456/rounds/advance",
            {"round_number": 1},
        ),
    ],
)
def test_database_failure_returns_service_unavailable(method, endpoint, payload):
    with patch("app.mongo") as mongo:
        mongo.__getitem__.side_effect = PyMongoError("Database unavailable")

        response = app.test_client().open(
            endpoint,
            method=method,
            json=payload,
        )

    assert response.status_code == 503
    assert "error" in response.json
