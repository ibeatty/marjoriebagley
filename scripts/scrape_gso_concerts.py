#!/usr/bin/env -S uv run --quiet --script
# /// script
# dependencies = [
#   "requests>=2.31.0",
# ]
# ///
"""
List upcoming Greensboro Symphony concerts and import chosen ones as events.

Marjorie isn't in every GSO event (and the listings don't say), so importing
is deliberately human-driven: run with no arguments to see a numbered list,
then rerun with --import to create files in _events/ for the ones she's
playing. Review them afterwards (locally, or in the Sveltia editor at
/admin/) — especially to set `role: Soloist` where deserved and to trim the
auto-extracted blurb.

Usage (from the repo root):
    uv run scripts/scrape_gso_concerts.py                 # list upcoming concerts
    uv run scripts/scrape_gso_concerts.py --import 1,3,5  # import those numbers
    uv run scripts/scrape_gso_concerts.py --import all    # import everything new
    uv run scripts/scrape_gso_concerts.py --start 2027-01-01   # look further out
    uv run scripts/scrape_gso_concerts.py --watch --report r.md  # what CI runs

--watch is the unattended mode run weekly by .github/workflows/gso-watch.yml:
it imports every GSO event it has never seen before as an UNPUBLISHED draft
(`published: false`, which Jekyll leaves out of the build) for a human to
review in Sveltia, remembers every event it has proposed in
scripts/gso_seen.json (so a draft that gets deleted is never proposed again),
and reports GSO-side date/title changes and cancellations. Anything that
looks like the GSO API changed shape makes it exit non-zero, loudly.

Or via the Makefile wrapper — note flags go inside ARGS, not after `make
scrape` directly (`make scrape --import all` fails: make itself tries to
parse `--import` as its own option):
    make scrape                          # list upcoming concerts
    make scrape ARGS="--import 1,3,5"    # import those numbers
    make scrape ARGS="--import all"      # import everything new

Data comes from the site's Events Calendar REST API
(/wp-json/tribe/events/v1/events) — a stable WordPress-plugin interface, far
less likely to break than HTML scraping. Concert blurbs aren't in the API, so
--import additionally fetches each chosen event's page and extracts the
program/description paragraphs as the event body (best effort; edit after).
"""

import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

import requests

BASE = "https://greensborosymphony.org"
API = f"{BASE}/wp-json/tribe/events/v1/events"
# The GSO's WAF rejects requests without a browser-like User-Agent.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    )
}

REPO_ROOT = Path(__file__).resolve().parent.parent
EVENTS_DIR = REPO_ROOT / "_events"
# --watch's memory: every GSO event URL it has ever proposed (or seeded),
# with GSO's own date/title at the time, so it can spot GSO-side changes.
SEEN_FILE = REPO_ROOT / "scripts" / "gso_seen.json"


class ApiShapeError(Exception):
    """The GSO API answered, but not in the shape this script understands."""

# Venue names as they should appear on the site (API name -> short form).
VENUE_MAP = {
    "Steven Tanger Center for the Performing Arts": "Tanger Center, Greensboro NC",
}


def series_for(categories):
    """Map GSO category names (often sponsor-prefixed) onto our series values."""
    joined = " ".join(c.get("name", "") for c in categories).lower()
    if "masterworks" in joined:
        return "GSO Masterworks"
    if "pops" in joined:
        return "GSO Pops"
    if "chamber" in joined:
        return "GSO Chamber"
    return "GSO"


