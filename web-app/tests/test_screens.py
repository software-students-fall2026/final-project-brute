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
