"""Tests for communication with the backend."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from backend_client import (
    BackendError,
    backend_request,
    create_game,
    fetch_room,
    join_game,
)


def test_backend_request_success():
    response = MagicMock()
    response.ok = True
    response.json.return_value = {"status": "ok"}

    with patch(
        "backend_client.requests.request",
        return_value=response,
    ):
        assert backend_request("GET", "/health") == {"status": "ok"}


def test_backend_request_connection_failure():
    with patch(
        "backend_client.requests.request",
        side_effect=requests.ConnectionError(),
    ):
        with pytest.raises(BackendError):
            backend_request("GET", "/health")


def test_backend_request_invalid_json():
    response = MagicMock()
    response.json.side_effect = ValueError()

    with patch(
        "backend_client.requests.request",
        return_value=response,
    ):
        with pytest.raises(BackendError):
            backend_request("GET", "/health")


def test_backend_request_invalid_response_type():
    response = MagicMock()
    response.json.return_value = []

    with patch(
        "backend_client.requests.request",
        return_value=response,
    ):
        with pytest.raises(BackendError):
            backend_request("GET", "/health")


def test_backend_request_error_response():
    response = MagicMock()
    response.ok = False
    response.status_code = 404
    response.json.return_value = {"error": "Room does not exist."}

    with patch(
        "backend_client.requests.request",
        return_value=response,
    ):
        with pytest.raises(BackendError) as error:
            fetch_room("999999")

    assert error.value.status_code == 404


def test_create_game_calls_backend():
    with patch("backend_client.backend_request") as send:
        create_game("kiwiicyutii")

    send.assert_called_once_with(
        "POST",
        "/rooms",
        {"nickname": "kiwiicyutii"},
    )


def test_join_game_calls_backend():
    with patch("backend_client.backend_request") as send:
        join_game("123456", "Alex")

    send.assert_called_once_with(
        "POST",
        "/rooms/123456/players",
        {"nickname": "Alex"},
    )


def test_fetch_room_calls_backend():
    with patch("backend_client.backend_request") as send:
        fetch_room("123456")

    send.assert_called_once_with(
        "GET",
        "/rooms/123456",
    )
