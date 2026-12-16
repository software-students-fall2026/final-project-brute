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


def test_complete_ten_round_game(real_client, real_database):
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

    host_headers = {"Authorization": f"Bearer {tokens[host_id]}"}

    state = real_client.post(
        f"/rooms/{room_code}/start",
        headers=host_headers,
    )

    assert state.status_code == 200

    questions = set()
    previous_hotseat = None

    for round_number in range(1, 11):
        assert state.json["current_round"] == round_number
        assert state.json["status"] == "answering"

        current = state.json["round"]
        question_id = current["question"]["question_id"]
        hotseat_id = current["hotseat_id"]

        assert question_id not in questions
        questions.add(question_id)

        if previous_hotseat is not None:
            assert hotseat_id != previous_hotseat

        previous_hotseat = hotseat_id

        guesser_id = next(player_id for player_id in tokens if player_id != hotseat_id)

        endpoint = f"/rooms/{room_code}/rounds/{round_number}"

        answered = real_client.post(
            f"{endpoint}/answer",
            json={"player_id": hotseat_id, "choice": 0},
            headers={"Authorization": f"Bearer {tokens[hotseat_id]}"},
        )

        assert answered.status_code == 200

        guessed = real_client.post(
            f"{endpoint}/guess",
            json={"player_id": guesser_id, "choice": 0},
            headers={"Authorization": f"Bearer {tokens[guesser_id]}"},
        )

        assert guessed.status_code == 200
        assert guessed.json["status"] == "reveal"

        state = real_client.post(
            f"/rooms/{room_code}/rounds/advance",
            json={"round_number": round_number},
            headers=host_headers,
        )

        assert state.status_code == 200

    assert state.json["status"] == "completed"
    assert len(questions) == 10

    stored = real_database.rooms.find_one({"room_code": room_code})

    assert stored["status"] == "completed"
    assert len(stored["round_questions"]) == 10
    assert len(stored["used_question_ids"]) == 10

    assert all(player["score"] == 500 for player in stored["players"])


def test_game_progression_restrictions(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    ).json

    room_code = created["room_code"]
    headers = {"Authorization": f"Bearer {created['host_token']}"}

    invalid_join = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": ""},
    )
    assert invalid_join.status_code == 400

    missing_room = real_client.delete("/rooms/nonexistent/players/player1")
    assert missing_room.status_code == 404

    joined = real_client.post(
        f"/rooms/{room_code}/players",
        json={"nickname": "Player2"},
    )
    assert joined.status_code == 201

    started = real_client.post(
        f"/rooms/{room_code}/start",
        headers=headers,
    )
    assert started.status_code == 200

    endpoint = f"/rooms/{room_code}/rounds/advance"

    invalid = real_client.post(
        endpoint,
        json={"round_number": True},
        headers=headers,
    )
    assert invalid.status_code == 400

    unauthorized = real_client.post(
        endpoint,
        json={"round_number": 1},
    )
    assert unauthorized.status_code == 403

    premature = real_client.post(
        endpoint,
        json={"round_number": 1},
        headers=headers,
    )
    assert premature.status_code == 409

    legacy = real_client.post(
        f"/rooms/{room_code}/rounds/start",
        headers=headers,
    )
    assert legacy.status_code == 409

    invalid_answer = real_client.post(
        f"/rooms/{room_code}/rounds/1/answer",
        json=[],
    )
    assert invalid_answer.status_code == 400

    real_database.rooms.update_one(
        {"room_code": room_code},
        {"$set": {"round_deadline": 1}},
    )

    expired = real_client.get(f"/rooms/{room_code}")
    assert expired.json["status"] == "reveal"

    restarted = real_client.post(
        f"/rooms/{room_code}/start",
        headers=headers,
    )
    assert restarted.status_code == 409


def test_partial_guesses_score_after_timeout(real_client, real_database):
    created = real_client.post(
        "/rooms",
        json={"nickname": "kiwiicyutii"},
    ).json

    room_code = created["room_code"]
    host_id = created["player_id"]

    tokens = {host_id: created["host_token"]}

    for nickname in ("Player2", "Player3", "Player4"):
        joined = real_client.post(
            f"/rooms/{room_code}/players",
            json={"nickname": nickname},
        ).json["player"]

        tokens[joined["player_id"]] = joined["player_token"]

    host_headers = {"Authorization": f"Bearer {tokens[host_id]}"}

    started = real_client.post(
        f"/rooms/{room_code}/start",
        headers=host_headers,
    )

    assert started.status_code == 200

    hotseat_id = started.json["round"]["hotseat_id"]

    correct_id, incorrect_id, missing_id = [
        player_id for player_id in tokens if player_id != hotseat_id
    ]

    endpoint = f"/rooms/{room_code}/rounds/1"

    answered = real_client.post(
        f"{endpoint}/answer",
        json={"player_id": hotseat_id, "choice": 0},
        headers={"Authorization": f"Bearer {tokens[hotseat_id]}"},
    )
    assert answered.status_code == 200

    for player_id, choice in (
        (correct_id, 0),
        (incorrect_id, 1),
    ):
        guessed = real_client.post(
            f"{endpoint}/guess",
            json={"player_id": player_id, "choice": choice},
            headers={"Authorization": f"Bearer {tokens[player_id]}"},
        )
        assert guessed.status_code == 200

    assert guessed.json["status"] == "answering"

    real_database.rooms.update_one(
        {"room_code": room_code},
        {"$set": {"round_deadline": 1}},
    )

    expired = real_client.get(f"/rooms/{room_code}")

    assert expired.status_code == 200
    assert expired.json["status"] == "reveal"

    scores = {
        player["player_id"]: player["score"] for player in expired.json["players"]
    }

    assert scores[correct_id] == 100
    assert scores[incorrect_id] == 0
    assert scores[missing_id] == 0
    assert scores[hotseat_id] == 0

    late = real_client.post(
        f"{endpoint}/guess",
        json={"player_id": missing_id, "choice": 0},
        headers={"Authorization": f"Bearer {tokens[missing_id]}"},
    )
    assert late.status_code == 409

    repeated = real_client.get(f"/rooms/{room_code}")

    assert {
        player["player_id"]: player["score"] for player in repeated.json["players"]
    } == scores

    advance = real_client.post(
        f"/rooms/{room_code}/rounds/advance",
        json={"round_number": 1},
        headers=host_headers,
    )

    assert advance.status_code == 200
    assert advance.json["current_round"] == 2

    repeated_advance = real_client.post(
        f"/rooms/{room_code}/rounds/advance",
        json={"round_number": 1},
        headers=host_headers,
    )

    assert repeated_advance.json["current_round"] == 2


