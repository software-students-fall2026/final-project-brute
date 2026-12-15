# pylint: disable=redefined-outer-name
import json
from unittest.mock import MagicMock, patch

import pytest
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError

from app import app, check_host_access
from questions import NoQuestionsAvailable, RoomNotFound
from rooms import (
    NoEligiblePlayers,
    PlayerNotFound,
    RoomNotFound as RoomsRoomNotFound,
    hash_host_token,
)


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


@pytest.fixture
def authorized_host():
    """Isolate existing game logic tests from host authentication."""
    with patch("app.check_host_access", return_value=None):
        yield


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
        "players": [{"nickname": "kiwiicyutii"}],
        "host_token": "test-host-token",
    }

    with patch("app.mongo") as mongo, patch(
        "app.create_room", return_value=expected_room
    ) as create:
        response = client.post("/rooms", json={"nickname": "kiwiicyutii"})

    assert response.status_code == 201

    assert response.json == {
        "room_code": "123456",
        "player_id": "player1",
        "nickname": "kiwiicyutii",
        "status": "waiting",
        "host_token": "test-host-token",
    }

    create.assert_called_once_with(mongo["hotseat"]["rooms"], "kiwiicyutii")


@pytest.mark.parametrize(
    "payload",
    [None, ["not", "an", "object"], "not an object"],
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
        response = client.post("/rooms", json={"nickname": "kiwiicyutii"})

    assert response.status_code == 503
    assert response.json == {"error": "Unable to create room."}


@pytest.mark.usefixtures("authorized_host")
def test_start_round_initializes_first_round(client, mongo_collections):
    _, rooms, questions = mongo_collections
    initial_room = {
        "room_code": "123456",
        "current_round": 0,
        "round_questions": {},
    }
    updated_room = {
        "room_code": "123456",
        "current_round": 1,
        "round_questions": {},
    }
    expected_question = {
        "question_id": "q1",
        "question_text": "Favorite color?",
        "category": "Favorites",
    }
    rooms.find_one.side_effect = [initial_room, updated_room, updated_room]

    expected_player = {"player_id": "p1", "nickname": "kiwiicyutii"}
    with patch("app.seed_questions") as seed, patch(
        "app.select_random_question", return_value=expected_question
    ) as select, patch(
        "app.select_random_hotseat_player", return_value=expected_player
    ) as select_player:
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 200
    assert response.json == {
        "round": 1,
        "question": expected_question,
        "hotseat_player": expected_player,
    }
    select_player.assert_called_once_with(rooms, "123456")
    seed.assert_called_once_with(questions)
    rooms.update_one.assert_called_once_with(
        {"room_code": "123456", "current_round": 0},
        {"$set": {"current_round": 1}},
    )
    select.assert_called_once_with(rooms, questions, "123456")


@pytest.mark.usefixtures("authorized_host")
def test_start_round_advances_after_current_round_has_question(
    client, mongo_collections
):
    _, rooms, questions = mongo_collections
    initial_room = {
        "room_code": "123456",
        "current_round": 1,
        "round_questions": {"1": {"question_id": "q1"}},
    }
    updated_room = {
        "room_code": "123456",
        "current_round": 2,
        "round_questions": {"1": {"question_id": "q1"}},
    }
    expected_question = {
        "question_id": "q2",
        "question_text": "Favorite food?",
        "category": "Favorites",
    }
    rooms.find_one.side_effect = [initial_room, updated_room, updated_room]

    expected_player = {"player_id": "p2", "nickname": "Nishika"}
    with patch("app.seed_questions"), patch(
        "app.select_random_question", return_value=expected_question
    ) as select, patch(
        "app.select_random_hotseat_player", return_value=expected_player
    ) as select_player:
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 200
    assert response.json == {
        "round": 2,
        "question": expected_question,
        "hotseat_player": expected_player,
    }
    select_player.assert_called_once_with(rooms, "123456")
    rooms.update_one.assert_called_once_with(
        {
            "room_code": "123456",
            "current_round": 1,
            "round_questions.1": {"$exists": True},
        },
        {"$inc": {"current_round": 1}},
    )
    select.assert_called_once_with(rooms, questions, "123456")


@pytest.mark.usefixtures("authorized_host")
def test_start_round_does_not_advance_if_current_round_has_no_question(
    client, mongo_collections
):
    _, rooms, questions = mongo_collections
    room = {
        "room_code": "123456",
        "current_round": 1,
        "round_questions": {},
    }
    expected_question = {
        "question_id": "q1",
        "question_text": "Favorite color?",
        "category": "Favorites",
    }
    rooms.find_one.side_effect = [room, room, room]

    expected_player = {"player_id": "p1", "nickname": "kiwiicyutii"}
    with patch("app.seed_questions"), patch(
        "app.select_random_question", return_value=expected_question
    ) as select, patch(
        "app.select_random_hotseat_player", return_value=expected_player
    ) as select_player:
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 200
    assert response.json == {
        "round": 1,
        "question": expected_question,
        "hotseat_player": expected_player,
    }
    select_player.assert_called_once_with(rooms, "123456")
    rooms.update_one.assert_not_called()
    select.assert_called_once_with(rooms, questions, "123456")


def test_start_round_room_not_found(client, mongo_collections):
    _, rooms, _ = mongo_collections
    rooms.find_one.return_value = None

    with patch("app.seed_questions"):
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 404
    assert response.json == {"error": "Room does not exist."}


@pytest.mark.usefixtures("authorized_host")
def test_start_round_no_questions_available(client, mongo_collections):
    _, rooms, _ = mongo_collections
    rooms.find_one.side_effect = [
        {
            "room_code": "123456",
            "current_round": 0,
            "round_questions": {},
        },
        {
            "room_code": "123456",
            "current_round": 1,
            "round_questions": {},
        },
    ]

    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=NoQuestionsAvailable("No unused questions are available."),
    ):
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 409
    assert response.json == {"error": "No unused questions are available."}


