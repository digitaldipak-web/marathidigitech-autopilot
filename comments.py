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
import sys
import time

import requests

from common import IG_TOKEN, IG_USER, QUEUE, ROOT, TG_CHAT, TG_TOKEN, git_push, ig, load_post, load_status, tg_text

CONFIG_FILE = ROOT / "comment_replies.json"
STATE_FILE = ROOT / "state" / "comment_replies.json"
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODELS = [m for m in [os.environ.get("GEMINI_MODEL"), "gemini-flash-latest", "gemini-2.5-flash"] if m]
REPORT = os.environ.get("REPORT") == "1"
NEEDED = ["instagram_basic", "instagram_manage_comments", "instagram_manage_messages"]
UTC = dt.timezone.utc
sys.stdout.reconfigure(line_buffering=True)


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


def guide_text(cfg, word, name, post):
    entry = {k.upper(): v for k, v in cfg.get("keywords", {}).items()}.get(word, {})
    text = fill(entry.get("dm") or cfg.get("default_dm", ""), name=name, keyword=word,
                post_summary=post_summary(post))
    if entry.get("link"):
        text += "\n\n📎 " + entry["link"]
    return text


PROFILE_URL = {"url": ""}


def gate_messages(text, cfg, quick_reply=True):
    """Richest first: button 'Follow करा' (opens profile) + quick reply 'Follow केलं ✅', then simpler."""
    btn = cfg.get("follow_button", "👤 Follow करा")
    quick = [{"content_type": "text", "title": cfg.get("followed_button", "Follow केलं ✅")[:20],
              "payload": "FOLLOWED"}]
    tpl = {"type": "template", "payload": {"template_type": "button", "text": text[:640],
           "buttons": [{"type": "web_url", "url": PROFILE_URL["url"], "title": btn[:20]}]}}
    plain = (text + "\n\n👉 " + PROFILE_URL["url"])[:990]  # no button? give the profile link instead
    if not quick_reply:
        return [{"attachment": tpl}, {"text": plain}]
    return [{"attachment": tpl, "quick_replies": quick}, {"text": plain, "quick_replies": quick},
            {"text": plain}]


PAGES = {"ids": None}


def senders():
    """Where a normal DM can be sent from: the IG account, then its Facebook Page(s)."""
    if PAGES["ids"] is None:
        PAGES["ids"] = []
        try:
            for p in ig("GET", "me/accounts", fields="id,instagram_business_account").get("data", []):
                if str((p.get("instagram_business_account") or {}).get("id")) == str(IG_USER):
                    PAGES["ids"].append(p["id"])
        except Exception as e:
            print("me/accounts failed:", e)
    return [IG_USER] + PAGES["ids"]


def send_variants(recipient, variants):
    last = None
    owners = [IG_USER] if "comment_id" in recipient else senders()
    for owner in owners:
        for v in variants:
            try:
                extra = {} if "comment_id" in recipient else {"messaging_type": "RESPONSE"}
                return ig("POST", f"{owner}/messages", recipient=json.dumps(recipient),
                          message=json.dumps(v, ensure_ascii=False), **extra)
            except Exception as e:
                last = e
                print(f"send via {owner} failed ({list(v)}):", e)
                if "allowed window" in str(e):
                    break  # simpler message won't help, try the next sender
    raise last


def send_dm(igsid, text):
    return send_variants({"id": igsid}, [{"text": text[:990]}])


def profile(igsid):
    return ig("GET", igsid, fields="username,is_user_follow_business")


def list_conversations(state):
    """Recent Instagram DM threads. Tries the IG account first, then its Facebook Page."""
    fields = "participants,updated_time,messages.limit(5){id,from,message,created_time}"
    owners = [state["conv_owner"]] if state.get("conv_owner") else []
    owners.append(IG_USER)
    try:
        for p in ig("GET", "me/accounts", fields="id,instagram_business_account").get("data", []):
            if str((p.get("instagram_business_account") or {}).get("id")) == str(IG_USER):
                owners.append(p["id"])
    except Exception as e:
        print("me/accounts failed", e)
    last = None
    for owner in dict.fromkeys(owners):
        try:
            data = ig("GET", f"{owner}/conversations", platform="instagram", fields=fields, limit=25)
            state["conv_owner"] = owner
            return data.get("data", [])
        except Exception as e:
            last = e
            print("conversations failed for", owner, e)
    raise RuntimeError(f"DM inbox padh nahi paaye: {last}")


