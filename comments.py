"""Auto-reply to new comments on @marathidigitech posts (runs every ~10 min in GitHub Actions).

- Looks at the latest posts, reads their comments, and answers each new comment once.
- Comment has the post's CTA keyword (e.g. GROWTH) -> sends a private reply (DM) with the guide,
  then a public reply "DM check करा 📩".
- Other comments -> short friendly public reply (Gemini if GEMINI_API_KEY is set, else from the list).
- Settings live in comment_replies.json (repo root). Replied ids are kept in state/comment_replies.json.
- REPORT=1 (manual "Run workflow") sends a permission/status report to Telegram.

Instagram limits: a private reply must be sent within 7 days of the comment, only once per comment.
"""
import datetime as dt
import json
import os
import random
import re
import time

import requests

from common import IG_TOKEN, IG_USER, QUEUE, ROOT, TG_CHAT, TG_TOKEN, git_push, ig, load_post, load_status, tg_text

CONFIG_FILE = ROOT / "comment_replies.json"
STATE_FILE = ROOT / "state" / "comment_replies.json"
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODELS = [m for m in [os.environ.get("GEMINI_MODEL"), "gemini-flash-latest", "gemini-2.5-flash"] if m]
REPORT = os.environ.get("REPORT") == "1"
NEEDED = ["instagram_basic", "instagram_manage_comments", "instagram_manage_messages", "pages_read_engagement"]
UTC = dt.timezone.utc


def now():
    return dt.datetime.now(UTC)


def parse_ts(s):
    # Instagram format: 2026-12-16T06:14:28+0000
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def clean(text):
    return re.sub(r"\*+", "", text or "").replace("\n", " ").strip()


def fill(template, **kw):
    out = template
    for k, v in kw.items():
        out = out.replace("{" + k + "}", str(v))
    return out


# ---------------- what we know about our own posts ----------------
def queue_posts_by_media():
    """media_id -> post.json for posts that were published by the autopilot."""
    out = {}
    for d in sorted(QUEUE.iterdir()):
        mid = load_status(d).get("media_id")
        if mid and (d / "post.json").exists():
            try:
                out[str(mid)] = load_post(d)
            except ValueError:
                pass
    return out


def post_keywords(post):
    words = set()
    for s in (post or {}).get("slides", []):
        if s.get("keyword"):
            words.add(str(s["keyword"]).strip().upper())
    return words


def caption_keywords(caption):
    # "Comment 'WORD'" / comment "WORD" / कमेंट 'WORD'
    pat = r"(?:comment|कमेंट|कॉमेंट)\s*(?:करा|kara|karo)?\s*[\"'‘“]([A-Za-z0-9]{2,20})[\"'’”]"
    found = {m.upper() for m in re.findall(pat, caption or "", flags=re.I)}
    found |= {m.upper() for m in re.findall(r"[\"'‘“]([A-Z0-9]{2,20})[\"'’”]\s*(?:comment|कमेंट|कॉमेंट)", caption or "")}
    return found


def post_summary(post, limit=650):
    if not post:
        return ""
    lines = []
    for s in post.get("slides", []):
        if s.get("layout") == "point":
            line = f"✅ {clean(s.get('title'))}"
            if s.get("example"):
                line += f": {clean(s.get('example'))}"
            lines.append(line)
    text = "\n".join(lines) or clean(post.get("topic"))
    return text[:limit]


def has_keyword(text, word):
    return re.search(r"(?<![A-Z0-9])" + re.escape(word) + r"(?![A-Z0-9])", (text or "").upper()) is not None


# ---------------- replies ----------------
def gemini_reply(style, caption, comment):
    if not GEMINI_KEY:
        return None
    prompt = (f"{style}\n\nPost caption (for context):\n{(caption or '')[:600]}\n\n"
              f"Comment:\n{comment}\n\nWrite only the reply text.")
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            r = requests.post(url, params={"key": GEMINI_KEY}, timeout=60,
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {"temperature": 0.8, "maxOutputTokens": 200}})
            if r.status_code == 200:
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"')
                if text:
                    return text[:300]
            print("Gemini failed", model, r.status_code, r.text[:200])
        except Exception as e:  # network / parse problem -> try next model
            print("Gemini error", model, e)
    return None


def public_reply(comment_id, text):
    return ig("POST", f"{comment_id}/replies", message=text)


def private_reply(comment_id, text):
    return ig("POST", f"{IG_USER}/messages",
              recipient=json.dumps({"comment_id": comment_id}),
              message=json.dumps({"text": text[:990]}, ensure_ascii=False))


# ---------------- report / alerts ----------------
def permissions():
    try:
        data = ig("GET", "me/permissions").get("data", [])
        return {p["permission"] for p in data if p.get("status") == "granted"}
    except Exception as e:
        print("permissions check failed", e)
        return None


def permission_text(granted):
    if granted is None:
        return "Permissions list nahi mili (token type ki wajah se), isliye neeche ka test result dekho."
    missing = [p for p in NEEDED if p not in granted]
    if not missing:
        return "✅ Saari zaroori permissions hain: " + ", ".join(NEEDED)
    return "❌ Ye permissions missing hain: " + ", ".join(missing)


def alert(state, text):
    """Send an error to Telegram at most once every 6 hours."""
    last = state.get("last_alert", 0)
    if REPORT or time.time() - last > 6 * 3600:
        tg_text("💬 Comment auto-reply: " + text)
        state["last_alert"] = time.time()


