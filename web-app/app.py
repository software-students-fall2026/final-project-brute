import os

import requests

from flask import (
    Flask,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from backend_client import (
    BackendError,
    advance_game_round,
    create_game,
    fetch_room,
    join_game,
    leave_game,
    start_game,
    submit_game_response,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.jinja_env.globals["TOTAL_ROUNDS"] = 10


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
    session["host_token"] = room["host_token"]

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
        pin = request.args.get("pin", "")
        if len(pin) != 6 or not pin.isascii() or not pin.isdigit():
            pin = ""
        return render_template("join.html", pin=pin)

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
    session["player_token"] = player.get("player_token")

    return redirect(url_for("room_page", room_code=room_code))


def rank_players(players):
    """Order players by score, sharing a rank when scores tie."""
    ordered = sorted(players, key=lambda player: player.get("score", 0), reverse=True)
    standings = []
    rank = 0
    previous = None
    for position, player in enumerate(ordered, start=1):
        score = player.get("score", 0)
        if score != previous:
            rank = position
            previous = score
        standings.append(
            {
                "rank": rank,
                "player_id": player["player_id"],
                "nickname": player["nickname"],
                "score": score,
            }
        )
    return standings


def describe_guesses(room, game_round, player_id):
    """Pair each guesser with the option they picked and whether it was right."""
    options = (game_round.get("question") or {}).get("options", [])
    guesses = game_round.get("guesses", {})
    answer = game_round.get("correct_answer")
    results = []
    my_result = "none"
    for player in room["players"]:
        if player["player_id"] == game_round.get("hotseat_id"):
            continue
        choice = guesses.get(player["player_id"])
        if choice is None or not 0 <= choice < len(options):
            continue
        correct = answer is not None and choice == answer
        results.append(
            {
                "nickname": player["nickname"],
                "letter": "ABCDEFGH"[choice],
                "choice": options[choice],
                "correct": correct,
            }
        )
        if player["player_id"] == player_id:
            my_result = "correct" if correct else "wrong"
    if player_id == game_round.get("hotseat_id"):
        my_result = "hotseat"
    return results, my_result


def render_screen(room, player_id):
    game_round = room.get("round") or {}
    hotseat_id = game_round.get("hotseat_id")
    context = {
        "room": room,
        "game_round": game_round,
        "player_id": player_id,
        "is_host": room["host_id"] == player_id,
        "hotseat_name": "",
        "standings": rank_players(room["players"]),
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
    if room["status"] == "reveal":
        results, my_result = describe_guesses(room, game_round, player_id)
        context["guess_results"] = results
        context["my_result"] = my_result
        return render_template("results.html", **context)
    if room["status"] == "completed":
        winners = []
        for entry in context["standings"]:
            if entry["rank"] == 1:
                winners.append(entry)
        context["winners"] = winners
        return render_template("final.html", **context)

    return render_template("lobby.html", **context)


@app.post("/room/<room_code>/start")
def start_game_page(room_code):
    """Start the game using the host's authenticated session."""
    if not session.get("player_id") or session.get("room_code") != room_code:
        return redirect(url_for("join_page"))

    host_token = session.get("host_token")

    if not host_token:
        flash("Only the host can start the game.")
        return redirect(url_for("room_page", room_code=room_code))

    try:
        start_game(room_code, host_token)
    except BackendError as error:
        flash(str(error))

    return redirect(url_for("room_page", room_code=room_code))


@app.post("/room/<room_code>/<any(answer,guess):action>")
def submit_response_page(room_code, action):
    """Submit an authenticated player response."""
    player_id = session.get("player_id")

    if not player_id or session.get("room_code") != room_code:
        return redirect(url_for("join_page"))

    token = session.get("player_token") or session.get("host_token")
    choice = request.form.get(action, type=int)
    round_number = request.form.get("round_number", type=int)

    if not token or choice is None or not round_number:
        flash("Unable to submit your response. Please try again.")
        return redirect(url_for("room_page", room_code=room_code))

    try:
        submit_game_response(room_code, round_number, player_id, token, choice, action)
    except BackendError as error:
        flash(str(error))

    return redirect(url_for("room_page", room_code=room_code))


@app.post("/room/<room_code>/next")
def advance_game_page(room_code):
    """Advance the game from the results screen."""
    if not session.get("player_id") or session.get("room_code") != room_code:
        return redirect(url_for("join_page"))

    token = session.get("host_token")
    round_number = request.form.get("round_number", type=int)

    if not token or not round_number:
        flash("Only the host can advance the game.")
        return redirect(url_for("room_page", room_code=room_code))

    try:
        advance_game_round(room_code, round_number, token)
    except BackendError as error:
        flash(str(error))

    return redirect(url_for("room_page", room_code=room_code))


@app.post("/room/<room_code>/leave")
def leave_game_page(room_code):
    """Remove the signed-in player from the lobby."""
    player_id = session.get("player_id")

    if not player_id or session.get("room_code") != room_code:
        return redirect(url_for("join_page"))

    if session.get("host_token"):
        flash("The host can't leave the lobby.")
        return redirect(url_for("room_page", room_code=room_code))

    try:
        leave_game(room_code, player_id)
    except BackendError as error:
        flash(str(error))
        return redirect(url_for("room_page", room_code=room_code))

    session.clear()
    flash("You left the game.")
    return redirect(url_for("index"))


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

    response = make_response(render_screen(room, player_id))

    response.headers["Cache-Control"] = "no-store"

    if room["status"] == "waiting":
        response.headers["Refresh"] = "2"
    elif room["status"] in ("answering", "reveal"):
        game_round = room.get("round") or {}

        if "answered" in game_round:
            response.headers["Refresh"] = "2"

    return response


@app.errorhandler(404)
def page_not_found(_error):
    return (
        render_template(
            "error.html",
            code=404,
            title="Page not found",
            message="That page doesn't exist. Check the link or head back home.",
        ),
        404,
    )


@app.errorhandler(500)
def server_error(_error):
    return (
        render_template(
            "error.html",
            code=500,
            title="Something went wrong",
            message="The game hit an unexpected error. Try again in a moment.",
        ),
        500,
    )