def check_follow_gate(cfg, state, by_media, log, problems):
    """People who commented a keyword were asked to follow and reply. When they reply,
    check if they follow; if yes send the guide, if not remind them (once per reply)."""
    gate = state.setdefault("gate", {})
    waiting = {k: v for k, v in gate.items() if v.get("status") == "waiting"}
    if not waiting:
        return
    convs = list_conversations(state)
    for conv in convs:
        for msg in (conv.get("messages") or {}).get("data", []):
            frm = msg.get("from") or {}
            uid, uname = str(frm.get("id", "")), (frm.get("username") or "").lower()
            key = uid if uid in waiting else uname if uname in waiting else None
            if not key:
                continue
            g = waiting[key]
            if msg["created_time"] <= g["asked_at"] or msg["id"] == g.get("seen_msg"):
                break  # newest message first; nothing new from this person
            name = frm.get("username") or g.get("name", "")
            print(f"gate: @{name} msg_from_id={uid} key={key} msg_time={msg['created_time']} asked={g['asked_at']}")
            try:
                prof = profile(uid)
                print(f"gate: @{name} follows={prof.get('is_user_follow_business')}")
                if prof.get("is_user_follow_business"):
                    send_dm(uid, guide_text(cfg, g["keyword"], name, by_media.get(g.get("media", ""))))
                    g["status"] = "delivered"
                    g["delivered_at"] = now().isoformat()
                    log.append(f"✅ @{name} ne follow kiya → {g['keyword']} guide bheji")
                else:
                    send_variants({"id": uid}, gate_messages(
                        fill(cfg.get("not_following_dm", ""), name=name, keyword=g["keyword"]), cfg))
                    log.append(f"⏳ @{name} ne abhi follow nahi kiya → reminder bheja")
                g["seen_msg"] = msg["id"]  # only after success, so a failure is retried next run
            except Exception as e:
                if "allowed window" in str(e):
                    # Instagram didn't count this as a real reply (no 24h window) -> skip it, wait for a real one
                    g["seen_msg"] = msg["id"]
                    print(f"window closed for @{name}, waiting for a new message")
                    problems.append(f"@{name} la guide pathavta ala nahi (Instagram: 24h window band). "
                                    "Tyanni DM madhe navin message pathavla ki bot parat try karel.")
                else:
                    problems.append(f"Follow check fail (@{name}): {e}")
            break
    # give up on people who never answered within 7 days
    cutoff = (now() - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    state["gate"] = {k: v for k, v in gate.items() if v.get("asked_at", "") > cutoff
                     or (v.get("status") == "delivered" and v.get("delivered_at", "") > (now() - dt.timedelta(days=30)).isoformat())}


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


def inbox_ok(state):
    try:
        list_conversations(state)
        return True
    except Exception as e:
        print(e)
        return False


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
    PROFILE_URL["url"] = f"https://www.instagram.com/{my_name}/"
    ignore = {u.lower().lstrip("@") for u in cfg.get("ignore_usernames", [])} | {my_name}
    max_age = dt.timedelta(days=cfg.get("max_comment_age_days", 7))
    budget = cfg.get("max_replies_per_run", 25)
    config_words = {k.upper(): v for k, v in cfg.get("keywords", {}).items()}
    by_media = queue_posts_by_media()
    gate_on = cfg.get("follow_gate", False)
    if gate_on and not inbox_ok(state):
        gate_on = False  # can't read replies -> send the guide directly so nobody is left waiting
        problems.append("Follow-gate ON hai par DM inbox padh nahi pa rahe, isliye guide seedha bhej rahe hain.")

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
        params = {"fields": "id,text,username,from,timestamp,replies{username}", "limit": 50}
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
                        uid = str((c.get("from") or {}).get("id") or "")
                        gate = state.setdefault("gate", {})
                        gkey = uid or name.lower()
                        follow_gate = gate_on
                        before = gate.get(gkey, {})
                        if follow_gate and before.get("keyword") == word:
                            # already waiting -> don't ask again; already followed -> send the guide directly
                            follow_gate = "skip" if before.get("status") == "waiting" else False
                        if cfg.get("send_dm", True) and follow_gate != "skip":
                            if follow_gate:
                                dm = fill(cfg.get("follow_gate_dm", ""), name=name, keyword=word)
                            else:
                                dm = guide_text(cfg, word, name, post)
                            try:
                                if follow_gate:
                                    send_variants({"comment_id": cid}, gate_messages(dm, cfg))
                                else:
                                    # guide + "Follow करा" button (falls back to plain text)
                                    send_variants({"comment_id": cid}, gate_messages(dm, cfg, quick_reply=False))
                                dm_sent = True
                                if follow_gate:
                                    gate[gkey] = {"status": "waiting", "keyword": word, "name": name,
                                                  "media": str(m["id"]), "asked_at": c["timestamp"]}
                            except Exception as e:
                                problems.append(f"DM fail (@{name}): {e}")
                        if dm_sent and follow_gate:
                            pub = random.choice(cfg.get("follow_gate_public_replies") or ["@{name} DM check करा 📩"])
                        elif dm_sent or follow_gate == "skip":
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

    if gate_on:
        try:
            check_follow_gate(cfg, state, by_media, log, problems)
        except Exception as e:
            problems.append(str(e))

    # forget ids older than 30 days so the file stays small
    cutoff = now() - dt.timedelta(days=30)
    state["done"] = {k: v for k, v in done.items() if dt.datetime.fromisoformat(v) > cutoff}

    if log and cfg.get("telegram_summary", True):
        tg_text("💬 Comment auto-reply:\n" + "\n".join(log))
    for p in problems:
        print("PROBLEM:", p)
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
                f"DM: {'ON' if cfg.get('send_dm', True) else 'OFF'}, "
                f"Follow-gate: {'ON' if cfg.get('follow_gate') else 'OFF'}"
                + (f", DM inbox: {'✅ padh pa rahe hain' if inbox_ok(state) else '❌ nahi padh pa rahe'}"
                   if cfg.get('follow_gate') else ""))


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
