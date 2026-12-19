import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from app import create_app


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = self.app.test_client()

    def test_auth_pages_render_and_include_csrf_token(self):
        for path in ("/login", "/register"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'name="_csrf_token"', response.data)

    def test_application_stylesheet_is_served_and_linked(self):
        response = self.client.get("/static/css/style.css?v=3")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b".welcome-banner", response.data)
        self.assertIn(b".answer-option.is-wrong", response.data)
        response.close()
        self.assertIn(b"css/style.css?v=3", self.client.get("/login").data)

    def test_mutation_without_csrf_token_is_rejected(self):
        response = self.client.post("/login", data={"email": "learner@example.com"})
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"security token", response.data)

    def test_quiz_pages_require_authentication(self):
        self.assertEqual(self.client.get("/categories").status_code, 302)
        self.assertEqual(self.client.get("/history").status_code, 302)

    def test_non_admin_cannot_open_admin_panel(self):
        with self.client.session_transaction() as state:
            state["user_id"] = 20
            state["role"] = "user"
        self.assertEqual(self.client.get("/admin/").status_code, 403)

    @patch("routes.auth.query_all")
    @patch("routes.auth.query_one")
    def test_dashboard_renders_stats_and_category_performance(self, query_one, query_all):
        query_one.side_effect = [
            {"completed": 2, "average_score": 70.0, "best_score": 90.0},
            {"total": 3},
        ]
        query_all.side_effect = [
            [],
            [{"category_name": "Python Programming", "attempts": 2,
              "average_score": 70.0, "best_score": 90.0}],
        ]
        with self.client.session_transaction() as state:
            state.update(user_id=20, username="Learner", role="user")
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Performance by topic", response.data)
        self.assertIn(b"Python Programming", response.data)

    @patch("routes.quiz.query_all")
    def test_category_page_renders_published_quiz(self, query_all):
        query_all.side_effect = [
            [{"category_id": 1, "category_name": "Python Programming", "quiz_count": 1}],
            [{"quiz_id": 7, "quiz_title": "Python basics", "description": "A first quiz",
              "difficulty": "Easy", "duration": 5, "total_questions": 2,
              "category_id": 1, "category_name": "Python Programming"}],
        ]
        with self.client.session_transaction() as state:
            state.update(user_id=20, username="Learner", role="user")
        response = self.client.get("/categories")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Python basics", response.data)
        self.assertIn(b"2 questions", response.data)

    @patch("routes.quiz.query_all")
    @patch("routes.quiz.query_one")
    def test_quiz_page_renders_server_saved_feedback(self, query_one, query_all):
        query_one.return_value = {
            "attempt_id": 8, "user_id": 20, "quiz_id": 7, "total_questions": 2,
            "quiz_title": "Python basics", "duration": 10, "elapsed_seconds": 15,
        }
        query_all.side_effect = [
            [{"question_id": 1, "question_text": "Which keyword defines a function?"},
             {"question_id": 2, "question_text": "Which type stores text?"}],
            [{"question_id": 1, "selected_option_id": 12, "selected_option_snapshot": "func",
              "correct_option_snapshot": "def", "correct_option_id_snapshot": 11,
              "is_correct": 0}],
            [{"option_id": 11, "option_text": "def"}, {"option_id": 12, "option_text": "func"}],
            [{"option_id": 21, "option_text": "str"}, {"option_id": 22, "option_text": "int"}],
        ]
        with self.client.session_transaction() as state:
            state.update(user_id=20, username="Learner", role="user")
        response = self.client.get("/attempt/8")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Incorrect.", response.data)
        self.assertIn(b"Correct answer:", response.data)
        self.assertIn(b"is-wrong", response.data)
        self.assertIn(b"is-correct", response.data)

    @patch("routes.admin.get_db_connection")
    @patch("routes.admin.query_one", return_value={"category_id": 1})
    def test_admin_can_create_quiz_draft(self, query_one, get_connection):
        cursor = MagicMock()
        cursor.lastrowid = 44
        connection = MagicMock()
        connection.cursor.return_value = cursor
        get_connection.return_value = connection
        with self.client.session_transaction() as state:
            state.update(user_id=1, username="Admin", role="admin", _csrf_token="test-token")
        response = self.client.post(
            "/admin/quizzes",
            data={
                "_csrf_token": "test-token",
                "quiz_title": "Python basics",
                "description": "A starter quiz",
                "category_id": "1",
                "difficulty": "Easy",
                "duration": "10",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/quizzes/44/edit"))
        connection.commit.assert_called_once()

    @patch("routes.result.query_all")
    @patch("routes.result.query_one")
    def test_completed_result_uses_saved_answer_snapshots(self, query_one, query_all):
        query_one.return_value = {
            "attempt_id": 8, "user_id": 20, "score": 1, "total_questions": 2,
            "percentage": 50.0, "time_taken": 61, "attempted_at": datetime(2026, 1, 1),
            "quiz_id": 7, "quiz_title": "Python basics", "duration": 5,
            "category_name": "Python Programming",
        }
        query_all.return_value = [
            {"question_text": "What is Python?", "selected_option": "A language",
             "correct_option": "A language", "is_correct": 1},
            {"question_text": "Unanswered question", "selected_option": None,
             "correct_option": "Correct choice", "is_correct": 0},
        ]
        with self.client.session_transaction() as state:
            state.update(user_id=20, username="Learner", role="user")
        response = self.client.get("/attempt/8/result")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"50%", response.data)
        self.assertIn(b"Correct choice", response.data)
        self.assertIn(b"Unanswered", response.data)

    @patch("routes.quiz.get_db_connection")
    def test_quiz_submission_scores_only_persisted_server_checked_answers(self, get_connection):
        class FakeCursor:
            def __init__(self):
                self.sql = ""
                self.params = ()
                self.attempt_update = None

            def execute(self, sql, params=()):
                self.sql, self.params = sql, params
                if "UPDATE quiz_attempts" in sql:
                    self.attempt_update = params

            def fetchone(self):
                if "FOR UPDATE" in self.sql:
                    return {"attempt_id": 8, "user_id": 20, "quiz_id": 7,
                            "total_questions": 2, "duration": 10, "elapsed_seconds": 30}
                if "SELECT selected_option_id, is_correct" in self.sql:
                    question_id = self.params[1]
                    return {"selected_option_id": 11 if question_id == 1 else 22,
                            "is_correct": question_id == 1}
                return None

            def fetchall(self):
                if "SELECT question_id FROM questions" in self.sql:
                    return [{"question_id": 1}, {"question_id": 2}]
                return []

        cursor = FakeCursor()
        connection = MagicMock()
        connection.cursor.return_value = cursor
        get_connection.return_value = connection
        with self.client.session_transaction() as state:
            state.update(user_id=20, username="Learner", role="user", _csrf_token="test-token")
        response = self.client.post(
            "/attempt/8/submit",
            data={"_csrf_token": "test-token", "question_1": "not-a-server-checked-answer"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(cursor.attempt_update[:3], (1, 2, 50.0))
        connection.commit.assert_called_once()

    @patch("app.mysql.connector.connect")
    def test_init_db_creates_database_and_executes_schema(self, connect):
        class FakeCursor:
            def __init__(self):
                self.sql = ""
                self.params = ()
                self.lastrowid = 0
                self.executed = []
                self.question_inserts = 0
                self.option_inserts = 0

            def execute(self, sql, params=()):
                self.sql, self.params = sql, params
                self.executed.append(sql)
                if "INSERT INTO quizzes" in sql:
                    self.lastrowid = 50
                elif "INSERT INTO questions" in sql:
                    self.lastrowid += 1
                    self.question_inserts += 1
                elif "INSERT INTO options" in sql:
                    self.option_inserts += 1

            def fetchone(self):
                if "SHOW COLUMNS" in self.sql:
                    return None
                if "SELECT category_id FROM categories" in self.sql:
                    return (1,)
                if "SELECT quiz_id FROM quizzes" in self.sql:
                    return None
                if "SELECT COUNT(*) FROM questions" in self.sql:
                    return (0,)
                return None

        cursor = FakeCursor()
        connection = MagicMock()
        connection.cursor.return_value = cursor
        connect.return_value = connection

        result = self.app.test_cli_runner().invoke(args=["init-db"])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("initialized", result.output)
        self.assertTrue(any("CREATE DATABASE IF NOT EXISTS `smart_quiz`" in sql for sql in cursor.executed))
        self.assertTrue(any("CREATE TABLE IF NOT EXISTS users" in sql for sql in cursor.executed))
        self.assertTrue(any("INSERT IGNORE INTO categories" in sql for sql in cursor.executed))
        self.assertEqual(cursor.question_inserts, 10)
        self.assertEqual(cursor.option_inserts, 40)
        self.assertTrue(any("UPDATE quizzes SET total_questions = %s, is_published = 1" in sql
                            for sql in cursor.executed))
        connection.close.assert_called_once()

    @patch("app.mysql.connector.connect")
    def test_init_db_rejects_unsafe_database_name(self, connect):
        self.app.config["MYSQL_DATABASE"] = "quiz; DROP DATABASE mysql"
        result = self.app.test_cli_runner().invoke(args=["init-db"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("letters, numbers, and underscores", result.output)
        connect.assert_not_called()

    @patch("routes.quiz.get_db_connection")
    def test_answer_feedback_is_server_checked_and_one_attempt_per_question(self, get_connection):
        options = [
            {"question_text": "What is 2 + 2?", "option_id": 11, "option_text": "4", "is_correct": 1},
            {"question_text": "What is 2 + 2?", "option_id": 12, "option_text": "5", "is_correct": 0},
            {"question_text": "What is 2 + 2?", "option_id": 13, "option_text": "6", "is_correct": 0},
            {"question_text": "What is 2 + 2?", "option_id": 14, "option_text": "7", "is_correct": 0},
        ]

        class FakeCursor:
            def __init__(self):
                self.sql = ""
                self.params = ()
                self.saved = None
                self.inserts = 0

            def execute(self, sql, params=()):
                self.sql, self.params = sql, params
                if "INSERT INTO user_answers" in sql:
                    self.inserts += 1
                    self.saved = {
                        "selected_option_id": params[2],
                        "selected_option_snapshot": params[4],
                        "correct_option_snapshot": params[5],
                        "correct_option_id_snapshot": params[6],
                        "is_correct": params[7],
                    }

            def fetchone(self):
                if "FOR UPDATE" in self.sql:
                    return {"user_id": 20, "quiz_id": 7, "duration": 10, "elapsed_seconds": 10}
                if "FROM user_answers" in self.sql:
                    return self.saved
                return None

            def fetchall(self):
                if "FROM questions q JOIN options" in self.sql:
                    return options
                return []

        cursor = FakeCursor()
        connection = MagicMock()
        connection.cursor.return_value = cursor
        get_connection.return_value = connection
        with self.client.session_transaction() as state:
            state.update(user_id=20, username="Learner", role="user", _csrf_token="test-token")

        wrong = self.client.post(
            "/attempt/8/answer",
            json={"question_id": 1, "option_id": 12},
            headers={"X-CSRF-Token": "test-token"},
        )
        self.assertEqual(wrong.status_code, 200)
        self.assertFalse(wrong.json["is_correct"])
        self.assertEqual(wrong.json["correct_option"], "4")
        self.assertEqual(wrong.json["selected_option_id"], 12)

        changed_answer = self.client.post(
            "/attempt/8/answer",
            json={"question_id": 1, "option_id": 11},
            headers={"X-CSRF-Token": "test-token"},
        )
        self.assertEqual(changed_answer.status_code, 200)
        self.assertFalse(changed_answer.json["is_correct"])
        self.assertEqual(changed_answer.json["selected_option_id"], 12)
        self.assertEqual(cursor.inserts, 1)


if __name__ == "__main__":
    unittest.main()
