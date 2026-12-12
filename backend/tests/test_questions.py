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


def make_room(
    current_round=1,
    used_question_ids=None,
    round_questions=None,
):
    return {
        "current_round": current_round,
        "used_question_ids": used_question_ids or [],
        "round_questions": round_questions or {},
    }


def make_question(question_id="q1"):
    return {
        "question_id": question_id,
        "question_text": "What is your favorite color?",
        "category": "Favorites",
    }


# -------------------------
# Question bank tests
# -------------------------


def test_seed_questions(collections):
    _, questions = collections

    seed_questions(questions)

    questions.create_index.assert_called_once_with(
        "question_id",
        unique=True,
    )

    assert questions.update_one.call_count == len(DEFAULT_QUESTIONS)


def test_seed_questions_uses_upsert(collections):
    _, questions = collections

    seed_questions(questions)

    for question in DEFAULT_QUESTIONS:
        questions.update_one.assert_any_call(
            {"question_id": question["question_id"]},
            {"$setOnInsert": question},
            upsert=True,
        )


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
    assert result["question_id"]

    questions.insert_one.assert_called_once_with(result)


def test_add_question_strips_whitespace(collections):
    _, questions = collections

    result = add_question(
        questions,
        "  What is your favorite sport?  ",
        "  Favorites  ",
    )

    assert result["question_text"] == "What is your favorite sport?"
    assert result["category"] == "Favorites"