def fetch_events(start):
    """Fetch all events from `start` onward, following API pagination."""
    events, page, total_pages = [], 1, 1
    while page <= total_pages:
        resp = requests.get(
            API,
            params={"start_date": start, "per_page": 50, "page": page},
            headers=HEADERS,
            timeout=30,
        )
        resp.raise_for_status()
        try:
            data = resp.json()
        except ValueError:
            raise ApiShapeError(
                f"API returned non-JSON (HTTP {resp.status_code}, "
                f"{resp.headers.get('content-type')}): {resp.text[:200]!r}")
        if not isinstance(data, dict) or not isinstance(data.get("events"), list):
            raise ApiShapeError(f"API JSON has no 'events' list: {str(data)[:200]!r}")
        total_pages = data.get("total_pages", 1)
        for e in data["events"]:
            missing = [k for k in ("url", "start_date", "title") if not e.get(k)]
            if missing or not re.match(r"\d{4}-\d{2}-\d{2}", str(e.get("start_date"))):
                raise ApiShapeError(
                    f"Event missing/odd fields {missing or ['start_date']}: "
                    f"{str(e)[:200]!r}")
            # Everything from the API is untrusted input: it ends up in a
            # filename, YAML front matter and site HTML. Keep the URL only if
            # it's really a GSO page, and reduce the slug to safe characters.
            if not e["url"].startswith(BASE + "/"):
                sys.exit(f"Unexpected event URL from GSO API: {e['url']!r}")
            slug = e["url"].rstrip("/").rsplit("/", 1)[-1].lower()
            slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "event"
            venue = (e.get("venue") or {}).get("venue", "")
            events.append(
                {
                    "date": e["start_date"][:10],
                    "title": html.unescape(e["title"]).strip(),
                    "series": series_for(e.get("categories", [])),
                    "venue": VENUE_MAP.get(venue, venue),
                    "url": e["url"],
                    "slug": slug,
                    "categories": [c.get("name", "") for c in e.get("categories") or []],
                }
            )
        page += 1
    events.sort(key=lambda e: e["date"])
    return events


def known_urls():
    """Event URLs already present in _events/ front matter."""
    urls = set()
    for f in EVENTS_DIR.glob("*.md"):
        m = re.search(r"^(?:link|url):\s*(\S+)", f.read_text(encoding="utf-8"), re.M)
        if m:
            urls.add(m.group(1).rstrip("/"))
    return urls


