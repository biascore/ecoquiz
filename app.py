import random
import uuid

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

import question_bank
from quiz_generator import (
    DIFFICULTIES,
    QUESTION_TYPES,
    TOPICS,
    QuizGenerationError,
    generate_questions,
    is_correct,
)

app = Flask(__name__)
question_bank.init_db()

# how many saved question texts to send so the model avoids repeating them.
MAX_AVOID = 40

# quiz_id -> quiz with answers, answers stay on the server so they can't be
# read from the browser before submitting, stored in memory, so it resets on restart.
QUIZZES = {}
MAX_STORED_QUIZZES = 500


@app.get("/")
def index():
    return render_template("index.html", topics=TOPICS, difficulties=DIFFICULTIES)


@app.post("/api/generate")
def api_generate():
    data = request.get_json(silent=True) or {}
    topic = (data.get("topic") or "").strip()[:100]
    difficulty = data.get("difficulty")
    types = [t for t in data.get("types", []) if t in QUESTION_TYPES]
    try:
        num = int(data.get("num_questions", 5))
    except (TypeError, ValueError):
        num = 5

    if not topic:
        return jsonify(error="Please choose or enter a topic."), 400
    if difficulty not in DIFFICULTIES:
        return jsonify(error="Invalid difficulty."), 400
    if not types:
        return jsonify(error="Select at least one question type."), 400
    num = max(3, min(num, 20))

    force = bool(data.get("force_regenerate"))

    counts = {t: num // len(types) for t in types}
    for t in types[: num % len(types)]:
        counts[t] += 1

    questions = []
    if not force:
        for t, n in counts.items():
            questions += question_bank.get_random(topic, difficulty, t, n)
    from_bank = len(questions)

    missing = {t: n - sum(q["type"] == t for q in questions) for t, n in counts.items()}
    if any(missing.values()):
        avoid = question_bank.get_question_texts(topic, difficulty, types, MAX_AVOID)
        try:
            new = generate_questions(topic, difficulty, missing, avoid)
        except QuizGenerationError as e:
            return jsonify(error=str(e)), 502
        question_bank.save(topic, difficulty, new)
        seen = {q["question"] for q in questions}
        for q in new:
            if missing[q["type"]] > 0 and q["question"] not in seen:
                questions.append(q)
                seen.add(q["question"])
                missing[q["type"]] -= 1

    random.shuffle(questions)
    quiz = {"title": f"{topic} Quiz", "questions": questions}

    if len(QUIZZES) >= MAX_STORED_QUIZZES:
        QUIZZES.pop(next(iter(QUIZZES)))
    quiz_id = uuid.uuid4().hex
    QUIZZES[quiz_id] = quiz

    public_questions = [
        {"type": q["type"], "question": q["question"], "options": q["options"]}
        for q in quiz["questions"]
    ]
    return jsonify(
        quiz_id=quiz_id,
        title=quiz["title"],
        questions=public_questions,
        from_bank=from_bank,
        generated=len(questions) - from_bank,
    )


@app.post("/api/submit")
def api_submit():
    data = request.get_json(silent=True) or {}
    quiz = QUIZZES.get(data.get("quiz_id"))
    if quiz is None:
        return jsonify(error="Quiz not found or expired. Generate a new one."), 404

    answers = data.get("answers") or {}
    results = []
    for i, q in enumerate(quiz["questions"]):
        user_answer = answers.get(str(i))
        results.append(
            {
                "correct": is_correct(q, user_answer),
                "your_answer": user_answer,
                "correct_answer": q["answer"],
                "explanation": q["explanation"],
            }
        )

    score = sum(r["correct"] for r in results)
    return jsonify(score=score, total=len(results), results=results)


if __name__ == "__main__":
    app.run(debug=True)
