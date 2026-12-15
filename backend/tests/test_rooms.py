from unittest.mock import MagicMock, patch

import pytest
from pymongo.errors import DuplicateKeyError

from rooms import (
    build_room,
    create_room,
    find_room,
    get_eligible_players,
    get_room_state,
    join_room,
    leave_room,
    PlayerNotFound,
    select_random_hotseat_player,
    RoomNotFound,
    NoEligiblePlayers,
    generate_player_id,
    generate_room_code,
    validate_nickname,
    generate_host_token,
    hash_host_token,
    is_host_token_valid,
)


def test_room_code_has_six_digits():
    code = generate_room_code()

    assert len(code) == 6
    assert code.isdigit()


def test_player_ids_are_unique():
    assert generate_player_id() != generate_player_id()


def test_valid_nickname():
    assert validate_nickname("kiwiicyutii") == "kiwiicyutii"


def test_nickname_removes_whitespace():
    assert validate_nickname("  kiwiicyutii  ") == "kiwiicyutii"


@pytest.mark.parametrize("nickname", ["", "   ", None, 123, "a" * 21])
def test_invalid_nickname(nickname):
    with pytest.raises(ValueError):
        validate_nickname(nickname)


def test_build_room():
    room = build_room("kiwiicyutii", "123456")

    assert room["room_code"] == "123456"
    assert room["status"] == "waiting"
    assert room["current_round"] == 0
    assert len(room["players"]) == 1
    assert room["players"][0]["nickname"] == "kiwiicyutii"
    assert room["players"][0]["score"] == 0
    assert room["host_id"] == room["players"][0]["player_id"]


def test_create_room():
    collection = MagicMock()

    room = create_room(collection, "kiwiicyutii")

    collection.create_index.assert_called_once_with("room_code", unique=True)
    stored_room = collection.insert_one.call_args.args[0]

    assert "host_token" not in stored_room
    assert stored_room["host_token_hash"] == hash_host_token(room["host_token"])
    assert room["players"][0]["nickname"] == "kiwiicyutii"


def test_create_room_retries_duplicate_code():
    collection = MagicMock()

    collection.insert_one.side_effect = [
        DuplicateKeyError("Duplicate code"),
        None,
    ]

    with patch(
        "rooms.generate_room_code",
        side_effect=["123456", "654321"],
    ):
        room = create_room(collection, "kiwiicyutii")

    assert room["room_code"] == "654321"
    assert collection.insert_one.call_count == 2


def test_create_room_fails_after_maximum_retries():
    collection = MagicMock()
    collection.insert_one.side_effect = DuplicateKeyError("Duplicate code")

    with pytest.raises(RuntimeError):
        create_room(collection, "kiwiicyutii")

    assert collection.insert_one.call_count == 10


def test_find_room():
    collection = MagicMock()
    collection.find_one.return_value = {"room_code": "123456"}

    room = find_room(collection, "123456")

    assert room["room_code"] == "123456"

    collection.find_one.assert_called_once_with(
        {"room_code": "123456"},
        {"_id": 0},
    )


def test_build_room_initializes_hotseat_tracking():
    room = build_room("kiwiicyutii", "123456")

    assert room["last_hotseat_player_id"] is None
    assert room["round_hotseat_players"] == {}


def test_get_eligible_players_returns_all_players_before_first_selection():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "players": players,
        "last_hotseat_player_id": None,
    }

    assert get_eligible_players(collection, "123456") == players


def test_get_eligible_players_excludes_previous_hotseat_player():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
        {"player_id": "p3", "nickname": "Raphael"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "players": players,
        "last_hotseat_player_id": "p2",
    }

    assert get_eligible_players(collection, "123456") == [players[0], players[2]]


def test_get_eligible_players_allows_single_player_to_repeat():
    player = {"player_id": "p1", "nickname": "Host"}
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "players": [player],
        "last_hotseat_player_id": "p1",
    }

    assert get_eligible_players(collection, "123456") == [player]


def test_get_eligible_players_raises_for_missing_room():
    collection = MagicMock()
    collection.find_one.return_value = None

    with pytest.raises(RoomNotFound):
        get_eligible_players(collection, "999999")


def test_select_random_hotseat_player_saves_selection():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 1,
        "players": players,
        "last_hotseat_player_id": None,
        "round_hotseat_players": {},
    }
    collection.update_one.return_value.modified_count = 1

    with patch("rooms.random.choice", return_value=players[1]):
        selected = select_random_hotseat_player(collection, "123456")

    assert selected == players[1]
    update_filter, update_values = collection.update_one.call_args.args
    assert update_filter["room_code"] == "123456"
    assert update_filter["current_round"] == 1
    assert update_filter["round_hotseat_players.1"] == {"$exists": False}
    assert update_values["$set"]["round_hotseat_players.1"] == players[1]
    assert update_values["$set"]["last_hotseat_player_id"] == "p2"


