from flask import Blueprint, abort, render_template, session

from database.db_connection import query_all, query_one
from routes.auth import login_required

result_bp = Blueprint("result", __name__)


@result_bp.get("/attempt/<int:attempt_id>/result")
@login_required
def show_result(attempt_id):
    attempt = query_one(
        """SELECT a.attempt_id, a.user_id, a.score, a.total_questions,
                  a.percentage, a.time_taken, a.attempted_at,
                  q.quiz_id, q.quiz_title, q.duration, c.category_name
           FROM quiz_attempts a
           JOIN quizzes q ON q.quiz_id = a.quiz_id
           JOIN categories c ON c.category_id = q.category_id
           WHERE a.attempt_id = %s AND a.status = 'completed'""",
        (attempt_id,),
    )
    if not attempt or (attempt["user_id"] != session["user_id"] and session.get("role") != "admin"):
        abort(404)
    answers = query_all(
        """SELECT question_text_snapshot AS question_text,
                  correct_option_snapshot AS correct_option,
                  selected_option_snapshot AS selected_option, is_correct
           FROM user_answers ua
           WHERE ua.attempt_id = %s ORDER BY ua.question_id""",
        (attempt_id,),
    )
    attempt["unanswered"] = attempt["total_questions"] - sum(
        1 for answer in answers if answer["selected_option"] is not None
    )
    return render_template("result.html", attempt=attempt, answers=answers)
