"""Telegram approval & alert bot. Strictly accepts commands only from TELEGRAM_ALLOWED_CHAT_ID."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from career_os.config import Settings
from career_os.db import Database


def is_authorized_chat(chat_id: int | str | None, allowed_chat_id: str) -> bool:
    if not allowed_chat_id:
        return False
    return str(chat_id) == str(allowed_chat_id).strip()


def build_telegram_app(settings: Settings, db: Database) -> Application:
    if not settings.telegram_bot_token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured")

    app = Application.builder().token(settings.telegram_bot_token).build()

    async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat or not is_authorized_chat(update.effective_chat.id, settings.telegram_allowed_chat_id):
            return
        pending = len(db.list_drafts_by_status("pending_approval"))
        approved = len(db.list_drafts_by_status("approved"))
        sent_today = db.count_sends_today()
        stopped = db.is_stopped()
        await update.message.reply_text(
            f"Career OS Status\n"
            f"- Kill switch (STOP): {stopped}\n"
            f"- Sent today: {sent_today}/{min(settings.daily_send_cap, 15)}\n"
            f"- Pending approval: {pending}\n"
            f"- Approved queue: {approved}"
        )

    async def cmd_stop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat or not is_authorized_chat(update.effective_chat.id, settings.telegram_allowed_chat_id):
            return
        db.set_kill_switch(True, reason="Telegram /stop command", actor="user")
        await update.message.reply_text("STOPPED: Kill switch activated. No further emails will send.")

    async def cmd_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat or not is_authorized_chat(update.effective_chat.id, settings.telegram_allowed_chat_id):
            return
        db.set_kill_switch(False, reason="Telegram /resume command", actor="user")
        await update.message.reply_text("RESUMED: Kill switch cleared.")

    async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat or not is_authorized_chat(update.effective_chat.id, settings.telegram_allowed_chat_id):
            return
        drafts = db.list_drafts_by_status("pending_approval", limit=5)
        if not drafts:
            await update.message.reply_text("No drafts waiting for approval.")
            return
        for d in drafts:
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("Approve", callback_data=f"approve:{d['id']}"),
                        InlineKeyboardButton("Reject", callback_data=f"reject:{d['id']}"),
                    ]
                ]
            )
            text = (
                f"Draft #{d['id']} -> {d['contact_name']} <{d['contact_email']}> ({d['contact_company']})\n"
                f"Subject: {d['subject']}\n\n{d['body']}"
            )
            await update.message.reply_text(text[:4000], reply_markup=keyboard)

    async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not update.effective_chat:
            return
        if not is_authorized_chat(update.effective_chat.id, settings.telegram_allowed_chat_id):
            await query.answer("Unauthorized", show_alert=True)
            return
        await query.answer()
        data = query.data or ""
        if data.startswith("approve:"):
            draft_id = int(data.split(":", 1)[1])
            ok = db.approve_draft(draft_id, actor="telegram_user")
            await query.edit_message_text(f"Draft #{draft_id}: {'APPROVED' if ok else 'Already processed'}")
        elif data.startswith("reject:"):
            draft_id = int(data.split(":", 1)[1])
            ok = db.reject_draft(draft_id, reason="Rejected via Telegram")
            await query.edit_message_text(f"Draft #{draft_id}: {'REJECTED' if ok else 'Already processed'}")

    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("stop", cmd_stop))
    app.add_handler(CommandHandler("resume", cmd_resume))
    app.add_handler(CommandHandler("queue", cmd_queue))
    app.add_handler(CallbackQueryHandler(handle_callback))
    return app
