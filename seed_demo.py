import os

from dotenv import load_dotenv

from library import Library

load_dotenv()


STUDENTS = [
    ("DEMO-S001", "Mimi Bekele", "DEMO-ALPHA-7"),
    ("DEMO-S002", "Daniel Tesfaye", "DEMO-BRAVO-8"),
    ("DEMO-S003", "Sara Alemu", "DEMO-CHARLIE-9"),
]

BOOKS = [
    ("DEMO-B001", "Introduction to Python Programming"),
    ("DEMO-B002", "Data Structures and Algorithms"),
    ("DEMO-B003", "Database Systems: A Practical Guide"),
    ("DEMO-B004", "Discrete Mathematics for Computing"),
    ("DEMO-B005", "Computer Networks: An Overview"),
    ("DEMO-B006", "Software Engineering Fundamentals"),
]


def main():
    library = Library(os.getenv("DATABASE_PATH", "library.db"))
    with library.connect() as db:
        db.executemany(
            "INSERT OR IGNORE INTO students(student_id, full_name, registration_code) VALUES (?, ?, ?)",
            STUDENTS,
        )
        db.executemany(
            "INSERT OR IGNORE INTO books(book_id, title) VALUES (?, ?)",
            BOOKS,
        )

    if not library.loans_for_student("DEMO-S001"):
        library.lend("DEMO-S001", "DEMO-B001")

    print("Demo data is ready.")
    print("Students and one-time registration codes:")
    for student_id, name, code in STUDENTS:
        student = library.student(student_id)
        print(f"  {student_id} — {name}: {code if student['registration_code'] else '(already registered)'}")
    print("Books:")
    for book_id, title in BOOKS:
        book = library.search_books(title)[0]
        status = "Available" if book["available"] else "On loan"
        print(f"  {book_id} — {title} ({status})")


if __name__ == "__main__":
    main()
