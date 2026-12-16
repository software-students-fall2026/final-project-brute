from app import app, render_screen


def build_room(**round_fields):
    game_round = {
        "hotseat_id": "p2",
        "question": {
            "question_text": "Dream vacation?",
            "options": ["Japan", "Italy", "Greece", "Maldives"],
        },
        "seconds_left": 12,
        "duration": 30,
        "answered": True,
        "guessed_ids": [],
    }
    game_round.update(round_fields)
    return {
        "room_code": "482913",
        "host_id": "p1",
        "status": "answering",
        "current_round": 3,
        "players": [
            {"player_id": "p1", "nickname": "Asri", "score": 0},
            {"player_id": "p2", "nickname": "Nishika", "score": 0},
        ],
        "round": game_round,
    }


def render(room, player_id):
    with app.test_request_context():
        return render_screen(room, player_id)


def test_options_support_keyboard_shortcuts():
    hotseat = render(build_room(answered=False), "p2")
    guesser = render(build_room(), "p1")
    for html in [hotseat, guesser]:

        assert 'aria-keyshortcuts="A 1"' in html
        assert 'aria-keyshortcuts="D 4"' in html
        assert "Press A to D or 1 to 4 to answer." in html
        assert "/static/keys.js" in html


def test_locked_screen_drops_shortcuts():
    html = render(build_room(guessed_ids=["p1"]), "p1")

    assert "Guess locked in." in html
    assert "keys.js" not in html


def test_progress_shows_current_round():
    html = render(build_room(), "p1")

    assert "Round 3 of 10" in html
    assert 'style="width: 30%"' in html


def test_progress_fills_on_last_round():
    room = build_room()
    room["current_round"] = 10

    assert 'style="width: 100%"' in render(room, "p2")


def test_timer_script_marks_last_seconds():
    with app.test_client() as client:
        script = client.get("/static/timer.js").get_data(as_text=True)

    assert 'toggle("timer-warning", left > 0 && left <= 5)' in script
