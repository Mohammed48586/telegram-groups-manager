import os
import re
import sqlite3
import asyncio
from urllib.parse import urlparse

from ddgs import DDGS
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

CATEGORIES = {
    "trading": "📊 مجموعات التداول",
    "stocks": "📈 مجموعات الأسهم",
    "forex": "💱 مجموعات الفوركس",
    "crypto": "₿ العملات الرقمية",
    "gold": "🥇 الذهب",
    "other": "🌐 مجالات أخرى"
}

# Search phrases used to discover publicly indexed Telegram links.
SEARCH_TERMS = {
    "trading": ["مجموعات تداول تيليجرام", "Telegram trading group t.me", "forex trading discussion Telegram group"],
    "stocks": ["مجموعات الأسهم تيليجرام", "Telegram stock trading group t.me", "US stocks discussion Telegram group"],
    "forex": ["مجموعات فوركس تيليجرام", "Telegram forex group t.me", "forex signals discussion Telegram"],
    "crypto": ["مجموعات العملات الرقمية تيليجرام", "Telegram crypto community group t.me", "cryptocurrency discussion Telegram group"],
    "gold": ["مجموعات الذهب تداول تيليجرام", "Telegram gold trading group t.me", "gold market discussion Telegram"],
    "other": ["مجموعات عامة تيليجرام", "public Telegram group t.me", "Telegram community group invite"]
}

# Keep the original SQLite database and admin-added groups feature.
db = sqlite3.connect("groups.db", check_same_thread=False)
db.execute("""CREATE TABLE IF NOT EXISTS groups (
    category TEXT,
    title TEXT,
    url TEXT,
    members INTEGER
)""")
db.commit()


def normalize_telegram_url(raw_url):
    """Return a clean public t.me link; reject non-Telegram destinations."""
    if not raw_url:
        return None
    raw_url = raw_url.strip().rstrip(".,);]}>\"'")
    if raw_url.startswith("//"):
        raw_url = "https:" + raw_url
    elif raw_url.startswith("t.me/"):
        raw_url = "https://" + raw_url
    elif raw_url.startswith("www.t.me/"):
        raw_url = "https://" + raw_url
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in ("t.me", "www.t.me"):
        return None
    path = parsed.path.strip("/")
    if not path or path.startswith(("s/", "share/", "proxy", "iv/")):
        return None
    # Public usernames and invite links are both useful to the user.
    return "https://t.me/" + path


def discover_telegram_links(category):
    """Search the public web index for Telegram links related to a category."""
    found = {}
    with DDGS() as search_engine:
        for phrase in SEARCH_TERMS[category]:
            query = f'{phrase} site:t.me'
            try:
                results = search_engine.text(query, max_results=20)
                for result in results or []:
                    candidates = [result.get("href", ""), result.get("body", ""), result.get("title", "")]
                    for candidate in candidates:
                        for match in re.findall(r'https?://(?:www\.)?t\.me/[A-Za-z0-9_+/-]+|(?:www\.)?t\.me/[A-Za-z0-9_+/-]+', candidate):
                            link = normalize_telegram_url(match)
                            if link:
                                title = (result.get("title") or "مجموعة تيليجرام").strip()
                                found.setdefault(link, title[:120])
            except Exception:
                # One failed query should not prevent the other category queries.
                continue
    return list(found.items())[:30]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton(name, callback_data=key)]
        for key, name in CATEGORIES.items()
    ]
    await update.message.reply_text(
        "أهلاً بك في دليل المجموعات 📚\nاختر التخصص للبحث عن مجموعات وروابط تيليجرام:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    category = query.data
    if category not in CATEGORIES:
        return

    status = await query.message.reply_text("🔎 جاري البحث عن روابط تيليجرام العامة... قد يستغرق بعض الوقت.")

    # First show the groups already stored by the administrator, as before.
    rows = db.execute(
        """SELECT title, url, members FROM groups
        WHERE category=? AND members BETWEEN 200 AND 50000
        LIMIT 30""",
        (category,)
    ).fetchall()

    discovered = await asyncio.to_thread(discover_telegram_links, category)
    known_urls = {url.rstrip("/").lower() for _, url, _ in rows}
    new_results = [(title, url) for url, title in discovered if url.rstrip("/").lower() not in known_urls]

    await status.edit_text(
        f"✅ انتهى البحث في المصادر العامة.\n"
        f"المجموعات المضافة من المشرف: {len(rows)}\n"
        f"الروابط العامة التي عُثر عليها: {len(new_results)}\n\n"
        "ملاحظة: نتائج البحث قد تتضمن قنوات أو روابط غير نشطة؛ افتح الرابط للتحقق. "
        "المجموعات الخاصة أو غير المنشورة لا يمكن اكتشافها بالبحث العام."
    )

    for title, url, members in rows:
        keyboard = [[InlineKeyboardButton("انضم للمجموعة", url=url)]]
        await query.message.reply_text(
            f"📌 {title}\n👥 الأعضاء: {members}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    for title, url in new_results:
        keyboard = [[InlineKeyboardButton("فتح الرابط / الانضمام", url=url)]]
        await query.message.reply_text(
            f"🔎 {title}\n👥 عدد الأعضاء: غير متاح من مصدر البحث\n🔗 {url}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    if not rows and not new_results:
        await query.message.reply_text("لم يعثر البحث على روابط مناسبة حالياً. جرّب مرة أخرى لاحقاً.")


async def addgroup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    try:
        category, title, url, members = " ".join(context.args).split("|")
        category = category.strip()
        title = title.strip()
        url = url.strip()
        if category not in CATEGORIES:
            raise ValueError()
        if not url.startswith(("https://t.me/", "http://t.me/")):
            raise ValueError()
        db.execute(
            "INSERT INTO groups VALUES (?,?,?,?)",
            (category, title, url, int(members))
        )
        db.commit()
        await update.message.reply_text("تمت إضافة المجموعة بنجاح ✅")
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
app.run_polling()
