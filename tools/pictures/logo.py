#!/usr/bin/env python3
"""Draw the logo of TARS: the A is a house with the light on.

    python3 tools/pictures/logo.py               into custom_components/tars/brand/, where Home Assistant looks for it
    python3 tools/pictures/logo.py --look FILE   everything on one sheet, on light and dark and down to 20 pixels
    python3 tools/pictures/logo.py --record      after looking at them: note them for the privacy check

It uses the browser and the font of shoot.py. Home Assistant takes the icon in 256 and 512 pixels, and a logo whose
short side is 256 and 512. The icon is the same on light and dark, only the letters beside it change.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
from pathlib import Path

from shoot import BINARIES, FONT, REPO, Chrome, shot

BRAND = REPO / "custom_components" / "tars" / "brand"
LIGHT, DARK = "#f6f1ea", "#241c17"
FLAME = "#ff9a3e"
ICON = f"""<svg viewBox="0 0 512 512"><defs>
<radialGradient id="room" cx="50%" cy="72%" r="80%"><stop offset="0" stop-color="#7d441a"/><stop offset=".5" stop-color="#432613"/><stop offset="1" stop-color="#1e1713"/></radialGradient>
<radialGradient id="glow"><stop offset="0" stop-color="#ffb566" stop-opacity=".95"/><stop offset=".35" stop-color="{FLAME}" stop-opacity=".5"/><stop offset="1" stop-color="#ff8a2a" stop-opacity="0"/></radialGradient>
<radialGradient id="lamp" cx="50%" cy="42%" r="62%"><stop offset="0" stop-color="#fff3df"/><stop offset=".55" stop-color="#ffd29a"/><stop offset="1" stop-color="#ffab57"/></radialGradient>
<clipPath id="tile"><rect width="512" height="512" rx="116"/></clipPath></defs>
<g clip-path="url(#tile)"><rect width="512" height="512" fill="url(#room)"/><circle cx="256" cy="348" r="236" fill="url(#glow)"/></g>
<rect x="3" y="3" width="506" height="506" rx="113" fill="none" stroke="#fff" stroke-opacity=".1" stroke-width="6"/>
<path d="M112 384L256 112l144 272" fill="none" stroke="{LIGHT}" stroke-width="50" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="256" cy="344" r="50" fill="url(#lamp)"/></svg>"""  # noqa: E501


def letters(color: str) -> str:
    """T, the house, R and S. The house stands on their line and is as high as they are: 0.71 of the font size."""
    house = f"""<svg viewBox="0 -4 92 75" style="width:.92em;height:.75em;margin:0 .1em 0 0"><path d="M3.6 85.2L46 4l42.4 81.2" fill="none" stroke="{color}" stroke-width="10.4" stroke-linejoin="round"/><circle cx="46" cy="60" r="10.5" fill="{FLAME}"/></svg>"""  # noqa: E501
    return f'<b style="color:{color}">T{house}<span>R</span>S</b>'


def logo(color: str) -> str:
    return f'<div class="logo">{ICON}{letters(color)}</div>'


STYLE = f"""<style>@font-face{{font-family:G;src:url(data:font/woff2;base64,{base64.b64encode(FONT.read_bytes()).decode()});font-weight:100 900}}
*{{margin:0;box-sizing:border-box}}html,body{{background:transparent}}svg{{display:block;flex:none}}#it{{width:max-content}}
.icon svg{{width:512px;height:512px}}.logo{{display:flex;align-items:center;gap:.36em;font-size:190px}}.logo>svg{{width:256px;height:256px}}
.logo b{{display:flex;align-items:baseline;font:500 1em/.75 G}}.logo span{{margin-right:.13em}}
.sheet{{width:1200px;font-family:G}}.sheet>div{{display:flex;align-items:center;gap:34px;padding:44px}}.sheet svg{{width:100%;height:100%}}.sheet .logo{{font-size:71px}}.sheet .logo>svg{{width:96px;height:96px}}</style>"""  # noqa: E501


async def draw(tab, body: str):
    """What is drawn, cut to its size, on nothing."""
    # every drawing on a sheet needs gradients of its own
    start = '<svg viewBox="0 0 512 512">'
    parts = body.split(start)
    for n, part in enumerate(parts[1:], 1):
        for name in ("room", "glow", "lamp", "tile"):
            part = part.replace(f'id="{name}"', f'id="{name}{n}"').replace(f"url(#{name})", f"url(#{name}{n})")
        parts[n] = part
    page = f'{STYLE}<div id="it">{start.join(parts)}</div>'
    await tab.js(f"document.documentElement.innerHTML = {json.dumps(page)}, true")
    await tab.js("document.fonts.load('500 20px G').then(() => document.fonts.ready).then(() => true)")
    await asyncio.sleep(0.3)
    box = await tab.js("(({width, height}) => [width, height])(document.querySelector('#it').getBoundingClientRect())")
    return await shot(tab, {"x": 0, "y": 0, "width": round(box[0]), "height": round(box[1])})


async def make(look: Path | None) -> None:
    from PIL import Image

    async with Chrome() as chrome:
        tab = await chrome.tab()
        await tab.size(1400, 1000, False)
        await tab.send("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
        if look:
            sizes = "".join(f'<i style="width:{n}px;height:{n}px">{ICON}</i>' for n in (180, 72, 40, 24, 20))
            grounds = (("#fff", DARK), ("#111418", LIGHT))
            sheet = "".join(f'<div style="background:{back}">{sizes}{logo(color)}</div>' for back, color in grounds)
            (await draw(tab, f'<div class="sheet">{sheet}</div>')).convert("RGB").save(look)
            return
        drawn = {
            "icon": await draw(tab, f'<div class="icon">{ICON}</div>'),
            "logo": await draw(tab, logo(DARK)),
            "dark_logo": await draw(tab, logo(LIGHT)),
        }
    BRAND.mkdir(exist_ok=True)
    for name, image in drawn.items():
        image = image.convert("RGBA")
        for high, ending in ((256, ""), (512, "@2x")):
            sized = image.resize((round(image.width * high / image.height), high), Image.LANCZOS)
            sized.save(BRAND / f"{name}{ending}.png", optimize=True)
            print(f"{name}{ending}.png", *sized.size)


def record() -> None:
    """Note them in tools/privacy/binaries.txt. Only after somebody has looked at every one of them."""
    here = BRAND.relative_to(REPO).as_posix()
    lines = [line for line in BINARIES.read_text(encoding="utf-8").splitlines() if f"{here}/" not in line]
    for file in sorted(BRAND.glob("*.png")):
        lines.append(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {here}/{file.name}")
    BINARIES.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--look", type=Path)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if args.record:
        record()
    else:
        asyncio.run(make(args.look))
