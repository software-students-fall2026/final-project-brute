import os

import requests

from flask import (
    Flask,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from backend_client import (
    BackendError,
    create_game,
    fetch_room,
    join_game,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


@app.get("/")
def index():
    return render_template("index.html")


@app.route("/create", methods=["GET", "POST"])
def create_page():
    """Display the create form and register a game host."""
    if request.method == "GET":
        return render_template("create.html")

    nickname = request.form.get("nickname", "").strip()

    if not nickname or len(nickname) > 20:
        return (
            render_template(
                "create.html",
                error="Enter a nickname between 1 and 20 characters.",
            ),
            400,
        )

    try:
        room = create_game(nickname)
    except BackendError as error:
        return (
            render_template(
                "create.html",
                error=str(error),
            ),
            error.status_code,
        )

    session.clear()
    session["room_code"] = room["room_code"]
    session["player_id"] = room["player_id"]
    session["nickname"] = room["nickname"]

    return redirect(
        url_for(
            "room_page",
            room_code=room["room_code"],
        )
    )


@app.route("/join", methods=["GET", "POST"])
def join_page():
    """Display the join form and register a player."""
    if request.method == "GET":
        return render_template("join.html")

    room_code = request.form.get("room_code", "").strip()

    nickname = request.form.get("nickname", "").strip()

    if len(room_code) != 6 or not room_code.isascii() or not room_code.isdigit():
        return (
            render_template(
                "join.html",
                error="Enter a valid six-digit game PIN.",
            ),
            400,
        )

    if not nickname or len(nickname) > 20:
        return (
            render_template(
                "join.html",
                error="Enter a nickname between 1 and 20 characters.",
            ),
            400,
        )

    try:
        result = join_game(room_code, nickname)
    except BackendError as error:
        return (
            render_template(
                "join.html",
                error=str(error),
            ),
            error.status_code,
        )

    player = result["player"]

    session.clear()
    session["room_code"] = room_code
    session["player_id"] = player["player_id"]
    session["nickname"] = player["nickname"]

    return redirect(url_for("room_page", room_code=room_code))


def render_screen(room, player_id):
    game_round = room.get("round") or {}
    hotseat_id = game_round.get("hotseat_id")
    context = {
        "room": room,
        "game_round": game_round,
        "player_id": player_id,
        "is_host": room["host_id"] == player_id,
        "hotseat_name": "",
    }
    for player in room["players"]:
        if player["player_id"] == hotseat_id:
            context["hotseat_name"] = player["nickname"]

    if room["status"] == "answering" and player_id == hotseat_id:
        context["locked"] = game_round.get("answered", False)
        return render_template("hotseat.html", **context)
    if room["status"] == "answering":
        context["locked"] = player_id in game_round.get("guessed_ids", [])
        return render_template("guess.html", **context)
    return render_template("lobby.html", **context)


@app.get("/health")
def health():
    service_url = os.getenv("BACKEND_URL", "http://localhost:8000")

    try:
        response = requests.get(f"{service_url.rstrip('/')}/health", timeout=4)
        if response.ok:
            return {"status": "ok"}
    except requests.RequestException:
        pass

    return {"status": "unavailable", "dependency": "service"}, 503


@app.get("/room/<room_code>")
def room_page(room_code):
    """Display the room associated with the player's session."""
    player_id = session.get("player_id")

    if not player_id or session.get("room_code") != room_code:
        return redirect(url_for("join_page"))

    try:
        room = fetch_room(room_code)
    except BackendError as error:
        if error.status_code == 404:
            session.clear()

        return (
            render_template(
                "join.html",
                error=str(error),
            ),
            error.status_code,
        )

    if not any(player["player_id"] == player_id for player in room["players"]):
        session.clear()

        return (
            render_template(
                "join.html",
                error="You are no longer in this room.",
            ),
            403,
        )

    return render_screen(room, player_id)

@app.get("/room/<room_code>/state")
def lobby_state(room_code):
    """Return live lobby information for the current player."""
    player_id = session.get("player_id")
    headers = {"Cache-Control": "no-store"}

    if not player_id or session.get("room_code") != room_code:
        return {"error": "You are not in this room."}, 403, headers

    try:
        room = fetch_room(room_code)
    except BackendError as error:
        if error.status_code == 404:
            session.clear()

        return {"error": str(error)}, error.status_code, headers

    players = room["players"]

    if not any(player["player_id"] == player_id for player in players):
        session.clear()
        return {"error": "You are no longer in this room."}, 403, headers

    return {
        "room_code": room_code,
        "status": room["status"],
        "player_count": len(players),
        "is_host": room["host_id"] == player_id,
        "players": [
            {
                "nickname": player["nickname"],
                "is_host": player["player_id"] == room["host_id"],
                "is_you": player["player_id"] == player_id,
            }
            for player in players
        ],
    }, 200, headers