@pytest.mark.parametrize(
    "question_text, category",
    [
        ("", "Favorites"),
        ("   ", "Favorites"),
        ("Question", ""),
        ("Question", "   "),
        (None, "Favorites"),
        ("Question", None),
        (123, "Favorites"),
        ("Question", 123),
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


# -------------------------
# Question selection tests
# -------------------------


def test_select_random_question(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()
    questions.aggregate.return_value = [make_question()]
    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result == make_question()
    rooms.update_one.assert_called_once()


def test_question_is_saved_to_current_round(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room(current_round=3)
    questions.aggregate.return_value = [make_question("q3")]
    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result["question_id"] == "q3"

    update_query, update_values = rooms.update_one.call_args[0]

    assert update_query["round_questions.3"] == {"$exists": False}
    assert update_values["$set"]["round_questions.3"] == make_question("q3")
    assert update_values["$addToSet"]["used_question_ids"] == "q3"


def test_same_round_returns_same_question(collections):
    rooms, questions = collections

    saved_question = make_question()

    rooms.find_one.return_value = make_room(
        current_round=1,
        used_question_ids=["q1"],
        round_questions={"1": saved_question},
    )

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result == saved_question
    questions.aggregate.assert_not_called()
    rooms.update_one.assert_not_called()


def test_new_round_gets_new_question(collections):
    rooms, questions = collections

    first_question = make_question("q1")

    second_question = {
        "question_id": "q2",
        "question_text": "What is your favorite food?",
        "category": "Favorites",
    }

    rooms.find_one.return_value = make_room(
        current_round=2,
        used_question_ids=["q1"],
        round_questions={"1": first_question},
    )

    questions.aggregate.return_value = [second_question]
    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result == second_question

    update_query = rooms.update_one.call_args[0][0]

    assert update_query["round_questions.2"] == {"$exists": False}


def test_select_question_by_category(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()

    travel_question = {
        "question_id": "q3",
        "question_text": "What is your dream vacation destination?",
        "category": "Travel",
    }

    questions.aggregate.return_value = [travel_question]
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


def test_select_question_strips_category_whitespace(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()
    questions.aggregate.return_value = [make_question()]
    rooms.update_one.return_value.modified_count = 1

    select_random_question(
        rooms,
        questions,
        "123456",
        category=" Favorites ",
    )

    pipeline = questions.aggregate.call_args[0][0]

    assert pipeline[0]["$match"]["category"] == "Favorites"


def test_select_question_without_category_does_not_filter_category(
    collections,
):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()
    questions.aggregate.return_value = [make_question()]
    rooms.update_one.return_value.modified_count = 1

    select_random_question(rooms, questions, "123456")

    pipeline = questions.aggregate.call_args[0][0]

    assert "category" not in pipeline[0]["$match"]


def test_select_question_excludes_used_questions(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room(
        used_question_ids=["q1", "q2"],
    )

    questions.aggregate.return_value = [make_question("q3")]
    rooms.update_one.return_value.modified_count = 1

    select_random_question(rooms, questions, "123456")

    pipeline = questions.aggregate.call_args[0][0]
    match_query = pipeline[0]["$match"]

    assert match_query["question_id"] == {"$nin": ["q1", "q2"]}


def test_select_question_only_selects_active_questions(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()
    questions.aggregate.return_value = [make_question()]
    rooms.update_one.return_value.modified_count = 1

    select_random_question(rooms, questions, "123456")

    pipeline = questions.aggregate.call_args[0][0]

    assert pipeline[0]["$match"]["is_active"] == {"$ne": False}


def test_select_question_returns_only_public_fields(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()

    question = {
        **make_question(),
        "is_active": True,
        "_id": "mongodb-id",
    }

    questions.aggregate.return_value = [question]
    rooms.update_one.return_value.modified_count = 1

    result = select_random_question(rooms, questions, "123456")

    assert set(result) == {
        "question_id",
        "question_text",
        "category",
    }


# -------------------------
# Error and retry tests
# -------------------------


def test_select_question_rejects_missing_room(collections):
    rooms, questions = collections

    rooms.find_one.return_value = None

    with pytest.raises(RoomNotFound):
        select_random_question(rooms, questions, "999999")

    questions.aggregate.assert_not_called()
    rooms.update_one.assert_not_called()


def test_select_question_when_no_questions_available(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room(
        used_question_ids=["q1", "q2"],
    )

    questions.aggregate.return_value = []

    with pytest.raises(NoQuestionsAvailable):
        select_random_question(rooms, questions, "123456")


@pytest.mark.parametrize(
    "room_code",
    ["", "   ", None, 123456],
)
def test_select_question_rejects_invalid_room_code(
    collections,
    room_code,
):
    rooms, questions = collections

    with pytest.raises(ValueError):
        select_random_question(rooms, questions, room_code)


@pytest.mark.parametrize(
    "category",
    ["", "   ", 123],
)
def test_select_question_rejects_invalid_category(
    collections,
    category,
):
    rooms, questions = collections

    with pytest.raises(ValueError):
        select_random_question(
            rooms,
            questions,
            "123456",
            category=category,
        )


def test_select_question_retries_when_reservation_fails(collections):
    rooms, questions = collections

    rooms.find_one.side_effect = [
        make_room(),
        make_room(used_question_ids=["q1"]),
    ]

    questions.aggregate.side_effect = [
        [make_question("q1")],
        [make_question("q2")],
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


def test_concurrent_assignment_returns_existing_question(collections):
    rooms, questions = collections

    saved_question = make_question("q1")
    competing_question = make_question("q2")

    rooms.find_one.side_effect = [
        make_room(),
        make_room(
            used_question_ids=["q1"],
            round_questions={"1": saved_question},
        ),
    ]

    questions.aggregate.return_value = [competing_question]
    rooms.update_one.return_value.modified_count = 0

    result = select_random_question(
        rooms,
        questions,
        "123456",
    )

    assert result == saved_question
    assert rooms.update_one.call_count == 1


def test_select_question_retries_until_limit(collections):
    rooms, questions = collections

    rooms.find_one.return_value = make_room()
    questions.aggregate.return_value = [make_question()]
    rooms.update_one.return_value.modified_count = 0

    with pytest.raises(NoQuestionsAvailable):
        select_random_question(rooms, questions, "123456")

    assert rooms.find_one.call_count == 10
    assert questions.aggregate.call_count == 10
    assert rooms.update_one.call_count == 10
