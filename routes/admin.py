from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from database.db_connection import get_db_connection, query_all, query_one
from routes.auth import admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.get("/")
@admin_required
def dashboard():
    categories = query_all("SELECT category_id, category_name FROM categories ORDER BY category_name")
    quizzes = query_all(
        """SELECT q.quiz_id, q.quiz_title, q.difficulty, q.duration, q.is_published,
                  c.category_name, COUNT(DISTINCT x.question_id) AS question_count
           FROM quizzes q JOIN categories c ON c.category_id = q.category_id
           LEFT JOIN questions x ON x.quiz_id = q.quiz_id
           GROUP BY q.quiz_id, c.category_name ORDER BY q.created_at DESC"""
    )
    stats = query_one(
        """SELECT (SELECT COUNT(*) FROM users WHERE role = 'user') AS users,
                  (SELECT COUNT(*) FROM quizzes) AS quizzes,
                  (SELECT COUNT(*) FROM quiz_attempts WHERE status = 'completed') AS attempts"""
    )
    return render_template("admin_dashboard.html", categories=categories, quizzes=quizzes, stats=stats)


@admin_bp.post("/categories")
@admin_required
def add_category():
    name = request.form.get("category_name", "").strip()
    if not name or len(name) > 100:
        flash("Category name is required and must be 100 characters or fewer.", "danger")
    else:
        connection = get_db_connection()
        added = False
        try:
            cursor = connection.cursor()
            cursor.execute(
                "INSERT INTO categories (category_name) VALUES (%s)",
                (name,),
            )
            connection.commit()
            added = True
        except Exception as exc:
            connection.rollback()
            if getattr(exc, "errno", None) == 1062:
                flash("That category already exists.", "warning")
            else:
                raise
        finally:
            connection.close()
        if added:
            flash("Category added.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.post("/quizzes")
@admin_required
def add_quiz():
    title = request.form.get("quiz_title", "").strip()
    description = request.form.get("description", "").strip()
    difficulty = request.form.get("difficulty", "")
    try:
        category_id = int(request.form.get("category_id", ""))
        duration = int(request.form.get("duration", ""))
    except ValueError:
        flash("Choose a category and enter a valid duration.", "danger")
        return redirect(url_for("admin.dashboard"))
    if (not title or len(title) > 160 or len(description) > 2000
            or difficulty not in {"Easy", "Medium", "Hard"} or not 1 <= duration <= 180):
        flash("Check the quiz title, description, difficulty, and duration.", "danger")
        return redirect(url_for("admin.dashboard"))
    category = query_one("SELECT category_id FROM categories WHERE category_id = %s", (category_id,))
    if not category:
        abort(400, description="Select an existing quiz category.")
    connection = get_db_connection()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """INSERT INTO quizzes
               (category_id, quiz_title, description, difficulty, duration, is_published)
               VALUES (%s, %s, %s, %s, %s, 0)""",
            (category_id, title, description, difficulty, duration),
        )
        quiz_id = cursor.lastrowid
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    flash("Draft quiz created. Add questions before publishing.", "success")
    return redirect(url_for("admin.edit_quiz", quiz_id=quiz_id))


