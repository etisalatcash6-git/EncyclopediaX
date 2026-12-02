import os
import asyncio
import requests
import json
import urllib.parse

from dotenv import load_dotenv
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

ADMIN_ID = 6822214365

API = "https://ar.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "m3lomacomBot/2.0"}

FAVORITES_FILE = "favorites.json"
HISTORY_FILE = "history.json"
USERS_FILE = "users.json"
STATS_FILE = "stats.json"

MAIN_MENU = ReplyKeyboardMarkup(
    [
        ["🔎 البحث عن معلومة"],
        ["🎲 معلومة عشوائية", "🌍 أقسام الموسوعة"],
        ["⭐ المفضلة", "🕘 سجل البحث"],
        ["ℹ️ حول الموسوعة"],
        ["🏠 الرئيسية"]
    ],
    resize_keyboard=True
)


# =========================
# JSON STORAGE
# =========================

def read_json(filename):
    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# =========================
# ADMIN STATISTICS
# =========================

def register_user(user_id):
    users = read_json(USERS_FILE)
    users[str(user_id)] = True
    write_json(USERS_FILE, users)


def record_search(term):
    stats = read_json(STATS_FILE)
    stats["total_searches"] = stats.get("total_searches", 0) + 1

    top = stats.setdefault("search_terms", {})
    top[term] = top.get(term, 0) + 1

    write_json(STATS_FILE, stats)


async def admin_panel(update, context):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text(
            "⛔ غير مسموح لك باستخدام لوحة الإدارة."
        )
        return

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 الإحصائيات", callback_data="admin:stats")],
        [InlineKeyboardButton("🔎 أكثر عمليات البحث", callback_data="admin:top")],
        [InlineKeyboardButton("↩️ رجوع للرئيسية", callback_data="nav:home")]
    ])

    await update.message.reply_text(
        "👨‍💻 لوحة إدارة m3lomacom\n\nاختر إحدى أدوات الإدارة:",
        reply_markup=keyboard
    )


# =========================
# FAVORITES
# =========================

def load_favorites():
    return read_json(FAVORITES_FILE)


def save_favorites(data):
    write_json(FAVORITES_FILE, data)


def add_favorite(user_id, title):
    data = load_favorites()
    key = str(user_id)

    data.setdefault(key, [])

    if title not in data[key]:
        data[key].append(title)
        save_favorites(data)
        return True

    return False


# =========================
# SEARCH HISTORY
# =========================

def load_history():
    return read_json(HISTORY_FILE)


def save_history(data):
    write_json(HISTORY_FILE, data)


def add_history(user_id, term):
    data = load_history()
    key = str(user_id)

    items = data.setdefault(key, [])

    if term in items:
        items.remove(term)

    items.insert(0, term)
    data[key] = items[:20]

    save_history(data)


# =========================
# WIKIPEDIA
# =========================

def search_wikipedia(query):
    try:
        response = requests.get(
            API,
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": 5,
                "format": "json",
                "utf8": 1
            },
            headers=HEADERS,
            timeout=20
        )

        response.raise_for_status()
        return response.json()["query"]["search"]

    except Exception as e:
        print("Search error:", e)
        return None


def get_article(title):
    try:
        response = requests.get(
            API,
            params={
                "action": "query",
                "prop": "extracts",
                "exintro": 1,
                "explaintext": 1,
                "titles": title,
                "format": "json"
            },
            headers=HEADERS,
            timeout=20
        )

        response.raise_for_status()

        pages = response.json()["query"]["pages"]
        page = next(iter(pages.values()))

        return page.get("extract", "")

    except Exception as e:
        print("Article error:", e)
        return None


def article_url(title):
    return (
        "https://ar.wikipedia.org/wiki/"
        + urllib.parse.quote(title.replace(" ", "_"))
    )


# =========================
# START
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    register_user(update.effective_user.id)

    welcome = """
🌍 أهلاً بك في m3lomacom

📚 موسوعتك العربية الشاملة!

ابحث عن أي موضوع تريده:

🌎 دول ومدن
🏛️ تاريخ وحضارات
🔬 علوم واكتشافات
🚀 فضاء وكواكب
🐾 حيوانات وطبيعة
💻 تكنولوجيا
👨‍🏫 شخصيات مشهورة

🔎 اكتب كلمة أو اسم موضوع للبحث.
"""

    await update.message.reply_text(
        welcome,
        reply_markup=MAIN_MENU
    )


