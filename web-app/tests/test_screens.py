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
