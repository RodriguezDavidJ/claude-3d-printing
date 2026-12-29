"""Find, evaluate, and download models from Thingiverse, through its official API.

Usage:
  python tools/models.py search QUERY [--limit 8]
  python tools/models.py show SITE:ID           # details, files, maker-recommended settings
  python tools/models.py fetch SITE:ID [--files NAME ...]    # download into models/<slug>/
  python tools/models.py comments SITE:ID [--match REGEX] [--limit N]    # comments, replies nested

Each fetched model gets models/<site>-<id>-<name>/ with:
  model.md     frontmatter (source, author, license, stats) + description as text
  source.json  raw API response, kept in case the listing disappears
  files/       model files
  images/      cover + a few gallery images
Folder names are never renamed; a re-fetch reuses the existing folder.

Needs THINGIVERSE_TOKEN in .env (free app token from thingiverse.com/apps/create).
Other sites: download by hand into inbox/, or add the site to SITES below if its terms allow it (docs/extending.md).
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from config import secret

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
UA = {"User-Agent": "Mozilla/5.0 (3d-printing-tools)"}
sys.stdout.reconfigure(encoding="utf-8")


# ---------- http ----------

def _req(url, data=None, headers=None, timeout=30):
    h = {**UA, **(headers or {})}
    if data is not None and not isinstance(data, bytes):
        data = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get_json(url, headers=None):
    return json.loads(_req(url, headers=headers))


def download(url, dest: Path, headers=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_req(url, headers=headers, timeout=300))
    return dest


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.out = []
    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr"):
            self.out.append("\n" + ("- " if tag == "li" else ""))
    def handle_data(self, d):
        self.out.append(d)


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    p = _Text(); p.feed(s)
    text = html.unescape("".join(p.out))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def slugify(s: str, n=40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:n].rstrip("-") or "model"


def _thread(items):
    """items: dicts with id/parent plus comment fields -> top-level comments with replies nested."""
    by_id = {i["id"]: {**i, "replies": []} for i in items}
    top = []
    for i in by_id.values():
        p = by_id.get(i.pop("parent"))
        if p:
            p["replies"].append({"by": i["by"], "text": i["text"]})
        else:
            top.append(i)
    for i in top:
        i.pop("id")
    return sorted(top, key=lambda c: c["date"], reverse=True)


# ---------- Thingiverse ----------

TV = "https://api.thingiverse.com/"


def tv_headers():
    tok = secret("THINGIVERSE_TOKEN")
    if not tok:
        raise RuntimeError("THINGIVERSE_TOKEN not set (create a free app token at thingiverse.com/apps/create)")
    return {"Authorization": f"Bearer {tok}"}


def tv_norm(t):
    return {
        "ref": f"thingiverse:{t['id']}", "title": t.get("name"),
        "url": t.get("public_url") or f"https://www.thingiverse.com/thing:{t['id']}",
        "author": (t.get("creator") or {}).get("name"), "likes": t.get("like_count"),
        "makes": t.get("make_count"), "downloads": t.get("download_count"),
        "license": t.get("license"), "published": (t.get("added") or "")[:10],
        "summary": None, "cover": t.get("preview_image") or t.get("thumbnail"),
    }


def tv_search(q, limit):
    d = get_json(TV + "search/" + urllib.parse.quote(q) + f"?type=things&per_page={limit}&sort=relevant",
                 tv_headers())
    return [tv_norm(t) for t in d.get("hits", [])]


def tv_detail(tid):
    h = tv_headers()
    t = get_json(TV + f"things/{tid}", h)
    info = tv_norm(t)
    files = get_json(TV + f"things/{tid}/files", h)
    imgs = get_json(TV + f"things/{tid}/images", h)
    info.update({
        "description": html_to_text(t.get("description_html") or t.get("description")),
        "category": None, "tags": [x.get("name") for x in t.get("tags") or []],
        "maker_settings": {"notes": html_to_text(t.get("details"))[:2000]} if t.get("details") else {},
        "comments": t.get("comment_count"),
        "images": [s["url"] for i in imgs for s in i.get("sizes", [])
                   if s.get("type") == "display" and s.get("size") == "large"],
        "files": [{"id": f["id"], "name": f["name"], "size": f.get("size"),
                   "url": f.get("download_url")} for f in files],
        "raw": t,
    })
    return info


def tv_comments(tid, limit=200):
    d = get_json(TV + f"things/{tid}/comments", tv_headers())
    return _thread([{"id": c["id"], "parent": c.get("parent_id"), "date": (c.get("added") or "")[:10],
                     "stars": None, "by": (c.get("user") or {}).get("name"),
                     "text": (c.get("body") or "").strip(), "images": len(c.get("attachments") or [])}
                    for c in d if not c.get("is_deleted")])[:limit]


# site name -> its functions; docs/extending.md describes what each returns
SITES = {"thingiverse": (tv_search, tv_detail)}
COMMENTS = {"thingiverse": tv_comments}
HEADERS = {"thingiverse": tv_headers}        # sent with file downloads


# ---------- commands ----------

def parse_ref(ref):
    site, _, mid = ref.partition(":")
    if site not in SITES or not mid:
        raise SystemExit(f"bad ref {ref!r}; expected SITE:ID with SITE in {list(SITES)}")
    return site, mid


def search(q, sites, limit):
    out, errs = [], {}
    for s in sites:
        try:
            out += [{**r, "site": s} for r in SITES[s][0](q, limit)]
        except Exception as e:  # one site failing shouldn't sink the search
            errs[s] = str(e)[:200]
    return {"results": out, "errors": errs}


def print_comments(ref, items, limit=40, match=None, chars=400, author=None):
    """Keep comment output small enough for an LLM context: one summary line over everything read,
    then a chosen subset. Without --match the subset favours what carries the most information:
    low ratings (problems), then threads the designer answered, then other threads, then newest."""
    items = sorted(items, key=lambda x: x["date"], reverse=True)
    norm = lambda s: re.sub(r"\W", "", (s or "").lower())
    designer = lambda x: author and any(norm(r["by"]) == norm(author) for r in x["replies"])
    stars = [x["stars"] for x in items if x["stars"]]
    hist = " ".join(f"{s}*:{stars.count(s)}" for s in (5, 4, 3, 2, 1) if stars.count(s))
    print(f"{ref}: read {len(items)} comments (newest first)"
          + (f"; ratings {hist}" if hist else "")
          + f"; {sum(1 for x in items if x['images'])} with photos; {sum(1 for x in items if x['replies'])} with replies"
          + (f", {sum(1 for x in items if designer(x))} answered by the designer ({author})" if author else ""))
    total = len(items)
    items = [x for x in items if x["text"] or x["replies"] or x["images"]]   # star-only: summary only
    if match:
        rx = re.compile(match, re.I)
        pick = [x for x in items if rx.search(x["text"] + " " + " ".join(r["text"] for r in x["replies"]))]
        why = f"matching /{match}/"
    elif len(items) <= limit:
        pick, why = items, "all"
    else:
        ranked = sorted(items, key=lambda x: (not (x["stars"] and x["stars"] <= 3), not designer(x),
                                              not x["replies"]))   # stable: newest first within each group
        chosen = {id(x) for x in ranked[:limit]}
        pick = [x for x in items if id(x) in chosen]
        why = "low ratings, then designer-answered, then other threads, then newest"
    shown = pick[:limit]
    print(f"showing {len(shown)} of {total} ({why}); use --match or --limit for more")

    def cut(s):
        s = " ".join(s.split())
        return s if len(s) <= chars else s[:chars] + "…"
    for x in shown:
        st = f" [{x['stars']}*]" if x["stars"] else ""
        pics = f" ({x['images']} photo)" if x["images"] else ""
        print(f"- {x['date']}{st} {x['by']}: {cut(x['text'])}{pics}")
        for r in x["replies"]:
            print(f"    > {r['by']}: {cut(r['text'])}")


def model_dir(site, mid, title):
    existing = sorted(MODELS.glob(f"{site}-{mid}-*")) + sorted(MODELS.glob(f"{site}-{mid}"))
    return existing[0] if existing else MODELS / f"{site}-{mid}-{slugify(title)}"


def fetch(ref, only=None, max_images=4):
    site, mid = parse_ref(ref)
    info = SITES[site][1](mid)
    d = model_dir(site, mid, info["title"])
    (d / "files").mkdir(parents=True, exist_ok=True)
    (d / "source.json").write_text(json.dumps(info.pop("raw"), indent=1, ensure_ascii=False), encoding="utf-8")

    got, failed = [], []
    for f in info["files"]:
        if only and f["name"] not in only:
            continue
        dest = d / "files" / Path(f["name"]).name
        try:
            if not dest.exists():
                download(f["url"], dest, HEADERS[site]() if site in HEADERS else None)
            got.append(dest.name)
        except Exception as e:
            failed.append(f"{f['name']}: {e}")

    imgs = []
    for i, url in enumerate(([info["cover"]] if info.get("cover") else []) + info["images"]):
        if len(imgs) >= max_images:
            break
        ext = Path(urllib.parse.urlparse(url).path).suffix or ".jpg"
        dest = d / "images" / f"{i:02d}{ext}"
        try:
            if not dest.exists():
                download(url, dest)
            imgs.append(dest.name)
        except Exception:
            pass

    write_model_md(d, site, mid, info, got)
    return {"dir": str(d), "downloaded": got, "failed": failed, "images": imgs}


def _yaml_line(k, v):
    # Flow-style YAML: JSON values are valid YAML, so one key per line stays greppable.
    return f"{k}: {json.dumps(v, ensure_ascii=False)}"


def write_model_md(d: Path, site, mid, info, files):
    md = d / "model.md"
    notes = ""
    if md.exists():  # keep anything written under "## Notes" by hand or by Claude
        m = re.search(r"^## Notes\n(.*)", md.read_text(encoding="utf-8"), re.S | re.M)
        notes = m.group(1).strip() if m else ""
    fm = {
        "source": site, "source_id": mid, "url": info["url"], "title": info["title"],
        "author": info["author"], "license": info["license"], "published": info["published"],
        "fetched": date.today().isoformat(),
        "stats_at_fetch": {k: info.get(k) for k in ("likes", "makes", "downloads", "comments")},
        "category": info.get("category"), "tags": info.get("tags")[:12],
        "files": files,
    }
    lines = ["---", *(_yaml_line(k, v) for k, v in fm.items()), "---", ""]
    lines += [f"# {info['title']}", "", info["url"], ""]
    if info.get("maker_settings"):
        lines += ["## Maker's settings", "```json", json.dumps(info["maker_settings"], indent=1, ensure_ascii=False), "```", ""]
    lines += ["## Description (snapshot)", "", info.get("description") or "_none_", "",
              "## Notes", "", notes, ""]
    md.write_text("\n".join(lines), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("query")
    s.add_argument("--sites", default=",".join(SITES))
    s.add_argument("--limit", type=int, default=8)
    s.add_argument("--json", action="store_true")
    sh = sub.add_parser("show"); sh.add_argument("ref")
    f = sub.add_parser("fetch"); f.add_argument("ref"); f.add_argument("--files", nargs="*")
    c = sub.add_parser("comments"); c.add_argument("ref")
    c.add_argument("--limit", type=int, default=40, help="comments to print (default 40)")
    c.add_argument("--scan", type=int, default=500, help="newest comments to read and summarise (default 500)")
    c.add_argument("--match", help="regex: print only comments (or replies) matching it, e.g. 'tip|flip|sink'")
    c.add_argument("--chars", type=int, default=400, help="truncate each comment/reply to this many characters")
    a = ap.parse_args(argv)

    if a.cmd == "search":
        res = search(a.query, a.sites.split(","), a.limit)
        if a.json:
            print(json.dumps(res, indent=1, ensure_ascii=False)); return
        for r in res["results"]:
            print(f"{r['ref']:<22} {r['title'][:55]:<55} makes={r['makes']} likes={r['likes']} "
                  f"dl={r['downloads']} [{r['license']}] {r['published']}")
        for s_, e in res["errors"].items():
            print(f"! {s_}: {e}")
    elif a.cmd == "show":
        site, mid = parse_ref(a.ref)
        info = SITES[site][1](mid); info.pop("raw")
        info["description"] = info["description"][:3000]
        print(json.dumps(info, indent=1, ensure_ascii=False))
    elif a.cmd == "fetch":
        print(json.dumps(fetch(a.ref, a.files), indent=1, ensure_ascii=False))
    elif a.cmd == "comments":
        site, mid = parse_ref(a.ref)
        try:
            author = SITES[site][1](mid).get("author")
        except (Exception, SystemExit):
            author = None
        print_comments(f"{site}:{mid}", COMMENTS[site](mid, a.scan), a.limit, a.match, a.chars, author)


if __name__ == "__main__":
    main()