@pytest.mark.usefixtures("authorized_host")
def test_start_round_room_disappears_before_second_read(client, mongo_collections):
    _, rooms, _ = mongo_collections
    rooms.find_one.side_effect = [
        {"room_code": "123456", "current_round": 0, "round_questions": {}},
        None,
    ]

    with patch("app.seed_questions"):
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 404
    assert response.json == {"error": "Room does not exist."}


@pytest.mark.usefixtures("authorized_host")
def test_start_round_handles_room_not_found_from_question_selection(
    client, mongo_collections
):
    _, rooms, _ = mongo_collections
    room = {"room_code": "123456", "current_round": 1, "round_questions": {}}
    rooms.find_one.side_effect = [room, room, room]

    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=RoomNotFound("Room does not exist."),
    ):
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 404
    assert response.json == {"error": "Room does not exist."}


def test_start_round_database_error(client, mongo_collections):
    _, rooms, _ = mongo_collections
    rooms.find_one.side_effect = PyMongoError("database unavailable")

    with patch("app.seed_questions"):
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 503
    assert response.json == {"error": "Unable to start the round."}


@pytest.mark.usefixtures("authorized_host")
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
    select.assert_called_once_with(rooms, questions, "123456", "Favorites")
    mongo.__getitem__.assert_called_with("hotseat")


@pytest.mark.usefixtures("authorized_host")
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


@pytest.mark.usefixtures("authorized_host")
def test_get_next_question_room_not_found(client):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=RoomNotFound("Room does not exist."),
    ):
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 404
    assert response.json == {"error": "Room does not exist."}


@pytest.mark.usefixtures("authorized_host")
def test_get_next_question_no_questions_available(client):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=NoQuestionsAvailable("No unused questions are available."),
    ):
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 409
    assert response.json == {"error": "No unused questions are available."}


@pytest.mark.usefixtures("authorized_host")
def test_get_next_question_invalid_category(client):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=ValueError("Category must be a non-empty string."),
    ):
        response = client.post(
            "/rooms/123456/questions/next",
            json={"category": " "},
        )

    assert response.status_code == 400
    assert response.json == {"error": "Category must be a non-empty string."}


@pytest.mark.usefixtures("authorized_host")
def test_get_next_question_database_error_while_seeding(client):
    with patch(
        "app.seed_questions",
        side_effect=PyMongoError("database unavailable"),
    ), patch("app.select_random_question") as select:
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 503
    assert response.json == {"error": "Unable to retrieve question."}
    select.assert_not_called()


@pytest.mark.usefixtures("authorized_host")
def test_get_next_question_database_error_while_selecting(client):
    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        side_effect=ServerSelectionTimeoutError("database unavailable"),
    ):
        response = client.post("/rooms/123456/questions/next", json={})

    assert response.status_code == 503
    assert response.json == {"error": "Unable to retrieve question."}


@pytest.mark.usefixtures("authorized_host")
def test_start_round_returns_conflict_when_no_players_are_available(
    client, mongo_collections
):
    _, rooms, _ = mongo_collections
    room = {"room_code": "123456", "current_round": 1}
    rooms.find_one.side_effect = [room, room, room]

    with patch("app.seed_questions"), patch(
        "app.select_random_question",
        return_value={
            "question_id": "q1",
            "question_text": "Test?",
            "category": "General",
        },
    ), patch(
        "app.select_random_hotseat_player",
        side_effect=NoEligiblePlayers(
            "No players are available for hotseat selection."
        ),
    ):
        response = client.post("/rooms/123456/rounds/start")

    assert response.status_code == 409
    assert response.json == {"error": "No players are available for hotseat selection."}


