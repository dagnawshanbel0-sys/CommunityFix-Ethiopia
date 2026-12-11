import os
import sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database" / "communityfix.db"
UPLOAD_FOLDER = BASE_DIR / "uploads"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-development-secret-key")
app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB

CATEGORIES = [
    "Road Damage", "Water Supply", "Electricity", "Streetlight",
    "Waste Management", "Drainage", "Public Facility", "Other"
]
STATUSES = ["Submitted", "Under Review", "In Progress", "Resolved", "Rejected"]
DEPARTMENTS = ["Roads Department", "Water Department", "Electricity Department",
               "Sanitation Department", "Public Works Department", "Other"]


def get_db():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    with get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'resident',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                location TEXT NOT NULL,
                image_filename TEXT,
                status TEXT NOT NULL DEFAULT 'Submitted',
                department TEXT,
                admin_note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
        """)
        admin = db.execute("SELECT id FROM users WHERE email = ?", ("admin@communityfix.local",)).fetchone()
        if not admin:
            db.execute(
                "INSERT INTO users (name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
                ("CommunityFix Admin", "admin@communityfix.local",
                 generate_password_hash("Admin123!"), "admin", datetime.now().isoformat(timespec="seconds"))
            )


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Administrator access is required.", "danger")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapped


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.context_processor
def inject_globals():
    return {"categories": CATEGORIES, "statuses": STATUSES, "departments": DEPARTMENTS}


@app.route("/")
def index():
    with get_db() as db:
        counts = {
            "total": db.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
            "resolved": db.execute("SELECT COUNT(*) FROM reports WHERE status='Resolved'").fetchone()[0],
            "in_progress": db.execute("SELECT COUNT(*) FROM reports WHERE status='In Progress'").fetchone()[0],
        }
    return render_template("index.html", counts=counts)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter your name, a valid email, and a password of at least 8 characters.", "danger")
            return render_template("register.html")
        try:
            with get_db() as db:
                db.execute(
                    "INSERT INTO users (name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
                    (name, email, generate_password_hash(password), "resident",
                     datetime.now().isoformat(timespec="seconds"))
                )
            flash("Your account was created. Please sign in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("An account with that email already exists.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    with get_db() as db:
        if session.get("role") == "admin":
            return redirect(url_for("admin_dashboard"))
        reports = db.execute(
            "SELECT * FROM reports WHERE user_id=? ORDER BY created_at DESC",
            (session["user_id"],)
        ).fetchall()
    return render_template("dashboard.html", reports=reports)


@app.route("/report/new", methods=["GET", "POST"])
@login_required
def new_report():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "")
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        image = request.files.get("image")
        if not title or category not in CATEGORIES or not description or not location:
            flash("Please complete all required fields and choose a valid category.", "danger")
            return render_template("report_form.html", report=None)
        filename = None
        if image and image.filename:
            if not allowed_file(image.filename):
                flash("Upload an image file (PNG, JPG, JPEG, GIF or WEBP).", "danger")
                return render_template("report_form.html", report=None)
            safe_name = secure_filename(image.filename)
            filename = f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{safe_name}"
            UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
            image.save(UPLOAD_FOLDER / filename)
        now = datetime.now().isoformat(timespec="seconds")
        with get_db() as db:
            db.execute("""
                INSERT INTO reports
                (user_id,title,category,description,location,image_filename,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,'Submitted',?,?)
            """, (session["user_id"], title, category, description, location, filename, now, now))
        flash("Your community issue has been submitted successfully.", "success")
        return redirect(url_for("dashboard"))
    return render_template("report_form.html", report=None)


@app.route("/report/<int:report_id>")
@login_required
def report_detail(report_id):
    with get_db() as db:
        report = db.execute("""
            SELECT reports.*, users.name AS resident_name, users.email AS resident_email
            FROM reports JOIN users ON users.id=reports.user_id WHERE reports.id=?
        """, (report_id,)).fetchone()
    if not report:
        flash("Report not found.", "danger")
        return redirect(url_for("admin_dashboard" if session.get("role") == "admin" else "dashboard"))
    if session.get("role") != "admin" and report["user_id"] != session["user_id"]:
        flash("You cannot view another resident's report.", "danger")
        return redirect(url_for("dashboard"))
    return render_template("report_detail.html", report=report)


@app.route("/admin")
@admin_required
def admin_dashboard():
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    sql = """SELECT reports.*, users.name AS resident_name
             FROM reports JOIN users ON users.id=reports.user_id WHERE 1=1"""
    params = []
    if query:
        sql += " AND (reports.title LIKE ? OR reports.location LIKE ? OR users.name LIKE ?)"
        params.extend([f"%{query}%"] * 3)
    if status in STATUSES:
        sql += " AND reports.status=?"
        params.append(status)
    sql += " ORDER BY reports.created_at DESC"
    with get_db() as db:
        reports = db.execute(sql, params).fetchall()
        stats = {
            "total": db.execute("SELECT COUNT(*) FROM reports").fetchone()[0],
            "submitted": db.execute("SELECT COUNT(*) FROM reports WHERE status='Submitted'").fetchone()[0],
            "progress": db.execute("SELECT COUNT(*) FROM reports WHERE status='In Progress'").fetchone()[0],
            "resolved": db.execute("SELECT COUNT(*) FROM reports WHERE status='Resolved'").fetchone()[0],
        }
    return render_template("admin.html", reports=reports, stats=stats, q=query, selected_status=status)


@app.route("/admin/report/<int:report_id>/update", methods=["POST"])
@admin_required
def update_report(report_id):
    status = request.form.get("status", "")
    department = request.form.get("department", "").strip()
    note = request.form.get("admin_note", "").strip()
    if status not in STATUSES or (department and department not in DEPARTMENTS):
        flash("Invalid status or department selection.", "danger")
        return redirect(url_for("report_detail", report_id=report_id))
    with get_db() as db:
        exists = db.execute("SELECT id FROM reports WHERE id=?", (report_id,)).fetchone()
        if not exists:
            flash("Report not found.", "danger")
            return redirect(url_for("admin_dashboard"))
        db.execute("""
            UPDATE reports SET status=?, department=?, admin_note=?, updated_at=? WHERE id=?
        """, (status, department or None, note or None,
              datetime.now().isoformat(timespec="seconds"), report_id))
    flash("Report details updated successfully.", "success")
    return redirect(url_for("report_detail", report_id=report_id))


@app.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.errorhandler(413)
def file_too_large(_error):
    flash("The image is too large. Maximum upload size is 5 MB.", "danger")
    return redirect(url_for("new_report"))


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    UPLOAD_FOLDER.mkdir(exist_ok=True)
    init_db()
    app.run(debug=True)
