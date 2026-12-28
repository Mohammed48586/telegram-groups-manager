import os
import sqlite3
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
PORT = int(os.environ.get("PORT", 10000))
RENDER_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")

CATEGORIES = {
    "trading": "📊 مجموعات التداول",
    "stocks": "📈 مجموعات الأسهم",
    "forex": "💱 مجموعات الفوركس",
    "crypto": "₿ العملات الرقمية",
    "gold": "🥇 الذهب",
    "other": "🌐 مجالات أخرى"
}

db = sqlite3.connect("groups.db", check_same_thread=False)

db.execute("""
CREATE TABLE IF NOT EXISTS groups (
    category TEXT,
    title TEXT,
    url TEXT,
    members INTEGER
)
""")
db.commit()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton(name, callback_data=key)]
        for key, name in CATEGORIES.items()
    ]

    await update.message.reply_text(
        "أهلاً بك في دليل المجموعات 📚\nاختر التخصص:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    category = query.data

    if category not in CATEGORIES:
        return

    rows = db.execute(
        """SELECT title, url, members FROM groups
        WHERE category=? AND members BETWEEN 200 AND 50000
        LIMIT 30""",
        (category,)
    ).fetchall()

    if not rows:
        await query.message.reply_text(
            "لا توجد مجموعات مضافة لهذا التخصص حالياً."
        )
        return

    for title, url, members in rows:
        keyboard = [[
            InlineKeyboardButton("انضم للمجموعة", url=url)
        ]]

        await query.message.reply_text(
            f"📌 {title}\n👥 الأعضاء: {members}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )


async def addgroup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    try:
        category, title, url, members = " ".join(
            context.args
        ).split("|")

        if category.strip() not in CATEGORIES:
            raise ValueError()

        if not url.strip().startswith(
            ("https://t.me/", "http://t.me/")
        ):
            raise ValueError()

        db.execute(
            "INSERT INTO groups VALUES (?,?,?,?)",
            (
                category.strip(),
                title.strip(),
                url.strip(),
                int(members)
            )
        )
        db.commit()

        await update.message.reply_text(
            "تمت إضافة المجموعة بنجاح ✅"
        )

    except Exception:
        await update.message.reply_text(
            "صيغة الإضافة:\n"
            "/addgroup trading | اسم المجموعة | "
            "https://t.me/example | 500"
        )


app = Application.builder().token(TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("addgroup", addgroup))
app.add_handler(CallbackQueryHandler(buttons))


app.run_webhook(
    listen="0.0.0.0",
    port=PORT,
    url_path=TOKEN,
    webhook_url=f"{RENDER_URL}/{TOKEN}"
)
