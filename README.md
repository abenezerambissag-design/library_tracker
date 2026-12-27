# Library bot

This is a Telegram bot for keeping track of library books. It saves data in a SQLite file called `library.db`.

## Run it on Windows

Install Python 3.10 or newer. Open Command Prompt in this folder and run:

```bat
py -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
```

Copy `.env.example` to `.env`. Put the bot token and librarian Telegram ID in `.env`, then start the bot:

```bat
py bot.py
```

Use `/myid` in Telegram to find your Telegram ID. If there is more than one librarian, separate their IDs with commas. Keep `.env` private.

## Commands

| Command | Who can use it | Example |
| --- | --- | --- |
| `/start`, `/help` | Anyone | `/help` |
| `/myid` | Anyone | `/myid` |
| `/addstudent` | Librarian | `/addstudent S1 Ada Lovelace` |
| `/addbook` | Librarian | `/addbook B1 Python Basics` |
| `/lend` | Librarian | `/lend S1 B1` |
| `/return` | Librarian | `/return B1` |
| `/overdue` | Librarian | `/overdue` |
| `/register` | Student | `/register S1 CODE` |
| `/search` | Anyone | `/search Python` |
| `/mybooks` | Registered student | `/mybooks` |
| `/score` | Registered student | `/score` |
| `/demooverdue` | Librarian | `/demooverdue S1 B1` |
| `/sendreminders` | Librarian | `/sendreminders` |

`/addstudent` prints a one-time code. The student uses it with `/register` to connect their Telegram account.

## Rules

- Each book ID is one copy. A loan lasts 7 days.
- New students start with 50 points. Returning on time adds 10 points. Returning late removes 15 points.
- Scores stay between 0 and 100.
- Scores 0–39 allow 1 book, 40–69 allow 2 books, and 70–100 allow 4 books.
- A student cannot borrow if they have an overdue book.
- The bot sends reminders at 9:00 in Addis Ababa time: the day before a book is due, on the due date, and each day after it is overdue.

Students can only see their own books and score. Lending and return messages are sent only to students who registered with the bot. They need to press Start in Telegram first.

## Demo data

Run this in Command Prompt to add sample students and books:

```bat
py seed_demo.py
```

The script can be run again. It adds 3 demo students, 6 books, and one sample loan. It prints the students' registration codes.

To make a loan overdue without waiting, a librarian can run `/demooverdue STUDENT_ID BOOK_ID`, then `/sendreminders`. This uses the normal book and borrowing checks.

## Tests

Run the automatic tests with:

```bat
py -m unittest discover -s tests -v
```

| What to try | Expected result |
| --- | --- |
| Non-librarian uses `/addbook` | Bot says librarian access is required |
| Register with the code from `/addstudent` | Account is linked and score is 50 |
| Search for a book | Bot shows whether it is available |
| Lend the same copy twice | Second loan is refused |
| Try to borrow over the score limit | Bot refuses the loan |
| Return on time | Score goes up by 10 |
| Return late | Score goes down by 15 |
| Student with an overdue loan tries to borrow | Bot refuses the loan |
| Use `/demooverdue`, then `/sendreminders` | Registered student gets a reminder |

## Files

- `bot.py` has the Telegram commands.
- `library.py` has the database and loan rules.
- `seed_demo.py` adds sample data.
- `tests` has the automatic tests.
