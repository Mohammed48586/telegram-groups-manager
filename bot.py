import os
import sqlite3
import logging
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

DB_PATH = "groups.db"
MIN_MEMBERS = 200
MAX_MEMBERS = 50000
ALLOWED_COUNTS = (200, 300, 500)

CATEGORIES = {
    "trading": "📊 مجموعات التداول",
    "stocks": "📈 مجموعات الأسهم",
    "forex": "💱 مجموعات الفوركس",
    "crypto": "₿ مجموعات العملات الرقمية",
    "gold": "🥇 مجموعات الذهب",
    "other": "🌐 مجالات أخرى",
}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def get_db():
    # A new connection per operation avoids sharing cursors between handlers.
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as db:
        # Keeps the existing groups table and its data intact.
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS groups (
                category TEXT,
                title TEXT,
                url TEXT,
                members INTEGER
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                confirmed INTEGER NOT NULL DEFAULT 0
            )
            """
        )


def is_confirmed(user_id: int) -> bool:
    with get_db() as db:
        row = db.execute(
            "SELECT confirmed FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    return bool(row and row["confirmed"])


def category_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(name, callback_data=f"cat:{key}")]
        for key, name in CATEGORIES.items()
    ])


def count_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(str(n), callback_data=f"count:{n}")
            for n in ALLOWED_COUNTS
        ],
        [InlineKeyboardButton("⬅️ رجوع للتخصصات", callback_data="back:cats")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ أؤكد أنني أستخدم حسابي بنفسي",
                              callback_data="confirm:yes")],
        [InlineKeyboardButton("❌ إلغاء", callback_data="confirm:no")],
    ])
    await update.effective_message.reply_text(
        "مرحباً بك.\n"
        "قبل المتابعة، أكّد أنك تستخدم حساب تيليجرام الخاص بك بنفسك.\n\n"
        "تنبيه: هذا التأكيد يعرّف البوت بحساب تيليجرام الذي ضغط الزر فقط، "
        "ولا يسجّل الدخول إلى حساب آخر ولا يمنح البوت صلاحية استخدامه.",
        reply_markup=keyboard,
    )


async def show_categories(message):
    await message.reply_text(
        "اختر التخصص الذي تريد استعراض مجموعاته:",
        reply_markup=category_keyboard(),
    )


async def show_current_group(query, context):
    items = context.user_data.get("queue", [])
    index = context.user_data.get("queue_index", 0)

    if index >= len(items):
        context.user_data.pop("queue", None)
        context.user_data.pop("queue_index", None)
        await query.message.reply_text("انتهت القائمة. لم ينضم البوت إلى أي مجموعة.")
        return

    title, url, members = items[index]
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("فتح المجموعة ومراجعتها", url=url)],
        [
            InlineKeyboardButton("التالي ➡️", callback_data="queue:next"),
            InlineKeyboardButton("إيقاف القائمة ⏹", callback_data="queue:stop"),
        ],
    ])
    await query.message.reply_text(
        f"المجموعة {index + 1} من {len(items)}\n"
        f"📌 {title}\n"
        f"👥 الأعضاء: {members}\n\n"
        "افتح المجموعة وراجعها بنفسك. الانضمام يتم يدويًا من داخل تيليجرام؛ "
        "هذا البوت لا ينفّذ الانضمام تلقائيًا.",
        reply_markup=keyboard,
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data or ""

    if data == "confirm:no":
        context.user_data.clear()
        await query.message.reply_text("تم الإلغاء. أرسل /start إذا أردت البدء من جديد.")
        return

    if data == "confirm:yes":
        with get_db() as db:
            db.execute(
                """
                INSERT INTO users (user_id, confirmed)
                VALUES (?, 1)
                ON CONFLICT(user_id) DO UPDATE SET confirmed = 1
                """,
                (user_id,),
            )
        await query.message.reply_text(
            "تم التأكيد لحسابك الحالي ✅\n"
            "اختر التخصص:",
            reply_markup=category_keyboard(),
        )
        return

    if not is_confirmed(user_id):
        await query.message.reply_text("أرسل /start وأكّد استخدام حسابك أولاً.")
        return

    if data == "back:cats":
        await query.message.reply_text("اختر التخصص:", reply_markup=category_keyboard())
        return

    if data.startswith("cat:"):
        category = data.split(":", 1)[1]
        if category not in CATEGORIES:
            return
        context.user_data["selected_category"] = category
        await query.message.reply_text(
            f"اختر الحد الأقصى لعدد المجموعات في قائمة المراجعة "
            f"ضمن «{CATEGORIES[category]}»:",
            reply_markup=count_keyboard(),
        )
        return

    if data.startswith("count:"):
        try:
            requested_count = int(data.split(":", 1)[1])
        except ValueError:
            return
        if requested_count not in ALLOWED_COUNTS:
            return

        category = context.user_data.get("selected_category")
        if category not in CATEGORIES:
            await query.message.reply_text("اختر التخصص أولاً.", reply_markup=category_keyboard())
            return

        with get_db() as db:
            rows = db.execute(
                """
                SELECT title, url, members
                FROM groups
                WHERE category = ?
                  AND members BETWEEN ? AND ?
                ORDER BY members DESC
                LIMIT ?
                """,
                (category, MIN_MEMBERS, MAX_MEMBERS, requested_count),
            ).fetchall()

        if not rows:
            await query.message.reply_text(
                "لا توجد مجموعات مضافة لهذا التخصص حالياً."
            )
            return

        context.user_data["queue"] = [
            (row["title"], row["url"], row["members"]) for row in rows
        ]
        context.user_data["queue_index"] = 0
        await query.message.reply_text(
            f"وجدت {len(rows)} مجموعة. ستظهر لك واحدة تلو الأخرى للمراجعة.\n"
            "لن ينضم البوت إلى المجموعات ولن ينفّذ انضمامًا آليًا."
        )
        await show_current_group(query, context)
        return

    if data == "queue:next":
        context.user_data["queue_index"] = context.user_data.get("queue_index", 0) + 1
        await show_current_group(query, context)
        return

    if data == "queue:stop":
        context.user_data.pop("queue", None)
        context.user_data.pop("queue_index", None)
        await query.message.reply_text("تم إيقاف القائمة.")
        return


async def addgroup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("هذا الأمر مخصص للمشرف فقط.")
        return

    raw = " ".join(context.args)
    try:
        parts = [part.strip() for part in raw.split("|")]
        if len(parts) != 4:
            raise ValueError("wrong number of fields")

        category, title, url, members_text = parts
        if category not in CATEGORIES:
            raise ValueError("unknown category")
        if not url.startswith(("https://t.me/", "http://t.me/")):
            raise ValueError("invalid Telegram URL")
        members = int(members_text)
        if members < 0:
            raise ValueError("invalid member count")
        if not title:
            raise ValueError("empty title")

        with get_db() as db:
            db.execute(
                "INSERT INTO groups (category, title, url, members) VALUES (?, ?, ?, ?)",
                (category, title, url, members),
            )

        await update.message.reply_text("تمت إضافة المجموعة بنجاح ✅")
    except Exception:
        await update.message.reply_text(
            "صيغة الإضافة:\n"
            "/addgroup trading | اسم المجموعة | https://t.me/example | 500\n\n"
            "التصنيفات: trading, stocks, forex, crypto, gold, other"
        )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("تم إيقاف العملية. أرسل /start للبدء من جديد.")


def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("addgroup", addgroup))
    app.add_handler(CallbackQueryHandler(buttons))
    logger.info("Bot is starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
