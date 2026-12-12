from app import app, render_screen


def build_room(status="waiting", **extra):
    room = {
        "room_code": "123456",
        "host_id": "p1",
        "status": status,
        "current_round": 1,
        "players": [
            {"player_id": "p1", "nickname": "Asri", "score": 0},
            {"player_id": "p2", "nickname": "Nishika", "score": 0},
        ],
    }
    room.update(extra)
    return room


def build_round(**extra):
    game_round = {
        "hotseat_id": "p2",
        "question": {
            "question_text": "Best pizza topping?",
            "options": ["Pepperoni", "Mushroom", "Pineapple", "Olives"],
        },
        "seconds_left": 15,
        "duration": 25,
    }
    game_round.update(extra)
    return game_round


def render(room, player_id):
    with app.test_request_context():
        return render_screen(room, player_id)


def test_lobby_lists_pin_and_players():
    html = render(build_room(), "p2")

    assert "123456" in html
    assert "Players (2)" in html
    assert "Asri" in html
    assert "Nishika" in html


def test_start_control_is_host_only():
    assert "Start game" in render(build_room(), "p1")
    assert "Start game" not in render(build_room(), "p2")
    assert "Waiting for the host" in render(build_room(), "p2")


def test_start_needs_two_players():
    room = build_room()
    room["players"] = room["players"][:1]

    html = render(room, "p1")

    assert "disabled" in html
    assert "Need at least 2 players" in html
    assert "disabled" not in render(build_room(), "p1")


def test_nicknames_are_escaped():
    room = build_room()
    room["players"][1]["nickname"] = "<img src=x onerror=alert(1)>"

    html = render(room, "p1")

    assert "<img src=x" not in html
    assert "&lt;img src=x" in html


def test_hotseat_view_for_hotseat_player():
    html = render(build_room("answering", round=build_round()), "p2")

    assert "Your turn in the hotseat" in html
    assert "Best pizza topping?" in html
    assert 'name="answer"' in html


def test_guess_view_for_everyone_else():
    html = render(build_room("answering", round=build_round()), "p1")

    assert "Nishika is in the hotseat" in html
    assert 'name="guess"' in html
    for letter, choice in zip("ABCD", ["Pepperoni", "Mushroom", "Pineapple", "Olives"]):
        assert f'<span class="letter">{letter}</span>{choice}' in html


def test_guess_view_hides_hotseat_answer():
    html = render(build_room("answering", round=build_round(answer=3)), "p1")

    assert "option-correct" not in html
    assert "data-answer" not in html


def test_options_hidden_after_locking_in():
    hotseat = build_room("answering", round=build_round(answered=True))
    guesser = build_room("answering", round=build_round(guessed_ids=["p1"]))

    assert 'name="answer"' not in render(hotseat, "p2")
    assert "Answer locked in" in render(hotseat, "p2")
    assert 'name="guess"' not in render(guesser, "p1")
    assert "Guess locked in" in render(guesser, "p1")


def test_countdown_starts_from_server_seconds():
    html = render(build_room("answering", round=build_round()), "p1")

    assert 'data-seconds="15"' in html
    assert 'data-total="25"' in html
    assert "/static/timer.js" in html


def test_countdown_skipped_without_seconds():
    game_round = build_round()
    del game_round["seconds_left"]

    html = render(build_room("answering", round=game_round), "p1")

    assert "timer.js" not in html


def test_reveal_highlights_hotseat_pick():
    game_round = build_round(answer=2, points={"p1": 900})

    html = render(build_room("revealing", round=game_round), "p1")

    assert "Nishika picked" in html
    assert "option-2 option-correct" in html
    assert "option-0 option-faded" in html
    assert "+900" in html


def test_reveal_tells_guesser_how_they_did():
    hit = build_room("revealing", round=build_round(answer=0, points={"p1": 700}))
    miss = build_room("revealing", round=build_round(answer=0))

    assert "You got it, +700" in render(hit, "p1")
    assert "You missed this one" in render(miss, "p1")
    assert "Nobody guessed it." in render(miss, "p1")
    assert "You missed" not in render(miss, "p2")


def test_game_over_keeps_engine_order():
    standings = [
        {"nickname": "Nishika", "score": 1500},
        {"nickname": "Asri", "score": 900},
    ]

    html = render(build_room("completed", leaderboard=standings), "p1")

    assert "Final standings" in html
    assert html.index("1. Nishika") < html.index("2. Asri")


def test_standings_fall_back_to_players():
    html = render(build_room("completed"), "p1")

    assert "1. Asri" in html
    assert "2. Nishika" in html
