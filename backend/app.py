import os

from flask import Flask, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from questions import (
    NoQuestionsAvailable,
    RoomNotFound,
    seed_questions,
    select_random_question,
)
from rooms import (
    NoEligiblePlayers,
    RoomNotFound as HotseatRoomNotFound,
    create_room,
    select_random_hotseat_player,
)

app = Flask(__name__)

mongo = MongoClient(
    os.getenv("MONGO_URI", "mongodb://localhost:27017/"),
    serverSelectionTimeoutMS=2000,
    timeoutMS=2500,
    connect=False,
)


@app.get("/health")
def health():
    try:
        mongo.admin.command("ping")
    except PyMongoError:
        return {"status": "unavailable", "dependency": "mongodb"}, 503

    return {"status": "ok"}


@app.post("/rooms")
def create_room_endpoint():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {"error": "A JSON object is required."}, 400

    nickname = data.get("nickname")

    try:
        room = create_room(mongo["hotseat"]["rooms"], nickname)
    except ValueError as error:
        return {"error": str(error)}, 400
    except (PyMongoError, RuntimeError):
        return {"error": "Unable to create room."}, 503

    return {
        "room_code": room["room_code"],
        "player_id": room["host_id"],
        "nickname": room["players"][0]["nickname"],
        "status": room["status"],
    }, 201


@app.post("/rooms/<room_code>/rounds/start")
# pylint: disable=too-many-return-statements
def start_round(room_code):
    try:
        rooms_collection = mongo["hotseat"]["rooms"]
        questions_collection = mongo["hotseat"]["questions"]

        seed_questions(questions_collection)

        room = rooms_collection.find_one({"room_code": room_code})
        if room is None:
            return {"error": "Room does not exist."}, 404

        current_round = room.get("current_round", 0)
        round_questions = room.get("round_questions", {})
        current_round_key = str(current_round)

        if current_round == 0:
            # Initialize the first round only once, even for duplicate requests.
            rooms_collection.update_one(
                {
                    "room_code": room_code,
                    "current_round": 0,
                },
                {"$set": {"current_round": 1}},
            )
        elif current_round_key in round_questions:
            # Advance only after the current round has an assigned question.
            # The conditional filter prevents concurrent requests from
            # advancing the same round more than once.
            rooms_collection.update_one(
                {
                    "room_code": room_code,
                    "current_round": current_round,
                    f"round_questions.{current_round_key}": {"$exists": True},
                },
                {"$inc": {"current_round": 1}},
            )

        # Re-read because another request may have advanced the round first.
        room = rooms_collection.find_one({"room_code": room_code})
        if room is None:
            return {"error": "Room does not exist."}, 404

        question = select_random_question(
            rooms_collection,
            questions_collection,
            room_code,
        )

        hotseat_player = select_random_hotseat_player(rooms_collection, room_code)

        # Read the latest round in case another request advanced it concurrently.
        latest_room = rooms_collection.find_one({"room_code": room_code})
        if latest_room is None:
            return {"error": "Room does not exist."}, 404

        return {
            "round": latest_room["current_round"],
            "question": question,
            "hotseat_player": hotseat_player,
        }, 200

    except HotseatRoomNotFound as error:
        return {"error": str(error)}, 404
    except NoEligiblePlayers as error:
        return {"error": str(error)}, 409
    except RoomNotFound as error:
        return {"error": str(error)}, 404
    except NoQuestionsAvailable as error:
        return {"error": str(error)}, 409
    except PyMongoError:
        return {"error": "Unable to start the round."}, 503


@app.post("/rooms/<room_code>/questions/next")
def get_next_question(room_code):
    data = request.get_json(silent=True)

    if data is None:
        data = {}

    if not isinstance(data, dict):
        return {"error": "A JSON object is required."}, 400

    category = data.get("category")

    try:
        rooms_collection = mongo["hotseat"]["rooms"]
        questions_collection = mongo["hotseat"]["questions"]

        seed_questions(questions_collection)

        question = select_random_question(
            rooms_collection,
            questions_collection,
            room_code,
            category,
        )

        return question, 200

    except RoomNotFound as error:
        return {"error": str(error)}, 404
    except NoQuestionsAvailable as error:
        return {"error": str(error)}, 409
    except ValueError as error:
        return {"error": str(error)}, 400
    except PyMongoError:
        return {"error": "Unable to retrieve question."}, 503
