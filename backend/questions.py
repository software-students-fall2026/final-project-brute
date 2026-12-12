import uuid

# Preset question bank
DEFAULT_QUESTIONS = [
    {
        "question_id": "q1",
        "question_text": "What is your favorite color?",
        "category": "Favorites",
        "is_active": True,
    },
    {
        "question_id": "q2",
        "question_text": "What is your favorite food?",
        "category": "Favorites",
        "is_active": True,
    },
    {
        "question_id": "q3",
        "question_text": "What is your dream vacation destination?",
        "category": "Travel",
        "is_active": True,
    },
    {
        "question_id": "q4",
        "question_text": "What is your biggest fear?",
        "category": "Personality",
        "is_active": True,
    },
    {
        "question_id": "q5",
        "question_text": "What is your favorite movie?",
        "category": "Entertainment",
        "is_active": True,
    },
    {
        "question_id": "q6",
        "question_text": "What is your dream job?",
        "category": "Personality",
        "is_active": True,
    },
    {
        "question_id": "q7",
        "question_text": "What is your favorite childhood memory?",
        "category": "Memories",
        "is_active": True,
    },
    {
        "question_id": "q8",
        "question_text": "Which celebrity would you want to meet?",
        "category": "Entertainment",
        "is_active": True,
    },
    {
        "question_id": "q9",
        "question_text": "What is your favorite season?",
        "category": "Favorites",
        "is_active": True,
    },
    {
        "question_id": "q10",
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
    Select a random unused question for a game room.

    Questions already used in the room are excluded.
    Different rooms can use the same questions.
    """

    if not isinstance(room_code, str) or not room_code.strip():
        raise ValueError("A valid room code is required.")

    if category is not None:
        if not isinstance(category, str) or not category.strip():
            raise ValueError("Category must be a non-empty string.")

        category = category.strip()

    # Retry if another request reserves the same question.
    for _ in range(10):

        # Find the room and its question history.
        room = rooms_collection.find_one(
            {"room_code": room_code},
            {"used_question_ids": 1},
        )

        if room is None:
            raise RoomNotFound("Room does not exist.")

        used_ids = room.get("used_question_ids", [])

        # Find active questions that have not been used.
        query = {
            "is_active": {"$ne": False},
            "question_id": {"$nin": used_ids},
        }

        if category:
            query["category"] = category

        # MongoDB randomly selects one matching question.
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

        question = results[0]

        # Atomically reserve the question for this room.
        result = rooms_collection.update_one(
            {
                "room_code": room_code,
                "used_question_ids": {"$ne": question["question_id"]},
            },
            {"$addToSet": {"used_question_ids": question["question_id"]}},
        )

        # Return the question only if reservation succeeded.
        if result.modified_count == 1:
            return {
                "question_id": question["question_id"],
                "question_text": question["question_text"],
                "category": question["category"],
            }

    raise NoQuestionsAvailable("Unable to reserve an unused question. Please retry.")
