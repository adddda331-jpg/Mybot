import os
import sqlite3
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHANNEL = os.environ.get("CHANNEL", "@iji1e")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DB_PATH = "bot.db"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER PRIMARY KEY,
                name        TEXT,
                referrer_id INTEGER,
                credited    INTEGER DEFAULT 0,
                joined_at   TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)


def get_user(user_id):
    with db() as c:
        return c.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def add_user(user_id, name, referrer_id):
    with db() as c:
        c.execute(
            "INSERT OR IGNORE INTO users (user_id, name, referrer_id) VALUES (?, ?, ?)",
            (user_id, name, referrer_id),
        )


def mark_credited(user_id):
    with db() as c:
        c.execute("UPDATE users SET credited=1 WHERE user_id=?", (user_id,))


def invite_count(user_id):
    with db() as c:
        return c.execute(
            "SELECT COUNT(*) FROM users WHERE referrer_id=? AND credited=1", (user_id,)
        ).fetchone()[0]


def top_inviters(limit=10):
    with db() as c:
        return c.execute("""
            SELECT u.user_id, u.name, COUNT(r.user_id) AS cnt
            FROM users u JOIN users r ON r.referrer_id = u.user_id AND r.credited = 1
            GROUP BY u.user_id ORDER BY cnt DESC LIMIT ?
        """, (limit,)).fetchall()


async def is_subscribed(context, user_id):
    try:
        member = await context.bot.get_chat_member(CHANNEL, user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception as e:
        log.warning("subscription check failed: %s", e)
        return False


def subscribe_keyboard():
    channel_link = f"https://t.me/{CHANNEL.lstrip('@')}"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 اشترك بالقناة", url=channel_link)],
        [InlineKeyboardButton("✅ اشتركت، تحقق", callback_data="check_sub")],
    ])


async def personal_link(context, user_id):
    me = await context.bot.get_me()
    return f"https://t.me/{me.username}?start={user_id}"


async def welcome_member(update_or_query, context, user):
    row = get_user(user.id)
    if row and row["referrer_id"] and not row["credited"]:
        mark_credited(user.id)
        try:
            await context.bot.send_message(
                row["referrer_id"],
                f"🎉 {user.first_name} اشترك عن طريق رابطك!\n"
                f"عدد دعواتك صار: {invite_count(row['referrer_id'])}",
            )
        except Exception:
            pass

    link = await personal_link(context, user.id)
    text = (
        f"أهلاً {user.first_name} 👋\n\n"
        f"هذا رابط الدعوة الخاص بيك:\n{link}\n\n"
        f"انشره، وكل شخص يشترك بالقناة عن طريقه ينحسبلك.\n"
        f"دعواتك الحالية: {invite_count(user.id)}\n\n"
        f"/top لوحة الصدارة  •  /mylink رابطك وعدادك"
    )
    await context.bot.send_message(user.id, text)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    referrer_id = None
    if context.args and context.args[0].isdigit():
        ref = int(context.args[0])
        if ref != user.id and get_user(ref):
            referrer_id = ref

    add_user(user.id, user.first_name, referrer_id)

    if await is_subscribed(context, user.id):
        await welcome_member(update, context, user)
    else:
        await update.message.reply_text(
            "حتى تستخدم البوت، لازم تشترك بالقناة أولاً 👇",
            reply_markup=subscribe_keyboard(),
        )


async def check_sub(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    if await is_subscribed(context, user.id):
        await query.answer("تم التحقق ✅")
        await query.message.delete()
        await welcome_member(query, context, user)
    else:
        await query.answer("بعدك ما مشترك بالقناة ❌", show_alert=True)


async def mylink(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not await is_subscribed(context, user.id):
        await update.message.reply_text("اشترك بالقناة أولاً 👇", reply_markup=subscribe_keyboard())
        return
    link = await personal_link(context, user.id)
    await update.message.reply_text(f"رابطك:\n{link}\n\nدعواتك: {invite_count(user.id)}")


async def top(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = top_inviters()
    if not rows:
        await update.message.reply_text("لحد الآن ماكو دعوات. كون أنت الأول! 🚀")
        return
    medals = ["🥇", "🥈", "🥉"]
    lines = [
        f"{medals[i] if i < 3 else f'{i+1}.'} {r['name']} — {r['cnt']}"
        for i, r in enumerate(rows)
    ]
    await update.message.reply_text("🏆 أكثر الداعين:\n\n" + "\n".join(lines))


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        via_ref = c.execute("SELECT COUNT(*) FROM users WHERE credited=1").fetchone()[0]
    await update.message.reply_text(
        f"📊 الإحصائيات\nمستخدمين البوت: {total}\nمشتركين عن طريق الدعوات: {via_ref}"
    )


def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("mylink", mylink))
    app.add_handler(CommandHandler("top", top))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(check_sub, pattern="^check_sub$"))
    log.info("Bot started")
    app.run_polling()


if __name__ == "__main__":
    main()
