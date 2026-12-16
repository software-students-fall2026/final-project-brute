"""Room creation, player management, and hotseat rotation logic."""

import random
import secrets
import uuid
import hashlib
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError

from round_timing import expire_round, new_deadline, timer_details


class RoomNotFound(Exception):
    """Raised when a room code does not match an existing room."""


class NoEligiblePlayers(Exception):
    """Raised when a room has no players available for hotseat selection."""


class PlayerNotFound(Exception):
    """Raised when a player is not part of the requested room."""


def generate_room_code():
    return str(secrets.randbelow(900000) + 100000)


def generate_player_id():
    return str(uuid.uuid4())


def validate_nickname(nickname):
    if not isinstance(nickname, str):
        raise ValueError("Nickname must be a string.")
    nickname = nickname.strip()
    if not nickname:
        raise ValueError("Nickname cannot be empty.")
    if len(nickname) > 20:
        raise ValueError("Nickname cannot exceed 20 characters.")
    return nickname


def build_room(nickname, room_code):
    nickname = validate_nickname(nickname)
    host_id = generate_player_id()
    return {
        "room_code": room_code,
        "host_id": host_id,
        "status": "waiting",
        "players": [{"player_id": host_id, "nickname": nickname, "score": 0}],
        "current_round": 0,
        "round_questions": {},
        "used_question_ids": [],
        "last_hotseat_player_id": None,
        "round_hotseat_players": {},
        "hotseat_rotation": [],
        "created_at": datetime.now(timezone.utc),
    }


def generate_host_token():
    """Generate a private credential for the game host."""
    return secrets.token_hex(32)


