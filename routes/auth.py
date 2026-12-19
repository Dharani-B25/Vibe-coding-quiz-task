import re
from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from mysql.connector.errors import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from database.db_connection import query_all, query_one

auth_bp = Blueprint("auth", __name__)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login"))
        if session.get("role") != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("auth.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not 2 <= len(username) <= 80:
            flash("Username must be between 2 and 80 characters.", "danger")
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Enter a valid email address.", "danger")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "danger")
        elif password != confirm:
            flash("The passwords do not match.", "danger")
        elif query_one("SELECT user_id FROM users WHERE email = %s", (email,)):
            flash("An account with that email already exists.", "danger")
        else:
            from database.db_connection import get_db_connection
            connection = get_db_connection()
            try:
                cursor = connection.cursor()
                cursor.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s)",
                    (username, email, generate_password_hash(password)),
                )
                connection.commit()
            except IntegrityError as exc:
                connection.rollback()
                if exc.errno == 1062:
                    flash("An account with that email already exists.", "danger")
                    return render_template("register.html")
                raise
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
            flash("Your account is ready. Please log in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("auth.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query_one(
            "SELECT user_id, username, email, password_hash, role FROM users WHERE email = %s",
            (email,),
        )
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = user["user_id"]
            session["username"] = user["username"]
            session["email"] = user["email"]
            session["role"] = user["role"]
            flash("Welcome back!", "success")
            destination = request.args.get("next", "")
            parsed_destination = urlsplit(destination)
            if (destination.startswith("/") and not destination.startswith("//")
                    and "\\" not in destination and not parsed_destination.scheme
                    and not parsed_destination.netloc):
                return redirect(destination)
            return redirect(url_for("auth.dashboard"))
        flash("Email or password is incorrect.", "danger")
    return render_template("login.html")


@auth_bp.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        if not 2 <= len(username) <= 80:
            flash("Username must be between 2 and 80 characters.", "danger")
        else:
            from database.db_connection import get_db_connection
            connection = get_db_connection()
            try:
                cursor = connection.cursor()
                cursor.execute(
                    "UPDATE users SET username = %s WHERE user_id = %s",
                    (username, session["user_id"]),
                )
                connection.commit()
            finally:
                connection.close()
            session["username"] = username
            flash("Profile updated.", "success")
            return redirect(url_for("auth.profile"))
    user = query_one(
        "SELECT username, email, created_at FROM users WHERE user_id = %s",
        (session["user_id"],),
    )
    return render_template("profile.html", user=user)


@auth_bp.get("/dashboard")
@login_required
def dashboard():
    user_id = session["user_id"]
    stats = query_one(
        """SELECT COUNT(*) AS completed,
                  COALESCE(AVG(percentage), 0) AS average_score,
                  COALESCE(MAX(percentage), 0) AS best_score
           FROM quiz_attempts WHERE user_id = %s AND status = 'completed'""",
        (user_id,),
    )
    available = query_one(
        "SELECT COUNT(*) AS total FROM quizzes q "
        "WHERE q.is_published = 1 AND "
        "(SELECT COUNT(*) FROM questions x WHERE x.quiz_id = q.quiz_id) > 0"
    )
    recent = query_all(
        """SELECT a.attempt_id, q.quiz_title, c.category_name, a.score,
                  a.total_questions, a.percentage, a.attempted_at
           FROM quiz_attempts a
           JOIN quizzes q ON q.quiz_id = a.quiz_id
           JOIN categories c ON c.category_id = q.category_id
           WHERE a.user_id = %s AND a.status = 'completed'
           ORDER BY a.attempted_at DESC LIMIT 5""",
        (user_id,),
    )
    category_performance = query_all(
        """SELECT c.category_name, COUNT(*) AS attempts,
                  AVG(a.percentage) AS average_score, MAX(a.percentage) AS best_score
           FROM quiz_attempts a
           JOIN quizzes q ON q.quiz_id = a.quiz_id
           JOIN categories c ON c.category_id = q.category_id
           WHERE a.user_id = %s AND a.status = 'completed'
           GROUP BY c.category_id, c.category_name
           ORDER BY attempts DESC, c.category_name LIMIT 8""",
        (user_id,),
    )
    return render_template(
        "dashboard.html", stats=stats, available=available["total"], recent=recent,
        category_performance=category_performance,
    )


@auth_bp.get("/history")
@login_required
def history():
    attempts = query_all(
        """SELECT a.attempt_id, q.quiz_title, c.category_name, q.difficulty,
                  a.score, a.total_questions, a.percentage, a.time_taken, a.attempted_at
           FROM quiz_attempts a
           JOIN quizzes q ON q.quiz_id = a.quiz_id
           JOIN categories c ON c.category_id = q.category_id
           WHERE a.user_id = %s AND a.status = 'completed'
           ORDER BY a.attempted_at DESC""",
        (session["user_id"],),
    )
    return render_template("history.html", attempts=attempts)
