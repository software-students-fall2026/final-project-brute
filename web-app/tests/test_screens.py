from app import app, render_screen


def make_room(status="waiting", **extra):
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


def make_round(**extra):
    game_round = {
        "hotseat_id": "p2",
        "question": {
            "question_text": "Favorite season?",
            "options": ["Spring", "Summer", "Fall", "Winter"],
        },
        "seconds_left": 20,
        "duration": 30,
    }
    game_round.update(extra)
    return game_round


def screen(room, player_id):
    with app.test_request_context():
        return render_screen(room, player_id)


def test_lobby_shows_pin_and_players():
    html = screen(make_room(), "p2")

    assert "123456" in html
    assert "Asri" in html
    assert "Nishika" in html
    assert "Players (2)" in html


def test_only_host_sees_start_button():
    assert "Start game" in screen(make_room(), "p1")
    assert "Start game" not in screen(make_room(), "p2")
    assert "Waiting for the host" in screen(make_room(), "p2")


def test_start_button_disabled_until_two_players():
    room = make_room()
    room["players"] = room["players"][:1]

    assert "disabled" in screen(room, "p1")
    assert "disabled" not in screen(make_room(), "p1")


def test_lobby_escapes_nicknames():
    room = make_room()
    room["players"][1]["nickname"] = "<script>alert(1)</script>"

    html = screen(room, "p1")

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_hotseat_player_gets_hotseat_screen():
    html = screen(make_room("answering", round=make_round()), "p2")

    assert "You're in the hotseat" in html
    assert "Favorite season?" in html
    assert 'name="answer"' in html


def test_other_players_get_guess_screen():
    html = screen(make_room("answering", round=make_round()), "p1")

    assert "Nishika is in the hotseat" in html
    assert 'name="guess"' in html
    for choice in ["Spring", "Summer", "Fall", "Winter"]:
        assert choice in html


def test_guess_screen_never_shows_hotseat_answer():
    room = make_room("answering", round=make_round(answer=2))

    html = screen(room, "p1")

    assert "option-correct" not in html
    assert "data-answer" not in html


def test_locked_screens_hide_options():
    hotseat = make_room("answering", round=make_round(answered=True))
    guesser = make_room("answering", round=make_round(guessed_ids=["p1"]))

    assert 'name="answer"' not in screen(hotseat, "p2")
    assert "Answer locked in" in screen(hotseat, "p2")
    assert 'name="guess"' not in screen(guesser, "p1")
    assert "Guess locked in" in screen(guesser, "p1")


def test_timer_counts_down_from_seconds_left():
    html = screen(make_room("answering", round=make_round()), "p1")

    assert 'data-seconds="20"' in html
    assert 'data-total="30"' in html
    assert "/static/timer.js" in html


def test_timer_hidden_without_seconds_left():
    game_round = make_round()
    del game_round["seconds_left"]

    html = screen(make_room("answering", round=game_round), "p1")

    assert "timer.js" not in html


def test_results_mark_the_hotseat_answer():
    game_round = make_round(answer=1, points={"p1": 850})

    html = screen(make_room("revealing", round=game_round), "p1")

    assert "Nishika picked" in html
    assert "option-1 option-correct" in html
    assert "option-0 option-faded" in html
    assert "+850" in html


def test_results_when_nobody_guessed():
    html = screen(make_room("revealing", round=make_round(answer=0)), "p1")

    assert "Nobody guessed it." in html


def test_final_screen_keeps_leaderboard_order():
    standings = [
        {"nickname": "Nishika", "score": 1200},
        {"nickname": "Asri", "score": 850},
    ]

    html = screen(make_room("completed", leaderboard=standings), "p1")

    assert "Final standings" in html
    assert html.index("1. Nishika") < html.index("2. Asri")


def test_leaderboard_falls_back_to_players():
    html = screen(make_room("completed"), "p1")

    assert "1. Asri" in html
    assert "2. Nishika" in html
