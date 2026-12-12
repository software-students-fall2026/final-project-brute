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


def test_add_question_strips_whitespace(collections):
    _, questions = collections

    result = add_question(
        questions,
        "  What is your favorite sport?  ",
        "  Favorites  ",
    )

    assert result["question_text"] == "What is your favorite sport?"
    assert result["category"] == "Favorites"


def test_add_question_rejects_non_string_question(collections):
    _, questions = collections

    with pytest.raises(ValueError, match="Question must be a string"):
        add_question(questions, 123, "Favorites")


def test_add_question_rejects_non_string_category(collections):
    _, questions = collections

    with pytest.raises(ValueError, match="Category must be a string"):
        add_question(questions, "Favorite color?", 123)


def test_seed_questions_uses_upsert(collections):
    _, questions = collections

    seed_questions(questions)

    for question in DEFAULT_QUESTIONS:
        questions.update_one.assert_any_call(
            {"question_id": question["question_id"]},
            {"$setOnInsert": question},
            upsert=True,
        )


def test_select_question_rejects_non_string_room_code(collections):
    rooms, questions = collections

    with pytest.raises(ValueError):
        select_random_question(rooms, questions, 123456)


def test_select_question_rejects_invalid_category(collections):
    rooms, questions = collections

    with pytest.raises(ValueError):
        select_random_question(
            rooms,
            questions,
            "123456",
            category="   ",
        )


def test_select_question_rejects_non_string_category(collections):
    rooms, questions = collections

    with pytest.raises(ValueError):
        select_random_question(
            rooms,
            questions,
            "123456",
            category=123,
        )


def test_select_question_returns_room_not_found(collections):
    rooms, questions = collections
    rooms.find_one.return_value = None

    with pytest.raises(RoomNotFound):
        select_random_question(
            rooms,
            questions,
            "123456",
        )

    questions.aggregate.assert_not_called()
    rooms.update_one.assert_not_called()


def test_select_question_excludes_previously_used_ids(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": ["q1", "q2"]}

    questions.aggregate.return_value = [
        {
            "question_id": "q3",
            "question_text": "What is your dream job?",
            "category": "Personality",
        }
    ]

    rooms.update_one.return_value.modified_count = 1

    select_random_question(rooms, questions, "123456")

    pipeline = questions.aggregate.call_args[0][0]
    match_query = pipeline[0]["$match"]

    assert match_query["question_id"] == {"$nin": ["q1", "q2"]}


def test_select_question_only_selects_active_questions(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": []}
    questions.aggregate.return_value = [
        {
            "question_id": "q1",
            "question_text": "Favorite color?",
            "category": "Favorites",
        }
    ]
    rooms.update_one.return_value.modified_count = 1

    select_random_question(rooms, questions, "123456")

    pipeline = questions.aggregate.call_args[0][0]

    assert pipeline[0]["$match"]["is_active"] == {"$ne": False}


def test_select_question_without_category_does_not_filter_category(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": []}
    questions.aggregate.return_value = [
        {
            "question_id": "q1",
            "question_text": "Favorite color?",
            "category": "Favorites",
        }
    ]
    rooms.update_one.return_value.modified_count = 1

    select_random_question(rooms, questions, "123456")

    pipeline = questions.aggregate.call_args[0][0]

    assert "category" not in pipeline[0]["$match"]


def test_select_question_retries_until_limit(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": []}
    questions.aggregate.return_value = [
        {
            "question_id": "q1",
            "question_text": "Favorite color?",
            "category": "Favorites",
        }
    ]
    rooms.update_one.return_value.modified_count = 0

    with pytest.raises(NoQuestionsAvailable):
        select_random_question(rooms, questions, "123456")

    assert rooms.find_one.call_count == 10
    assert questions.aggregate.call_count == 10
    assert rooms.update_one.call_count == 10


def test_select_question_returns_only_public_question_fields(collections):
    rooms, questions = collections

    rooms.find_one.return_value = {"used_question_ids": []}
    questions.aggregate.return_value = [
        {
            "question_id": "q1",
            "question_text": "Favorite color?",
            "category": "Favorites",
            "is_active": True,
            "_id": "mongodb-id",
        }
    ]
    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(rooms, questions, "123456")

    assert set(result.keys()) == {
        "question_id",
        "question_text",
        "category",
    }
    assert "_id" not in result
    assert "is_active" not in result
