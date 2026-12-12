import os

import requests
from flask import Flask, render_template

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/create")
def create_page():
    return render_template("create.html")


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
        "standings": room.get("leaderboard") or room["players"],
        "scorers": [],
    }
    points = game_round.get("points", {})
    context["my_points"] = points.get(player_id, 0)
    for player in room["players"]:
        if player["player_id"] == hotseat_id:
            context["hotseat_name"] = player["nickname"]
        if points.get(player["player_id"]):
            context["scorers"].append(
                {"nickname": player["nickname"], "points": points[player["player_id"]]}
            )

    if room["status"] == "answering" and player_id == hotseat_id:
        context["locked"] = game_round.get("answered", False)
        return render_template("hotseat.html", **context)
    if room["status"] == "answering":
        context["locked"] = player_id in game_round.get("guessed_ids", [])
        return render_template("guess.html", **context)
    if room["status"] == "revealing":
        return render_template("results.html", **context)
    if room["status"] == "completed":
        return render_template("final.html", **context)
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
