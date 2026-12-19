import secrets
from datetime import timedelta
from pathlib import Path
import re

import click
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
import mysql.connector
from werkzeug.security import generate_password_hash

from config import Config
from database.db_connection import get_db_connection
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.quiz import quiz_bp
from routes.result import result_bp


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(
        seconds=app.config["PERMANENT_SESSION_LIFETIME"]
    )
    app.register_blueprint(auth_bp)
    app.register_blueprint(quiz_bp)
    app.register_blueprint(result_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_template_helpers():
        def csrf_token():
            token = session.get("_csrf_token")
            if token is None:
                token = secrets.token_urlsafe(32)
                session["_csrf_token"] = token
            return token
        return {"csrf_token": csrf_token}

    @app.before_request
    def protect_mutations():
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            supplied = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token")
            expected = session.get("_csrf_token")
            if not supplied or not expected or not secrets.compare_digest(supplied, expected):
                abort(400, description="Invalid or missing security token. Refresh and try again.")

    @app.get("/")
    def home():
        if session.get("user_id"):
            return redirect(url_for("auth.dashboard"))
        return redirect(url_for("auth.login"))

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True)
    @click.password_option()
    def create_admin(username, email, password):
        """Create an administrator account."""
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters.")
        connection = get_db_connection()
        try:
            cursor = connection.cursor()
            cursor.execute(
                "INSERT INTO users (username, email, password_hash, role) "
                "VALUES (%s, %s, %s, 'admin')",
                (username.strip(), email.strip().lower(), generate_password_hash(password)),
            )
            connection.commit()
        except Exception as exc:
            connection.rollback()
            raise click.ClickException(f"Could not create admin: {exc}") from exc
        finally:
            connection.close()
        click.echo("Administrator account created.")

    @app.cli.command("init-db")
    def initialize_database():
        """Create the configured database and initialize its tables/categories."""
        database = app.config["MYSQL_DATABASE"]
        if not re.fullmatch(r"[A-Za-z0-9_]+", database):
            raise click.ClickException("MYSQL_DATABASE may contain only letters, numbers, and underscores.")
        connection = None
        try:
            connection = mysql.connector.connect(
                host=app.config["MYSQL_HOST"],
                port=app.config["MYSQL_PORT"],
                user=app.config["MYSQL_USER"],
                password=app.config["MYSQL_PASSWORD"],
                autocommit=True,
            )
            cursor = connection.cursor()
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{database}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            cursor.execute(f"USE `{database}`")
            schema_path = Path(app.root_path) / "schema.sql"
            statements = [
                statement.strip()
                for statement in schema_path.read_text(encoding="utf-8").split(";")
                if statement.strip()
            ]
            for statement in statements:
                normalized = statement.upper()
                if normalized.startswith("CREATE DATABASE IF NOT EXISTS") or normalized.startswith("USE SMART_QUIZ"):
                    continue
                cursor.execute(statement)
            cursor.execute("SHOW COLUMNS FROM user_answers LIKE 'correct_option_id_snapshot'")
            if not cursor.fetchone():
                cursor.execute(
                    "ALTER TABLE user_answers ADD COLUMN "
                    "correct_option_id_snapshot INT NULL AFTER correct_option_snapshot"
                )
            seed_sample_quiz(cursor)
        except Exception as exc:
            raise click.ClickException(f"Database initialization failed: {exc}") from exc
        finally:
            if connection is not None:
                connection.close()
        click.echo(f"Database '{database}' initialized with tables and default categories.")

    def seed_sample_quiz(cursor):
        questions = [
            ("What does print('Hello') do?", ["Reads keyboard input", "Displays Hello", "Creates a variable", "Starts a loop"], 1),
            ("Which Python type stores an ordered, changeable collection?", ["tuple", "str", "list", "bool"], 2),
            ("What is the result of len([4, 5, 6])?", ["2", "3", "4", "An error"], 1),
            ("Which operator raises a number to a power?", ["^", "**", "//", "%"], 1),
            ("Which keyword starts a function definition?", ["func", "function", "define", "def"], 3),
            ("What type of value does input() return by default?", ["str", "int", "bool", "list"], 0),
            ("Which value is the Boolean false value in Python?", ["false", "0", "None", "False"], 3),
            ("Which list method adds an item to the end?", ["append()", "add()", "push()", "insert_end()"], 0),
            ("What is the index of the first item in a Python list?", ["0", "1", "-1", "It has no index"], 0),
            ("Which brackets create a dictionary literal?", ["[]", "()", "{}", "<>"], 2),
        ]
        category_name = "Python Programming"
        quiz_title = "Python Basics - Starter Quiz"
        cursor.execute(
            "SELECT category_id FROM categories WHERE category_name = %s",
            (category_name,),
        )
        category = cursor.fetchone()
        if not category:
            raise click.ClickException("The Python Programming category is missing from the database.")
        category_id = category[0] if isinstance(category, tuple) else category["category_id"]
        cursor.execute(
            "SELECT quiz_id FROM quizzes WHERE category_id = %s AND quiz_title = %s",
            (category_id, quiz_title),
        )
        quiz = cursor.fetchone()
        if quiz:
            quiz_id = quiz[0] if isinstance(quiz, tuple) else quiz["quiz_id"]
            cursor.execute("SELECT COUNT(*) FROM questions WHERE quiz_id = %s", (quiz_id,))
            question_count = cursor.fetchone()
            question_count = question_count[0] if isinstance(question_count, tuple) else question_count["COUNT(*)"]
            if question_count:
                return
        else:
            cursor.execute(
                """INSERT INTO quizzes
                   (category_id, quiz_title, description, difficulty, duration,
                    total_questions, is_published)
                   VALUES (%s, %s, %s, 'Easy', 10, 0, 0)""",
                (category_id, quiz_title, "A friendly 10-question introduction to Python."),
            )
            quiz_id = cursor.lastrowid

        for question_text, options, correct_index in questions:
            cursor.execute(
                "INSERT INTO questions (quiz_id, question_text) VALUES (%s, %s)",
                (quiz_id, question_text),
            )
            question_id = cursor.lastrowid
            for index, option_text in enumerate(options):
                cursor.execute(
                    """INSERT INTO options (question_id, option_text, is_correct)
                       VALUES (%s, %s, %s)""",
                    (question_id, option_text, int(index == correct_index)),
                )
        cursor.execute(
            """UPDATE quizzes SET total_questions = %s, is_published = 1
               WHERE quiz_id = %s""",
            (len(questions), quiz_id),
        )

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", code=400, message=error.description), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template(
            "error.html", code=403, message="You do not have permission to access this page."
        ), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template(
            "error.html", code=404, message="The page you requested could not be found."
        ), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=app.config.get("DEBUG", False))
