"""Shared helpers: Telegram, Instagram Graph API, git, post status."""
import json
import os
import subprocess
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "queue"

TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = str(os.environ.get("TELEGRAM_CHAT_ID", ""))
IG_TOKEN = os.environ.get("IG_ACCESS_TOKEN", "")
IG_USER = os.environ.get("IG_USER_ID", "me")
IG_API = "https://graph.instagram.com/" + os.environ.get("IG_API_VERSION", "v25.0")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
BRANCH = os.environ.get("GITHUB_REF_NAME", "main")


# ---------------- Telegram ----------------
def tg(method, files=None, **params):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    for k, v in list(params.items()):
        if isinstance(v, (dict, list)):
            params[k] = json.dumps(v)
    r = requests.post(url, data=params, files=files, timeout=60)
    data = r.json()
    if not data.get("ok"):
        print("Telegram error", method, data)
    return data


def tg_text(text, buttons=None):
    # Telegram limit is 4096 chars per message
    chunks = [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]
    for n, chunk in enumerate(chunks):
        params = {"chat_id": TG_CHAT, "text": chunk, "disable_web_page_preview": True}
        if buttons and n == len(chunks) - 1:
            params["reply_markup"] = {"inline_keyboard": buttons}
        tg("sendMessage", **params)


def tg_album(paths, caption=""):
    paths = list(paths)
    for start in range(0, len(paths), 10):
        group = paths[start:start + 10]
        files, media = {}, []
        for i, p in enumerate(group):
            key = f"f{i}"
            files[key] = open(p, "rb")
            item = {"type": "photo", "media": f"attach://{key}"}
            if i == 0 and start == 0 and caption:
                item["caption"] = caption[:1000]
            media.append(item)
        if len(group) == 1:
            tg("sendPhoto", files={"photo": files["f0"]}, chat_id=TG_CHAT, caption=caption[:1000])
        else:
            tg("sendMediaGroup", files=files, chat_id=TG_CHAT, media=media)


def approval_buttons(date):
    return [[{"text": "✅ Approve & Publish", "callback_data": f"approve:{date}"},
             {"text": "❌ Reject", "callback_data": f"reject:{date}"}]]


# ---------------- Post status ----------------
def load_status(d):
    f = Path(d) / "status.json"
    return json.loads(f.read_text()) if f.exists() else {}


def save_status(d, **kw):
    st = load_status(d)
    st.update(kw)
    st["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (Path(d) / "status.json").write_text(json.dumps(st, indent=2, ensure_ascii=False))
    return st


def load_post(d):
    return json.loads((Path(d) / "post.json").read_text(encoding="utf-8"))


def full_caption(post):
    tags = " ".join(post.get("hashtags", []))
    return (post.get("caption", "") + ("\n\n" + tags if tags else "")).strip()


# ---------------- git ----------------
def git_push(msg):
    subprocess.run(["git", "config", "user.name", "ig-autopilot-bot"], cwd=ROOT)
    subprocess.run(["git", "config", "user.email", "ig-autopilot-bot@users.noreply.github.com"], cwd=ROOT)
    subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0:
        return
    subprocess.run(["git", "commit", "-m", msg], cwd=ROOT, check=True)
    for _ in range(3):
        if subprocess.run(["git", "push"], cwd=ROOT).returncode == 0:
            return
        subprocess.run(["git", "pull", "--rebase"], cwd=ROOT)
    raise RuntimeError("git push failed")


def raw_url(path):
    rel = Path(path).resolve().relative_to(ROOT).as_posix()
    return f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{rel}"


# ---------------- Instagram ----------------
def ig(method, path, **params):
    params["access_token"] = IG_TOKEN
    r = requests.request(method, f"{IG_API}/{path}", data=params if method == "POST" else None,
                         params=params if method == "GET" else None, timeout=120)
    data = r.json()
    if "error" in data:
        raise RuntimeError(f"Instagram API error: {data['error'].get('message')}")
    return data


def wait_ready(container_id, tries=30, delay=10):
    for _ in range(tries):
        st = ig("GET", container_id, fields="status_code").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {container_id} status {st}")
        time.sleep(delay)
    raise RuntimeError("container not ready in time")


def publish(d):
    """Publish the post in folder d. Returns (media_id, permalink)."""
    d = Path(d)
    post = load_post(d)
    kind = post.get("type", "carousel")
    caption = full_caption(post)
    slides = sorted(d.glob("slide_*.jpg"))
    video = d / "reel.mp4"

    if kind == "reel":
        if not video.exists():
            raise RuntimeError("Reel video abhi nahi mila. Telegram pe video bhejo.")
        cid = ig("POST", f"{IG_USER}/media", media_type="REELS", video_url=raw_url(video),
                 caption=caption, share_to_feed="true")["id"]
    elif kind == "story":
        cid = ig("POST", f"{IG_USER}/media", media_type="STORIES", image_url=raw_url(slides[0]))["id"]
    elif len(slides) == 1:
        cid = ig("POST", f"{IG_USER}/media", image_url=raw_url(slides[0]), caption=caption)["id"]
    else:
        children = []
        for s in slides[:10]:
            children.append(ig("POST", f"{IG_USER}/media", image_url=raw_url(s), is_carousel_item="true")["id"])
        for c in children:
            wait_ready(c, tries=12, delay=5)
        cid = ig("POST", f"{IG_USER}/media", media_type="CAROUSEL", children=",".join(children),
                 caption=caption)["id"]
    wait_ready(cid)
    media_id = ig("POST", f"{IG_USER}/media_publish", creation_id=cid)["id"]
    try:
        link = ig("GET", media_id, fields="permalink").get("permalink", "")
    except Exception:
        link = ""
    return media_id, link
