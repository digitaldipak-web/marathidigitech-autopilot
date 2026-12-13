# @marathidigitech Instagram autopilot

Claude writes a daily post → GitHub Actions renders the design and sends it to Telegram →
you approve → it's published to Instagram. See **SETUP.md** (Hinglish) to switch it on.

- `CLAUDE.md` – what the daily Claude run does
- `CONTENT_PLAN.md` – audience, voice, pillars, weekly rotation, design rules
- `scripts/render.py` – post.json → 1080x1350 JPEG slides (1080x1920 for stories)
- `scripts/process_new.py` – render new posts and send to Telegram
- `scripts/poll.py` – read Telegram approvals, publish via Instagram API
- `queue/<date>/` – one folder per post (post.json, slides, status.json)
