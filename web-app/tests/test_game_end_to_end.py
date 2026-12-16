"""Verify complete frontend gameplay against a running backend."""

import os

import pytest

from app import app


def test_full_multiplayer_game_through_frontend():
    test_url = os.getenv("TEST_BACKEND_URL")

    if not test_url:
        pytest.skip("A real test backend is not configured.")

    assert os.getenv("BACKEND_URL") == test_url

    previous_secret = app.config["SECRET_KEY"]
    app.config["SECRET_KEY"] = "isolated-frontend-test-session-key"

    try:
        host = app.test_client()
        guest = app.test_client()

        created = host.post(
            "/create",
            data={"nickname": "kiwiicyutii"},
        )

        assert created.status_code == 302

        with host.session_transaction() as state:
            room_code = state["room_code"]

        joined = guest.post(
            "/join",
            data={
                "nickname": "Player2",
                "room_code": room_code,
            },
        )

        assert joined.status_code == 302

        room_url = f"/room/{room_code}"

        started = host.post(f"{room_url}/start")
        assert started.status_code == 302

        for round_number in range(1, 11):
            host_screen = host.get(room_url).get_data(as_text=True)
            guest_screen = guest.get(room_url).get_data(as_text=True)

            if "Your turn in the hotseat" in host_screen:
                hotseat, guesser = host, guest
                assert "is in the hotseat" in guest_screen
            else:
                hotseat, guesser = guest, host
                assert "Your turn in the hotseat" in guest_screen

            answered = hotseat.post(
                f"{room_url}/answer",
                data={
                    "answer": "0",
                    "round_number": str(round_number),
                },
            )

            assert answered.status_code == 302

            guessed = guesser.post(
                f"{room_url}/guess",
                data={
                    "guess": "0",
                    "round_number": str(round_number),
                },
            )

            assert guessed.status_code == 302

            results = host.get(room_url).get_data(as_text=True)

            assert "Leaderboard" in results

            advanced = host.post(
                f"{room_url}/next",
                data={"round_number": str(round_number)},
            )

            assert advanced.status_code == 302

        final = host.get(room_url).get_data(as_text=True)

        assert "Game Complete!" in final
        assert "kiwiicyutii" in final
        assert "Player2" in final
        assert "500 points" in final

    finally:
        app.config["SECRET_KEY"] = previous_secret
