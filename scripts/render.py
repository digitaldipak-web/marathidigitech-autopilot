"""Render a post.json into Instagram-ready JPEG slides.

Usage: python scripts/render.py queue/2026-12-14
Writes slide_01.jpg, slide_02.jpg ... into the same folder.

Text markup inside any title/body:
  *word*   -> accent colour, italic serif (like "real sound." in the references)
  **word** -> highlighted box (yellow marker)
"""
import html
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
HANDLE = os.environ.get("IG_HANDLE", "@marathidigitech")

SIZES = {"feed": (1080, 1350), "story": (1080, 1920)}

THEMES = {
    # dark, like @uplika_center / @ignitegenix
    "dark": {"bg": "radial-gradient(120% 80% at 50% 0%, #2a1a1a 0%, #111 55%, #050505 100%)",
             "fg": "#ffffff", "muted": "#b9b9b9", "accent": "#FFD60A", "accent2": "#FF3B30", "hl_fg": "#0b0b0b",
             "card": "rgba(255,255,255,0.06)", "pill_bg": "#1f1f1f", "pill_fg": "#ffffff"},
    # yellow cover, like @shubhek.gupta
    "yellow": {"bg": "linear-gradient(160deg, #FFE14D 0%, #FFC300 100%)",
               "fg": "#0b0b0b", "muted": "#3a3a3a", "accent": "#D7261E", "accent2": "#D7261E", "hl_fg": "#ffffff",
               "card": "rgba(0,0,0,0.07)", "pill_bg": "#0b0b0b", "pill_fg": "#FFE14D"},
    # light, clean knowledge slides
    "light": {"bg": "linear-gradient(180deg, #f6f1ea 0%, #efe7dc 100%)",
              "fg": "#141414", "muted": "#555", "accent": "#E4572E", "accent2": "#E4572E", "hl_fg": "#ffffff",
              "card": "#ffffff", "pill_bg": "#141414", "pill_fg": "#ffffff"},
}


def md(text):
    """Escape HTML, then apply **highlight** and *accent* markup and line breaks."""
    t = html.escape(str(text or ""))
    t = re.sub(r"\*\*(.+?)\*\*", r'<span class="hl">\1</span>', t)
    t = re.sub(r"\*(.+?)\*", r'<span class="ac">\1</span>', t)
    return t.replace("\n", "<br>")


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@500;600;700;800;900&family=Mukta:wght@500;600;700;800&family=Playfair+Display:ital,wght@1,700;1,800&display=block');
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:%(w)dpx;height:%(h)dpx;overflow:hidden}
body{background:%(bg)s;color:%(fg)s;font-family:'Poppins','Mukta',sans-serif;
  padding:%(pad)dpx 84px;display:flex;flex-direction:column;position:relative}
.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:40px}
.pill{background:%(pill_bg)s;color:%(pill_fg)s;font-weight:700;font-size:26px;letter-spacing:2px;
  padding:12px 26px;border-radius:999px;text-transform:uppercase;display:inline-flex;gap:12px;align-items:center}
.pill:before{content:'';width:12px;height:12px;border-radius:50%%;background:%(accent2)s}
.count{font-weight:600;font-size:28px;color:%(muted)s}
.main{flex:1;display:flex;flex-direction:column;justify-content:center;overflow:hidden}
h1{font-weight:900;line-height:1.05;letter-spacing:-1.5px}
h2{font-weight:800;line-height:1.12;letter-spacing:-0.5px;font-size:72px;margin-bottom:30px}
.ac{font-family:'Playfair Display','Mukta',serif;font-style:italic;color:%(accent)s;font-weight:800}
.hl{background:%(accent)s;color:%(hl_fg)s;padding:0 14px;white-space:nowrap;border-radius:10px;box-decoration-break:clone;-webkit-box-decoration-break:clone}
.sub{font-size:40px;color:%(muted)s;font-weight:500;line-height:1.35;margin-top:34px}
.body{font-size:42px;line-height:1.45;font-weight:500}
.num{width:110px;height:110px;border-radius:28px;background:%(accent)s;color:#0b0b0b;font-weight:900;
  font-size:60px;display:flex;align-items:center;justify-content:center;margin-bottom:40px}
ul{list-style:none;margin-top:10px}
li{font-size:40px;line-height:1.35;font-weight:600;padding:22px 28px;margin-bottom:18px;
  background:%(card)s;border-radius:22px;display:flex;gap:20px}
li:before{content:'✓';color:%(accent)s;font-weight:900}
.box{margin-top:36px;background:%(card)s;border-left:10px solid %(accent)s;border-radius:18px;
  padding:30px 34px;font-size:36px;line-height:1.4;font-weight:500}
.box b{display:block;font-size:26px;letter-spacing:2px;text-transform:uppercase;color:%(accent)s;margin-bottom:10px}
.quote{font-size:64px;font-weight:800;line-height:1.25}
.kw{display:inline-block;margin-top:44px;border:3px solid %(fg)s;border-radius:999px;padding:20px 40px;
  font-size:40px;font-weight:700}
