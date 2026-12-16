"""Integration tests using an actual MongoDB database."""

import os
import uuid

import pytest

import app as app_module
from rooms import find_room, hash_host_token


@pytest.fixture
def real_database():
    """Create an isolated database for each integration test."""
    test_uri = os.getenv("TEST_MONGO_URI")

    if not test_uri:
        pytest.skip("TEST_MONGO_URI is not configured.")

    if os.getenv("MONGO_URI") != test_uri:
        pytest.fail("MONGO_URI must point to the test MongoDB instance.")

    app_module.mongo.admin.command("ping")

    database_name = f"hotseat_test_{uuid.uuid4().hex}"
    previous_database = app_module.app.config["MONGO_DATABASE"]

    app_module.app.config["MONGO_DATABASE"] = database_name

    try:
        yield app_module.mongo[database_name]
    finally:
        app_module.app.config["MONGO_DATABASE"] = previous_database
        app_module.mongo.drop_database(database_name)


@pytest.fixture
def real_client(real_database):
    """Create a Flask client connected to actual MongoDB."""
    return app_module.app.test_client()


def test_create_room_persists_in_mongodb(real_client, real_database):
    response = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    )

    assert response.status_code == 201

    data = response.json

    stored_room = real_database.rooms.find_one({"room_code": data["room_code"]})

    assert stored_room is not None
    assert stored_room["room_code"] == data["room_code"]
    assert len(data["room_code"]) == 6
    assert data["room_code"].isdigit()
    assert data["nickname"] == "kiwiicyutii"
    assert data["status"] == "waiting"
    assert len(stored_room["players"]) == 1

    indexes = real_database.rooms.index_information()
    assert any(
        index.get("unique") and index["key"] == [("room_code", 1)]
        for index in indexes.values()
    )

    retrieved = find_room(real_database.rooms, data["room_code"])
    assert retrieved is not None
    assert retrieved["room_code"] == data["room_code"]
    assert "_id" not in retrieved
    assert stored_room["host_id"] == data["player_id"]
    assert stored_room["players"][0]["nickname"] == "kiwiicyutii"
    assert stored_room["players"][0]["score"] == 0
    assert stored_room["status"] == "waiting"

    assert stored_room["host_token_hash"] == hash_host_token(data["host_token"])

    assert "host_token" not in stored_room


def test_player_join_and_leave_persist(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    )

    assert created.status_code == 201

    room_code = created.json["room_code"]

    joined = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": "Player2"},
    )

    assert joined.status_code == 201

    player_id = joined.json["player"]["player_id"]

    stored_room = real_database.rooms.find_one({"room_code": room_code})

    assert len(stored_room["players"]) == 2

    assert any(player["player_id"] == player_id for player in stored_room["players"])

    state = real_client.get(f"/rooms/{room_code}")

    assert state.status_code == 200
    assert len(state.json["players"]) == 2
    assert "host_token" not in state.json
    assert "host_token_hash" not in state.json

    left = real_client.delete(f"/rooms/{room_code}/players/{player_id}")

    assert left.status_code == 200

    stored_room = real_database.rooms.find_one({"room_code": room_code})

    assert len(stored_room["players"]) == 1
    assert left.json == {"status": "left"}

    final_state = real_client.get(f"/rooms/{room_code}")
    assert final_state.status_code == 200
    assert len(final_state.json["players"]) == 1


