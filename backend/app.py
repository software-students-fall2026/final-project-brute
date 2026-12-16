import os

from flask import Flask, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from gameplay import (
    SubmissionConflict,
    SubmissionForbidden,
    submit_response,
)
from questions import (
    NoQuestionsAvailable,
    RoomNotFound,
    seed_game_questions,
    seed_questions,
    select_random_question,
)
from rooms import (
    NoEligiblePlayers,
    PlayerNotFound,
    RoomNotFound as HotseatRoomNotFound,
    advance_game,
    begin_game,
    create_room,
    get_room_state,
    join_room,
    leave_room,
    select_random_hotseat_player,
    is_host_token_valid,
)

app = Flask(__name__)
app.config["MONGO_DATABASE"] = os.getenv("MONGO_DATABASE", "hotseat")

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
    try:
        room = create_room(
            mongo[app.config["MONGO_DATABASE"]]["rooms"], data.get("nickname")
        )
    except ValueError as error:
        return {"error": str(error)}, 400
    except (PyMongoError, RuntimeError):
        return {"error": "Unable to create room."}, 503
    return {
        "room_code": room["room_code"],
        "player_id": room["host_id"],
        "nickname": room["players"][0]["nickname"],
        "status": room["status"],
        "host_token": room["host_token"],
    }, 201


@app.post("/rooms/<room_code>/players")
def join_room_endpoint(room_code):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "A JSON object is required."}, 400
    try:
        player = join_room(
            mongo[app.config["MONGO_DATABASE"]]["rooms"],
            room_code,
            data.get("nickname"),
        )
        return {"player": player}, 201
    except HotseatRoomNotFound as error:
        return {"error": str(error)}, 404
    except ValueError as error:
        return {"error": str(error)}, 400
    except (PyMongoError, RuntimeError):
        return {"error": "Unable to join the room."}, 503


@app.delete("/rooms/<room_code>/players/<player_id>")
def leave_room_endpoint(room_code, player_id):
    try:
        leave_room(mongo[app.config["MONGO_DATABASE"]]["rooms"], room_code, player_id)
        return {"status": "left"}, 200
    except HotseatRoomNotFound as error:
        return {"error": str(error)}, 404
    except PlayerNotFound as error:
        return {"error": str(error)}, 404
    except PyMongoError:
        return {"error": "Unable to leave the room."}, 503


def check_host_access(collection, room_code, minimum_players=0):
    """Verify that the request is authorized by the room host."""
    room = collection.find_one({"room_code": room_code})

    if room is None:
        return {"error": "Room does not exist."}, 404

    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")

    if scheme.lower() != "bearer" or not is_host_token_valid(room, token):
        return {"error": "Only the host can perform this action."}, 403

    players = room.get("players", [])

    if not any(player["player_id"] == room["host_id"] for player in players):
        return {"error": "The host is no longer in this room."}, 403

    if len(players) < minimum_players:
        return {"error": "At least two players are required."}, 409

    return None


@app.post("/rooms/<room_code>/rounds/start")
# pylint: disable=too-many-return-statements
def start_round(room_code):
    try:
        questions_collection = mongo[app.config["MONGO_DATABASE"]]["questions"]
        rooms_collection = mongo[app.config["MONGO_DATABASE"]]["rooms"]

        access_error = check_host_access(rooms_collection, room_code, minimum_players=2)

        if access_error is not None:
            return access_error

        seed_questions(questions_collection)

        room = rooms_collection.find_one({"room_code": room_code})

        if room is None:
            return {"error": "Room does not exist."}, 404
        if room.get("status") in ("answering", "reveal", "completed"):
            return {"error": "Use the game progression endpoint."}, 409

        current_round = room.get("current_round", 0)
        round_key = str(current_round)
        if current_round == 0:
            rooms_collection.update_one(
                {"room_code": room_code, "current_round": 0},
                {"$set": {"current_round": 1}},
            )
        elif round_key in room.get("round_questions", {}):
            rooms_collection.update_one(
                {
                    "room_code": room_code,
                    "current_round": current_round,
                    f"round_questions.{round_key}": {"$exists": True},
                },
                {"$inc": {"current_round": 1}},
            )

        room = rooms_collection.find_one({"room_code": room_code})
        if room is None:
            return {"error": "Room does not exist."}, 404
        question = select_random_question(
            rooms_collection, questions_collection, room_code
        )
        hotseat_player = select_random_hotseat_player(rooms_collection, room_code)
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

    try:
        questions_collection = mongo[app.config["MONGO_DATABASE"]]["questions"]
        rooms_collection = mongo[app.config["MONGO_DATABASE"]]["rooms"]

        access_error = check_host_access(rooms_collection, room_code)

        if access_error is not None:
            return access_error

        seed_questions(questions_collection)

        question = select_random_question(
            rooms_collection,
            questions_collection,
            room_code,
            data.get("category"),
        )

        return question, 200

    except RoomNotFound as error:
        return {"error": str(error)}, 404
    except (NoQuestionsAvailable, ValueError) as error:
        status_code = 409 if isinstance(error, NoQuestionsAvailable) else 400
        return {"error": str(error)}, status_code
    except PyMongoError:
        return {"error": "Unable to retrieve question."}, 503


