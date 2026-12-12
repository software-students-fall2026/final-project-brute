import os

import requests
from flask import Flask, render_template

app = Flask(__name__)


@app.get("/")
def index():
    return "Final project setup is running."


@app.get("/create")
def create_page():
    return render_template("create.html")


@app.get("/join")
def join_page():
    return render_template("join.html")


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
