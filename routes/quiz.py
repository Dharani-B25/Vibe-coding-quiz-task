import random

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for

from database.db_connection import get_db_connection, query_all, query_one
from routes.auth import login_required

quiz_bp = Blueprint("quiz", __name__)


@quiz_bp.get("/categories")
@login_required
def categories():
    categories = query_all(
        """SELECT c.category_id, c.category_name, COUNT(q.quiz_id) AS quiz_count
           FROM categories c LEFT JOIN quizzes q
             ON q.category_id = c.category_id AND q.is_published = 1
           GROUP BY c.category_id, c.category_name ORDER BY c.category_name"""
    )
    quizzes = query_all(
        """SELECT q.quiz_id, q.quiz_title, q.description, q.difficulty,
                  q.duration, q.total_questions, c.category_id, c.category_name
           FROM quizzes q JOIN categories c ON c.category_id = q.category_id
           WHERE q.is_published = 1
             AND (SELECT COUNT(*) FROM questions x WHERE x.quiz_id = q.quiz_id) > 0
           ORDER BY c.category_name, q.quiz_title"""
    )
    return render_template("categories.html", categories=categories, quizzes=quizzes)


@quiz_bp.post("/quiz/<int:quiz_id>/start")
@login_required
def start_quiz(quiz_id):
    quiz = query_one(
        """SELECT q.quiz_id, q.duration, q.quiz_title,
                  (SELECT COUNT(*) FROM questions x WHERE x.quiz_id = q.quiz_id) AS question_count
           FROM quizzes q WHERE q.quiz_id = %s AND q.is_published = 1""",
        (quiz_id,),
    )
    if not quiz or quiz["question_count"] == 0:
        abort(404)
    connection = get_db_connection()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """INSERT INTO quiz_attempts (user_id, quiz_id, total_questions, status)
               VALUES (%s, %s, %s, 'in_progress')""",
            (session["user_id"], quiz_id, quiz["question_count"]),
        )
        attempt_id = cursor.lastrowid
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    session["active_attempt_id"] = attempt_id
    return redirect(url_for("quiz.take_quiz", attempt_id=attempt_id))


@quiz_bp.get("/attempt/<int:attempt_id>")
@login_required
def take_quiz(attempt_id):
    attempt = query_one(
        """SELECT a.attempt_id, a.user_id, a.quiz_id, a.total_questions,
                  q.quiz_title, q.duration,
                  TIMESTAMPDIFF(SECOND, a.started_at, NOW()) AS elapsed_seconds
           FROM quiz_attempts a JOIN quizzes q ON q.quiz_id = a.quiz_id
           WHERE a.attempt_id = %s AND a.status = 'in_progress'""",
        (attempt_id,),
    )
    if not attempt or attempt["user_id"] != session["user_id"]:
        abort(404)
    questions = query_all(
        """SELECT question_id, question_text FROM questions
           WHERE quiz_id = %s ORDER BY question_id""",
        (attempt["quiz_id"],),
    )
    saved_answers = query_all(
        """SELECT question_id, selected_option_id, selected_option_snapshot,
                  correct_option_snapshot, correct_option_id_snapshot, is_correct
           FROM user_answers WHERE attempt_id = %s""",
        (attempt_id,),
    )
    saved_by_question = {answer["question_id"]: answer for answer in saved_answers}
    random.shuffle(questions)
    for question in questions:
        question["options"] = query_all(
            "SELECT option_id, option_text FROM options WHERE question_id = %s",
            (question["question_id"],),
        )
        question["saved_answer"] = saved_by_question.get(question["question_id"])
        random.shuffle(question["options"])
    remaining = max(0, attempt["duration"] * 60 - attempt["elapsed_seconds"])
    return render_template("quiz.html", attempt=attempt, questions=questions, remaining=remaining)


