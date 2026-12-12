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
    context = {
        "room": room,
        "player_id": player_id,
        "is_host": room["host_id"] == player_id,
    }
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