# ---------------- main ----------------
def run(state):
    cfg = load_json(CONFIG_FILE, {})
    done = state.setdefault("done", {})
    log = []          # lines for the Telegram summary
    problems = []

    if not cfg.get("enabled", True) and not REPORT:
        print("Comment auto-reply disabled in comment_replies.json")
        return

    me = ig("GET", IG_USER, fields="username")
    my_name = me.get("username", "").lower()
    ignore = {u.lower().lstrip("@") for u in cfg.get("ignore_usernames", [])} | {my_name}
    max_age = dt.timedelta(days=cfg.get("max_comment_age_days", 7))
    budget = cfg.get("max_replies_per_run", 25)
    config_words = {k.upper(): v for k, v in cfg.get("keywords", {}).items()}
    by_media = queue_posts_by_media()

    media = ig("GET", f"{IG_USER}/media", fields="id,caption,comments_count,timestamp,permalink",
               limit=cfg.get("check_last_posts", 10)).get("data", [])
    checked = 0
    for m in media:
        if budget <= 0:
            break
        if not m.get("comments_count") or now() - parse_ts(m["timestamp"]) > dt.timedelta(days=60):
            continue
        post = by_media.get(str(m["id"]))
        post_words = post_keywords(post) | caption_keywords(m.get("caption"))
        url = f"{m['id']}/comments"
        params = {"fields": "id,text,username,timestamp,replies{username}", "limit": 50}
        for _page in range(4):
            data = ig("GET", url, **params)
            for c in data.get("data", []):
                cid = c["id"]
                if cid in done or budget <= 0:
                    continue
                checked += 1
                name = (c.get("username") or "").lstrip("@")
                if name.lower() in ignore:
                    done[cid] = now().isoformat()
                    continue
                if any((r.get("username") or "").lower() == my_name
                       for r in (c.get("replies") or {}).get("data", [])):
                    done[cid] = now().isoformat()  # already answered by hand
                    continue
                if now() - parse_ts(c["timestamp"]) > max_age:
                    continue

                text = c.get("text", "")
                word = next((w for w in sorted(set(config_words) | post_words) if has_keyword(text, w)), None)
                try:
                    if word:
                        dm_sent = False
                        if cfg.get("send_dm", True):
                            tmpl = config_words.get(word, {}).get("dm") or cfg.get("default_dm", "")
                            dm = fill(tmpl, name=name, keyword=word, post_summary=post_summary(post))
                            try:
                                private_reply(cid, dm)
                                dm_sent = True
                            except Exception as e:
                                problems.append(f"DM fail (@{name}): {e}")
                        if dm_sent:
                            pub = random.choice(cfg.get("keyword_public_replies") or ["@{name} DM check करा 📩"])
                        else:
                            pub = cfg.get("keyword_public_reply_if_dm_fails",
                                          "@{name} धन्यवाद 🙏 आम्हाला '{keyword}' असा DM करा, लगेच guide पाठवतो!")
                        public_reply(cid, fill(pub, name=name, keyword=word))
                        log.append(f"🔑 @{name}: \"{text[:60]}\" → {'DM + ' if dm_sent else ''}reply")
                    elif cfg.get("reply_to_other_comments", True):
                        reply = None
                        if cfg.get("use_gemini_for_other_comments", True):
                            reply = gemini_reply(cfg.get("gemini_style", ""), m.get("caption"), text)
                            if reply and not reply.startswith("@"):
                                reply = f"@{name} {reply}"
                        if not reply:
                            reply = fill(random.choice(cfg.get("other_comment_replies") or ["धन्यवाद @{name} 🙏"]),
                                         name=name)
                        public_reply(cid, reply)
                        log.append(f"💬 @{name}: \"{text[:60]}\" → {reply[:80]}")
                    else:
                        done[cid] = now().isoformat()
                        continue
                    done[cid] = now().isoformat()
                    budget -= 1
                    time.sleep(3)
                except Exception as e:
                    problems.append(f"Reply fail (@{name}): {e}")
            nxt = data.get("paging", {}).get("next")
            if not nxt or budget <= 0:
                break
            after = data.get("paging", {}).get("cursors", {}).get("after")
            if not after:
                break
            params["after"] = after

    # forget ids older than 30 days so the file stays small
    cutoff = now() - dt.timedelta(days=30)
    state["done"] = {k: v for k, v in done.items() if dt.datetime.fromisoformat(v) > cutoff}

    if log and cfg.get("telegram_summary", True):
        tg_text("💬 Comment auto-reply:\n" + "\n".join(log))
    if problems:
        hint = ""
        if any("permission" in p.lower() or "(#10)" in p or "(#200)" in p or "(#3)" in p for p in problems):
            hint = "\n\n" + permission_text(permissions())
        alert(state, "kuch replies fail huye:\n" + "\n".join(problems[:5]) + hint)
    if REPORT:
        tg_text("💬 Comment auto-reply report\n"
                f"Account: @{my_name}\nPosts dekhe: {len(media)}, naye comments: {checked}, "
                f"replies: {len(log)}, errors: {len(problems)}\n"
                f"{permission_text(permissions())}\n"
                f"Auto-reply: {'ON' if cfg.get('enabled', True) else 'OFF'}, "
                f"DM: {'ON' if cfg.get('send_dm', True) else 'OFF'}")


if __name__ == "__main__":
    if not IG_TOKEN:
        raise SystemExit("IG_ACCESS_TOKEN missing")
    st = load_json(STATE_FILE, {})
    try:
        run(st)
    except Exception as e:
        msg = str(e)
        print("Comment auto-reply failed:", msg)
        if TG_TOKEN and TG_CHAT:
            alert(st, f"chal nahi paaya: {msg}\n\n{permission_text(permissions())}")
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    git_push("Comment auto-reply state")
