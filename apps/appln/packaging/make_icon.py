"""Render the lyre logo from web/index.html into appln.ico (dev-only helper).

Needs Playwright (Chromium) and Pillow:  python packaging/make_icon.py
"""

import io
import re
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
svg = re.search(r"<svg id=\"logo\".*?</svg>", (ROOT / "appln/web/index.html").read_text(), re.S).group(0)
svg = re.sub(r'width="62" height="68"', 'width="220" height="241"', svg)
svg = svg.replace('stroke-width="1.6"', 'stroke-width="1.9"').replace('stroke-width="0.8"', 'stroke-width="1.0"')
html = ("<html><body style='margin:0;background:#fff'><div id=b style='width:256px;height:256px;"
        "display:flex;align-items:center;justify-content:center;background:#fff;color:#000'>" + svg + "</div></body></html>")

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 256, "height": 256})
    page.set_content(html)
    png = page.locator("#b").screenshot()
    b.close()

img = Image.open(io.BytesIO(png)).convert("RGBA")
img.save(ROOT / "packaging/appln.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(ROOT / "packaging/appln-256.png")
print("wrote packaging/appln.ico")