def test_select_random_hotseat_player_returns_existing_round_assignment():
    assigned = {"player_id": "p2", "nickname": "Nishika"}
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 2,
        "players": [assigned],
        "last_hotseat_player_id": "p2",
        "round_hotseat_players": {"2": assigned},
    }

    assert select_random_hotseat_player(collection, "123456") == assigned
    collection.update_one.assert_not_called()


def test_select_random_hotseat_player_never_repeats_previous_if_other_players_exist():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 2,
        "players": players,
        "last_hotseat_player_id": "p1",
        "round_hotseat_players": {},
    }
    collection.update_one.return_value.modified_count = 1

    with patch("rooms.random.choice", return_value=players[1]) as choose:
        selected = select_random_hotseat_player(collection, "123456")

    choose.assert_called_once_with([players[1]])
    assert selected == players[1]


def test_select_random_hotseat_player_raises_when_room_has_no_players():
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 1,
        "players": [],
        "round_hotseat_players": {},
    }

    with pytest.raises(NoEligiblePlayers):
        select_random_hotseat_player(collection, "123456")


def test_join_room_adds_new_player():
    collection = MagicMock()
    collection.find_one.return_value = {"room_code": "123456", "players": []}
    collection.update_one.return_value.modified_count = 1

    with patch("rooms.generate_player_id", return_value="p2"):
        player = join_room(collection, "123456", "Nishika")

    assert player == {"player_id": "p2", "nickname": "Nishika", "score": 0}
    collection.update_one.assert_called_once_with(
        {"room_code": "123456", "players.player_id": {"$ne": "p2"}},
        {"$push": {"players": player}},
    )


def test_join_room_rejects_missing_room():
    collection = MagicMock()
    collection.find_one.return_value = None
    with pytest.raises(RoomNotFound):
        join_room(collection, "999999", "Nishika")


def test_leave_room_removes_player_and_rotation_entry():
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "players": [{"player_id": "p1"}, {"player_id": "p2"}],
        "last_hotseat_player_id": "p2",
    }
    leave_room(collection, "123456", "p2")
    collection.update_one.assert_any_call(
        {"room_code": "123456", "players.player_id": "p2"},
        {"$pull": {"players": {"player_id": "p2"}, "hotseat_rotation": "p2"}},
    )
    collection.update_one.assert_any_call(
        {"room_code": "123456", "last_hotseat_player_id": "p2"},
        {"$unset": {"last_hotseat_player_id": ""}},
    )


def test_leave_room_rejects_unknown_player():
    collection = MagicMock()
    collection.find_one.return_value = {"room_code": "123456", "players": []}
    with pytest.raises(PlayerNotFound):
        leave_room(collection, "123456", "missing")


def test_rotation_selects_only_players_who_have_not_played():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
        {"player_id": "p3", "nickname": "Raphael"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 3,
        "players": players,
        "hotseat_rotation": ["p1", "p3"],
        "round_hotseat_players": {},
    }
    collection.update_one.return_value.modified_count = 1
    with patch("rooms.random.choice", return_value=players[1]) as choose:
        selected = select_random_hotseat_player(collection, "123456")
    choose.assert_called_once_with([players[1]])
    assert selected == players[1]
    update = collection.update_one.call_args.args[1]
    assert update["$set"]["hotseat_rotation"] == ["p1", "p3", "p2"]


def test_rotation_resets_after_all_current_players_have_played():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 4,
        "players": players,
        "last_hotseat_player_id": "p2",
        "hotseat_rotation": ["p1", "p2"],
        "round_hotseat_players": {},
    }
    collection.update_one.return_value.modified_count = 1
    with patch("rooms.random.choice", return_value=players[0]) as choose:
        selected = select_random_hotseat_player(collection, "123456")
    choose.assert_called_once_with([players[0]])
    assert selected == players[0]
    update = collection.update_one.call_args.args[1]
    assert update["$set"]["hotseat_rotation"] == ["p1"]