def hash_host_token(token):
    """Return a digest of the host credential."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_host_token_valid(room, token):
    """Verify the host credential against its stored digest."""
    if not isinstance(token, str):
        return False

    if len(token) != 64 or not token.isascii():
        return False

    stored_hash = room.get("host_token_hash")

    if not stored_hash:
        return False

    return secrets.compare_digest(
        stored_hash,
        hash_host_token(token),
    )


def create_room(collection, nickname):
    """Create a multiplayer room with a private host credential."""
    nickname = validate_nickname(nickname)
    collection.create_index("room_code", unique=True)

    for _ in range(10):
        room_code = generate_room_code()
        room = build_room(nickname, room_code)

        host_token = generate_host_token()
        room["host_token_hash"] = hash_host_token(host_token)

        try:
            collection.insert_one(room)

            return {
                **room,
                "host_token": host_token,
            }

        except DuplicateKeyError:
            continue

    raise RuntimeError("Unable to generate a unique room code.")


def find_room(collection, room_code):
    """Find an existing room by its game PIN."""
    return collection.find_one({"room_code": room_code}, {"_id": 0})


def join_room(collection, room_code, nickname):
    """Add a uniquely identified player to an existing room."""
    nickname = validate_nickname(nickname)
    room = find_room(collection, room_code)
    if room is None:
        raise RoomNotFound("Room does not exist.")
    player = {"player_id": generate_player_id(), "nickname": nickname, "score": 0}
    player_token = generate_host_token()
    player["player_token_hash"] = hash_host_token(player_token)

    result = collection.update_one(
        {"room_code": room_code, "players.player_id": {"$ne": player["player_id"]}},
        {"$push": {"players": player}},
    )
    if result.modified_count != 1:
        raise RuntimeError("Unable to join the room. Please try again.")
    return {
        "player_id": player["player_id"],
        "nickname": player["nickname"],
        "score": player["score"],
        "player_token": player_token,
    }


def leave_room(collection, room_code, player_id):
    """Remove a player from a room and from the active rotation."""
    room = find_room(collection, room_code)
    if room is None:
        raise RoomNotFound("Room does not exist.")
    if not any(p.get("player_id") == player_id for p in room.get("players", [])):
        raise PlayerNotFound("Player does not exist in this room.")
    collection.update_one(
        {"room_code": room_code, "players.player_id": player_id},
        {
            "$pull": {
                "players": {"player_id": player_id},
                "hotseat_rotation": player_id,
            }
        },
    )
    if room.get("last_hotseat_player_id") == player_id:
        collection.update_one(
            {"room_code": room_code, "last_hotseat_player_id": player_id},
            {"$unset": {"last_hotseat_player_id": ""}},
        )
    return True


def get_eligible_players(collection, room_code):
    """Return players who have not yet had a turn in the current rotation."""
    room = find_room(collection, room_code)
    if room is None:
        raise RoomNotFound("Room does not exist.")
    players = room.get("players", [])
    if not players:
        return []
    completed_ids = room.get("hotseat_rotation")
    if completed_ids is None:
        previous_id = room.get("last_hotseat_player_id")
        completed_ids = [previous_id] if previous_id else []
    completed = set(completed_ids)
    eligible = [p for p in players if p.get("player_id") not in completed]
    if eligible:
        return eligible

    # A new cycle starts after everyone has played, but the last player from
    # the previous cycle must sit out the first selection when possible.
    previous_id = room.get("last_hotseat_player_id")
    eligible = [p for p in players if p.get("player_id") != previous_id]
    return eligible or players


def select_random_hotseat_player(collection, room_code):
    """Assign one player per round, giving each current player one turn per cycle."""
    for _ in range(10):
        room = find_room(collection, room_code)
        if room is None:
            raise RoomNotFound("Room does not exist.")
        current_round = room.get("current_round", 0)
        round_key = str(current_round)
        assignments = room.get("round_hotseat_players", {})
        if assignments.get(round_key) is not None:
            return assignments[round_key]

        players = room.get("players", [])
        if not players:
            raise NoEligiblePlayers("No players are available for hotseat selection.")
        completed = room.get("hotseat_rotation")
        if completed is None:
            previous = room.get("last_hotseat_player_id")
            completed = [previous] if previous else []
        eligible = [p for p in players if p.get("player_id") not in completed]
        next_rotation = list(completed)
        if not eligible:
            # Start a fresh cycle without immediately repeating the player
            # who occupied the hotseat at the end of the previous cycle.
            previous_id = room.get("last_hotseat_player_id")
            eligible = [
                player for player in players if player.get("player_id") != previous_id
            ]
            if not eligible:
                eligible = players
            next_rotation = []

        selected = random.choice(eligible)
        selected_id = selected.get("player_id")
        if not selected_id:
            raise ValueError("Every player must have a player_id.")
        query = {
            "room_code": room_code,
            "current_round": current_round,
            f"round_hotseat_players.{round_key}": {"$exists": False},
            "players.player_id": selected_id,
        }
        if "hotseat_rotation" in room:
            query["hotseat_rotation"] = completed
        else:
            query["hotseat_rotation"] = {"$exists": False}
        update = {
            "$set": {
                f"round_hotseat_players.{round_key}": selected,
                "last_hotseat_player_id": selected_id,
                "hotseat_rotation": next_rotation + [selected_id],
            }
        }
        result = collection.update_one(query, update)
        if result.modified_count == 1:
            return selected

    room = find_room(collection, room_code)
    if room is None:
        raise RoomNotFound("Room does not exist.")
    assigned = room.get("round_hotseat_players", {}).get(
        str(room.get("current_round", 0))
    )
    if assigned is not None:
        return assigned
    raise RuntimeError("Unable to select a hotseat player. Please try again.")


def get_room_state(collection, room_code):
    """Return public multiplayer room and round information."""
    room = expire_round(collection, find_room(collection, room_code))

    if room is None:
        raise RoomNotFound("Room does not exist.")

    current_round = room.get("current_round", 0)
    round_key = str(current_round)

    hotseat = room.get("round_hotseat_players", {}).get(round_key) or {}

    question = room.get("round_questions", {}).get(round_key) or {}
    submission = room.get("round_submissions", {}).get(round_key) or {}

    return {
        "room_code": room["room_code"],
        "host_id": room["host_id"],
        "status": room["status"],
        "players": [
            {
                "player_id": player["player_id"],
                "nickname": player["nickname"],
                "score": player.get("score", 0),
            }
            for player in room.get("players", [])
        ],
        "current_round": current_round,
        "round": {
            **(
                {
                    "answered": "answer" in submission,
                    "guessed_ids": list(submission.get("guesses", {})),
                }
                if question.get("options")
                else {}
            ),
            **(
                {
                    "correct_answer": submission.get("answer"),
                    "guesses": submission.get("guesses", {}),
                }
                if room["status"] == "reveal"
                else {}
            ),
            **timer_details(room),
            "hotseat_id": hotseat.get("player_id"),
            "question_id": question.get("question_id"),
            "question_text": question.get("question_text"),
            "category": question.get("category"),
            **(
                {
                    "question": {
                        "question_id": question.get("question_id"),
                        "question_text": question.get("question_text"),
                        "category": question.get("category"),
                        "options": question["options"],
                    }
                }
                if question.get("options")
                else {}
            ),
        },
    }


def begin_game(rooms_collection, questions_collection, room_code):
    """Initialize the first round using persisted MongoDB data."""
    room = find_room(rooms_collection, room_code)

    if room is None:
        raise RoomNotFound("Room does not exist.")

    if room["status"] == "answering":
        return get_room_state(rooms_collection, room_code)

    if room["status"] != "waiting" or room["current_round"] != 0:
        raise ValueError("This game cannot be started again.")

    if len(room["players"]) < 2:
        raise ValueError("At least two players are required.")

    results = list(
        questions_collection.aggregate(
            [
                {
                    "$match": {
                        "is_active": {"$ne": False},
                        "options.1": {"$exists": True},
                        "question_id": {"$nin": room.get("used_question_ids", [])},
                    }
                },
                {"$sample": {"size": 1}},
            ]
        )
    )

    if not results:
        raise ValueError("No playable questions are available.")

    question = {
        key: results[0][key]
        for key in ("question_id", "question_text", "category", "options")
    }

    hotseat = random.choice(room["players"])

    result = rooms_collection.update_one(
        {
            "room_code": room_code,
            "status": "waiting",
            "current_round": 0,
            "players": room["players"],
        },
        {
            "$set": {
                "status": "answering",
                "round_deadline": new_deadline(),
                "current_round": 1,
                "round_questions.1": question,
                "round_hotseat_players.1": hotseat,
                "last_hotseat_player_id": hotseat["player_id"],
                "hotseat_rotation": [hotseat["player_id"]],
            },
            "$addToSet": {
                "used_question_ids": question["question_id"],
            },
        },
    )

    state = get_room_state(rooms_collection, room_code)

    if result.modified_count != 1 and state["status"] != "answering":
        raise ValueError("The room changed. Please try again.")

    return state


TOTAL_ROUNDS = 10


def advance_game(rooms_collection, questions_collection, room_code, expected_round):
    """Advance a completed round or finish the multiplayer game."""
    room = find_room(rooms_collection, room_code)

    if room is None:
        raise RoomNotFound("Room does not exist.")

    if room["status"] == "completed":
        return get_room_state(rooms_collection, room_code)

    if room["current_round"] > expected_round:
        return get_room_state(rooms_collection, room_code)

    if room["status"] != "reveal" or room["current_round"] != expected_round:
        raise ValueError("The current round must finish before advancing.")

    query = {
        "room_code": room_code,
        "status": "reveal",
        "current_round": expected_round,
        "players": room["players"],
    }

    if expected_round >= TOTAL_ROUNDS or len(room["players"]) < 2:
        changes = {"status": "completed"}
        update = {"$set": changes}

    else:
        results = list(
            questions_collection.aggregate(
                [
                    {
                        "$match": {
                            "is_active": {"$ne": False},
                            "options.1": {"$exists": True},
                            "question_id": {"$nin": room.get("used_question_ids", [])},
                        }
                    },
                    {"$sample": {"size": 1}},
                ]
            )
        )

        if not results:
            raise ValueError("No unused playable questions are available.")

        question = {
            key: results[0][key]
            for key in ("question_id", "question_text", "category", "options")
        }

        eligible = get_eligible_players(rooms_collection, room_code)

        if not eligible:
            raise ValueError("No eligible hotseat players are available.")

        selected = random.choice(eligible)

        hotseat = {
            "player_id": selected["player_id"],
            "nickname": selected["nickname"],
            "score": selected.get("score", 0),
        }

        rotation = room.get("hotseat_rotation", [])

        if all(player["player_id"] in rotation for player in room["players"]):
            rotation = []

        next_round = expected_round + 1

        changes = {
            "status": "answering",
            "current_round": next_round,
            "round_deadline": new_deadline(),
            f"round_questions.{next_round}": question,
            f"round_hotseat_players.{next_round}": hotseat,
            "last_hotseat_player_id": hotseat["player_id"],
            "hotseat_rotation": rotation + [hotseat["player_id"]],
        }

        update = {
            "$set": changes,
            "$addToSet": {
                "used_question_ids": question["question_id"],
            },
        }

    result = rooms_collection.update_one(query, update)

    state = get_room_state(rooms_collection, room_code)

    if (
        result.modified_count != 1
        and state["status"] != "completed"
        and state["current_round"] == expected_round
    ):
        raise ValueError("The game changed. Please try again.")

    return state
