import os
import sqlite3
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "news.db"
ARTICLES_DIR = BASE_DIR / "articles"
ALLOWED_EXTENSIONS = {"txt"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    ARTICLES_DIR.mkdir(exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            filename TEXT NOT NULL,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(created_by) REFERENCES users(id)
        );
        """
    )

    admin_username = os.environ.get("ADMIN_USERNAME", "admin")
    admin_password = os.environ.get("ADMIN_PASSWORD", "Admin@123")
    reader_username = os.environ.get("READER_USERNAME", "reader")
    reader_password = os.environ.get("READER_PASSWORD", "Reader@123")

    db.execute(
        """
        INSERT OR IGNORE INTO users (username, password_hash, is_admin)
        VALUES (?, ?, 1)
        """,
        (admin_username, generate_password_hash(admin_password)),
    )
    db.execute(
        """
        INSERT OR IGNORE INTO users (username, password_hash, is_admin)
        VALUES (?, ?, 0)
        """,
        (reader_username, generate_password_hash(reader_password)),
    )
    db.commit()
    db.close()


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        if not g.user["is_admin"]:
            flash("Only admin users can access this section.")
            return redirect(url_for("index"))
        return view(*args, **kwargs)

    return wrapped


@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


@app.route("/")
def home():
    if g.user:
        return redirect(url_for("index"))
    return redirect(url_for("login"))


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Username and password are required.")
            return render_template("signup.html")

        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 0)",
                (username, generate_password_hash(password)),
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash("Username already exists.")
            return render_template("signup.html")

        flash("Account created. Please log in.")
        return redirect(url_for("login"))

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid username or password.")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


@app.route("/news")
@login_required
def index():
    articles = get_db().execute(
        """
        SELECT a.*, u.username AS author
        FROM articles a
        JOIN users u ON a.created_by = u.id
        ORDER BY a.updated_at DESC
        """
    ).fetchall()
    return render_template("index.html", articles=articles)


@app.route("/news/<int:article_id>")
@login_required
def view_article(article_id: int):
    article = get_db().execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
    if article is None:
        flash("Article not found.")
        return redirect(url_for("index"))

    article_path = ARTICLES_DIR / article["filename"]
    if not article_path.exists():
        flash("Article file is missing on disk.")
        return redirect(url_for("index"))

    content = article_path.read_text(encoding="utf-8")
    return render_template("article.html", article=article, content=content)


@app.route("/admin/upload", methods=["GET", "POST"])
@admin_required
def upload_article():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        file = request.files.get("article_file")

        if not title:
            flash("Title is required.")
            return render_template("upload.html")
        if file is None or file.filename == "":
            flash("Please select a .txt file to upload.")
            return render_template("upload.html")
        if not allowed_file(file.filename):
            flash("Only .txt files are allowed.")
            return render_template("upload.html")

        safe_filename = secure_filename(file.filename)
        stem, ext = os.path.splitext(safe_filename)
        final_name = f"{stem}_{os.urandom(4).hex()}{ext}"
        file_path = ARTICLES_DIR / final_name
        file.save(file_path)

        db = get_db()
        db.execute(
            "INSERT INTO articles (title, filename, created_by) VALUES (?, ?, ?)",
            (title, final_name, g.user["id"]),
        )
        db.commit()
        flash("Article uploaded successfully.")
        return redirect(url_for("index"))

    return render_template("upload.html")


@app.route("/admin/news/<int:article_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_article(article_id: int):
    db = get_db()
    article = db.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
    if article is None:
        flash("Article not found.")
        return redirect(url_for("index"))

    article_path = ARTICLES_DIR / article["filename"]
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "")

        if not title:
            flash("Title is required.")
            return render_template("edit.html", article=article, content=content)

        article_path.write_text(content, encoding="utf-8")
        db.execute(
            "UPDATE articles SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (title, article_id),
        )
        db.commit()
        flash("Article updated.")
        return redirect(url_for("view_article", article_id=article_id))

    content = article_path.read_text(encoding="utf-8") if article_path.exists() else ""
    return render_template("edit.html", article=article, content=content)


@app.route("/admin/news/<int:article_id>/delete", methods=["POST"])
@admin_required
def delete_article(article_id: int):
    db = get_db()
    article = db.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
    if article is None:
        flash("Article not found.")
        return redirect(url_for("index"))

    article_path = ARTICLES_DIR / article["filename"]
    if article_path.exists():
        article_path.unlink()

    db.execute("DELETE FROM articles WHERE id = ?", (article_id,))
    db.commit()
    flash("Article deleted.")
    return redirect(url_for("index"))


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