@app.get("/rooms/<room_code>")
def room_state_endpoint(room_code):
    """Retrieve the public state of a multiplayer room."""
    try:
        return (
            get_room_state(
                mongo[app.config["MONGO_DATABASE"]]["rooms"],
                room_code,
            ),
            200,
        )
    except HotseatRoomNotFound as error:
        return {"error": str(error)}, 404
    except PyMongoError:
        return {"error": "Unable to retrieve room."}, 503


@app.post("/rooms/<room_code>/start")
def start_game_endpoint(room_code):
    """Allow the authenticated host to start the game."""
    try:
        database = mongo[app.config["MONGO_DATABASE"]]
        access_error = check_host_access(
            database["rooms"], room_code, minimum_players=2
        )

        if access_error is not None:
            return access_error

        seed_game_questions(database["questions"])

        return begin_game(database["rooms"], database["questions"], room_code), 200

    except HotseatRoomNotFound as error:
        return {"error": str(error)}, 404
    except ValueError as error:
        return {"error": str(error)}, 409
    except PyMongoError:
        return {"error": "Unable to start the game."}, 503


@app.post("/rooms/<room_code>/rounds/<int:round_number>/<action>")
def submit_response_endpoint(room_code, round_number, action):
    """Accept an authenticated answer or guess."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {"error": "A JSON object is required."}, 400

    token = request.headers.get("Authorization", "").removeprefix("Bearer ")

    try:
        return (
            submit_response(
                mongo[app.config["MONGO_DATABASE"]]["rooms"],
                room_code,
                round_number,
                data.get("player_id"),
                token,
                data.get("choice"),
                action,
            ),
            200,
        )

    except (
        HotseatRoomNotFound,
        SubmissionForbidden,
        SubmissionConflict,
        ValueError,
    ) as error:
        codes = {
            HotseatRoomNotFound: 404,
            SubmissionForbidden: 403,
            SubmissionConflict: 409,
            ValueError: 400,
        }
        return {"error": str(error)}, codes[type(error)]

    except PyMongoError:
        return {"error": "Unable to save the response."}, 503


@app.post("/rooms/<room_code>/rounds/advance")
def advance_game_endpoint(room_code):
    """Allow the authenticated host to advance a finished round."""
    data = request.get_json(silent=True)

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("round_number"), int)
        or isinstance(data.get("round_number"), bool)
        or data["round_number"] < 1
    ):
        return {"error": "A valid round number is required."}, 400

    try:
        database = mongo[app.config["MONGO_DATABASE"]]

        access_error = check_host_access(database["rooms"], room_code)

        if access_error is not None:
            return access_error

        return (
            advance_game(
                database["rooms"],
                database["questions"],
                room_code,
                data["round_number"],
            ),
            200,
        )

    except HotseatRoomNotFound as error:
        return {"error": str(error)}, 404
    except ValueError as error:
        return {"error": str(error)}, 409
    except PyMongoError:
        return {"error": "Unable to advance the game."}, 503