.kw span{color:%(accent)s}
.foot{display:flex;justify-content:space-between;align-items:center;margin-top:40px;font-size:30px;
  font-weight:600;color:%(muted)s}
.foot .sw{color:%(accent)s}
"""

FIT_JS = """
() => {
  const main = document.querySelector('.main');
  const el = document.querySelector('[data-fit]');
  if (!main || !el) return;
  let size = parseFloat(getComputedStyle(el).fontSize);
  while (main.scrollHeight > main.clientHeight + 2 && size > 34) {
    size -= 3; el.style.fontSize = size + 'px';
  }
  // shrink every text block if still overflowing
  let scale = 1;
  while (main.scrollHeight > main.clientHeight + 2 && scale > 0.6) {
    scale -= 0.04; main.style.zoom = scale;
  }
}
"""


def slide_html(s, idx, total, post):
    layout = s.get("layout", "point")
    theme = THEMES[s.get("theme") or post.get("theme") or "dark"]
    fmt = "story" if post.get("type") == "story" else "feed"
    w, h = SIZES[fmt]
    css = CSS % dict(theme, w=w, h=h, pad=150 if fmt == "story" else 80)

    tag = s.get("tag") or post.get("tag") or "Marathi Digital Tip"
    count = f'<div class="count">{idx}/{total}</div>' if total > 1 else ""
    top = f'<div class="top"><div class="pill">{md(tag)}</div>{count}</div>'
    swipe = '<span class="sw">Swipe →</span>' if idx < total else '<span class="sw">Save ⭐ Share</span>'
    foot = f'<div class="foot"><span>{HANDLE}</span>{swipe}</div>'

    if layout == "cover":
        size = s.get("size", 120)
        inner = f'<h1 data-fit style="font-size:{size}px">{md(s.get("title"))}</h1>'
        if s.get("subtitle"):
            inner += f'<div class="sub">{md(s["subtitle"])}</div>'
        if s.get("keyword"):
            inner += f'<div><div class="kw">Comment "<span>{md(s["keyword"])}</span>" for the guide</div></div>'
    elif layout == "story":  # storytelling text slide
        qs = 92 if fmt == "story" else 64
        inner = f'<div class="quote" data-fit style="font-size:{qs}px">{md(s.get("text") or s.get("title"))}</div>'
        if s.get("body"):
            inner += f'<div class="sub">{md(s["body"])}</div>'
    elif layout == "cta":
        inner = f'<h1 data-fit style="font-size:96px">{md(s.get("title", "Follow for more"))}</h1>'
        if s.get("body"):
            inner += f'<div class="sub">{md(s["body"])}</div>'
        if s.get("keyword"):
            inner += f'<div><div class="kw">Comment "<span>{md(s["keyword"])}</span>"</div></div>'
        inner += f'<div class="sub" style="margin-top:50px">Follow <b style="color:inherit">{HANDLE}</b> for daily Marathi digital tips</div>'
    else:  # point / list
        inner = ""
        if s.get("num") is not None:
            inner += f'<div class="num">{md(s["num"])}</div>'
        if s.get("title"):
            inner += f'<h2>{md(s["title"])}</h2>'
        if s.get("body"):
            inner += f'<div class="body" data-fit>{md(s["body"])}</div>'
        if s.get("bullets"):
            inner += "<ul>" + "".join(f"<li><div>{md(b)}</div></li>" for b in s["bullets"]) + "</ul>"
        if s.get("example"):
            label = s.get("example_label", "Example")
            inner += f'<div class="box"><b>{md(label)}</b>{md(s["example"])}</div>'

    return (w, h), f"""<!doctype html><html lang="mr"><head><meta charset="utf-8"><style>{css}</style></head>
<body>{top}<div class="main">{inner}</div>{foot}</body></html>"""


def render(post_dir):
    post_dir = Path(post_dir)
    post = json.loads((post_dir / "post.json").read_text(encoding="utf-8"))
    slides = post.get("slides") or []
    if not slides:
        print("no slides (reel day?) - nothing to render")
        return []
    for old in post_dir.glob("slide_*.jpg"):
        old.unlink()
    out = []
    exe = os.environ.get("CHROME_PATH")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        for i, s in enumerate(slides, 1):
            (w, h), doc = slide_html(s, i, len(slides), post)
            page = browser.new_page(viewport={"width": w, "height": h})
            page.set_content(doc, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.evaluate(FIT_JS)
            path = post_dir / f"slide_{i:02d}.jpg"
            page.screenshot(path=str(path), type="jpeg", quality=92)
            page.close()
            out.append(path)
            print("rendered", path)
        browser.close()
    return out


if __name__ == "__main__":
    render(sys.argv[1])
