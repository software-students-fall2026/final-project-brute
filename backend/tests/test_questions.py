from unittest.mock import MagicMock

import pytest

from questions import (
    DEFAULT_QUESTIONS,
    NoQuestionsAvailable,
    RoomNotFound,
    add_question,
    seed_questions,
    select_random_question,
)


@pytest.fixture
def collections():
    rooms_collection = MagicMock()
    questions_collection = MagicMock()

    return rooms_collection, questions_collection


def test_seed_questions(collections):
    _, questions = collections

    seed_questions(questions)

    questions.create_index.assert_called_once_with(
        "question_id",
        unique=True,
    )

    assert questions.update_one.call_count == len(DEFAULT_QUESTIONS)


def test_add_question(collections):
    _, questions = collections

    result = add_question(
        questions,
        "What is your favorite sport?",
        "Favorites",
    )

    assert result["question_text"] == "What is your favorite sport?"
    assert result["category"] == "Favorites"
    assert result["is_active"] is True
    assert "question_id" in result

    questions.insert_one.assert_called_once_with(result)


@pytest.mark.parametrize(
    "question_text, category",
    [
        ("", "Favorites"),
        ("   ", "Favorites"),
        ("What is your favorite food?", ""),
        ("What is your favorite food?", "   "),
        (None, "Favorites"),
        ("Question", None),
    ],
)
def test_add_question_rejects_invalid_input(
    collections,
    question_text,
    category,
):
    _, questions = collections

    with pytest.raises(ValueError):
        add_question(questions, question_text, category)


def test_select_random_question(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": []}

    questions.aggregate.return_value = [
        {
            "question_id": "q1",
            "question_text": "What is your favorite color?",
            "category": "Favorites",
        }
    ]

    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result == {
        "question_id": "q1",
        "question_text": "What is your favorite color?",
        "category": "Favorites",
    }

    rooms.update_one.assert_called_once()


def test_select_question_by_category(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": []}

    questions.aggregate.return_value = [
        {
            "question_id": "q3",
            "question_text": "What is your dream vacation destination?",
            "category": "Travel",
        }
    ]

    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(
        rooms,
        questions,
        "123456",
        category="Travel",
    )

    assert result["category"] == "Travel"

    pipeline = questions.aggregate.call_args[0][0]

    assert pipeline[0]["$match"]["category"] == "Travel"


def test_select_question_excludes_used_questions(collections):
    rooms, questions = collections

    rooms.find_one.side_effect = [
        {"used_question_ids": []},
        {"used_question_ids": ["q1"]},
    ]

    questions.aggregate.side_effect = [
        [
            {
                "question_id": "q1",
                "question_text": "Favorite color?",
                "category": "Favorites",
            }
        ],
        [
            {
                "question_id": "q2",
                "question_text": "Favorite food?",
                "category": "Favorites",
            }
        ],
    ]

    rooms.update_one.side_effect = [
        MagicMock(modified_count=1),
        MagicMock(modified_count=1),
    ]

    first = select_random_question(
        rooms,
        questions,
        "123456",
    )

    second = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert first["question_id"] == "q1"
    assert second["question_id"] == "q2"


def test_select_question_rejects_missing_room(collections):
    rooms, questions = collections

    rooms.find_one.return_value = None

    with pytest.raises(RoomNotFound):
        select_random_question(
            rooms,
            questions,
            "999999",
        )


def test_select_question_when_no_questions_available(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": ["q1", "q2"]}

    questions.aggregate.return_value = []

    with pytest.raises(NoQuestionsAvailable):
        select_random_question(
            rooms,
            questions,
            "123456",
        )


def test_select_question_rejects_invalid_room_code(collections):
    rooms, questions = collections

    with pytest.raises(ValueError):
        select_random_question(
            rooms,
            questions,
            "",
        )


def test_select_question_retries_when_reservation_fails(collections):
    rooms, questions = collections

    rooms.find_one.side_effect = [
        {"used_question_ids": []},
        {"used_question_ids": ["q1"]},
    ]

    questions.aggregate.side_effect = [
        [
            {
                "question_id": "q1",
                "question_text": "Favorite color?",
                "category": "Favorites",
            }
        ],
        [
            {
                "question_id": "q2",
                "question_text": "Favorite food?",
                "category": "Favorites",
            }
        ],
    ]

    rooms.update_one.side_effect = [
        MagicMock(modified_count=0),
        MagicMock(modified_count=1),
    ]

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result["question_id"] == "q2"
    assert rooms.update_one.call_count == 2
