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




@app.get("/join")
def join_page():
    return render_template("join.html")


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
