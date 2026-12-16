"""Server-controlled round deadlines and scoring."""

import math
import time

ROUND_DURATION = 30


def new_deadline():
    """Return the deadline for a new answering phase."""
    return time.time() + ROUND_DURATION


def timer_details(room):
    """Return public countdown information."""
    deadline = room.get("round_deadline")

    if room["status"] != "answering" or deadline is None:
        return {}

    return {
        "seconds_left": max(0, math.ceil(deadline - time.time())),
        "duration": ROUND_DURATION,
    }


def score_players(players, submission, hotseat_id):
    """Award points for submitted correct guesses."""
    answer = submission.get("answer")
    guesses = submission.get("guesses", {})

    return [
        {
            **player,
            "score": player.get("score", 0)
            + (
                100
                if answer is not None
                and player["player_id"] != hotseat_id
                and guesses.get(player["player_id"]) == answer
                else 0
            ),
        }
        for player in players
    ]


def expire_round(collection, room):
    """Finish an expired round and persist its scores exactly once."""
    for _ in range(10):
        if room is None or room.get("status") != "answering":
            return room

        deadline = room.get("round_deadline")

        if deadline is None or deadline > time.time():
            return room

        round_number = room["current_round"]
        key = str(round_number)

        hotseat = room.get("round_hotseat_players", {}).get(key, {})
        previous = room.get("round_submissions", {}).get(key)
        submission = previous or {}

        field = f"round_submissions.{key}"

        query = {
            "room_code": room["room_code"],
            "status": "answering",
            "current_round": round_number,
            "round_deadline": deadline,
            "players": room["players"],
            field: previous if previous is not None else {"$exists": False},
        }

        result = collection.update_one(
            query,
            {
                "$set": {
                    "status": "reveal",
                    "players": score_players(
                        room["players"],
                        submission,
                        hotseat.get("player_id"),
                    ),
                }
            },
        )

        room = collection.find_one(
            {"room_code": room["room_code"]},
            {"_id": 0},
        )

        if result.modified_count == 1:
            return room

    return room