@quiz_bp.post("/attempt/<int:attempt_id>/answer")
@login_required
def check_answer(attempt_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        abort(400, description="Choose an answer before requesting feedback.")
    try:
        question_id = int(payload.get("question_id"))
        option_id = int(payload.get("option_id"))
    except (TypeError, ValueError):
        abort(400, description="The selected question or option is invalid.")

    connection = get_db_connection()
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """SELECT a.user_id, a.quiz_id, q.duration,
                      TIMESTAMPDIFF(SECOND, a.started_at, NOW()) AS elapsed_seconds
               FROM quiz_attempts a JOIN quizzes q ON q.quiz_id = a.quiz_id
               WHERE a.attempt_id = %s AND a.status = 'in_progress'
               FOR UPDATE""",
            (attempt_id,),
        )
        attempt = cursor.fetchone()
        if not attempt or attempt["user_id"] != session["user_id"]:
            abort(404)
        if attempt["elapsed_seconds"] >= attempt["duration"] * 60:
            abort(400, description="Time is up. Submit the quiz to see your result.")

        cursor.execute(
            """SELECT selected_option_id, selected_option_snapshot,
                      correct_option_snapshot, correct_option_id_snapshot, is_correct
               FROM user_answers WHERE attempt_id = %s AND question_id = %s""",
            (attempt_id, question_id),
        )
        saved = cursor.fetchone()
        if saved:
            connection.commit()
            return jsonify(
                is_correct=bool(saved["is_correct"]),
                selected_option_id=saved["selected_option_id"],
                correct_option_id=saved["correct_option_id_snapshot"],
                correct_option=saved["correct_option_snapshot"],
                message=(
                    "Correct!"
                    if saved["is_correct"]
                    else f"Incorrect. Correct answer: {saved['correct_option_snapshot']}"
                ),
            )

        cursor.execute(
            """SELECT q.question_text, o.option_id, o.option_text, o.is_correct
               FROM questions q JOIN options o ON o.question_id = q.question_id
               WHERE q.question_id = %s AND q.quiz_id = %s""",
            (question_id, attempt["quiz_id"]),
        )
        options = cursor.fetchall()
        selected = next((option for option in options if option["option_id"] == option_id), None)
        correct_options = [option for option in options if option["is_correct"]]
        if not selected or len(correct_options) != 1:
            abort(400, description="This answer is not valid for the current question.")
        correct_option = correct_options[0]
        is_correct = bool(selected["is_correct"])
        cursor.execute(
            """INSERT INTO user_answers
               (attempt_id, question_id, selected_option_id, question_text_snapshot,
                selected_option_snapshot, correct_option_snapshot,
                correct_option_id_snapshot, is_correct)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                attempt_id, question_id, option_id, selected["question_text"],
                selected["option_text"], correct_option["option_text"],
                correct_option["option_id"], int(is_correct),
            ),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    return jsonify(
        is_correct=is_correct,
        selected_option_id=option_id,
        correct_option_id=correct_option["option_id"],
        correct_option=correct_option["option_text"],
        message=(
            "Correct!"
            if is_correct
            else f"Incorrect. Correct answer: {correct_option['option_text']}"
        ),
    )


@quiz_bp.post("/attempt/<int:attempt_id>/submit")
@login_required
def submit_quiz(attempt_id):
    connection = get_db_connection()
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """SELECT a.attempt_id, a.user_id, a.quiz_id, a.total_questions, q.duration,
                      TIMESTAMPDIFF(SECOND, a.started_at, NOW()) AS elapsed_seconds
               FROM quiz_attempts a JOIN quizzes q ON q.quiz_id = a.quiz_id
               WHERE a.attempt_id = %s AND a.status = 'in_progress'
               FOR UPDATE""",
            (attempt_id,),
        )
        attempt = cursor.fetchone()
        if not attempt or attempt["user_id"] != session["user_id"]:
            connection.rollback()
            abort(404)
        cursor.execute(
            "SELECT question_id FROM questions WHERE quiz_id = %s",
            (attempt["quiz_id"],),
        )
        question_ids = {row["question_id"] for row in cursor.fetchall()}

        elapsed = max(0, int(attempt["elapsed_seconds"]))
        time_taken = min(elapsed, attempt["duration"] * 60)
        correct = 0
        for question_id in question_ids:
            cursor.execute(
                """SELECT selected_option_id, is_correct
                   FROM user_answers WHERE attempt_id = %s AND question_id = %s""",
                (attempt_id, question_id),
            )
            saved = cursor.fetchone()
            if saved:
                correct += int(saved["is_correct"])
                continue

            cursor.execute(
                """SELECT q.question_text, o.option_id, o.option_text, o.is_correct
                   FROM questions q JOIN options o ON o.question_id = q.question_id
                   WHERE q.question_id = %s""",
                (question_id,),
            )
            options = cursor.fetchall()
            correct_options = [option for option in options if option["is_correct"]]
            if not correct_options:
                raise ValueError(f"Question {question_id} does not have a correct answer.")
            cursor.execute(
                """INSERT INTO user_answers
                   (attempt_id, question_id, selected_option_id, question_text_snapshot,
                    selected_option_snapshot, correct_option_snapshot,
                    correct_option_id_snapshot, is_correct)
                   VALUES (%s, %s, NULL, %s, NULL, %s, %s, 0)""",
                (
                    attempt_id, question_id, options[0]["question_text"],
                    correct_options[0]["option_text"], correct_options[0]["option_id"],
                ),
            )
        total = len(question_ids)
        percentage = round((correct / total) * 100, 2) if total else 0
        cursor.execute(
            """UPDATE quiz_attempts SET score = %s, total_questions = %s,
                   percentage = %s, time_taken = %s, status = 'completed',
                   attempted_at = NOW() WHERE attempt_id = %s""",
            (correct, total, percentage, time_taken, attempt_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    session.pop("active_attempt_id", None)
    return redirect(url_for("result.show_result", attempt_id=attempt_id))