# =========================
# SEARCH RESULTS
# =========================

async def show_results(update, context, query):
    msg = await update.message.reply_text(
        "🔎 جاري البحث في الموسوعة..."
    )

    results = await asyncio.to_thread(
        search_wikipedia,
        query
    )

    if results is None:
        await msg.edit_text(
            "⚠️ تعذر الاتصال بالموسوعة. حاول مرة أخرى."
        )
        return

    if not results:
        await msg.edit_text(
            "❌ لم يتم العثور على نتائج."
        )
        return

    context.user_data["results"] = results
    context.user_data["last_query"] = query

    add_history(update.effective_user.id, query)
    record_search(query)

    keyboard = []

    for index, item in enumerate(results):
        keyboard.append([
            InlineKeyboardButton(
                f"📖 {item['title']}",
                callback_data=f"article:{index}"
            )
        ])

    await msg.edit_text(
        f"🔎 نتائج البحث عن: {query}\n\n"
        "اختر الموضوع الذي تريد قراءته:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# =========================
# MAIN MENU AND MESSAGES
# =========================

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.message.text.strip()

    if query == "🏠 الرئيسية":
        await start(update, context)
        return

    if query == "🔎 البحث عن معلومة":
        await update.message.reply_text(
            "✍️ اكتب اسم الموضوع الذي تريد البحث عنه."
        )
        return

    if query == "🎲 معلومة عشوائية":
        msg = await update.message.reply_text(
            "🎲 جاري اختيار مقال عشوائي..."
        )

        from engines.features import random_article

        title, text = await asyncio.to_thread(random_article)

        if not title or not text:
            await msg.edit_text(
                "⚠️ تعذر جلب مقال عشوائي. حاول مرة أخرى."
            )
            return

        text = text.strip()

        if len(text) > 3500:
            text = text[:3500].rsplit(" ", 1)[0] + "..."

        url = article_url(title)

        await msg.edit_text(
            f"🎲 معلومة عشوائية\n\n"
            f"📖 {title}\n\n"
            f"{text}\n\n"
            f"🔗 {url}",
            disable_web_page_preview=True
        )
        return

    if query == "🌍 أقسام الموسوعة":
        categories = [
            ("🔬 العلوم", "علوم"),
            ("🏛️ التاريخ", "تاريخ"),
            ("🌎 الجغرافيا", "جغرافيا"),
            ("🚀 الفضاء", "فضاء"),
            ("🐾 الحيوانات", "حيوانات"),
            ("💻 التكنولوجيا", "تكنولوجيا"),
        ]

        keyboard = [
            [InlineKeyboardButton(name, callback_data=f"category:{term}")]
            for name, term in categories
        ]

        await update.message.reply_text(
            "🌍 اختر قسمًا لاستكشاف موضوعاته:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    if query == "🕘 سجل البحث":
        items = load_history().get(
            str(update.effective_user.id), []
        )

        if not items:
            await update.message.reply_text(
                "🕘 سجل البحث فارغ حاليًا."
            )
            return

        keyboard = [
            [
                InlineKeyboardButton(
                    "🔎 " + item[:50],
                    callback_data=f"history:{i}"
                )
            ]
            for i, item in enumerate(items)
        ]

        keyboard.append([
            InlineKeyboardButton(
                "🗑️ مسح السجل",
                callback_data="history_clear"
            )
        ])

        await update.message.reply_text(
            "🕘 آخر عمليات البحث:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    if query == "⭐ المفضلة":
        data = load_favorites()
        titles = data.get(str(update.effective_user.id), [])

        if not titles:
            await update.message.reply_text(
                "⭐ المفضلة فارغة حاليًا. افتح مقالًا واضغط حفظ في المفضلة."
            )
            return

        keyboard = []

        for index, title in enumerate(titles):
            keyboard.append([
                InlineKeyboardButton(
                    "📖 " + title,
                    url=article_url(title)
                )
            ])

            keyboard.append([
                InlineKeyboardButton(
                    "🗑️ حذف: " + title[:35],
                    callback_data=f"unfav:{index}"
                )
            ])

        await update.message.reply_text(
            "⭐ مقالاتك المحفوظة:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    if query == "ℹ️ حول الموسوعة":
        await update.message.reply_text(
            "📚 m3lomacom\n"
            "موسوعة عربية للمعرفة والمعلومات."
        )
        return

    if not query:
        return

    if len(query) > 150:
        await update.message.reply_text(
            "⚠️ البحث طويل جدًا."
        )
        return

    await show_results(update, context, query)


# =========================
# BUTTON HANDLER
# =========================

async def button_handler(update, context):
    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "nav:home":
        await query.message.reply_text(
            "🏠 القائمة الرئيسية:",
            reply_markup=MAIN_MENU
        )
        return

    if data == "nav:categories":
        categories = [
            ("🔬 العلوم", "علوم"),
            ("🏛️ التاريخ", "تاريخ"),
            ("🌎 الجغرافيا", "جغرافيا"),
            ("🚀 الفضاء", "فضاء"),
            ("🐾 الحيوانات", "حيوانات"),
            ("💻 التكنولوجيا", "تكنولوجيا"),
        ]
        keyboard = [
            [InlineKeyboardButton(name, callback_data=f"category:{term}")]
            for name, term in categories
        ]
        keyboard.append([
            InlineKeyboardButton("↩️ رجوع للرئيسية", callback_data="nav:home")
        ])
        await query.edit_message_text(
            "🌍 اختر قسمًا:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return


    # ADMIN STATISTICS
    if data == "admin:stats":
        if update.effective_user.id != ADMIN_ID:
            return

        users = read_json(USERS_FILE)
        stats = read_json(STATS_FILE)

        await query.edit_message_text(
            "📊 إحصائيات m3lomacom\n\n"
            f"👥 المستخدمون المسجلون: {len(users)}\n"
            f"🔎 عمليات البحث: {stats.get('total_searches', 0)}"
        )
        return

    if data == "admin:top":
        if update.effective_user.id != ADMIN_ID:
            return

        stats = read_json(STATS_FILE)
        terms = stats.get("search_terms", {})

        top = sorted(
            terms.items(),
            key=lambda x: x[1],
            reverse=True
        )[:10]

        if not top:
            result = "لا توجد عمليات بحث مسجلة حتى الآن."
        else:
            result = "\n".join(
                f"{i}. {term} — {count} مرة"
                for i, (term, count) in enumerate(top, 1)
            )

        await query.edit_message_text(
            "🔎 أكثر عمليات البحث:\n\n" + result
        )
        return

    # CLEAR HISTORY
    if data == "history_clear":
        data_store = load_history()
        data_store[str(update.effective_user.id)] = []
        save_history(data_store)

        await query.edit_message_text(
            "🗑️ تم مسح سجل البحث."
        )
        return

    # REPEAT OLD SEARCH
    if data.startswith("history:"):
        index = int(data.split(":")[1])

        items = load_history().get(
            str(update.effective_user.id), []
        )

        if not 0 <= index < len(items):
            await query.answer(
                "انتهت صلاحية هذا البحث.",
                show_alert=True
            )
            return

        term = items[index]

        await query.edit_message_text(
            f"🔎 جاري إعادة البحث عن: {term}..."
        )

        results = await asyncio.to_thread(
            search_wikipedia,
            term
        )

        if not results:
            await query.edit_message_text(
                "⚠️ لم يتم العثور على نتائج."
            )
            return

        context.user_data["results"] = results
        context.user_data["last_query"] = term

        keyboard = [
            [
                InlineKeyboardButton(
                    f"📖 {item['title']}",
                    callback_data=f"article:{i}"
                )
            ]
            for i, item in enumerate(results)
        ]

        await query.edit_message_text(
            f"🔎 نتائج البحث عن: {term}\n\n"
            "اختر موضوعًا للقراءة:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # ADD FAVORITE
    if data.startswith("favorite:"):
        index = int(data.split(":")[1])
        results = context.user_data.get("results", [])

        if not 0 <= index < len(results):
            await query.answer(
                "انتهت صلاحية المقال. ابحث عنه من جديد.",
                show_alert=True
            )
            return

        title = results[index]["title"]
        added = add_favorite(
            update.effective_user.id,
            title
        )

        await query.answer(
            "⭐ تمت الإضافة للمفضلة!" if added
            else "المقال محفوظ بالفعل ⭐",
            show_alert=True
        )
        return

    # REMOVE FAVORITE
    if data.startswith("unfav:"):
        index = int(data.split(":")[1])

        data_store = load_favorites()
        key = str(update.effective_user.id)
        titles = data_store.get(key, [])

        if 0 <= index < len(titles):
            removed = titles.pop(index)
            data_store[key] = titles
            save_favorites(data_store)

            await query.edit_message_text(
                f"🗑️ تم حذف «{removed}» من المفضلة."
            )
        else:
            await query.answer(
                "العنصر غير موجود.",
                show_alert=True
            )
        return

    # CATEGORIES
    if data.startswith("category:"):
        term = data.split(":", 1)[1]

        await query.edit_message_text(
            f"🔎 جاري البحث في قسم {term}..."
        )

        results = await asyncio.to_thread(
            search_wikipedia,
            term
        )

        if not results:
            await query.edit_message_text(
                "⚠️ لم أجد نتائج لهذا القسم. حاول مرة أخرى."
            )
            return

        context.user_data["results"] = results
        context.user_data["last_query"] = term

        keyboard = [
            [
                InlineKeyboardButton(
                    f"📖 {item['title']}",
                    callback_data=f"article:{index}"
                )
            ]
            for index, item in enumerate(results)
        ]

        await query.edit_message_text(
            f"🌍 نتائج قسم: {term}\n\n"
            "اختر موضوعًا للقراءة:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    # OPEN ARTICLE
    if data.startswith("article:"):
        index = int(data.split(":")[1])
        results = context.user_data.get("results", [])

        if not 0 <= index < len(results):
            await query.edit_message_text(
                "انتهت صلاحية النتائج. ابحث مرة أخرى."
            )
            return

        title = results[index]["title"]

        await query.edit_message_text(
            "📚 جاري تحميل المقال..."
        )

        description = await asyncio.to_thread(
            get_article,
            title
        )

        if description is None:
            await query.edit_message_text(
                "⚠️ تعذر تحميل المقال."
            )
            return

        if not description:
            description = "لا يوجد ملخص متاح."

        description = description[:3200]
        link = article_url(title)

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "🌐 قراءة المقال كاملًا",
                    url=link
                )
            ],
            [
                InlineKeyboardButton(
                    "⭐ حفظ في المفضلة",
                    callback_data=f"favorite:{index}"
                )
            ],
            [
                InlineKeyboardButton(
                    "↩️ العودة للنتائج",
                    callback_data="back"
                )
            ]
        ])

        text = (
            f"📚 {title}\n"
            "━━━━━━━━━━━━━━\n\n"
            f"{description}\n\n"
            "━━━━━━━━━━━━━━\n"
            "📖 المصدر: ويكيبيديا العربية\n"
            "🤖 m3lomacom"
        )

        await query.edit_message_text(
            text,
            reply_markup=keyboard,
            disable_web_page_preview=True
        )
        return

    # BACK TO RESULTS
    if data == "back":
        results = context.user_data.get("results", [])
        last_query = context.user_data.get("last_query", "")

        keyboard = []

        for index, item in enumerate(results):
            keyboard.append([
                InlineKeyboardButton(
                    f"📖 {item['title']}",
                    callback_data=f"article:{index}"
                )
            ])

        await query.edit_message_text(
            f"🔎 نتائج البحث عن: {last_query}\n\n"
            "اختر الموضوع:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return


# =========================
# MAIN
# =========================

def main():
    if not TOKEN:
        raise RuntimeError(
            "BOT_TOKEN غير موجود في ملف .env"
        )

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))

    app.add_handler(
        CallbackQueryHandler(button_handler)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            search
        )
    )

    print("m3lomacom v2.0 is running!")

    app.run_polling()


if __name__ == "__main__":
    main()
