import random
import secrets
import uuid
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError


class RoomNotFound(Exception):
    """Raised when a room code does not match an existing room."""


class NoEligiblePlayers(Exception):
    """Raised when a room has no players available for hotseat selection."""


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
        "players": [
            {
                "player_id": host_id,
                "nickname": nickname,
                "score": 0,
            }
        ],
        "current_round": 0,
        "round_questions": {},
        "used_question_ids": [],
        "last_hotseat_player_id": None,
        "round_hotseat_players": {},
        "created_at": datetime.now(timezone.utc),
    }


def create_room(collection, nickname):
    nickname = validate_nickname(nickname)

    collection.create_index("room_code", unique=True)

    for _ in range(10):
        room_code = generate_room_code()
        room = build_room(nickname, room_code)

        try:
            collection.insert_one(room)
            return room
        except DuplicateKeyError:
            continue

    raise RuntimeError("Unable to generate a unique room code.")


def find_room(collection, room_code):
    """Find an existing room by its game PIN."""
    return collection.find_one(
        {"room_code": room_code},
        {"_id": 0},
    )



def get_eligible_players(collection, room_code):
    """Return players eligible for the next hotseat selection.

    The previous hotseat player is excluded when another player is present.
    If only one player is in the room, that player remains eligible.
    """
    room = find_room(collection, room_code)
    if room is None:
        raise RoomNotFound("Room does not exist.")

    players = room.get("players", [])
    if not players:
        return []

    previous_player_id = room.get("last_hotseat_player_id")
    eligible = [
        player for player in players
        if player.get("player_id") != previous_player_id
    ]

    return eligible or players


def select_random_hotseat_player(collection, room_code):
    """Choose and persist one hotseat player for the room's current round.

    A player is assigned at most once per round. Conditional MongoDB updates
    prevent concurrent requests from assigning different players to the same
    round or from both updating the previous-player pointer.
    """
    for _ in range(10):
        room = find_room(collection, room_code)
        if room is None:
            raise RoomNotFound("Room does not exist.")

        current_round = room.get("current_round", 0)
        round_key = str(current_round)
        assigned = room.get("round_hotseat_players", {}).get(round_key)
        if assigned is not None:
            return assigned

        players = room.get("players", [])
        if not players:
            raise NoEligiblePlayers("No players are available for hotseat selection.")

        previous_player_id = room.get("last_hotseat_player_id")
        eligible = [
            player for player in players
            if player.get("player_id") != previous_player_id
        ]
        if not eligible:
            eligible = players

        selected = random.choice(eligible)
        selected_id = selected.get("player_id")
        if not selected_id:
            raise ValueError("Every player must have a player_id.")

        query = {
            "room_code": room_code,
            "current_round": current_round,
            f"round_hotseat_players.{round_key}": {"$exists": False},
        }
        if previous_player_id is None:
            query["$or"] = [
                {"last_hotseat_player_id": None},
                {"last_hotseat_player_id": {"$exists": False}},
            ]
        else:
            query["last_hotseat_player_id"] = previous_player_id

        result = collection.update_one(
            query,
            {
                "$set": {
                    f"round_hotseat_players.{round_key}": selected,
                    "last_hotseat_player_id": selected_id,
                }
            },
        )

        if result.modified_count == 1:
            return selected

        # Another request may have won the assignment. Re-read and return it.

    room = find_room(collection, room_code)
    if room is None:
        raise RoomNotFound("Room does not exist.")

    assigned = room.get("round_hotseat_players", {}).get(
        str(room.get("current_round", 0))
    )
    if assigned is not None:
        return assigned

    raise RuntimeError("Unable to select a hotseat player. Please try again.")
