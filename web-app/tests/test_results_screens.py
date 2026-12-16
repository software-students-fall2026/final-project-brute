from app import app, rank_players, render_screen


def build_room(status, scores, **round_fields):
    players = []
    for number, score in enumerate(scores, start=1):
        players.append(
            {"player_id": f"p{number}", "nickname": f"Player {number}", "score": score}
        )
    game_round = {
        "hotseat_id": "p2",
        "question": {
            "question_text": "Favorite season?",
            "options": ["Spring", "Summer", "Fall", "Winter"],
        },
    }
    game_round.update(round_fields)
    return {
        "room_code": "123456",
        "host_id": "p1",
        "status": status,
        "current_round": 3,
        "players": players,
        "round": game_round,
    }


def render(room, player_id):
    with app.test_request_context():
        return render_screen(room, player_id)


def test_rank_players_shares_rank_on_ties():
    players = [
        {"player_id": "a", "nickname": "A", "score": 200},
        {"player_id": "b", "nickname": "B", "score": 300},
        {"player_id": "c", "nickname": "C", "score": 200},
        {"player_id": "d", "nickname": "D"},
    ]

    ranks = []
    for entry in rank_players(players):
        ranks.append((entry["nickname"], entry["rank"], entry["score"]))

    assert ranks == [("B", 1, 300), ("A", 2, 200), ("C", 2, 200), ("D", 4, 0)]


def test_reveal_highlights_pick_and_lists_guesses():
    room = build_room(
        "reveal", [100, 0, 0], correct_answer=1, guesses={"p1": 1, "p3": 3}
    )

    html = render(room, "p1")

    assert "Player 2 picked" in html
    assert "option-1 option-correct" in html
    assert "option-0 option-faded" in html
    assert "Player 1 picked B, Summer" in html
    assert "Player 3 picked D, Winter" in html
    assert "You got it, +100" in html
    assert "Next Round" in html


def test_reveal_tells_each_player_how_they_did():
    room = build_room("reveal", [0, 0, 0, 0], correct_answer=0, guesses={"p3": 2})

    assert "You missed this one." in render(room, "p3")
    assert "You didn't guess in time." in render(room, "p4")
    assert "You missed" not in render(room, "p2")
    assert "Waiting for the host to continue." in render(room, "p3")


def test_reveal_handles_expired_round():
    room = build_room("reveal", [0, 0], correct_answer=None, guesses={})

    html = render(room, "p1")

    assert "Time expired before the hotseat player answered." in html
    assert "option-correct" not in html
    assert "Guesses" not in html


def test_reveal_ignores_out_of_range_guess():
    room = build_room("reveal", [0, 0], correct_answer=1, guesses={"p1": 9})

    html = render(room, "p1")

    assert "picked" in html
    assert "Player 1 picked" not in html


def test_last_round_offers_finish():
    room = build_room("reveal", [0, 0], correct_answer=1, guesses={})
    room["current_round"] = 10

    assert "Finish Game" in render(room, "p1")


def test_final_screen_names_every_tied_winner():
    room = build_room("completed", [500, 200, 500])

    html = render(room, "p2")

    assert "Game Complete!" in html
    assert "Winners" in html
    assert "Player 1, Player 3" in html
    assert "500 points" in html
    assert "Return Home" in html
    assert "Next Round" not in html


def test_final_screen_single_winner_and_ranks():
    room = build_room("completed", [100, 400, 250])

    html = render(room, "p1")

    assert "Winner<" in html
    assert html.index("Player 2") < html.index("Player 3") < html.index("Player 1")
    assert '<span class="rank">3</span>' in html
