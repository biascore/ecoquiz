import json
import os

from google import genai
from google.genai import errors, types

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")

TOPICS = [
    "Climate Change",
    "Biodiversity & Conservation",
    "Air Pollution",
    "Water Pollution & Resources",
    "Renewable Energy",
    "Waste Management & Recycling",
    "Ecosystems & Food Chains",
    "Deforestation & Land Use",
    "Ozone Layer",
    "Sustainable Development",
    "Natural Disasters",
    "Environmental Laws & Treaties",
]

DIFFICULTIES = ["easy", "medium", "hard"]

QUESTION_TYPES = {
    "mcq": "multiple choice with exactly 4 options",
    "true_false": "true/false",
    "fill_blank": "fill in the blank (the blank is written as ____ and the answer is 1-3 words)",
}

SYSTEM_PROMPT = """You write quiz questions for environmental studies (EVS) students.

Questions must be factually accurate and reflect current scientific consensus \
(IPCC, UNEP, WHO and similar sources). Each question tests one clear idea and has \
exactly one defensible correct answer. Vary the questions: mix definitions, causes \
and effects, real-world examples, numbers, and applications rather than repeating \
one pattern.

Difficulty guide:
- easy: basic facts and definitions a school student would know.
- medium: understanding of processes, causes and effects.
- hard: application, analysis, specific figures, treaties, or multi-step reasoning.

Format rules per question type:
- mcq: "options" holds exactly 4 distinct choices; "answer" is copied exactly from \
one of the options. Distractors should be plausible, not silly.
- true_false: "options" is ["True", "False"]; "answer" is "True" or "False".
- fill_blank: "question" contains ____ where the answer goes; "options" is empty; \
"answer" is the expected word or phrase; "accepted_answers" lists other reasonable \
spellings or synonyms (may be empty).

The "explanation" (2-3 sentences) says why the answer is correct, teaching the \
underlying concept so a student who got it wrong learns something."""

QUIZ_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": list(QUESTION_TYPES)},
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "answer": {"type": "string"},
                    "accepted_answers": {"type": "array", "items": {"type": "string"}},
                    "explanation": {"type": "string"},
                },
                "required": [
                    "type",
                    "question",
                    "options",
                    "answer",
                    "accepted_answers",
                    "explanation",
                ],
            },
        },
    },
    "required": ["questions"],
}


class QuizGenerationError(Exception):
    """Raised when Gemini could not produce a usable quiz."""


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client()
    return _client


def generate_questions(topic, difficulty, counts, avoid=()):
    wanted = "\n".join(f"- {n} x {t}: {QUESTION_TYPES[t]}" for t, n in counts.items() if n)
    prompt = (
        f"Create {difficulty} quiz questions on the topic: {topic}.\n"
        f"Write exactly these questions:\n{wanted}"
    )
    if avoid:
        listed = "\n".join(f"- {q}" for q in avoid)
        prompt += (
            "\n\nThese questions already exist. Do not repeat them or ask about the "
            f"same fact in different words:\n{listed}"
        )

    try:
        response = _get_client().models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_json_schema=QUIZ_SCHEMA,
            ),
        )
    except ValueError as e:
        raise QuizGenerationError("GEMINI_API_KEY is not set. Add it to .env.") from e
    except errors.ClientError as e:
        if e.code == 429:
            raise QuizGenerationError("Rate limited by the Gemini API. Try again shortly.") from e
        if e.code in (400, 401, 403) and "API key" in str(e):
            raise QuizGenerationError("Invalid GEMINI_API_KEY.") from e
        raise QuizGenerationError(f"Gemini API error: {e.message}") from e
    except errors.APIError as e:
        raise QuizGenerationError(f"Gemini API error: {e.message}") from e

    if response.prompt_feedback and response.prompt_feedback.block_reason:
        raise QuizGenerationError("The request was blocked. Try a different topic.")
    if not response.candidates:
        raise QuizGenerationError("Gemini returned no response.")
    finish = response.candidates[0].finish_reason
    if finish == types.FinishReason.MAX_TOKENS:
        raise QuizGenerationError("Response was cut off. Try fewer questions.")
    if finish not in (types.FinishReason.STOP, None):
        raise QuizGenerationError(f"Gemini stopped early ({finish.name}). Try again.")

    try:
        quiz = json.loads(response.text or "")
    except json.JSONDecodeError as e:
        raise QuizGenerationError("Gemini returned malformed JSON.") from e

    questions = [q for q in quiz["questions"] if q["type"] in counts and _is_valid(q)]
    if not questions:
        raise QuizGenerationError("No valid questions were generated.")
    return questions


def _is_valid(q):
    if q["type"] == "mcq":
        return len(q["options"]) >= 2 and q["answer"] in q["options"]
    if q["type"] == "true_false":
        q["options"] = ["True", "False"]
        return q["answer"] in q["options"]
    return bool(q["answer"].strip())


def _normalize(s):
    return " ".join(s.lower().strip().rstrip(".").split())


def is_correct(question, user_answer):
    if user_answer is None:
        return False
    if question["type"] == "fill_blank":
        accepted = [question["answer"], *question["accepted_answers"]]
        return _normalize(user_answer) in {_normalize(a) for a in accepted}
    return user_answer == question["answer"]
