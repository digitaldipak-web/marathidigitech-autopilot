"""Daily content writer that runs inside GitHub Actions with the free Gemini API.

1. If a post has status 'changes_requested', rewrite it using feedback.txt.
2. Otherwise, if today's post (IST) doesn't exist yet, research headlines and write it.
Then process_new.py renders it and sends it to Telegram.
"""
import datetime as dt
import json
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET

import requests

from common import QUEUE, ROOT, load_status, save_status

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KEY = os.environ.get("GEMINI_API_KEY", "")
MODELS = [m for m in [os.environ.get("GEMINI_MODEL"), "gemini-flash-latest", "gemini-2.5-flash"] if m]

ROTATION = {0: "carousel (practical how-to)", 1: "single (one strong tip / myth-buster)",
            2: "carousel (storytelling)", 3: "reel (script for the creator to record)",
            4: "carousel (knowledge: framework / checklist / mistakes)",
            5: "single (engagement question)", 6: "story (one 1080x1920 poll-style question)"}

NEWS_QUERIES = ["Instagram new feature", "Instagram algorithm update", "AI tools content creators",
                "ChatGPT new feature", "Meta ads update India", "digital marketing India small business"]


def headlines(limit=25):
    out = []
    for q in NEWS_QUERIES:
        url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q + " when:7d")
               + "&hl=en-IN&gl=IN&ceid=IN:en")
        try:
            root = ET.fromstring(requests.get(url, timeout=20).content)
            for item in root.iter("item"):
                out.append(f"- {item.findtext('title')} ({item.findtext('link')})")
                if len(out) >= limit:
                    return out
        except Exception as e:
            print("news fetch failed", q, e)
    return out


def recent_topics(n=14):
    rows = []
    for d in sorted(QUEUE.iterdir())[-n:]:
        f = d / "post.json"
        if f.exists():
            p = json.loads(f.read_text(encoding="utf-8"))
            rows.append(f"- {d.name} [{p.get('type')}] {p.get('topic')}")
    return rows


def gemini(prompt):
    last = None
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9}}
        r = requests.post(url, params={"key": KEY}, json=body, timeout=180)
        if r.status_code == 200:
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        last = f"{model}: {r.status_code} {r.text[:300]}"
        print("Gemini failed", last)
    raise RuntimeError(last)


def build_prompt(date, kind, extra=""):
    plan = (ROOT / "CONTENT_PLAN.md").read_text(encoding="utf-8")
    rules = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    schema = rules[rules.find("## post.json schema"):]
    return f"""You are the content team for the Instagram account @marathidigitech.

{plan}

Today is {date} (IST). Today's format: {kind}.

Recent news headlines (last 7 days) - use one only if it's relevant and useful for this audience:
{chr(10).join(headlines())}

Posts from the last 2 weeks - do NOT repeat these topics or hooks:
{chr(10).join(recent_topics()) or '- none yet'}
{extra}
Write ONE post as JSON following this schema and rules exactly (date = {date}; omit publish_at):
{schema}

Return only the JSON object."""


def validate(post, date):
    post["date"] = date
    post.pop("publish_at", None)
    t = post.get("type")
    if t not in ("carousel", "single", "story", "reel"):
        raise ValueError(f"bad type {t}")
    if t == "reel":
        post["slides"] = []
        assert post.get("reel", {}).get("script"), "reel script missing"
    else:
        assert post.get("slides"), "no slides"
        post["slides"] = post["slides"][:10]
        if t in ("single", "story"):
            post["slides"] = post["slides"][:1]
    assert post.get("caption") or t == "story", "caption missing"
    return post


def write(d, post):
    d.mkdir(parents=True, exist_ok=True)
    (d / "post.json").write_text(json.dumps(post, indent=2, ensure_ascii=False), encoding="utf-8")
    for old in d.glob("slide_*.jpg"):
        old.unlink()


def main():
    if not KEY:
        raise SystemExit("GEMINI_API_KEY secret missing")
    did = False
    for d in sorted(QUEUE.iterdir()):
        if load_status(d).get("status") == "changes_requested":
            old = (d / "post.json").read_text(encoding="utf-8")
            fb = (d / "feedback.txt").read_text(encoding="utf-8") if (d / "feedback.txt").exists() else ""
            kind = json.loads(old).get("type")
            extra = f"\nThis is a REWRITE. Previous version:\n{old}\n\nCreator's feedback (apply it):\n{fb}\n"
            write(d, validate(gemini(build_prompt(d.name, kind, extra)), d.name))
            save_status(d, status="regenerated")
            did = True

    today = dt.datetime.now(IST).date()
    d = QUEUE / today.isoformat()
    if not (d / "post.json").exists() and os.environ.get("ONLY_CHANGES") != "1":
        kind = ROTATION[today.weekday()]
        post = validate(gemini(build_prompt(today.isoformat(), kind)), today.isoformat())
        write(d, post)
        with open(ROOT / "research_log.md", "a", encoding="utf-8") as f:
            f.write(f"- {today}: {post.get('topic')} — {post.get('why', '')}\n")
        did = True
    print("generated" if did else "nothing to do")


if __name__ == "__main__":
    main()
