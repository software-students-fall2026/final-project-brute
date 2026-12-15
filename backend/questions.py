"""Question bank management and round question selection."""

import uuid

# Preset question bank
DEFAULT_QUESTIONS = [
    {
        "question_id": "q1",
        "options": ["Red", "Blue", "Pink", "Green"],
        "question_text": "What is your favorite color?",
        "category": "Favorites",
        "is_active": True,
    },
    {
        "question_id": "q2",
        "options": ["Pizza", "Sushi", "Pasta", "Tacos"],
        "question_text": "What is your favorite food?",
        "category": "Favorites",
        "is_active": True,
    },
    {
        "question_id": "q3",
        "options": ["Japan", "Italy", "Greece", "Maldives"],
        "question_text": "What is your dream vacation destination?",
        "category": "Travel",
        "is_active": True,
    },
    {
        "question_id": "q4",
        "options": ["Heights", "Spiders", "The dark", "Public speaking"],
        "question_text": "What is your biggest fear?",
        "category": "Personality",
        "is_active": True,
    },
    {
        "question_id": "q5",
        "options": ["Interstellar", "Mean Girls", "Titanic", "The Avengers"],
        "question_text": "What is your favorite movie?",
        "category": "Entertainment",
        "is_active": True,
    },
    {
        "question_id": "q6",
        "options": ["Software engineer", "Doctor", "Artist", "Entrepreneur"],
        "question_text": "What is your dream job?",
        "category": "Personality",
        "is_active": True,
    },
    {
        "question_id": "q7",
        "options": [
            "Family vacation",
            "Birthday party",
            "School trip",
            "Playing with friends",
        ],
        "question_text": "What is your favorite childhood memory?",
        "category": "Memories",
        "is_active": True,
    },
    {
        "question_id": "q8",
        "options": ["Taylor Swift", "Rihanna", "Zendaya", "Beyonce"],
        "question_text": "Which celebrity would you want to meet?",
        "category": "Entertainment",
        "is_active": True,
    },
    {
        "question_id": "q9",
        "options": ["Spring", "Summer", "Fall", "Winter"],
        "question_text": "What is your favorite season?",
        "category": "Favorites",
        "is_active": True,
    },
    {
        "question_id": "q10",
        "options": ["New York", "Paris", "Tokyo", "London"],
        "question_text": "Where would you live if you could live anywhere?",
        "category": "Travel",
        "is_active": True,
    },
]


class RoomNotFound(Exception):
    """Raised when the requested game room does not exist."""

    pass


class NoQuestionsAvailable(Exception):
    """Raised when no unused questions are available."""

    pass


def seed_questions(collection):
    """
    Insert predefined questions into MongoDB.
    Existing questions will not be duplicated.
    """

    collection.create_index("question_id", unique=True)

    for question in DEFAULT_QUESTIONS:
        collection.update_one(
            {"question_id": question["question_id"]},
            {"$setOnInsert": question},
            upsert=True,
        )


def add_question(collection, question_text, category):
    """
    Add a custom question to the question bank.
    """

    if not isinstance(question_text, str):
        raise ValueError("Question must be a string.")

    if not isinstance(category, str):
        raise ValueError("Category must be a string.")

    question_text = question_text.strip()
    category = category.strip()

    if not question_text:
        raise ValueError("Question cannot be empty.")

    if not category:
        raise ValueError("Category cannot be empty.")

    question = {
        "question_id": str(uuid.uuid4()),
        "question_text": question_text,
        "category": category,
        "is_active": True,
    }

    collection.insert_one(question)

    return question


def select_random_question(
    rooms_collection,
    questions_collection,
    room_code,
    category=None,
):
    """
    Get the question assigned to the room's current round.

    If the round already has a question, return it.
    Otherwise, randomly select and atomically save an unused question.
    """

    if not isinstance(room_code, str) or not room_code.strip():
        raise ValueError("A valid room code is required.")

    if category is not None:
        if not isinstance(category, str) or not category.strip():
            raise ValueError("Category must be a non-empty string.")

        category = category.strip()

    for _ in range(10):
        room = rooms_collection.find_one(
            {"room_code": room_code},
            {
                "current_round": 1,
                "round_questions": 1,
                "used_question_ids": 1,
            },
        )

        if room is None:
            raise RoomNotFound("Room does not exist.")

        current_round = room.get("current_round", 0)

        if not isinstance(current_round, int) or current_round < 0:
            raise ValueError("Room has an invalid current round.")

        round_key = str(current_round)

        # Return the existing question if this round already has one.
        existing_question = room.get("round_questions", {}).get(round_key)

        if existing_question:
            return {
                "question_id": existing_question["question_id"],
                "question_text": existing_question["question_text"],
                "category": existing_question["category"],
            }

        used_ids = room.get("used_question_ids", [])

        query = {
            "is_active": {"$ne": False},
            "question_id": {"$nin": used_ids},
        }

        if category:
            query["category"] = category

        results = list(
            questions_collection.aggregate(
                [
                    {"$match": query},
                    {"$sample": {"size": 1}},
                ]
            )
        )

        if not results:
            raise NoQuestionsAvailable("No unused questions are available.")

        question = {
            "question_id": results[0]["question_id"],
            "question_text": results[0]["question_text"],
            "category": results[0]["category"],
        }

        # Only one request can assign a question to this round.
        result = rooms_collection.update_one(
            {
                "room_code": room_code,
                f"round_questions.{round_key}": {"$exists": False},
                "used_question_ids": {"$ne": question["question_id"]},
            },
            {
                "$set": {
                    f"round_questions.{round_key}": question,
                },
                "$addToSet": {
                    "used_question_ids": question["question_id"],
                },
            },
        )

        if result.modified_count == 1:
            return question

        # Another request may have assigned the question first.
        # Retry and retrieve that saved question.

    raise NoQuestionsAvailable(
        "Unable to assign a question to this round. Please retry."
    )


def seed_game_questions(collection):
    """Seed playable questions and upgrade existing database records."""
    seed_questions(collection)

    for question in DEFAULT_QUESTIONS:
        collection.update_one(
            {
                "question_id": question["question_id"],
                "options": {"$exists": False},
            },
            {"$set": {"options": question["options"]}},
        )
