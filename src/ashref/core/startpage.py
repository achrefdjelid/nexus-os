"""The first page of the system's own browser, written anew each time it is opened (ashref.apps.browser).

It is a page of ours at an address that web sites cannot open or read. Everything in it is local: the wallpaper, the colours of the
template, bookmarks, the sites that were opened most, and the workspaces. Nothing is loaded from the network for it."""
from __future__ import annotations

import datetime as dt
from html import escape
from urllib.parse import urlsplit

START, GO, SPACE = "ashref://start/", "ashref://go/", "ashref://space/"
WALL = START + "wall"
SOME = (("https://www.wikipedia.org/", "Wikipedia"), ("https://www.youtube.com/", "YouTube"), ("https://github.com/", "GitHub"), ("https://www.openstreetmap.org/", "Maps"),
        ("https://archive.org/", "Internet Archive"), ("https://translate.google.com/", "Translate"))
TILES, ROW = 12, 6


def greeting(hour: int) -> str:
    return "Good night" if hour < 5 else "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def host(url: str) -> str:
    return (urlsplit(url).hostname or url).removeprefix("www.")


def site(url: str) -> str:
    """The last two parts of its name: en.wikipedia.org and www.wikipedia.org are one site."""
    return ".".join(host(url).split(".")[-2:])


def tiles(bookmarks: list[dict], visited: list[tuple], private: bool = False) -> list[tuple[str, str]]:
    """(address, name): the bookmarks first, then the sites opened most, one for each site; well-known ones fill the first row."""
    good = ("https://", "http://", "file://")
    out = [(b["url"], b.get("title") or host(b["url"])) for b in bookmarks if b.get("url", "").startswith(good)]
    hosts = {host(u) for u, _t in out}
    for url, *_ in [] if private else visited:
        if url.startswith(good) and host(url) not in hosts:
            hosts.add(host(url))
            out.append((url, host(url)))
    for url, title in SOME:
        if len(out) < ROW and site(url) not in {site(u) for u, _t in out}:
            out.append((url, title))
    return out[:TILES]


def dial() -> str:
    """A clock face with hands."""
    marks = "".join(f'<line x1="100" y1="{14 if i % 3 else 11}" x2="100" y2="{22 if i % 3 else 28}" transform="rotate({i * 30} 100 100)" class="{"m" if i % 3 else "q"}"/>' for i in range(12))
    return f'<svg class="dial" viewBox="0 0 200 200" aria-hidden="true">{marks}<line class="hand h" x1="100" y1="106" x2="100" y2="56"/><line class="hand n" x1="100" y1="110" x2="100" y2="34"/><circle class="pin" cx="100" cy="100" r="5"/></svg>'


SCRIPT = """
const p=n=>String(n).padStart(2,'0'),all=s=>document.querySelectorAll(s);
function tick(){const d=new Date(),h=d.getHours(),m=d.getMinutes(),day=document.body.dataset.day==='1';
all('.hh').forEach(e=>e.textContent=day?p(h):String(h%12||12));all('.mm').forEach(e=>e.textContent=p(m));
all('.h').forEach(e=>e.setAttribute('transform',`rotate(${h*30+m/2} 100 100)`));all('.n').forEach(e=>e.setAttribute('transform',`rotate(${m*6} 100 100)`));
setTimeout(tick,60200-(d.getSeconds()*1000+d.getMilliseconds()))}tick();
"""


def page(form: str, variables: str, sheet: str, font: str, scheme: str, name: str, engine: str, sites: list[tuple[str, str, str]], spaces: list[tuple[str, str, str]] = (),
         private: bool = False, day_clock: bool = True, glass: bool = True, nonce: str = "", now: dt.datetime | None = None) -> str:
    """`sites` are (address, name, picture as a data: address or ""), `spaces` are (id, name, colour)."""
    now = now or dt.datetime.now()
    links = "".join(f'<a class="tile" href="{escape(u, True)}" title="{escape(u, True)}"><i>{f"<img src={chr(34)}{escape(pic, True)}{chr(34)} alt={chr(34) * 2}>" if pic else escape((t.strip() or "?")[0].upper())}</i><b>{escape(t[:40])}</b></a>'
                    for u, t, pic in sites)
    mine = "".join(f'<a href="{SPACE}{escape(i, True)}"><i style="background:{escape(c, True)}"></i>{escape(n)}</a>' for i, n, c in spaces)
    head = "Private window" if private else f"{greeting(now.hour)}{', ' + escape(name) if name else ''}"
    under = "Nothing you do here is kept after you close it." if private else f"{now:%A} {now.day} {now:%B}"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>New tab</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ashref: data:; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; form-action ashref:; base-uri 'none'">
<style>{variables}
:root {{ color-scheme: {"dark" if scheme == "dark" else "light"}; --font: "{font}"; }}
{sheet}</style></head>
<body class="f-{form} {"glass" if glass else "plain"}" data-day="{int(day_clock)}"><div class="wall"></div><main>
<header><div class="clock"><span class="hh">{now:%H}</span><span class="dots">:</span><span class="mm">{now:%M}</span></div>{dial()}<div class="hello"><h1>{head}</h1><p>{under}</p></div></header>
<form action="{GO}"><svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.6"/><path d="M10.500 10.500L14 14"/></svg><input name="q" aria-label="Search or enter an address" placeholder="Search with {escape(engine)}, or enter an address" autocomplete="off" spellcheck="false"></form>
<nav aria-label="Your sites">{links}</nav>{f'<section aria-label="Your workspaces"><span>Workspaces</span>{mine}</section>' if mine else ""}
</main><script nonce="{nonce}">{SCRIPT}</script></body></html>"""
