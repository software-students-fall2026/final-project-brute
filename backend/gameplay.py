"""Persist multiplayer answers, guesses and scores."""

import hmac
import time

from round_timing import (
    expire_round,
    new_deadline,
    score_players,
)
from rooms import (
    RoomNotFound,
    find_room,
    get_room_state,
    hash_host_token,
    is_host_token_valid,
)


class SubmissionForbidden(Exception):
    """The player is not authorized to submit this response."""


class SubmissionConflict(Exception):
    """The response cannot be accepted in the current game state."""


def valid_player_token(room, player, token):
    """Verify a player's private session credential."""
    if player["player_id"] == room["host_id"]:
        return is_host_token_valid(room, token)

    if not isinstance(token, str) or len(token) != 64 or not token.isascii():
        return False

    stored = player.get("player_token_hash", "")

    return hmac.compare_digest(stored, hash_host_token(token))


def submit_response(
    collection,
    room_code,
    round_number,
    player_id,
    token,
    choice,
    action,
):
    """Accept one response per player and atomically calculate scores."""
    if action not in ("answer", "guess"):
        raise ValueError("Invalid submission action.")

    if type(choice) is not int:
        raise ValueError("A valid answer choice is required.")

    for _ in range(10):
        room = expire_round(collection, find_room(collection, room_code))

        if room is None:
            raise RoomNotFound("Room does not exist.")

        player = next(
            (item for item in room["players"] if item["player_id"] == player_id),
            None,
        )

        if player is None or not valid_player_token(room, player, token):
            raise SubmissionForbidden("Invalid player credentials.")

        if room["status"] != "answering" or room["current_round"] != round_number:
            raise SubmissionConflict("This round is no longer accepting answers.")

        key = str(round_number)

        question = room.get("round_questions", {}).get(key, {})
        choices = question.get("options", [])

        if not 0 <= choice < len(choices):
            raise ValueError("Invalid answer choice.")

        hotseat = room.get("round_hotseat_players", {}).get(key, {})
        hotseat_id = hotseat.get("player_id")

        previous = room.get("round_submissions", {}).get(key)

        previous_state = previous or {}
        state = {
            **previous_state,
            "guesses": dict(previous_state.get("guesses", {})),
        }

        if action == "answer":
            if player_id != hotseat_id:
                raise SubmissionForbidden("Only the hotseat player can answer.")

            if "answer" in state:
                raise SubmissionConflict("Your answer is already locked in.")

            state["answer"] = choice

        else:
            if player_id == hotseat_id:
                raise SubmissionForbidden("The hotseat player cannot guess.")

            if "answer" not in state:
                raise SubmissionConflict("Wait for the hotseat player to answer.")

            if player_id in state["guesses"]:
                raise SubmissionConflict("Your guess is already locked in.")

            state["guesses"][player_id] = choice

        eligible_ids = {
            item["player_id"]
            for item in room["players"]
            if item["player_id"] != hotseat_id
        }

        completed = "answer" in state and eligible_ids.issubset(state["guesses"])

        field = f"round_submissions.{key}"

        query = {
            "room_code": room_code,
            "current_round": round_number,
            "status": "answering",
            "players": room["players"],
            field: previous if previous is not None else {"$exists": False},
        }

        if room.get("round_deadline") is not None:
            query["round_deadline"] = {
                "$eq": room["round_deadline"],
                "$gt": time.time(),
            }

        changes = {field: state}

        if action == "answer":
            changes["round_deadline"] = new_deadline()

        if completed:
            changes["status"] = "reveal"
            changes["players"] = score_players(room["players"], state, hotseat_id)

        result = collection.update_one(query, {"$set": changes})

        if result.modified_count == 1:
            return get_room_state(collection, room_code)

    raise SubmissionConflict("The game changed. Please try again.")