def test_rotation_reset_does_not_repeat_last_player():
    players = [
        {"player_id": "host", "nickname": "Host"},
        {"player_id": "guest", "nickname": "Guest"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 5,
        "players": players,
        "last_hotseat_player_id": "guest",
        "hotseat_rotation": ["host", "guest"],
        "round_hotseat_players": {},
    }
    collection.update_one.return_value.modified_count = 1

    with patch("rooms.random.choice", return_value=players[0]) as choose:
        selected = select_random_hotseat_player(collection, "123456")

    choose.assert_called_once_with([players[0]])
    assert selected == players[0]
    update = collection.update_one.call_args.args[1]
    assert update["$set"]["last_hotseat_player_id"] == "host"
    assert update["$set"]["hotseat_rotation"] == ["host"]


def test_rotation_reset_allows_repeat_when_only_one_player_exists():
    player = {"player_id": "host", "nickname": "Host"}
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "current_round": 5,
        "players": [player],
        "last_hotseat_player_id": "host",
        "hotseat_rotation": ["host"],
        "round_hotseat_players": {},
    }
    collection.update_one.return_value.modified_count = 1

    with patch("rooms.random.choice", return_value=player) as choose:
        selected = select_random_hotseat_player(collection, "123456")

    choose.assert_called_once_with([player])
    assert selected == player


def test_get_eligible_players_after_completed_rotation_excludes_last_player():
    players = [
        {"player_id": "host", "nickname": "Host"},
        {"player_id": "guest", "nickname": "Guest"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "players": players,
        "last_hotseat_player_id": "guest",
        "hotseat_rotation": ["host", "guest"],
    }

    assert get_eligible_players(collection, "123456") == [players[0]]


def test_new_player_is_eligible_during_current_rotation():
    players = [
        {"player_id": "p1", "nickname": "Host"},
        {"player_id": "p2", "nickname": "Nishika"},
        {"player_id": "p3", "nickname": "New player"},
    ]
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "players": players,
        "hotseat_rotation": ["p1", "p2"],
    }
    assert get_eligible_players(collection, "123456") == [players[2]]


def test_get_room_state():
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "waiting",
        "current_round": 0,
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
            }
        ],
    }

    state = get_room_state(collection, "123456")

    assert state["room_code"] == "123456"
    assert state["host_id"] == "p1"
    assert state["status"] == "waiting"
    assert state["current_round"] == 0
    assert state["players"][0]["nickname"] == "kiwiicyutii"


def test_get_room_state_missing_room():
    collection = MagicMock()
    collection.find_one.return_value = None

    with pytest.raises(RoomNotFound):
        get_room_state(collection, "999999")


def test_get_room_state_includes_current_round():
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "answering",
        "current_round": 1,
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
            }
        ],
        "round_hotseat_players": {
            "1": {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
            }
        },
        "round_questions": {
            "1": {
                "question_id": "q1",
                "question_text": "Favorite color?",
                "category": "Favorites",
            }
        },
    }

    state = get_room_state(collection, "123456")

    assert state["current_round"] == 1
    assert state["round"]["hotseat_id"] == "p1"
    assert state["round"]["question_id"] == "q1"
    assert state["round"]["question_text"] == ("Favorite color?")


def test_get_room_state_hides_private_information():
    collection = MagicMock()
    collection.find_one.return_value = {
        "room_code": "123456",
        "host_id": "p1",
        "status": "answering",
        "current_round": 1,
        "players": [
            {
                "player_id": "p1",
                "nickname": "kiwiicyutii",
                "score": 0,
                "private_token": "secret",
            }
        ],
        "round_questions": {
            "1": {
                "question_id": "q1",
                "question_text": "Favorite color?",
                "correct_answer": "Blue",
            }
        },
        "secret_answer": "Blue",
    }

    state = get_room_state(collection, "123456")

    assert "private_token" not in state["players"][0]
    assert "secret_answer" not in state
    assert "correct_answer" not in state["round"]


def test_host_token_generation():
    first_token = generate_host_token()
    second_token = generate_host_token()

    assert len(first_token) == 64
    assert first_token != second_token


def test_valid_host_token():
    token = generate_host_token()

    room = {
        "host_token_hash": hash_host_token(token),
    }

    assert is_host_token_valid(room, token)


def test_invalid_host_token():
    token = generate_host_token()

    room = {
        "host_token_hash": hash_host_token(token),
    }

    assert not is_host_token_valid(room, generate_host_token())


@pytest.mark.parametrize("token", [None, "", 123, "invalid"])
def test_malformed_host_token(token):
    room = {
        "host_token_hash": hash_host_token(generate_host_token()),
    }

    assert not is_host_token_valid(room, token)


def test_room_without_host_credentials():
    assert not is_host_token_valid({}, generate_host_token())
