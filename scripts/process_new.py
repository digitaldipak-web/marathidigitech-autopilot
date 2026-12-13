"""Find new posts in queue/ (post.json without status.json, or status 'regenerated'),
render the slides, push them to GitHub, and send them to Telegram for approval."""
from common import (QUEUE, approval_buttons, full_caption, git_push, load_post, load_status,
                    save_status, tg_album, tg_text)
from render import render

TYPE_LABEL = {"carousel": "🎠 Carousel", "single": "🖼 Single post", "story": "📱 Story",
              "reel": "🎬 Reel (script)", "storytelling": "📖 Storytelling carousel"}


def main():
    sent = []
    for d in sorted(QUEUE.iterdir()):
        if not (d / "post.json").exists():
            continue
        st = load_status(d)
        if st and st.get("status") not in ("regenerated",):
            continue
        post = load_post(d)
        slides = render(d)
        save_status(d, status="awaiting_video" if post.get("type") == "reel" else "pending")
        sent.append((d, post, slides))

    if not sent:
        print("nothing new")
        return
    git_push("Render new posts for approval")  # images must be online before Instagram can fetch them

    for d, post, slides in sent:
        date = d.name
        label = TYPE_LABEL.get(post.get("type"), post.get("type"))
        if slides:
            tg_album(slides)
        msg = [f"{label} — {date}", f"Topic: {post.get('topic', '')}", ""]
        if post.get("why"):
            msg += [f"Why this topic: {post['why']}", ""]
        if post.get("type") == "reel":
            r = post.get("reel", {})
            msg += ["🎬 REEL SCRIPT", "",
                    "Hooks:", *[f"• {h}" for h in r.get("hooks", [])], "",
                    r.get("script", ""), "",
                    "Shots: " + "; ".join(r.get("shots", [])), "",
                    "On-screen text: " + " | ".join(r.get("on_screen_text", [])), "",
                    "👉 Reel record karke video yahi chat me bhejo. Phir Approve dabao, publish ho jayega.", ""]
        if post.get("type") != "story":
            msg += ["— CAPTION —", full_caption(post), ""]
        msg += ["Approve dabao ya likho: approve", "Badlav chahiye to likho: change <kya badalna hai>"]
        buttons = None if post.get("type") == "reel" else approval_buttons(date)
        tg_text("\n".join(msg), buttons)


if __name__ == "__main__":
    main()
