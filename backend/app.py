import os

from flask import Flask, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from rooms import create_room

from questions import (
    seed_questions,
    select_random_question,
    RoomNotFound,
    NoQuestionsAvailable,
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


@app.post("/rooms/<room_code>/questions/next")
def get_next_question(room_code):
    data = request.get_json(silent=True) or {}

    if not isinstance(data, dict):
        return {"error": "A JSON object is required."}, 400

    category = data.get("category")

    try:
        rooms_collection = mongo["hotseat"]["rooms"]
        questions_collection = mongo["hotseat"]["questions"]

        # Ensure default questions exist.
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
