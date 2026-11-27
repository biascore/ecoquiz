import json
import os
import sqlite3

DB_PATH = os.environ.get(
    "QUIZ_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "quiz_bank.db")
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    topic            TEXT NOT NULL,   -- normalized: lowercase, single spaces
    difficulty       TEXT NOT NULL,
    type             TEXT NOT NULL,
    question         TEXT NOT NULL,
    options          TEXT NOT NULL,   -- JSON list
    answer           TEXT NOT NULL,
    accepted_answers TEXT NOT NULL,   -- JSON list
    explanation      TEXT NOT NULL,
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (topic, difficulty, question)
);
CREATE INDEX IF NOT EXISTS idx_lookup ON questions (topic, difficulty, type);
"""


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _connect() as conn:
        conn.executescript(SCHEMA)


def normalize_topic(topic):
    return " ".join(topic.lower().split())


def _row_to_question(row):
    return {
        "type": row["type"],
        "question": row["question"],
        "options": json.loads(row["options"]),
        "answer": row["answer"],
        "accepted_answers": json.loads(row["accepted_answers"]),
        "explanation": row["explanation"],
    }


def get_random(topic, difficulty, qtype, limit):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM questions WHERE topic = ? AND difficulty = ? AND type = ? "
            "ORDER BY RANDOM() LIMIT ?",
            (normalize_topic(topic), difficulty, qtype, limit),
        ).fetchall()
    return [_row_to_question(r) for r in rows]


def get_question_texts(topic, difficulty, qtypes, limit):
    placeholders = ",".join("?" * len(qtypes))
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT question FROM questions WHERE topic = ? AND difficulty = ? "
            f"AND type IN ({placeholders}) ORDER BY id DESC LIMIT ?",
            (normalize_topic(topic), difficulty, *qtypes, limit),
        ).fetchall()
    return [r["question"] for r in rows]


def save(topic, difficulty, questions):
    with _connect() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO questions "
            "(topic, difficulty, type, question, options, answer, accepted_answers, explanation) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    normalize_topic(topic),
                    difficulty,
                    q["type"],
                    q["question"],
                    json.dumps(q["options"]),
                    q["answer"],
                    json.dumps(q["accepted_answers"]),
                    q["explanation"],
                )
                for q in questions
            ],
        )