def test_join_room_endpoint(client):
    player = {"player_id": "p2", "nickname": "Nishika", "score": 0}
    with patch("app.join_room", return_value=player) as join:
        response = client.post("/rooms/123456/players", json={"nickname": "Nishika"})
    assert response.status_code == 201
    assert response.json == {"player": player}
    join.assert_called_once()


def test_join_room_rejects_invalid_json(client):
    response = client.post("/rooms/123456/players", json=["invalid"])
    assert response.status_code == 400
    assert response.json == {"error": "A JSON object is required."}


def test_join_room_missing_room(client):

    with patch("app.join_room", side_effect=RoomsRoomNotFound("Room does not exist.")):
        response = client.post("/rooms/123456/players", json={"nickname": "Nishika"})
    assert response.status_code == 404


def test_leave_room_endpoint(client):
    with patch("app.leave_room", return_value=True) as leave:
        response = client.delete("/rooms/123456/players/p2")
    assert response.status_code == 200
    assert response.json == {"status": "left"}
    leave.assert_called_once()


def test_leave_room_unknown_player(client):
    with patch(
        "app.leave_room",
        side_effect=PlayerNotFound("Player does not exist in this room."),
    ):
        response = client.delete("/rooms/123456/players/missing")
    assert response.status_code == 404
    assert response.json == {"error": "Player does not exist in this room."}


def test_room_state_endpoint(client):
    state = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "waiting",
        "players": [],
    }

    with patch("app.get_room_state", return_value=state):
        response = client.get("/rooms/123456")

    assert response.status_code == 200
    assert response.json == state


def test_room_state_missing_room(client):
    with patch(
        "app.get_room_state",
        side_effect=RoomsRoomNotFound("Room does not exist."),
    ):
        response = client.get("/rooms/999999")

    assert response.status_code == 404
    assert response.json == {"error": "Room does not exist."}


def test_room_state_database_failure(client):
    with patch(
        "app.get_room_state",
        side_effect=PyMongoError("Database unavailable"),
    ):
        response = client.get("/rooms/123456")

    assert response.status_code == 503
    assert response.json == {"error": "Unable to retrieve room."}


def test_host_access_accepts_valid_token():
    from app import check_host_access

    token = "a" * 64
    collection = MagicMock()

    collection.find_one.return_value = {
        "host_id": "p1",
        "host_token_hash": hash_host_token(token),
        "players": [
            {"player_id": "p1", "nickname": "kiwiicyutii"},
            {"player_id": "p2", "nickname": "Player2"},
        ],
    }

    with app.test_request_context(headers={"Authorization": f"Bearer {token}"}):
        assert check_host_access(collection, "123456", 2) is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "/rooms/123456/rounds/start",
        "/rooms/123456/questions/next",
    ],
)
def test_host_only_endpoints_reject_missing_token(client, mongo_collections, endpoint):
    _, rooms, _ = mongo_collections

    rooms.find_one.return_value = {
        "host_id": "p1",
        "host_token_hash": hash_host_token("a" * 64),
        "players": [{"player_id": "p1"}],
    }

    response = client.post(endpoint)

    assert response.status_code == 403
    rooms.update_one.assert_not_called()


def test_game_start_rejects_invalid_host_token(client, mongo_collections):
    _, rooms, _ = mongo_collections

    rooms.find_one.return_value = {
        "host_id": "p1",
        "host_token_hash": hash_host_token("a" * 64),
        "players": [{"player_id": "p1"}],
    }

    response = client.post(
        "/rooms/123456/rounds/start",
        headers={"Authorization": f"Bearer {'b' * 64}"},
    )

    assert response.status_code == 403


def test_game_start_requires_two_players(client, mongo_collections):
    _, rooms, _ = mongo_collections
    token = "a" * 64

    rooms.find_one.return_value = {
        "host_id": "p1",
        "host_token_hash": hash_host_token(token),
        "players": [{"player_id": "p1"}],
    }

    response = client.post(
        "/rooms/123456/rounds/start",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert response.json["error"] == ("At least two players are required.")


def test_game_start_rejects_departed_host(client, mongo_collections):
    _, rooms, _ = mongo_collections
    token = "a" * 64

    rooms.find_one.return_value = {
        "host_id": "p1",
        "host_token_hash": hash_host_token(token),
        "players": [{"player_id": "p2"}],
    }

    response = client.post(
        "/rooms/123456/rounds/start",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