@admin_bp.route("/quizzes/<int:quiz_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_quiz(quiz_id):
    quiz = query_one(
        """SELECT q.quiz_id, q.quiz_title, q.description, q.difficulty, q.duration,
                  q.is_published, q.category_id,
                  (SELECT COUNT(*) FROM questions x WHERE x.quiz_id = q.quiz_id) AS question_count
           FROM quizzes q WHERE q.quiz_id = %s""",
        (quiz_id,),
    )
    if not quiz:
        abort(404)
    if request.method == "POST":
        title = request.form.get("quiz_title", "").strip()
        description = request.form.get("description", "").strip()
        difficulty = request.form.get("difficulty", "")
        try:
            category_id = int(request.form.get("category_id", ""))
            duration = int(request.form.get("duration", ""))
        except ValueError:
            flash("Choose a category and enter a valid duration.", "danger")
            return redirect(url_for("admin.edit_quiz", quiz_id=quiz_id))
        if not title or len(title) > 160 or len(description) > 2000 or difficulty not in {"Easy", "Medium", "Hard"} or not 1 <= duration <= 180:
            flash("Check the quiz information and try again.", "danger")
            return redirect(url_for("admin.edit_quiz", quiz_id=quiz_id))
        category = query_one("SELECT category_id FROM categories WHERE category_id = %s", (category_id,))
        if not category:
            abort(400, description="Select an existing quiz category.")
        published = int(request.form.get("is_published") == "1" and quiz["question_count"] > 0)
        connection = get_db_connection()
        try:
            cursor = connection.cursor()
            cursor.execute(
                """UPDATE quizzes SET category_id=%s, quiz_title=%s, description=%s,
                   difficulty=%s, duration=%s, is_published=%s WHERE quiz_id=%s""",
                (category_id, title, description, difficulty, duration, published, quiz_id),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        flash("Quiz updated.", "success")
        return redirect(url_for("admin.edit_quiz", quiz_id=quiz_id))

    categories = query_all("SELECT category_id, category_name FROM categories ORDER BY category_name")
    questions = query_all(
        "SELECT question_id, question_text FROM questions WHERE quiz_id = %s ORDER BY question_id",
        (quiz_id,),
    )
    for question in questions:
        question["options"] = query_all(
            "SELECT option_id, option_text, is_correct FROM options WHERE question_id = %s ORDER BY option_id",
            (question["question_id"],),
        )
    return render_template("edit_quiz.html", quiz=quiz, categories=categories, questions=questions)


@admin_bp.post("/quizzes/<int:quiz_id>/questions")
@admin_required
def add_question(quiz_id):
    quiz = query_one("SELECT quiz_id FROM quizzes WHERE quiz_id = %s", (quiz_id,))
    if not quiz:
        abort(404)
    text = request.form.get("question_text", "").strip()
    options = [request.form.get("option_" + str(i), "").strip() for i in range(1, 5)]
    try:
        correct = int(request.form.get("correct_option", ""))
    except ValueError:
        correct = 0
    if not text or len(text) > 2000 or any(not option or len(option) > 500 for option in options) or correct not in range(1, 5):
        flash("Add a question, four options, and choose the correct option.", "danger")
        return redirect(url_for("admin.edit_quiz", quiz_id=quiz_id))
    connection = get_db_connection()
    try:
        cursor = connection.cursor()
        cursor.execute("INSERT INTO questions (quiz_id, question_text) VALUES (%s, %s)", (quiz_id, text))
        question_id = cursor.lastrowid
        for index, option in enumerate(options, start=1):
            cursor.execute(
                "INSERT INTO options (question_id, option_text, is_correct) VALUES (%s, %s, %s)",
                (question_id, option, int(index == correct)),
            )
        cursor.execute(
            "UPDATE quizzes SET total_questions = "
            "(SELECT COUNT(*) FROM questions WHERE quiz_id = %s), is_published = 0 WHERE quiz_id = %s",
            (quiz_id, quiz_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    flash("Question added. Review and publish the quiz when it is ready.", "success")
    return redirect(url_for("admin.edit_quiz", quiz_id=quiz_id))


@admin_bp.route("/questions/<int:question_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_question(question_id):
    question = query_one(
        """SELECT q.question_id, q.quiz_id, q.question_text
           FROM questions q WHERE q.question_id = %s""",
        (question_id,),
    )
    if not question:
        abort(404)
    options = query_all(
        "SELECT option_id, option_text, is_correct FROM options WHERE question_id = %s ORDER BY option_id",
        (question_id,),
    )
    if len(options) != 4:
        abort(400, description="This question does not have four options and cannot be edited.")
    if request.method == "POST":
        text = request.form.get("question_text", "").strip()
        texts = [request.form.get("option_" + str(i), "").strip() for i in range(1, 5)]
        try:
            correct = int(request.form.get("correct_option", ""))
        except ValueError:
            correct = 0
        if not text or len(text) > 2000 or any(not value or len(value) > 500 for value in texts) or correct not in range(1, 5):
            flash("Check the question, all four options, and correct answer.", "danger")
            return redirect(url_for("admin.edit_question", question_id=question_id))
        connection = get_db_connection()
        try:
            cursor = connection.cursor()
            cursor.execute("UPDATE questions SET question_text=%s WHERE question_id=%s", (text, question_id))
            for index, option in enumerate(options):
                cursor.execute(
                    "UPDATE options SET option_text=%s, is_correct=%s WHERE option_id=%s",
                    (texts[index], int(index + 1 == correct), option["option_id"]),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        flash("Question updated.", "success")
        return redirect(url_for("admin.edit_quiz", quiz_id=question["quiz_id"]))
    return render_template("edit_question.html", question=question, options=options)


@admin_bp.post("/questions/<int:question_id>/delete")
@admin_required
def delete_question(question_id):
    question = query_one("SELECT quiz_id FROM questions WHERE question_id = %s", (question_id,))
    if not question:
        abort(404)
    connection = get_db_connection()
    try:
        cursor = connection.cursor()
        cursor.execute("DELETE FROM questions WHERE question_id = %s", (question_id,))
        cursor.execute(
            """UPDATE quizzes SET total_questions =
               (SELECT COUNT(*) FROM questions WHERE quiz_id = %s),
               is_published = IF((SELECT COUNT(*) FROM questions WHERE quiz_id = %s) = 0, 0, is_published)
               WHERE quiz_id = %s""",
            (question["quiz_id"], question["quiz_id"], question["quiz_id"]),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    flash("Question deleted.", "success")
    return redirect(url_for("admin.edit_quiz", quiz_id=question["quiz_id"]))


@admin_bp.get("/users")
@admin_required
def users():
    users = query_all(
        """SELECT u.user_id, u.username, u.email, u.created_at,
                  COUNT(a.attempt_id) AS attempts
           FROM users u LEFT JOIN quiz_attempts a
             ON a.user_id = u.user_id AND a.status = 'completed'
           WHERE u.role = 'user'
           GROUP BY u.user_id ORDER BY u.created_at DESC"""
    )
    return render_template("admin_users.html", users=users)


@admin_bp.get("/results")
@admin_required
def results():
    results = query_all(
        """SELECT a.attempt_id, u.username, q.quiz_title, a.score,
                  a.total_questions, a.percentage, a.time_taken, a.attempted_at
           FROM quiz_attempts a JOIN users u ON u.user_id = a.user_id
           JOIN quizzes q ON q.quiz_id = a.quiz_id
           WHERE a.status = 'completed' ORDER BY a.attempted_at DESC LIMIT 200"""
    )
    return render_template("admin_results.html", results=results)