def test_round_selection_uses_real_database(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    )

    assert created.status_code == 201

    room_code = created.json["room_code"]
    token = created.json["host_token"]

    joined = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": "Player2"},
    )

    assert joined.status_code == 201

    unauthorized = real_client.post(f"/rooms/{room_code}/rounds/start")

    assert unauthorized.status_code == 403

    stored_room = real_database.rooms.find_one({"room_code": room_code})

    assert stored_room["current_round"] == 0

    started = real_client.post(
        f"/rooms/{room_code}/rounds/start",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert started.status_code == 200

    stored_room = real_database.rooms.find_one({"room_code": room_code})

    assert stored_room["current_round"] == 1

    selected_question = stored_room["round_questions"]["1"]

    assert "1" in stored_room["round_hotseat_players"]

    assert (
        real_database.questions.find_one(
            {"question_id": selected_question["question_id"]}
        )
        is not None
    )


def test_start_game_persists_playable_round(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    )
    room_code = created.json["room_code"]
    token = created.json["host_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = real_client.post(f"/rooms/{room_code}/start", headers=headers)
    assert response.status_code == 409

    joined = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": "Player2"},
    )
    assert joined.status_code == 201

    unauthorized = real_client.post(f"/rooms/{room_code}/start")
    assert unauthorized.status_code == 403

    started = real_client.post(f"/rooms/{room_code}/start", headers=headers)
    assert started.status_code == 200
    assert started.json["status"] == "answering"

    room = real_database.rooms.find_one({"room_code": room_code})
    question = room["round_questions"]["1"]

    assert room["current_round"] == 1
    assert room["status"] == "answering"
    assert len(question["options"]) == 4

    stored_question = real_database.questions.find_one(
        {"question_id": question["question_id"]}
    )
    assert stored_question["options"] == question["options"]

    repeated = real_client.post(f"/rooms/{room_code}/start", headers=headers)
    assert repeated.status_code == 200
    assert repeated.json["current_round"] == 1
    assert repeated.json["round"]["question"] == question


def test_playable_round_answers_and_scoring(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    ).json

    room_code = created["room_code"]
    host_id = created["player_id"]

    joined = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": "Player2"},
    ).json["player"]

    tokens = {
        host_id: created["host_token"],
        joined["player_id"]: joined["player_token"],
    }

    started = real_client.post(
        f"/rooms/{room_code}/start",
        headers={"Authorization": f"Bearer {tokens[host_id]}"},
    )

    assert started.status_code == 200

    hotseat_id = started.json["round"]["hotseat_id"]
    guesser_id = next(player_id for player_id in tokens if player_id != hotseat_id)

    endpoint = f"/rooms/{room_code}/rounds/1"

    unauthorized = real_client.post(
        f"{endpoint}/answer",
        json={"player_id": hotseat_id, "choice": 0},
    )

    assert unauthorized.status_code == 403

    answer = real_client.post(
        f"{endpoint}/answer",
        json={"player_id": hotseat_id, "choice": 0},
        headers={"Authorization": f"Bearer {tokens[hotseat_id]}"},
    )

    assert answer.status_code == 200
    assert "correct_answer" not in answer.json["round"]

    repeated = real_client.post(
        f"{endpoint}/answer",
        json={"player_id": hotseat_id, "choice": 1},
        headers={"Authorization": f"Bearer {tokens[hotseat_id]}"},
    )

    assert repeated.status_code == 409

    guessed = real_client.post(
        f"{endpoint}/guess",
        json={"player_id": guesser_id, "choice": 0},
        headers={"Authorization": f"Bearer {tokens[guesser_id]}"},
    )

    assert guessed.status_code == 200
    assert guessed.json["status"] == "reveal"
    assert guessed.json["round"]["correct_answer"] == 0

    stored = real_database.rooms.find_one({"room_code": room_code})

    assert stored["round_submissions"]["1"]["answer"] == 0
    assert stored["round_submissions"]["1"]["guesses"][guesser_id] == 0

    scores = {player["player_id"]: player["score"] for player in stored["players"]}

    assert scores[guesser_id] == 100
    assert scores[hotseat_id] == 0

    duplicate = real_client.post(
        f"{endpoint}/guess",
        json={"player_id": guesser_id, "choice": 0},
        headers={"Authorization": f"Bearer {tokens[guesser_id]}"},
    )

    assert duplicate.status_code == 409


def test_expired_round_finishes_without_hotseat_answer(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    ).json

    room_code = created["room_code"]

    joined = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": "Player2"},
    )

    assert joined.status_code == 201

    started = real_client.post(
        f"/rooms/{room_code}/start",
        headers={"Authorization": f"Bearer {created['host_token']}"},
    )

    assert started.status_code == 200
    assert started.json["round"]["seconds_left"] > 0

    real_database.rooms.update_one(
        {"room_code": room_code},
        {"$set": {"round_deadline": 1}},
    )

    state = real_client.get(f"/rooms/{room_code}")

    assert state.status_code == 200
    assert state.json["status"] == "reveal"
    assert state.json["round"]["correct_answer"] is None

    assert all(player["score"] == 0 for player in state.json["players"])
