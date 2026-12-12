import json
from unittest.mock import MagicMock, patch

import pytest
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError

import app as app_module
from app import app
from questions import NoQuestionsAvailable, RoomNotFound


@pytest.fixture
def client():
    return app.test_client()


@pytest.fixture
def mongo_collections():
    rooms = MagicMock(name="rooms_collection")
    questions = MagicMock(name="questions_collection")
    database = MagicMock(name="database")
    database.__getitem__.side_effect = {
        "rooms": rooms,
        "questions": questions,
    }.__getitem__

    with patch("app.mongo") as mongo:
        mongo.__getitem__.return_value = database
        yield mongo, rooms, questions


def test_health_checks_mongodb(client):
    with patch("app.mongo") as mongo:
        response = client.get("/health")

    mongo.admin.command.assert_called_once_with("ping")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_health_when_database_cannot_be_reached(client):
    with patch("app.mongo") as mongo:
        mongo.admin.command.side_effect = ServerSelectionTimeoutError("offline")
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json == {
        "status": "unavailable",
        "dependency": "mongodb",
    }


def test_create_room_endpoint(client):
    expected_room = {
        "room_code": "123456",
        "host_id": "player1",
        "status": "waiting",
        "players": [{"nickname": "Asri"}],
    }

    with patch("app.mongo") as mongo, patch(
        "app.create_room", return_value=expected_room
    ) as create:
        response = client.post("/rooms", json={"nickname": "Asri"})

    assert response.status_code == 201
    assert response.json == {
        "room_code": "123456",
        "player_id": "player1",
        "nickname": "Asri",
        "status": "waiting",
    }
    create.assert_called_once_with(mongo["hotseat"]["rooms"], "Asri")


@pytest.mark.parametrize(
    "payload",
    [
        None,
        ["not", "an", "object"],
        "not an object",
    ],
)
def test_create_room_rejects_non_object_json(client, payload):
    if payload is None:
        response = client.post("/rooms")
    else:
        response = client.post(
            "/rooms",
            data=json.dumps(payload),
            content_type="application/json",
        )

    assert response.status_code == 400
    assert response.json == {"error": "A JSON object is required."}


def test_create_room_invalid_nickname(client):
    with patch("app.create_room", side_effect=ValueError("Invalid nickname.")):
        response = client.post("/rooms", json={"nickname": ""})

    assert response.status_code == 400
    assert response.json == {"error": "Invalid nickname."}


@pytest.mark.parametrize(
    "error",
    [
        PyMongoError("database error"),
        RuntimeError("room creation failed"),
    ],
)
def test_create_room_returns_503_for_database_or_runtime_error(client, error):
    with patch("app.create_room", side_effect=error):
        response = client.post("/rooms", json={"nickname": "Asri"})

    assert response.status_code == 503
    assert response.json == {"error": "Unable to create room."}


def test_get_next_question_success_with_category(client, mongo_collections):
    mongo, rooms, questions = mongo_collections
    expected_question = {
        "question_id": "q1",
        "question_text": "Favorite color?",
        "category": "Favorites",
    }

    with patch("app.seed_questions") as seed, patch(
        "app.select_random_question", return_value=expected_question
    ) as select:
        response = client.post(
            "/rooms/123456/questions/next",
            json={"category": "Favorites"},
        )

    assert response.status_code == 200
    assert response.json == expected_question
    seed.assert_called_once_with(questions)
    select.assert_called_once_with(
        rooms,
        questions,
        "123456",
        "Favorites",
    )
    mongo.__getitem__.assert_called_with("hotseat")


def test_get_next_question_success_without_request_body(client, mongo_collections):
    _, rooms, questions = mongo_collections
    expected_question = {
        "question_id": "q2",
        "question_text": "Favorite food?",
        "category": "Favorites",
    }

    with patch("app.seed_questions") as seed, patch(
        "app.select_random_question", return_value=expected_question
    ) as select:
        response = client.post("/rooms/123456/questions/next")

    assert response.status_code == 200
    assert response.json == expected_question
    seed.assert_called_once_with(questions)
    select.assert_called_once_with(rooms, questions, "123456", None)


def test_get_next_question_rejects_non_object_json(client):
    response = client.post(
        "/rooms/123456/questions/next",
        data=json.dumps(["invalid", "payload"]),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json == {"error": "A JSON object is required."}


def test_get_next_question_room_not_found(client, mongo_collections):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=RoomNotFound("Room does not exist."),
    ):
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 404
    assert response.json == {"error": "Room does not exist."}


def test_get_next_question_no_questions_available(client, mongo_collections):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=NoQuestionsAvailable("No unused questions are available."),
    ):
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 409
    assert response.json == {
        "error": "No unused questions are available."
    }


def test_get_next_question_invalid_category(client, mongo_collections):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=ValueError("Category must be a non-empty string."),
    ):
        response = client.post(
            "/rooms/123456/questions/next",
            json={"category": " "},
        )

    assert response.status_code == 400
    assert response.json == {
        "error": "Category must be a non-empty string."
    }


def test_get_next_question_database_error_while_seeding(client, mongo_collections):
    with patch(
        "app.seed_questions",
        side_effect=PyMongoError("database unavailable"),
    ), patch("app.select_random_question") as select:
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 503
    assert response.json == {"error": "Unable to retrieve question."}
    select.assert_not_called()


def test_get_next_question_database_error_while_selecting(client, mongo_collections):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=ServerSelectionTimeoutError("database unavailable"),
    ):
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 503
    assert response.json == {"error": "Unable to retrieve question."}
