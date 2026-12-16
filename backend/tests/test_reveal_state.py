from unittest.mock import MagicMock

from rooms import get_room_state


def build_room(status, guesses):
    return {
        "room_code": "123456",
        "host_id": "p1",
        "status": status,
        "current_round": 2,
        "players": [
            {"player_id": "p1", "nickname": "Asri", "score": 100},
            {"player_id": "p2", "nickname": "Nishika", "score": 0},
            {"player_id": "p3", "nickname": "Krishiv", "score": 100},
        ],
        "round_hotseat_players": {"2": {"player_id": "p2", "nickname": "Nishika"}},
        "round_questions": {
            "2": {
                "question_id": "q7",
                "question_text": "Favorite season?",
                "category": "Favorites",
                "options": ["Spring", "Summer", "Fall", "Winter"],
            }
        },
        "round_submissions": {"2": {"answer": 1, "guesses": guesses}},
    }


def test_reveal_shares_every_guess():
    collection = MagicMock()
    collection.find_one.return_value = build_room("reveal", {"p1": 1, "p3": 3})

    state = get_room_state(collection, "123456")

    assert state["round"]["correct_answer"] == 1
    assert state["round"]["guesses"] == {"p1": 1, "p3": 3}


def test_guesses_stay_hidden_before_reveal():
    collection = MagicMock()
    room = build_room("answering", {"p1": 1})
    room["round_deadline"] = None
    collection.find_one.return_value = room

    state = get_room_state(collection, "123456")

    assert "guesses" not in state["round"]
    assert "correct_answer" not in state["round"]
    assert state["round"]["guessed_ids"] == ["p1"]
