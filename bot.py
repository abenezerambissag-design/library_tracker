import asyncio
import logging
import os
import secrets
from datetime import time
from functools import wraps
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from library import Library, as_datetime

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
# HTTP request URLs include Telegram's bot token, so keep them out of logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger(__name__)
TZ = ZoneInfo("Africa/Addis_Ababa")
library = Library(os.getenv("DATABASE_PATH", "library.db"))
LIBRARIAN_IDS = {int(item.strip()) for item in os.getenv("LIBRARIAN_IDS", "").split(",") if item.strip()}


def librarian_only(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id not in LIBRARIAN_IDS:
            await update.effective_message.reply_text("This command is for librarians only.")
            return
        return await func(update, context)
    return wrapped


def student_required(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE):
        student = library.student_for_telegram(update.effective_user.id)
        if not student:
            await update.effective_message.reply_text("Your Telegram account is not registered. Use /register <student_id> <code>.")
            return
        return await func(update, context, student)
    return wrapped


async def reply_error(update, message):
    await update.effective_message.reply_text(f"Error: {message}")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text("Welcome to the university library bot. Use /help to see commands.")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = ("Students: /register <student_id> <code>, /search <title>, /mybooks, /score, /myid\n"
            "Librarians: /addstudent <student_id> <full name>, /addbook <book_id> <title>, "
            "/lend <student_id> <book_id>, /return <book_id>, /overdue, /myid\n"
            "Librarian demo: /demooverdue <student_id> <book_id>, /sendreminders")
    await update.effective_message.reply_text(text)


async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(f"Your Telegram ID is {update.effective_user.id}.")


@librarian_only
async def addstudent(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        return await reply_error(update, "Usage: /addstudent <student_id> <full name>")
    student_id, name = context.args[0], " ".join(context.args[1:]).strip()
    code = secrets.token_urlsafe(6)
    try:
        library.add_student(student_id, name, code)
    except Exception:
        return await reply_error(update, "Could not add student. Check that the student ID is new.")
    await update.effective_message.reply_text(f"Added {name} ({student_id}). One-time registration code: {code}")


@librarian_only
async def addbook(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        return await reply_error(update, "Usage: /addbook <book_id> <title>")
    try:
        library.add_book(context.args[0], " ".join(context.args[1:]))
    except Exception:
        return await reply_error(update, "Could not add book. Check that the book ID is new.")
    await update.effective_message.reply_text("Book added.")


@librarian_only
async def lend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 2:
        return await reply_error(update, "Usage: /lend <student_id> <book_id>")
    try:
        result = library.lend(*context.args)
    except ValueError as exc:
        return await reply_error(update, str(exc))
    due = result["due_at"].strftime("%Y-%m-%d %H:%M %Z")
    await update.effective_message.reply_text(f"Lent '{result['book']['title']}' to {result['student']['full_name']}. Due {due}.")
    telegram_id = result["student"]["telegram_id"]
    if telegram_id:
        try:
            await context.bot.send_message(telegram_id, f"You borrowed '{result['book']['title']}'. Please return it by {due}.")
        except Exception:
            log.exception("Could not send lending confirmation")


@librarian_only
async def return_book(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 1:
        return await reply_error(update, "Usage: /return <book_id>")
    try:
        result = library.return_book(context.args[0])
    except ValueError as exc:
        return await reply_error(update, str(exc))
    state = "on time" if result["on_time"] else "late"
    await update.effective_message.reply_text(f"Returned '{result['title']}' ({state}); score is now {result['score']} ({result['change']:+d}).")
    if result["telegram_id"]:
        try:
            await context.bot.send_message(result["telegram_id"], f"Your return of '{result['title']}' was recorded ({state}). Score: {result['score']} ({result['change']:+d}).")
        except Exception:
            log.exception("Could not send return confirmation")


@librarian_only
async def overdue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    loans = library.overdue()
    if not loans:
        return await update.effective_message.reply_text("There are no overdue books.")
    lines = [f"{x['book_id']} — {x['title']} — {x['full_name']} ({x['student_id']}); due {as_datetime(x['due_at']).strftime('%Y-%m-%d')}" for x in loans]
    await update.effective_message.reply_text("Overdue loans:\n" + "\n".join(lines))


async def register(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 2:
        return await reply_error(update, "Usage: /register <student_id> <code>")
    try:
        student = library.register(context.args[0], context.args[1], update.effective_user.id)
    except ValueError as exc:
        return await reply_error(update, str(exc))
    await update.effective_message.reply_text(f"Registered as {student['full_name']}. Your score starts at {student['score']}.")


async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        return await reply_error(update, "Usage: /search <title>")
    books = library.search_books(" ".join(context.args))
    if not books:
        return await update.effective_message.reply_text("No matching books found.")
    lines = [f"{b['book_id']} — {b['title']}: {'Available' if b['available'] else 'On loan'}" for b in books]
    await update.effective_message.reply_text("\n".join(lines))


@student_required
async def mybooks(update: Update, context: ContextTypes.DEFAULT_TYPE, student):
    loans = library.loans_for_student(student["student_id"])
    if not loans:
        return await update.effective_message.reply_text("You have no books on loan.")
    lines = [f"{x['book_id']} — {x['title']}; due {as_datetime(x['due_at']).strftime('%Y-%m-%d %H:%M %Z')}" for x in loans]
    await update.effective_message.reply_text("Your loans:\n" + "\n".join(lines))


@student_required
async def score(update: Update, context: ContextTypes.DEFAULT_TYPE, student):
    limit = library.book_limit(student["score"])
    await update.effective_message.reply_text(f"Your score is {student['score']}/100. Your borrowing limit is {limit} book(s).")


@librarian_only
async def demo_overdue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 2:
        return await reply_error(update, "Usage: /demooverdue <student_id> <book_id>")
    try:
        result = library.make_overdue(*context.args)
    except ValueError as exc:
        return await reply_error(update, str(exc))
    await update.effective_message.reply_text(f"Demo overdue loan created for {result['student']['full_name']} and '{result['book']['title']}'. Use /sendreminders to notify registered students now.")


async def send_due_reminders(application):
    for loan in library.reminder_loans():
        due = as_datetime(loan["due_at"]).strftime("%Y-%m-%d")
        try:
            await application.bot.send_message(loan["telegram_id"], f"Library reminder: '{loan['title']}' is {loan['reminder_kind']} (due {due}). Please return it to the library.")
        except Exception:
            log.exception("Could not send reminder for loan %s", loan["loan_id"])


@librarian_only
async def send_reminders_now(update: Update, context: ContextTypes.DEFAULT_TYPE):
    loans = library.reminder_loans()
    await send_due_reminders(context.application)
    await update.effective_message.reply_text(f"Sent reminder attempts for {len(loans)} registered-student loan(s) due tomorrow, today, or overdue.")


async def daily_reminders(context: ContextTypes.DEFAULT_TYPE):
    await send_due_reminders(context.application)


def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit("Set BOT_TOKEN in your .env file first.")
    if not LIBRARIAN_IDS:
        raise SystemExit("Set LIBRARIAN_IDS in your .env file (comma-separated Telegram IDs).")
    app = Application.builder().token(token).build()
    commands = {
        "start": start, "help": help_command, "myid": myid,
        "addstudent": addstudent, "addbook": addbook, "lend": lend,
        "return": return_book, "overdue": overdue, "register": register,
        "search": search, "mybooks": mybooks, "score": score,
        "demooverdue": demo_overdue, "sendreminders": send_reminders_now,
    }
    for name, callback in commands.items():
        app.add_handler(CommandHandler(name, callback))
    app.job_queue.run_daily(daily_reminders, time=time(hour=9, minute=0, tzinfo=TZ), name="daily-library-reminders")
    log.info("Library bot is starting; daily reminders run at 09:00 Africa/Addis_Ababa.")
    # Python 3.14+ no longer creates the main event loop implicitly.
    asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling()


if __name__ == "__main__":
    main()
