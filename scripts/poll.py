"""Runs every ~10 minutes in GitHub Actions.
1. Reads new Telegram messages/button presses from your chat only.
2. approve -> marks the post approved; reject -> rejected; change ... -> saves feedback for Claude.
3. A video sent in the chat is attached to the pending reel.
4. Publishes approved posts once their publish time has come.
"""
import datetime as dt
import json
import re
from pathlib import Path

import requests

from common import (QUEUE, ROOT, TG_CHAT, TG_TOKEN, approval_buttons, git_push, load_post,
                    load_status, publish, save_status, tg, tg_text)

OFFSET_FILE = ROOT / "state" / "telegram_offset.txt"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def posts_with(*statuses):
    out = []
    for d in sorted(QUEUE.iterdir()):
        if (d / "post.json").exists() and load_status(d).get("status") in statuses:
            out.append(d)
    return out


def pick(text, *statuses):
    m = DATE_RE.search(text or "")
    if m and (QUEUE / m.group(0)).exists():
        return QUEUE / m.group(0)
    found = posts_with(*statuses)
    return found[-1] if found else None


def approve(d):
    if d is None:
        tg_text("Koi pending post nahi mila.")
        return
    st = load_status(d)
    if st.get("status") == "awaiting_video":
        tg_text(f"{d.name}: Reel ka video abhi nahi aaya. Pehle video bhejo.")
        return
    if st.get("status") in ("published",):
        tg_text(f"{d.name} pehle hi publish ho chuka hai.")
        return
    save_status(d, status="approved", approved_at=dt.datetime.now(IST).isoformat())
    when = load_post(d).get("publish_at")
    tg_text(f"✅ {d.name} approved. " + (f"Publish time: {when}" if when else "Abhi publish ho raha hai…"))


def handle_video(msg):
    d = pick(msg.get("caption", ""), "awaiting_video", "pending")
    if d is None or load_post(d).get("type") != "reel":
        tg_text("Video mila, lekin koi pending reel nahi hai.")
        return
    file_id = (msg.get("video") or msg.get("document"))["file_id"]
    info = tg("getFile", file_id=file_id)
    if not info.get("ok"):
        tg_text("Video download nahi hua (Telegram bot limit 20MB). Thoda compress karke bhejo.")
        return
    url = f"https://api.telegram.org/file/bot{TG_TOKEN}/{info['result']['file_path']}"
    (d / "reel.mp4").write_bytes(requests.get(url, timeout=300).content)
    save_status(d, status="pending")
    git_push(f"Add reel video for {d.name}")
    tg_text(f"🎬 Video mil gaya ({d.name}). Publish karna hai?", approval_buttons(d.name))


def handle_updates():
    offset = int(OFFSET_FILE.read_text().strip() or 0) if OFFSET_FILE.exists() else 0
    data = tg("getUpdates", offset=offset, timeout=0,
              allowed_updates=["message", "callback_query"])
    for upd in data.get("result", []):
        offset = upd["update_id"] + 1
        if "callback_query" in upd:
            cq = upd["callback_query"]
            if str(cq["message"]["chat"]["id"]) != TG_CHAT:
                continue
            tg("answerCallbackQuery", callback_query_id=cq["id"], text="Got it")
            action, _, date = cq.get("data", "").partition(":")
            d = QUEUE / date
            if action == "approve":
                approve(d)
            elif action == "reject":
                save_status(d, status="rejected")
                tg_text(f"❌ {date} rejected. Badlav chahiye to likho: change {date} <kya badalna hai>")
            continue

        msg = upd.get("message") or {}
        if not TG_CHAT and (msg.get("text") or "").startswith("/start"):
            tg("sendMessage", chat_id=msg["chat"]["id"],
               text=f"Aapka chat id: {msg['chat']['id']}\nIse GitHub secret TELEGRAM_CHAT_ID me daalo.")
            continue
        if str(msg.get("chat", {}).get("id")) != TG_CHAT:
            continue  # ignore strangers
        if msg.get("video") or (msg.get("document", {}).get("mime_type", "").startswith("video")):
            handle_video(msg)
            continue
        text = (msg.get("text") or "").strip()
        low = text.lower()
        if low.startswith(("approve", "ok", "yes", "haan", "publish")):
            approve(pick(text, "pending", "rejected", "changes_requested", "failed"))
        elif low.startswith("reject"):
            d = pick(text, "pending")
            if d:
                save_status(d, status="rejected")
                tg_text(f"❌ {d.name} rejected.")
        elif low.startswith(("change", "edit", "badlo")):
            d = pick(text, "pending", "rejected", "changes_requested", "awaiting_video")
            if d:
                fb = d / "feedback.txt"
                old = fb.read_text() if fb.exists() else ""
                fb.write_text(old + text + "\n", encoding="utf-8")
                save_status(d, status="changes_requested")
                tg_text(f"📝 Feedback save ho gaya ({d.name}). 3 vajta navin version yeil.")
        elif low.startswith(("status", "/status")):
            lines = [f"{d.name}: {load_status(d).get('status')}" for d in sorted(QUEUE.iterdir())[-7:]
                     if (d / "post.json").exists()]
            tg_text("Last posts:\n" + "\n".join(lines))
        elif low.startswith("/start"):
            tg_text(f"Namaskar! Bot ready hai. Aapka chat id: {msg['chat']['id']}")
    OFFSET_FILE.parent.mkdir(exist_ok=True)
    OFFSET_FILE.write_text(str(offset))


def publish_due():
    now = dt.datetime.now(IST)
    for d in posts_with("approved"):
        when = load_post(d).get("publish_at")
        if when:
            try:
                if dt.datetime.fromisoformat(when) > now:
                    continue
            except ValueError:
                pass
        try:
            media_id, link = publish(d)
            save_status(d, status="published", media_id=media_id, permalink=link)
            tg_text(f"🚀 Published! {d.name}\n{link}")
        except Exception as e:  # keep going, report to Telegram
            save_status(d, status="failed", error=str(e))
            tg_text(f"⚠️ {d.name} publish fail hua: {e}\nTheek karke likho: approve {d.name}")


if __name__ == "__main__":
    if not TG_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN missing")
    handle_updates()
    publish_due()
    git_push("Update post status from Telegram")
