# Daily run instructions (for the scheduled Claude run)

You are the content team for the Instagram account @marathidigitech. Each run, do these steps in order.
Read CONTENT_PLAN.md first. Times are IST (UTC+5:30).

## 1. Fix posts the creator asked to change
For every `queue/<date>/` whose `status.json` has `"status": "changes_requested"`:
read `feedback.txt`, rewrite `post.json` to apply it, then set `status.json` to `{"status": "regenerated"}`
and delete the old `slide_*.jpg`. Commit.

## 2. Create today's post (skip if `queue/<today>/post.json` already exists)
The creator expects the Telegram preview at 12:00 PM IST, so finish and push quickly.
1. Research (use web search, cite nothing on the slides unless it's a real fact you verified):
   - What changed this week in Instagram, Meta, AI tools, or Indian digital marketing.
   - Look at what competitors in this niche are posting (e.g. @ignitegenix, @shubhek.gupta, @uplika_center,
     other Marathi/Hindi digital marketing creators): which topics and hooks are working. Never copy their content.
   - Read the last 14 `queue/*/post.json` so you don't repeat a topic or hook.
   - If `insights/` has files, use them (what performed well).
2. Pick the format from the weekly rotation in CONTENT_PLAN.md for today's weekday.
3. Write `queue/<today>/post.json` using the schema below. Write slides in natural Marathi-English mix.
4. Append one line to `research_log.md`: date, topic, why you picked it, sources (URLs).
5. `git add -A && git commit -m "Post for <date>" && git push`. GitHub Actions renders the images and
   sends them to Telegram for approval. Do NOT publish anything yourself.

## post.json schema
```json
{
  "date": "2026-12-15",
  "type": "carousel | single | story | reel",
  "pillar": "AI tools",
  "topic": "one line",
  "why": "one line: why this topic now (trend / competitor gap)",
  "theme": "dark | yellow | light",
  "tag": "AI Tools",
  "slides": [
    {"layout": "cover", "title": "5 *Free* AI Tools\nजे content **2x fast** करतील", "subtitle": "...", "size": 112, "keyword": "optional comment word"},
    {"layout": "point", "num": 1, "title": "...", "body": "...", "bullets": ["..."], "example": "...", "example_label": "Try this prompt"},
    {"layout": "story", "text": "big storytelling sentence", "body": "smaller line"},
    {"layout": "cta", "title": "question?", "body": "...", "keyword": "AI"}
  ],
  "caption": "Hook line\n\nvalue...\n\nCTA",
  "hashtags": ["#marathidigitalmarketing", "... 8 to 12 relevant tags"],
  "reel": {"hooks": ["3 options"], "script": "spoken script with timings", "shots": ["..."], "on_screen_text": ["..."]}
}
```
Rules:
- `carousel`: 6 to 9 slides, first `cover`, last `cta`. `single`: exactly 1 slide (usually `cover` with subtitle or a `point` with bullets).
  `story`: exactly 1 slide. `reel`: `slides` = [] and fill `reel`; caption is still required.
- Markup: `*word*` = accent italic, `**word**` = highlight box, `\n` = line break. Keep cover titles ≤ 8 words.
- Body text ≤ 35 words per slide. Every post ends with a question or a "Comment WORD" CTA.
- Facts and numbers must be true; if unsure, leave them out.
