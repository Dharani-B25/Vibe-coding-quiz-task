<<<<<<< HEAD
# Quizly — Smart Quiz Application

A responsive Flask and MySQL quiz app with learner accounts, timed multiple-choice quizzes, instant results, performance summaries, and an administrator quiz builder.

## Requirements

- Python 3.10+
- MySQL 8.0+
- A modern browser

## 1. Create a database and install the app

From this project folder, create and activate a virtual environment in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Set the MySQL connection settings in PowerShell first. These are read from environment variables; the database password is not stored in the source files:

```powershell
$env:MYSQL_HOST = "localhost"
$env:MYSQL_PORT = "3306"
$env:MYSQL_USER = "root"
$env:MYSQL_PASSWORD = "your-mysql-password"
$env:MYSQL_DATABASE = "smart_quiz"
$env:SECRET_KEY = "replace-with-a-long-random-secret"
```

`SECRET_KEY` is required for a stable, secure deployment. If it is omitted, the app generates a random key when it starts; sessions will expire when the process restarts.

## 2. Initialize the database and create the administrator

Initialize the schema and default quiz categories. This command does not require the MySQL CLI to be on PATH:

```powershell
python -m flask --app app init-db
```

```powershell
python -m flask --app app create-admin
```

Create the administrator account when prompted, then start the app:

```powershell
python -m flask --app app run --debug
```

Open `http://127.0.0.1:5000`. Use the administrator account to open **Admin** and create a quiz:

1. Add or select a category.
2. Create a quiz draft.
3. Add questions with four options and mark one correct answer.
4. Save the quiz settings and select **Published and visible to learners**.

Learners can register, browse published quizzes, take a timed quiz, and review their result and answer explanations.

## Project map

- `app.py` creates the Flask app, registers routes, validates CSRF tokens, and provides the `create-admin` command.
- `config.py` reads the MySQL and session settings from environment variables.
- `schema.sql` creates the database tables and seeds the eight requested topic categories.
- `database/db_connection.py` provides parameterized MySQL query helpers.
- `routes/auth.py` handles registration, login/logout, profiles, dashboard, and history.
- `routes/quiz.py` handles quiz browsing, attempt creation, timers, and server-side scoring.
- `routes/result.py` displays completed results and answer reviews.
- `routes/admin.py` manages categories, quizzes, questions, users, and results.
- `templates/` contains the responsive Bootstrap pages; `static/css/style.css` and `static/js/quiz.js` provide styling and quiz navigation/timer behavior.

## Security and behavior

- Passwords use Werkzeug's salted password hashing; plaintext passwords are never saved.
- All quiz grading and option-to-question checks happen on the server. Correct answers are not sent to the quiz page.
- Each attempt is persisted as `in_progress` and can be completed only once. The server calculates the elapsed time and score on submission; the browser countdown is only a convenience.
- Answer text and correctness are snapshotted when an attempt is submitted, so later question edits/deletions do not change completed result reviews.
- `flask --app app init-db` seeds a published Python Basics quiz with 10 beginner questions when it is not already present.
- Each answer is checked on the server when selected and saved once. Correct answers show green feedback; wrong answers show red feedback and the right answer.
- Database values are passed as SQL parameters. Mutating forms require a session CSRF token.
- Admin routes check the authenticated user's role. Configure HTTPS and set `SESSION_COOKIE_SECURE=1` behind HTTPS in production.
- Passing is set to 60% in the result view. Adjust that threshold in `templates/result.html` if your course uses a different rule.

## Development phases

1. **Foundation and authentication:** schema, database settings, registration, login/logout, and profile.
2. **Quiz authoring and attempts:** categories, admin quiz builder, question navigation, option randomization, and timer.
3. **Results and tracking:** server-side grading, answer review, history, dashboard statistics, and topic performance.
4. **Operations and verification:** create the admin account, publish sample quizzes, and exercise the workflows below.

## Manual verification checklist

- Register a learner, log in, update the display name, and log out.
- As admin, add a quiz with four-option questions, edit/delete a question, and publish it.
- As learner, take the quiz, navigate backwards and forwards, leave an answer blank, and confirm the countdown submits at zero.
- Verify the score and answer review, then confirm the attempt appears in history and dashboard topic performance.
- Try visiting `/admin/` as a learner and confirm access is denied.
- Verify MySQL is running and database environment variables are set before launching Flask.

=======
# Vibe-coding-quiz-task
>>>>>>> d1d7f999deaf97d6e9adcee200337d73445a8ed1
