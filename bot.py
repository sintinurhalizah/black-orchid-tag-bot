import os
import html
import sqlite3
from telegram import Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
DB_PATH = os.getenv("DB_PATH", "members.db")
MAX_LENGTH = 4096


# DATABASE
def setup_database():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)

    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS members (
                chat_id INTEGER,
                user_id INTEGER,
                full_name TEXT,
                username TEXT,
                PRIMARY KEY (chat_id, user_id)
            )
        """)


def save_member(chat_id, user):
    if user.is_bot:
        return

    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT OR REPLACE INTO members
            (chat_id, user_id, full_name, username)
            VALUES (?, ?, ?, ?)
        """, (
            chat_id,
            user.id,
            user.full_name,
            user.username
        ))


def remove_member(chat_id, user_id):
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "DELETE FROM members WHERE chat_id=? AND user_id=?",
            (chat_id, user_id)
        )


def get_members(chat_id):
    with sqlite3.connect(DB_PATH) as db:
        return db.execute("""
            SELECT user_id, full_name
            FROM members
            WHERE chat_id=?
            ORDER BY full_name
        """, (chat_id,)).fetchall()


# SAVE MEMBERS FROM GROUP MESSAGES
async def remember_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat

    if not message or not chat:
        return

    if message.from_user:
        save_member(chat.id, message.from_user)

    for user in message.new_chat_members:
        save_member(chat.id, user)


# TRACK MEMBERS JOINING OR LEAVING
async def track_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    change = update.chat_member
    if not change:
        return

    chat_id = change.chat.id
    user = change.new_chat_member.user
    status = change.new_chat_member.status

    if status in ("member", "administrator", "creator"):
        save_member(chat_id, user)
    elif status in ("left", "kicked"):
        remove_member(chat_id, user.id)
    elif status == "restricted":
        if change.new_chat_member.is_member:
            save_member(chat_id, user)
        else:
            remove_member(chat_id, user.id)


# /ALL COMMAND
async def all_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        await message.reply_text("Perintah ini hanya bisa digunakan di grup.")
        return

    # Only group admins can use /all
    member = await context.bot.get_chat_member(chat.id, user.id)

    if member.status not in ("administrator", "creator"):
        await message.reply_text("Maaf, hanya admin grup yang bisa menggunakan /all.")
        return

    save_member(chat.id, user)

    members = get_members(chat.id)

    if not members:
        await message.reply_text("Belum ada anggota yang terdata.")
        return

    extra_text = " ".join(context.args)

    mentions = []
    for user_id, full_name in members:
        safe_name = html.escape(full_name)
        mentions.append(
            f'<a href="tg://user?id={user_id}">{safe_name}</a>'
        )

    mention_text = " ".join(mentions)

    if extra_text:
        final_text = html.escape(extra_text) + "\n\n" + mention_text
    else:
        final_text = mention_text

    # Count actual text length in UTF-16 units
    plain_text = (
        extra_text + "\n\n" + " ".join(name for _, name in members)
        if extra_text else " ".join(name for _, name in members)
    )

    text_length = len(plain_text.encode("utf-16-le")) // 2

    if text_length > MAX_LENGTH:
        await message.reply_text(
            f"⚠️ Gagal mengirim mention!\n\n"
            f"Jumlah anggota terdata: {len(members)}\n"
            f"Panjang pesan melebihi batas Telegram.\n"
            f"Bot tidak akan membagi pesan menjadi beberapa bagian."
        )
        return

    await message.reply_text(
        final_text,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True
    )


# START BOT
def main():
    if not TOKEN:
        raise ValueError("BOT_TOKEN belum diatur!")

    setup_database()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("all", all_command))

    app.add_handler(
        MessageHandler(filters.ChatType.GROUPS, remember_message)
    )

    app.add_handler(
        ChatMemberHandler(track_members, ChatMemberHandler.CHAT_MEMBER)
    )

    print("Black Orchid Tag Bot is running...")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