def extract_blurb(event_url):
    """Best-effort: pull program/description paragraphs from the event page."""
    try:
        resp = requests.get(event_url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.RequestException:
        return ""
    page = resp.text
    blurb_paras = []
    for para in re.findall(r"<p[^>]*>(.*?)</p>", page, re.S):
        para = re.sub(r"<br\s*/?>", "\n", para)
        text = html.unescape(re.sub(r"<[^>]+>", "", para))
        # <br>-separated program lines would collapse in Markdown anyway;
        # join them with a middle dot, which reads well inline.
        text = " · ".join(
            line.strip() for line in text.splitlines() if line.strip()
        )
        # The text becomes Markdown that Jekyll renders as-is: neutralize
        # tags and Liquid tags (renders identically; ordinary text is untouched).
        text = text.replace("<", "&lt;").replace("{", "&#123;")
        # Skip navigation menus and boilerplate that WordPress wraps in <p>.
        if len(text) < 40 or "View All Concerts" in text:
            continue
        blurb_paras.append(text)
        if len(blurb_paras) == 2:
            break
    return "\n\n".join(blurb_paras)


def write_event(ev, blurb, published=True):
    lines = ["---"]
    # json.dumps gives a correctly escaped YAML double-quoted string, so a
    # title containing a quote or colon can't break the front matter.
    q = lambda v: json.dumps(v, ensure_ascii=False)
    lines.append(f"title: {q(ev['title'])}")
    lines.append(f"date: {ev['date']}")
    lines.append(f"series: {ev['series']}")
    if ev["venue"]:
        lines.append(f"venue: {q(ev['venue'])}")
    lines.append(f"link: {ev['url']}")
    lines.append(f"published: {'true' if published else 'false'}")
    lines.append("---")
    body = (blurb + "\n") if blurb else ""
    dest = EVENTS_DIR / f"{ev['date']}-{ev['slug']}.md"
    if dest.exists():  # same date+slug, different URL: don't clobber
        dest = dest.with_name(f"{ev['date']}-{ev['slug']}-2.md")
    dest.write_text("\n".join(lines) + "\n\n" + body, encoding="utf-8")
    return dest


def admin_url():
    """The Sveltia editor's URL, from admin/config.yml's display_url."""
    cfg = (REPO_ROOT / "admin" / "config.yml").read_text(encoding="utf-8")
    m = re.search(r"^display_url:\s*(\S+)", cfg, re.M)
    return (m.group(1).rstrip("/") if m else "") + "/admin/"


def md(text):
    """Make GSO-supplied text inert in the GitHub issue the report becomes:
    no @-mentions (which would notify strangers), no link/emphasis markup."""
    text = text.replace("@", "@\u200b")
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", text)


def watch(start, report_path):
    """Unattended mode (weekly CI): draft never-seen events, report changes.

    Returns the process exit code. Writes a Markdown report to report_path
    only if a human should look at something; no file means nothing new.
    Raises (-> non-zero exit, red CI run, 'watcher broken' issue) on any
    network error or unexpected API shape.
    """
    events = fetch_events(start)
    if not events:
        # A real season always has upcoming events listed; zero almost
        # certainly means the API changed, not that the GSO stopped playing.
        raise ApiShapeError("API returned zero upcoming events.")

    # A multi-performance run may list one URL under several dates; the
    # site has one entry per URL, so keep the earliest.
    by_url = {}
    for e in events:
        by_url.setdefault(e["url"].rstrip("/"), e)
    events = list(by_url.values())

    first_run = not SEEN_FILE.exists()
    seen = {} if first_run else json.loads(SEEN_FILE.read_text(encoding="utf-8"))
    have = known_urls()
    today = date.today().isoformat()
    key = lambda url: url.rstrip("/")

    new, changed, unmapped = [], [], []
    for e in events:
        k = key(e["url"])
        prev = seen.get(k)
        if prev is None:
            if k not in have:
                new.append(e)
            seen[k] = {"date": e["date"], "title": e["title"]}
            if e["series"] == "GSO" and e["categories"]:
                unmapped.append(e)
            continue
        diffs = [f"{f}: {prev.get(f)!r} → {e[f]!r}"
                 for f in ("date", "title") if prev.get(f) != e[f]]
        if diffs:
            changed.append((e, diffs, k in have))
            prev.update(date=e["date"], title=e["title"])
        prev.pop("vanished", None)

    # Upcoming events GSO used to list but no longer does (cancelled/moved?).
    listed = {key(e["url"]) for e in events}
    vanished = []
    for k, v in seen.items():
        if k not in listed and v.get("date", "") > start and not v.get("vanished"):
            v["vanished"] = today
            vanished.append((k, v, k in have))

    lines = []
    if first_run:
        # Seed the memory without drafting: the 2026-27 season was already
        # reviewed by hand, so anything GSO lists that isn't on the site was
        # (presumably) deliberately left off.
        lines.append(
            f"**First run:** recorded {len(events)} upcoming GSO events as already "
            "reviewed; no drafts were created. These are listed by GSO but are "
            "**not** on Marjorie's site. If any should be, add it with "
            "`make scrape ARGS=\"--import N\"` or by hand in the editor.\n")
        lines += [f"- {e['date']} — [{md(e['title'])}]({e['url']}) ({e['series']})"
                  for e in new]
        new = []
    elif new:
        lines.append(
            f"**{len(new)} new GSO concert(s)** were added as unpublished drafts. "
            f"Open the [site editor]({admin_url()}) → Concerts & Events → "
            "filter **Needs review**. For each: delete it if Marjorie isn't "
            "playing (it won't be suggested again), otherwise adjust the "
            "wording/role and tick **Published**. Nothing appears on the site "
            "until then.\n")
        blurbless = 0
        for e in new:
            blurb = extract_blurb(e["url"])
            blurbless += not blurb
            dest = write_event(e, blurb, published=False)
            lines.append(f"- {e['date']} — **{md(e['title'])}** ({e['series']}) · "
                         f"[GSO page]({e['url']}) · `{dest.relative_to(REPO_ROOT)}`"
                         + ("" if blurb else " · _no blurb found_"))
        if blurbless == len(new) and len(new) > 1:
            lines.append("\n⚠️ **No blurb could be extracted for any of them** — "
                         "the GSO event-page layout has probably changed. "
                         "`extract_blurb()` in `scripts/scrape_gso_concerts.py` "
                         "needs a look (the drafts themselves are fine).")
    if changed:
        lines.append("\n**GSO changed details of concerts it had already listed.** "
                     "Nothing on the site was edited automatically; check by hand:\n")
        for e, diffs, on_site in changed:
            lines.append(f"- [{md(e['title'])}]({e['url']}) — " + md("; ".join(diffs))
                         + (" — **this one is on Marjorie's site**" if on_site else ""))
    if vanished:
        lines.append("\n**GSO no longer lists these upcoming concerts** "
                     "(cancelled, moved, or renamed?):\n")
        for k, v, on_site in vanished:
            lines.append(f"- {v.get('date')} — [{md(str(v.get('title')))}]({k})"
                         + (" — **this one is on Marjorie's site**" if on_site else ""))
    if unmapped:
        lines.append("\nNote: these had GSO categories the script doesn't recognize, "
                     "so they were filed under plain `GSO` series: "
                     + md("; ".join(f"{e['title']} ({', '.join(e['categories'])})"
                                 for e in unmapped)))

    SEEN_FILE.write_text(json.dumps(dict(sorted(seen.items())), indent=1,
                                    ensure_ascii=False) + "\n", encoding="utf-8")
    report = "\n".join(lines).strip()
    print(report or f"Checked {len(events)} GSO events: nothing new.")
    if report and report_path:
        Path(report_path).write_text(report + "\n", encoding="utf-8")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", default=date.today().isoformat(),
                    help="earliest date to list (YYYY-MM-DD, default today)")
    ap.add_argument("--import", dest="imports", metavar="N,M|all",
                    help="import these list numbers ('all' = every new one)")
    ap.add_argument("--watch", action="store_true",
                    help="unattended CI mode: draft never-seen events as unpublished")
    ap.add_argument("--report", metavar="FILE",
                    help="with --watch: write a Markdown report here if there's news")
    args = ap.parse_args()

    if args.watch:
        return watch(args.start, args.report)

    print(f"Fetching GSO events from {args.start} on …")
    events = fetch_events(args.start)
    if not events:
        print("No events returned — check the site or try an earlier --start.")
        return 1

    have = known_urls()
    for e in events:
        e["have"] = e["url"].rstrip("/") in have

    width = max(len(e["title"]) for e in events)
    for i, e in enumerate(events, 1):
        mark = "have" if e["have"] else "    "
        print(f"{i:3}. [{mark}] {e['date']}  {e['title']:<{width}}  {e['series']}")

    if not args.imports:
        print("\nNothing imported. Rerun to choose which concerts to add:")
        print('  make scrape ARGS="--import N,M"     (or ARGS="--import all")')
        print("  uv run scripts/scrape_gso_concerts.py --import N,M   (direct, no make)")
        return 0

    if args.imports.strip().lower() == "all":
        chosen = [e for e in events if not e["have"]]
    else:
        try:
            idxs = [int(n) for n in args.imports.replace(" ", "").split(",")]
        except ValueError:
            print(f"Couldn't parse --import '{args.imports}' — use e.g. 1,3,5 or all.")
            return 1
        bad = [n for n in idxs if not 1 <= n <= len(events)]
        if bad:
            print(f"Out-of-range number(s): {bad} (list has {len(events)} entries).")
            return 1
        chosen = [events[n - 1] for n in idxs]

    imported = 0
    for e in chosen:
        if e["have"]:
            print(f"skip (already have): {e['title']}")
            continue
        blurb = extract_blurb(e["url"])
        dest = write_event(e, blurb)
        imported += 1
        print(f"wrote {dest.relative_to(REPO_ROOT)}"
              + ("" if blurb else "   (no blurb found — add one by hand)"))

    if imported:
        print(f"\n{imported} event(s) imported. Review them (role/blurb/venue), "
              "then commit and push — or edit further in Sveltia at /admin/.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
