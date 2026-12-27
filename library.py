from datetime import datetime, timedelta
import sqlite3
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Africa/Addis_Ababa")


def now_local():
    return datetime.now(TZ)


def as_datetime(value):
    return datetime.fromisoformat(value).astimezone(TZ)


class Library:
    def __init__(self, db_path="library.db"):
        self.db_path = str(db_path)
        self.initialize()

    def connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def initialize(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS students (
                    student_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    registration_code TEXT,
                    telegram_id INTEGER UNIQUE,
                    score INTEGER NOT NULL DEFAULT 50 CHECK(score BETWEEN 0 AND 100)
                );
                CREATE TABLE IF NOT EXISTS books (
                    book_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS loans (
                    loan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id TEXT NOT NULL REFERENCES students(student_id),
                    book_id TEXT NOT NULL REFERENCES books(book_id),
                    borrowed_at TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    returned_at TEXT
                );
                CREATE INDEX IF NOT EXISTS loans_active_idx ON loans(returned_at, due_at);
            """)

    @staticmethod
    def book_limit(score):
        if score < 40:
            return 1
        if score < 70:
            return 2
        return 4

    def add_student(self, student_id, full_name, code):
        with self.connect() as db:
            db.execute("INSERT INTO students(student_id, full_name, registration_code) VALUES (?, ?, ?)",
                       (student_id, full_name, code))

    def register(self, student_id, code, telegram_id):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT registration_code, telegram_id FROM students WHERE student_id=?", (student_id,)).fetchone()
            if row is None:
                raise ValueError("Student ID was not found. Ask a librarian to add you.")
            if row["telegram_id"] is not None:
                raise ValueError("This student is already linked to a Telegram account.")
            if row["registration_code"] != code:
                raise ValueError("That registration code is incorrect.")
            try:
                db.execute("UPDATE students SET telegram_id=?, registration_code=NULL WHERE student_id=?",
                           (telegram_id, student_id))
            except sqlite3.IntegrityError as exc:
                raise ValueError("This Telegram account is already linked to another student.") from exc
        return self.student(student_id)

    def student(self, student_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM students WHERE student_id=?", (student_id,)).fetchone()
        if row is None:
            raise ValueError("Student ID was not found.")
        return dict(row)

    def student_for_telegram(self, telegram_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM students WHERE telegram_id=?", (telegram_id,)).fetchone()
        return dict(row) if row else None

    def add_book(self, book_id, title):
        with self.connect() as db:
            db.execute("INSERT INTO books(book_id, title) VALUES (?, ?)", (book_id, title))

    def search_books(self, title):
        with self.connect() as db:
            rows = db.execute("""SELECT b.book_id, b.title,
                CASE WHEN l.loan_id IS NULL THEN 1 ELSE 0 END AS available
                FROM books b LEFT JOIN loans l ON l.book_id=b.book_id AND l.returned_at IS NULL
                WHERE b.title LIKE ? COLLATE NOCASE ORDER BY b.title, b.book_id""", (f"%{title}%",)).fetchall()
        return [dict(row) for row in rows]

    def lend(self, student_id, book_id, *, borrowed_at=None, due_at=None):
        borrowed_at = borrowed_at or now_local()
        due_at = due_at or (borrowed_at + timedelta(days=7))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            student = db.execute("SELECT * FROM students WHERE student_id=?", (student_id,)).fetchone()
            if student is None:
                raise ValueError("Student ID was not found.")
            book = db.execute("SELECT * FROM books WHERE book_id=?", (book_id,)).fetchone()
            if book is None:
                raise ValueError("Book ID was not found.")
            if db.execute("SELECT 1 FROM loans WHERE book_id=? AND returned_at IS NULL", (book_id,)).fetchone():
                raise ValueError("This book is already out.")
            active = db.execute("SELECT due_at FROM loans WHERE student_id=? AND returned_at IS NULL", (student_id,)).fetchall()
            current = now_local()
            if any(as_datetime(row["due_at"]) < current for row in active):
                raise ValueError("This student has an overdue book and cannot borrow another.")
            limit = self.book_limit(student["score"])
            if len(active) >= limit:
                raise ValueError(f"This student has reached their {limit}-book limit (score {student['score']}).")
            db.execute("INSERT INTO loans(student_id, book_id, borrowed_at, due_at) VALUES (?, ?, ?, ?)",
                       (student_id, book_id, borrowed_at.isoformat(), due_at.isoformat()))
        return {"student": dict(student), "book": dict(book), "due_at": due_at}

    def return_book(self, book_id, *, returned_at=None):
        returned_at = returned_at or now_local()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT l.*, s.full_name, s.telegram_id, s.score, b.title
                FROM loans l JOIN students s ON s.student_id=l.student_id
                JOIN books b ON b.book_id=l.book_id
                WHERE l.book_id=? AND l.returned_at IS NULL""", (book_id,)).fetchone()
            if row is None:
                raise ValueError("This book is not currently on loan.")
            on_time = returned_at <= as_datetime(row["due_at"])
            change = 10 if on_time else -15
            score = max(0, min(100, row["score"] + change))
            db.execute("UPDATE loans SET returned_at=? WHERE loan_id=?", (returned_at.isoformat(), row["loan_id"]))
            db.execute("UPDATE students SET score=? WHERE student_id=?", (score, row["student_id"]))
        return {**dict(row), "score": score, "change": change, "on_time": on_time, "returned_at": returned_at}

    def loans_for_student(self, student_id):
        with self.connect() as db:
            rows = db.execute("""SELECT l.*, b.title FROM loans l JOIN books b USING(book_id)
                WHERE l.student_id=? AND l.returned_at IS NULL ORDER BY l.due_at""", (student_id,)).fetchall()
        return [dict(row) for row in rows]

    def overdue(self, *, at=None):
        at = at or now_local()
        with self.connect() as db:
            rows = db.execute("""SELECT l.*, s.full_name, s.telegram_id, b.title
                FROM loans l JOIN students s USING(student_id) JOIN books b USING(book_id)
                WHERE l.returned_at IS NULL AND l.due_at < ? ORDER BY l.due_at""", (at.isoformat(),)).fetchall()
        return [dict(row) for row in rows]

    def reminder_loans(self, *, at=None):
        at = at or now_local()
        tomorrow = at.date() + timedelta(days=1)
        with self.connect() as db:
            rows = db.execute("""SELECT l.*, s.full_name, s.telegram_id, b.title
                FROM loans l JOIN students s USING(student_id) JOIN books b USING(book_id)
                WHERE l.returned_at IS NULL AND s.telegram_id IS NOT NULL""").fetchall()
        selected = []
        for row in rows:
            due = as_datetime(row["due_at"])
            if due.date() <= tomorrow:
                selected.append({**dict(row), "reminder_kind": "overdue" if due < at and due.date() < at.date() else
                                 ("due today" if due.date() == at.date() else "due tomorrow")})
        return selected

    def make_overdue(self, student_id, book_id):
        borrowed = now_local() - timedelta(days=8)
        due = now_local() - timedelta(days=1)
        return self.lend(student_id, book_id, borrowed_at=borrowed, due_at=due)
