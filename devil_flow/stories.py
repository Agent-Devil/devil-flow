"""News from outside: headlines with a link, chosen by topic.

The server fetches them, never the phone, so a source doesn't learn who reads what. Only sources that allow it and cost
nothing are named in SOURCES, and none is asked until the setting DEVIL_FLOW_NEWS names it:

    DEVIL_FLOW_NEWS=pib

What is kept is the headline, the link, the day and where it is from; nothing else of the article. PIB, the Indian
government's press office, lets its material be reproduced free of charge if it is exact and PIB is named as the source
(pib.gov.in, Copyright Policy, read on 24 December 2026). The Reserve Bank asks for a permission to link to its pages
and SEBI for one to reproduce, so they are not here.

A source that is slow, down or strange adds nothing and holds nobody up: fetching has a thread of its own, and a page
only reads what is already stored. The stories are the same for every company. Which topics a person chose is stored
with their company's data.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import os
import re
import threading
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

from .rooms import not_ours
from .store import SHARED, dumps, loads

VARIABLE = "DEVIL_FLOW_NEWS"
SOURCES = {"pib": {"name": "Press Information Bureau, Government of India", "feed": "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3", "site": "pib.gov.in"}}
EVERY = 3 * 3600
KEPT = 30 * 86400
BIGGEST = 1_000_000
PATIENCE = 15  # seconds for one source
SHOWN, MOST = 40, 60  # on a page; from one fetch
MADE_UP = "Made-up news"

# a topic, the words in a headline that belong to it, and the words in a job title that make it likely to matter
TOPICS = {
    "Money and tax": ("gst tax taxes budget rbi bank banks banking loan loans credit rupee inflation upi payment payments msme msmes insurance", "account accounts accountant finance owner ceo founder"),
    "Trade": ("export exports exporters import imports trade tariff customs retail ecommerce market markets commerce gem startup startups", "sales shop store trade export purchase buyer owner ceo founder"),
    "Technology": ("ai digital technology software cyber internet telecom 5g 6g data semiconductor semiconductors electronics space isro satellite", "designer developer engineer it technology software data"),
    "Food and farming": ("food farmers farmer agriculture agricultural crop crops kharif rabi fssai spices dairy fisheries wheat rice millets", "kitchen food chef quality farm"),
    "Work and skills": ("jobs employment labour workers skill skills training apprenticeship epfo esic wages", "people hr human training owner manager"),
    "Transport": ("railway railways rail highway highways port ports airport airports logistics shipping road roads freight metro", "driver transport logistics operations delivery van dispatch"),
    "Health": ("health hospital hospitals medicine medicines vaccine vaccination ayush disease medical doctors", "health nurse doctor safety"),
    "Marketing and media": ("media advertising broadcasting film films brand brands tourism festival creators", "marketing brand content social media designer"),
}
_WORDS = {name: (set(a.split()), set(b.split())) for name, (a, b) in TOPICS.items()}


def _split(text: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower().replace("e-commerce", "ecommerce")))


def topic_of(headline: str) -> str | None:
    """The topic with the most words in the headline, or none."""
    here = _split(headline)
    best = max(_WORDS, key=lambda t: len(here & _WORDS[t][0]))
    return best if here & _WORDS[best][0] else None


# ------------------------------------------------------------------ fetching

class _SameSite(urllib.request.HTTPRedirectHandler):
    def __init__(self, site: str):
        self.site = site

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _on(self.site, newurl):
            raise ValueError("the source sent us somewhere else")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _on(site: str, url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname == site or (parts.hostname or "").endswith("." + site)) and "@" not in parts.netloc


def get(source: dict) -> bytes:
    req = urllib.request.Request(source["feed"], headers={"User-Agent": "Mozilla/5.0 (compatible; news reader)", "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.build_opener(_SameSite(source["site"])).open(req, timeout=PATIENCE) as r:
        data = r.read(BIGGEST + 1)
    if len(data) > BIGGEST:
        raise ValueError("the feed is too big")
    return data


def read(source: dict, data: bytes) -> list[dict]:
    """The stories in an RSS feed. An entry without a headline, or with a link to somewhere else, is passed over."""
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", data.replace(b"\0", b""), re.I):
        raise ValueError("the feed holds more than a feed should")
    out = []
    for item in ET.fromstring(data).iter("item"):
        title = " ".join(html.unescape(item.findtext("title") or "").split())
        link = urljoin(source["feed"], (item.findtext("link") or "").strip())
        if link.startswith("http://"):
            link = "https://" + link[len("http://"):]
        if not title or not title.isprintable() or len(title) > 400 or len(link) > 500 or not link.isprintable() or " " in link or not _on(source["site"], link):
            continue
        out.append({"title": title, "link": link, "at": _when(item.findtext("pubDate"))})
        if len(out) == MOST:
            break
    return out


def _when(text: str | None) -> float | None:
    try:
        return parsedate_to_datetime(text).astimezone(dt.timezone.utc).timestamp() if text else None
    except (TypeError, ValueError, OverflowError):
        return None


class Wire:
    """Fills the store. `engine` is the one for all clients, because the stories belong to nobody."""

    def __init__(self, engine, names: list[str], fetch=get):
        self.engine, self.store, self.fetch = engine, engine.store, fetch
        self.names = [n for n in names if n in SOURCES]
        for n in set(names) - set(self.names):
            print(f"there is no news source called {n!r}", flush=True)
        self._stop = threading.Event()

    @classmethod
    def from_env(cls, engine) -> "Wire | None":
        names = [n.strip().lower() for n in os.environ.get(VARIABLE, "").split(",") if n.strip()]
        return cls(engine, names) if names else None

    def once(self) -> int:
        """Ask every source once. Returns how many stories are new."""
        n = 0
        for name in self.names:
            source = SOURCES[name]
            try:
                n += put(self.engine, source["name"], read(source, self.fetch(source)))
            except Exception as e:  # noqa: BLE001 - whatever a source does, the others and the app go on
                print(f"news from {name}: {type(e).__name__}: {e}", flush=True)
        self.store.run("DELETE FROM stories WHERE found_at < ?", (self.engine.clock.now() - KEPT,))
        return n

    def start(self) -> None:
        def work():
            while True:
                try:
                    self.once()
                except Exception as e:  # noqa: BLE001 - for example when the database is away for a moment
                    print(f"news: {type(e).__name__}: {e}", flush=True)
                if self._stop.wait(EVERY):
                    return
        threading.Thread(target=work, name="news", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()


def put(engine, source: str, stories: list[dict]) -> int:
    """Store what is new. A story is told apart by its link; a date in the future, or none, becomes now."""
    n, now = 0, engine.clock.now()
    with engine.store.tx():
        for i, s in enumerate(stories):
            sid = "story_" + hashlib.sha256(s["link"].encode()).hexdigest()[:20]
            at = s["at"] if s["at"] and s["at"] < now else now - i / 1000  # a feed has the newest first
            if at > now - KEPT:
                n += engine.store.run("INSERT INTO stories (tenant, story_id, title, source, link, at, topic, found_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                                      "ON CONFLICT DO NOTHING", (SHARED, sid, s["title"], source, s["link"], at, s.get("topic") or topic_of(s["title"]), now))
    return n


# ------------------------------------------------------------------ reading

class Stories:
    """What one person sees. `engine` is the one for all clients: the stories are shared, the choice of topics is not."""

    def __init__(self, engine, user):
        not_ours(user)
        self.store, self.user = engine.store, user

    def _chosen(self) -> list[str] | None:
        row = self.store.one("SELECT topics FROM story_topics WHERE tenant = ? AND user_id = ?", (self.user.tenant, self.user.user_id))
        return row and [t for t in loads(row["topics"]) if t in TOPICS]

    def _title(self) -> str | None:
        row = self.store.one("SELECT title FROM profiles WHERE tenant = ? AND user_id = ?", (self.user.tenant, self.user.user_id))
        return row and row["title"]

    def show(self, topic: str | None = None) -> dict:
        """The newest of their topics first, then the others. `topic`: only that one."""
        if topic is not None and topic not in TOPICS:
            raise ValueError("there is no such topic")
        chosen, title = self._chosen(), self._title()
        mine = chosen if chosen is not None else [t for t in TOPICS if _split(title) & _WORDS[t][1]]

        def why(t):
            if t not in mine:
                return None
            return f"You chose {t}" if chosen is not None else f"Because you are {title}"
        sql, params = "SELECT * FROM stories WHERE tenant = ?", [SHARED]
        if topic:
            rows = self.store.all(f"{sql} AND topic = ? ORDER BY at DESC, story_id LIMIT ?", (*params, topic, SHOWN))
        else:
            rows = self.store.all(f"{sql} AND topic IN ({', '.join('?' * len(mine))}) ORDER BY at DESC, story_id LIMIT ?", (*params, *mine, SHOWN)) if mine else []
            have = {r["story_id"] for r in rows}
            rows += [r for r in self.store.all(f"{sql} ORDER BY at DESC, story_id LIMIT ?", (*params, SHOWN)) if r["story_id"] not in have][:SHOWN - len(rows)]
        return {"topics": [{"name": t, "chosen": t in mine} for t in TOPICS],
                "stories": [{"id": r["story_id"], "title": r["title"], "source": r["source"], "link": r["link"], "at": r["at"], "topic": r["topic"],
                             "why": why(r["topic"])} for r in rows]}

    def choose(self, topics) -> None:
        if not isinstance(topics, list) or not all(isinstance(t, str) and t in TOPICS for t in topics):
            raise ValueError("topics must be a list of the topics we have")
        self.store.run("INSERT INTO story_topics (tenant, user_id, topics) VALUES (?, ?, ?) ON CONFLICT (tenant, user_id) DO UPDATE SET topics = excluded.topics",
                       (self.user.tenant, self.user.user_id, dumps([t for t in TOPICS if t in topics])))


def forget_person(store, tenant: str, user_id: str) -> None:
    store.run("DELETE FROM story_topics WHERE tenant = ? AND user_id = ?", (tenant, user_id))
