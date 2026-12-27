import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from library import Library, now_local


class LibraryRulesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.lib = Library(Path(self.temp.name) / "test.db")
        self.lib.add_student("S1", "A Student", "code1")
        self.lib.register("S1", "code1", 1234)
        for number in range(1, 7):
            self.lib.add_book(f"B{number}", f"Book {number}")

    def tearDown(self):
        self.temp.cleanup()

    def test_loan_due_seven_days_and_book_becomes_unavailable(self):
        before = now_local()
        loan = self.lib.lend("S1", "B1")
        after = now_local()
        self.assertGreaterEqual(loan["due_at"], before + timedelta(days=7))
        self.assertLessEqual(loan["due_at"], after + timedelta(days=7))
        self.assertFalse(self.lib.search_books("Book 1")[0]["available"])
        with self.assertRaisesRegex(ValueError, "already out"):
            self.lib.lend("S1", "B1")

    def test_on_time_return_adds_ten_and_caps_at_100(self):
        self.lib.lend("S1", "B1")
        result = self.lib.return_book("B1")
        self.assertTrue(result["on_time"])
        self.assertEqual(result["score"], 60)
        with self.lib.connect() as db:
            db.execute("UPDATE students SET score=100 WHERE student_id='S1'")
        self.lib.lend("S1", "B2")
        self.assertEqual(self.lib.return_book("B2")["score"], 100)

    def test_late_return_subtracts_fifteen_and_floors_at_zero(self):
        now = now_local()
        self.lib.lend("S1", "B1", borrowed_at=now - timedelta(days=8), due_at=now - timedelta(days=1))
        result = self.lib.return_book("B1", returned_at=now)
        self.assertFalse(result["on_time"])
        self.assertEqual(result["score"], 35)
        with self.lib.connect() as db:
            db.execute("UPDATE students SET score=5 WHERE student_id='S1'")
        now = now_local()
        self.lib.lend("S1", "B2", borrowed_at=now - timedelta(days=8), due_at=now - timedelta(days=1))
        self.assertEqual(self.lib.return_book("B2", returned_at=now)["score"], 0)

    def test_score_sets_borrowing_limits(self):
        self.assertEqual([self.lib.book_limit(n) for n in (0, 39, 40, 69, 70, 100)], [1, 1, 2, 2, 4, 4])
        self.lib.lend("S1", "B1")
        self.lib.lend("S1", "B2")
        with self.assertRaisesRegex(ValueError, "2-book limit"):
            self.lib.lend("S1", "B3")

    def test_overdue_student_cannot_borrow_more(self):
        now = now_local()
        self.lib.lend("S1", "B1", borrowed_at=now - timedelta(days=8), due_at=now - timedelta(days=1))
        with self.assertRaisesRegex(ValueError, "overdue book"):
            self.lib.lend("S1", "B2")

    def test_reminders_include_tomorrow_today_and_overdue_for_registered_student(self):
        now = now_local()
        with self.lib.connect() as db:
            for book_id, borrowed, due in (
                ("B1", now, now + timedelta(days=1)),
                ("B2", now - timedelta(days=7), now),
                ("B3", now - timedelta(days=8), now - timedelta(days=1)),
            ):
                db.execute("INSERT INTO loans(student_id, book_id, borrowed_at, due_at) VALUES (?, ?, ?, ?)",
                           ("S1", book_id, borrowed.isoformat(), due.isoformat()))
        reminders = self.lib.reminder_loans(at=now)
        self.assertEqual({item["reminder_kind"] for item in reminders}, {"due tomorrow", "due today", "overdue"})


if __name__ == "__main__":
    unittest.main()