@pytest.fixture
def active_round(real_client):
    """Start a game through the API and identify both roles."""
    created = real_client.post("/rooms", json={"nickname": "Taylor"}).json
    room_code = created["room_code"]
    joined = real_client.post(
        f"/rooms/{room_code}/players", json={"nickname": "Avery"}
    ).json["player"]
    tokens = {
        created["player_id"]: created["host_token"],
        joined["player_id"]: joined["player_token"],
    }
    host_headers = {"Authorization": f"Bearer {created['host_token']}"}
    response = real_client.post(f"/rooms/{room_code}/start", headers=host_headers)
    assert response.status_code == 200
    hotseat_id = response.json["round"]["hotseat_id"]
    guesser_id = next(player_id for player_id in tokens if player_id != hotseat_id)

    return {
        "url": f"/rooms/{room_code}",
        "code": room_code,
        "host_headers": host_headers,
        "hotseat_id": hotseat_id,
        "guesser_id": guesser_id,
        "tokens": tokens,
    }


def post_round_choice(client, game, role, action, choice, round_number=1):
    """Submit a choice through the same endpoint the web app uses."""
    player_id = game[f"{role}_id"]
    return client.post(
        f"{game['url']}/rounds/{round_number}/{action}",
        json={"player_id": player_id, "choice": choice},
        headers={"Authorization": f"Bearer {game['tokens'][player_id]}"},
    )


@pytest.mark.parametrize("choice", [-1, 99, True, "0"])
def test_invalid_choice_leaves_round_unanswered(real_client, active_round, choice):
    response = post_round_choice(real_client, active_round, "hotseat", "answer", choice)

    assert response.status_code == 400
    current = real_client.get(active_round["url"]).json
    assert current["status"] == "answering"
    assert current["round"]["answered"] is False
    assert current["round"]["guessed_ids"] == []


def test_guess_before_answer_can_be_retried(real_client, active_round):
    first_guess = post_round_choice(real_client, active_round, "guesser", "guess", 0)
    assert first_guess.status_code == 409
    current = real_client.get(active_round["url"]).json
    assert current["round"]["guessed_ids"] == []

    answer = post_round_choice(real_client, active_round, "hotseat", "answer", 0)
    assert answer.status_code == 200
    second_guess = post_round_choice(real_client, active_round, "guesser", "guess", 0)

    assert second_guess.status_code == 200
    assert second_guess.json["status"] == "reveal"
    scores = {
        player["player_id"]: player["score"] for player in second_guess.json["players"]
    }
    assert scores[active_round["guesser_id"]] == 100


def test_second_start_preserves_question_and_deadline(
    real_client, real_database, active_round
):
    query = {"room_code": active_round["code"]}
    before = real_database.rooms.find_one(query)
    response = real_client.post(
        f"{active_round['url']}/start", headers=active_round["host_headers"]
    )
    after = real_database.rooms.find_one(query)

    assert response.status_code == 200
    assert response.json["current_round"] == 1
    assert after["round_questions"] == before["round_questions"]
    assert after["round_hotseat_players"] == before["round_hotseat_players"]
    assert after["round_deadline"] == before["round_deadline"]


def test_old_round_submission_keeps_new_round_unchanged(real_client, active_round):
    answer = post_round_choice(real_client, active_round, "hotseat", "answer", 0)
    guess = post_round_choice(real_client, active_round, "guesser", "guess", 0)
    assert answer.status_code == 200
    assert guess.status_code == 200

    advance = real_client.post(
        f"{active_round['url']}/rounds/advance",
        json={"round_number": 1},
        headers=active_round["host_headers"],
    )
    assert advance.status_code == 200

    stale = post_round_choice(real_client, active_round, "guesser", "guess", 1)
    assert stale.status_code == 409

    current = real_client.get(active_round["url"]).json
    assert current["current_round"] == 2
    assert current["round"]["answered"] is False
    assert current["round"]["guessed_ids"] == []
    assert current["players"] == advance.json["players"]
