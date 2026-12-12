import secrets
import uuid
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError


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
