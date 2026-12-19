#!/usr/bin/env python3
"""trap-scan.py: find search, pager and filter address spaces that grow without end (crawl traps).

Built 2026-11-18 after a client site whose blank site search listed every post, page after page, at
addresses nothing kept out of Google.

READ-ONLY: GET requests only, through crawl_transport (the bot's user agent, paced, robots.txt obeyed).
A search form that posts (method=post) is never submitted: its search is reported as not tested. An
address robots.txt forbids is not requested and is listed in "robots_disallowed": not measured, never a
verdict.

Usage: trap-scan.py <crawl.json> <site-url> <out.json> [--no-index] [--max-requests N]

What it reads: the crawl JSON (pages, their canonicals and every internal link). What it fetches live:
at most --max-requests pages (default 120), one at a time, on the crawl's own transport. It never
invents an address space to count it: every count is of addresses the site itself links or answers.

Checks (each writes one block to out.json and one log line starting with TRAP-):
  C1 pagers      templates with a page segment (/P470, /page-3, /page/3, ?page=3) and how many
                 distinct addresses of each the site links. TRAP-PAGER lines.
  C2 search      finds the site search form, builds the address a GET search leads to, then fetches a
                 made-up word, a blank search and a junk segment. TRAP-SEARCH lines. Verdicts:
                 BLANK-LISTS-ALL, ECHOES-IN-TITLE, SELF-CANONICAL-NO-NOINDEX, JUNK-SEGMENT-200.
  C3 canonical   for pager and filter addresses whose canonical points elsewhere: do both pages list
                 the same posts? Under 50% shared = CANONICAL-MISMATCH (Google ignores the hint).
  C4 filters     filter parameters read from the site's own links in the raw HTML (names may hold
                 ":"), values per parameter, which parameters the site combines, and the distinct
                 filter lists. TRAP-FILTERS lines.
  C5 soft 404    each listing template with a junk segment, a page past the last linked one and a
                 made-up filter value. 200 = SOFT-404. TRAP-SOFT404 lines.
  C6 echo        a made-up parameter added to a listing: copied into its pager links = PARAM-REFLECTED.
  C7 index       site: searches for the exact templates found above (SerpAPI). No key or an error =
                 UNKNOWN, never clean. TRAP-INDEX lines.

Tests: tests/test_trap_scan.py (offline, saved pages). TRAPSCAN_FIXTURES=<dir> makes every fetch
read <dir>/manifest.json instead of the network.
"""
import json, math, os, random, re, string, sys, time, urllib.parse as up
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import crawl_io, crawl_transport as _tx
import importlib.util as _ilu
_s = _ilu.spec_from_file_location("trap_detector", os.path.join(HERE, "crawler", "trap_detector.py"))
_TD = _ilu.module_from_spec(_s); _s.loader.exec_module(_TD)

TRACKING = re.compile(r"^(utm_|fbclid|gclid|msclkid|mc_|_ga|_gl|__hs|_hs|hsa_|hsCta|ref$|source$|share$|replytocom$)", re.I)
PAGE_KEYS = {"page", "paged", "_paged", "pg", "p", "start", "offset"}
PAGE_SEG = re.compile(r"^(?:P(\d+)|page-(\d+))$")
SEARCH_NAMES = ("q", "s", "keywords", "keyword", "search", "query", "term", "k", "search_query", "searchterm")
NO_RESULTS = re.compile(r"no results|nothing found|no matches|did not match|0 results|no entries|"
                        r"no posts|not found|returned no|couldn't find|could not find", re.I)
THRESH = _TD.DEFAULT_TRAP_THRESHOLD


def template(u):
    """crawler/trap_detector.py's URL template, with pager segments grouped too: ExpressionEngine pages lists as
    /P10, /P20 ... (an offset), others use /page-3 or /page/3. Left as written, the hundreds of search pages of one site
    never grouped into one template."""
    s = up.urlsplit(u)
    segs = s.path.split("/")
    segs = ["{PAGE}" if PAGE_SEG.match(x) or (i > 0 and segs[i - 1].lower() == "page" and x.isdigit()) else x
            for i, x in enumerate(segs)]
    return _TD._url_to_template(up.urlunsplit((s.scheme, s.netloc, "/".join(segs), s.query, "")))


A = sys.argv[1:]
NO_INDEX = "--no-index" in A
MAXREQ = int(A[A.index("--max-requests") + 1]) if "--max-requests" in A else 120
REQS = []                       # every live request made: (url, status) - goes into the JSON
ROBOTS_SKIPPED = []             # addresses robots.txt forbids: never requested
FIX = os.environ.get("TRAPSCAN_FIXTURES")
_MANIFEST = json.load(open(os.path.join(FIX, "manifest.json"))) if FIX else None


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- fetching
def fetch(url):
    """One GET, redirects followed -> dict(status, body str, headers {lower: [v]}, final). Counts against MAXREQ.
    status None = not fetched (robots.txt forbids it, budget spent or no answer)."""
    if len([r for r in REQS if r[1] != "budget"]) >= MAXREQ:
        REQS.append((url, "budget"))
        return {"status": None, "body": "", "headers": {}, "final": url}
    if _MANIFEST is not None:
        m = _MANIFEST.get(url)
        if m is None:                    # regex rules for made-up words: {"match", "status", "html"}
            for rule in _MANIFEST.get("__rules__") or []:
                mm = re.search(rule["match"], url)
                if mm:
                    html = rule.get("html", "").replace("{w}", mm.group(1) if mm.groups() else "")
                    REQS.append((url, rule["status"]))
                    return {"status": rule["status"], "body": html, "headers": {}, "final": url}
        if m is None:                    # an address the fixture site does not have: page not found
            REQS.append((url, 404))
            return {"status": 404, "body": "", "headers": {}, "final": url}
        with open(os.path.join(FIX, m["file"]), encoding="utf-8", errors="replace") as f:
            body = f.read()
        REQS.append((url, m.get("status")))
        return {"status": m.get("status"), "body": body, "headers": {k.lower(): [v] for k, v in (m.get("headers") or {}).items()},
                "final": m.get("final", url)}
    r = _tx.request(url, follow=True, max_bytes=3_000_000, headers={"Accept": "text/html,*/*"})
    if r["robots_disallowed"]:
        if url not in ROBOTS_SKIPPED:
            ROBOTS_SKIPPED.append(url)
        return {"status": None, "body": "", "headers": {}, "final": url}
    body = _tx.body_text(r)            # decompressed and decoded; None = bytes nothing here can read
    REQS.append((url, r["status"]))
    return {"status": r["status"] if body is not None else None, "body": body or "", "headers": r["headers"], "final": url}


# ---------------------------------------------------------------- page reading
HREF = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*["']([^"']+)["']""", re.I)


def meta(body, name):
    m = re.search(r"<meta\b[^>]*(?:name|property)\s*=\s*[\"']%s[\"'][^>]*>" % re.escape(name), body, re.I)
    if not m:
        return ""
    c = re.search(r"content\s*=\s*([\"'])(.*?)\1", m.group(0), re.I | re.S)
    return c.group(2) if c else ""


def canonical(body, base):
    for m in re.finditer(r"<link\b[^>]*>", body, re.I):
        t = m.group(0)
        if re.search(r"rel\s*=\s*[\"']canonical[\"']", t, re.I):
            h = re.search(r"href\s*=\s*[\"']([^\"']*)[\"']", t, re.I)
            if h:
                return up.urljoin(base, h.group(1).replace("&amp;", "&"))
    return ""


def title(body):
    m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def links(body, base, host):
    out = []
    for h in HREF.findall(body or ""):
        if h.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        u = up.urljoin(base, h.replace("&amp;", "&"))
        s = up.urlsplit(u)
        if s.netloc.lower() == host:
            out.append(up.urlunsplit((s.scheme, s.netloc.lower(), s.path or "/", s.query, "")))
    return out


def is_pager_or_query(u):
    s = up.urlsplit(u)
    return bool(s.query) or any(PAGE_SEG.match(x) for x in s.path.split("/")) or "/page/" in s.path


def content_set(urls, boiler):
    """Article-like links: not sitewide boilerplate, no query, no pager segment."""
    return {u for u in urls if u not in boiler and not is_pager_or_query(u)}


def robots_noindex(body, headers):
    vals = [meta(body, "robots"), meta(body, "googlebot")] + list((headers or {}).get("x-robots-tag") or [])
    return any("noindex" in (v or "").lower() for v in vals)


def norm(u):
    s = up.urlsplit(u)
    return up.urlunsplit((s.scheme, s.netloc.lower(), s.path or "/", s.query, ""))


def page_num(u):
    s = up.urlsplit(u)
    for seg in s.path.split("/"):
        m = PAGE_SEG.match(seg)
        if m:
            return int(m.group(1) or m.group(2))
    segs = s.path.strip("/").split("/")
    for i, seg in enumerate(segs[1:], 1):
        if segs[i - 1].lower() == "page" and seg.isdigit():
            return int(seg)
    for k, v in up.parse_qsl(s.query, keep_blank_values=True):
        if k.lower() in PAGE_KEYS and v.isdigit():
            return int(v)
    return None


def strip_pager(u):
    """The listing an address pages through: pager segment and page parameter removed."""
    s = up.urlsplit(u)
    segs = [x for x in s.path.split("/") if not PAGE_SEG.match(x)]
    path = "/".join(segs) or "/"
    path = re.sub(r"/page/\d+/?$", "", path) or "/"
    q = [(k, v) for k, v in up.parse_qsl(s.query, keep_blank_values=True) if k.lower() not in PAGE_KEYS]
    return up.urlunsplit((s.scheme, s.netloc, path, up.urlencode(q, safe=":"), ""))


def with_page(u, n, style):
    s = up.urlsplit(u)
    if style == "P":
        return up.urlunsplit((s.scheme, s.netloc, s.path.rstrip("/") + f"/P{n}", s.query, ""))
    if style == "page-":
        return up.urlunsplit((s.scheme, s.netloc, s.path.rstrip("/") + f"/page-{n}", s.query, ""))
    if style == "page/":
        return up.urlunsplit((s.scheme, s.netloc, s.path.rstrip("/") + f"/page/{n}/", s.query, ""))
    q = [(k, v) for k, v in up.parse_qsl(s.query, keep_blank_values=True) if k != style] + [(style, str(n))]
    return up.urlunsplit((s.scheme, s.netloc, s.path, up.urlencode(q, safe=":"), ""))


def pager_style(u):
    s = up.urlsplit(u)
    for seg in s.path.split("/"):
        if re.match(r"^P\d+$", seg):
            return "P"
        if re.match(r"^page-\d+$", seg):
            return "page-"
    if re.search(r"/page/\d+", s.path):
        return "page/"
    for k, v in up.parse_qsl(s.query):
        if k.lower() in PAGE_KEYS and v.isdigit():
            return k
    return None


def made_up(prefix="zzq"):
    return prefix + "".join(random.choice(string.ascii_lowercase) for _ in range(6))


# ---------------------------------------------------------------- main
def main():
    if len(A) < 3:
        sys.exit(__doc__)
    crawl_path, site, out_path = A[0], A[1].rstrip("/"), A[2]
    _tx.set_audited(site)
    d = crawl_io.load_crawl(crawl_path) or {}
    pages = [p for p in (d.get("pages") or []) if isinstance(p, dict)]
    host = up.urlsplit(site).netloc.lower()
    R = {"site": site, "crawl": crawl_path, "pages_in_crawl": len(pages), "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    # every linked address, and on how many pages each link appears (sitewide boilerplate)
    linked = Counter()
    link_pages = Counter()
    by_url = {}
    for p in pages:
        u = norm(p.get("url") or "")
        by_url[u] = p
        seen = set()
        for l in p.get("internal_links") or []:
            h = l.get("href") or ""
            if not h:
                continue
            h = norm(h)
            if up.urlsplit(h).netloc.lower() != host:
                continue
            linked[h] += 1
            seen.add(h)
        for h in seen:
            link_pages[h] += 1
    n200 = sum(1 for p in pages if p.get("status") == 200) or 1
    boiler = {h for h, c in link_pages.items() if c >= max(5, n200 * 0.3)}
    all_urls = set(linked) | set(by_url)
    R["linked_addresses"] = len(linked)

    # ---------------- C1 pager templates
    tmpl = defaultdict(set)
    for u in all_urls:
        if page_num(u) is not None:
            tmpl[template(u)].add(u)
    pagers = []
    for t, us in sorted(tmpl.items(), key=lambda x: -len(x[1])):
        nums = sorted({page_num(u) for u in us if page_num(u) is not None})
        nz = [n for n in nums if n]
        step = 0
        for n in nz:
            step = math.gcd(step, n)
        listings = {strip_pager(u) for u in us}
        crawled = sum(1 for u in us if u in by_url)
        style = pager_style(next(iter(us)))
        # Pages the site's own pager exposes: each listing's last-page link says how many there are
        # (offset styles count from 0: P0 is the bare listing). Read from links, never invented.
        per_list = defaultdict(int)
        for u in us:
            n = page_num(u) or 0
            per_list[strip_pager(u)] = max(per_list[strip_pager(u)], n)
        offset = style == "P" or (style or "").lower() in ("start", "offset")
        implied = {l: (m // (step or 1) + 1 if offset else max(m, 1)) for l, m in per_list.items()}
        big = max(implied.items(), key=lambda x: x[1]) if implied else (None, 0)
        pagers.append({"template": t, "linked_distinct": len(us), "crawled": crawled, "listings": len(listings),
                       "pages_implied_total": sum(implied.values()), "largest_listing": big[0], "largest_pages": big[1],
                       "max_page": max(nums) if nums else None, "step": step or 1,
                       "style": style, "over_threshold": len(us) > THRESH or sum(implied.values()) > THRESH,
                       "examples": sorted(us, key=lambda x: page_num(x) or 0)[-3:]})
    R["pagers"] = pagers
    # one line per listing path (/library/browse/{PAGE}), whatever filter keys ride along
    groups = defaultdict(lambda: {"linked_distinct": 0, "listings": 0, "templates": 0, "pages_implied_total": 0})
    for p in pagers:
        g = groups[p["template"].split("?")[0]]
        g["linked_distinct"] += p["linked_distinct"]; g["listings"] += p["listings"]
        g["templates"] += 1; g["pages_implied_total"] += p["pages_implied_total"]
    R["pager_paths"] = [dict(path=k, **v) for k, v in sorted(groups.items(), key=lambda x: -x[1]["linked_distinct"])]
    for g in R["pager_paths"][:6]:
        log(f"TRAP-PAGER-PATH: {g['path']} linked={g['linked_distinct']} listings={g['listings']} "
            f"pages_linked_at_least={g['pages_implied_total']}")
    for p in pagers[:8]:
        log(f"TRAP-PAGER: {p['template']} linked={p['linked_distinct']} crawled={p['crawled']} listings={p['listings']} "
            f"max={p['max_page']} step={p['step']} pages={p['pages_implied_total']} "
            f"largest={p['largest_pages']}{' OVER' if p['over_threshold'] else ''}")

    # ---------------- C4 filter parameters from the raw links
    fparams = defaultdict(set)
    combos = Counter()
    lists = defaultdict(set)            # (path, filter tuple) -> linked addresses (pager variants)
    link_count = 0
    link_on_pages = set()
    for p in pages:
        for l in p.get("internal_links") or []:
            h = norm(l.get("href") or "")
            s = up.urlsplit(h)
            if s.netloc.lower() != host or not s.query:
                continue
            q = [(up.unquote(k), v) for k, v in up.parse_qsl(s.query, keep_blank_values=True) if not TRACKING.match(k)]
            fq = [(k, v) for k, v in q if v != "" and k.lower() not in PAGE_KEYS]
            if not fq:
                continue
            link_count += 1
            link_on_pages.add(p.get("url"))
            for k, v in fq:
                fparams[k].add(v)
            combos[tuple(sorted({k for k, _ in fq}))] += 1
            base = strip_pager(h)
            bs = up.urlsplit(base)
            lists[(bs.path, tuple(sorted(fq)))].add(h)
    # identity-only params (a title echoed beside a filter) are not filters: one value per filter value
    filters = {k: len(v) for k, v in sorted(fparams.items(), key=lambda x: -len(x[1]))}
    R["filters"] = {"links": link_count, "on_pages": len(link_on_pages), "parameters": filters,
                    "combined": [{"params": list(k), "links": c} for k, c in combos.most_common(12) if len(k) > 1],
                    "lists": len(lists),
                    "list_examples": [{"path": k[0], "filters": [list(x) for x in k[1]]} for k in list(lists)[:10]]}
    if filters:
        log(f"TRAP-FILTERS: {len(lists)} distinct filter lists from {link_count} links on {len(link_on_pages)} pages; "
            f"parameters {json.dumps(dict(list(filters.items())[:8]))}")

    # ---------------- C3 canonical content match
    cand = []
    for u, p in by_url.items():
        c = p.get("canonical") or ""
        if p.get("status") == 200 and c and norm(c) != u and is_pager_or_query(u):
            cand.append((u, norm(c)))
    # one per template, most-repeated templates first, max 12
    per_t, picked = Counter(), []
    tcount = Counter(template(u) for u, _ in cand)
    for u, c in sorted(cand, key=lambda x: -tcount[template(x[0])]):
        if per_t[template(u)] < 2 and len(picked) < 12:
            per_t[template(u)] += 1
            picked.append((u, c))
    # A 1,000-page crawl can hold NO filtered-list page while 128 lists are linked. Top up from the linked lists: one per (path, filter keys), fetched live.
    live_src = {}
    if len(picked) < 12:
        seen_k = {(up.urlsplit(u).path, tuple(sorted(k for k, _ in up.parse_qsl(up.urlsplit(u).query)))) for u, _ in picked}
        for (path, fq), hs in sorted(lists.items(), key=lambda x: -len(x[1])):
            k = (path, tuple(sorted(x for x, _ in fq)))
            if k in seen_k or len(picked) >= 12:
                continue
            u = sorted(hs, key=lambda x: (page_num(x) or 0, len(x)))[0]
            if u in by_url:
                continue
            r = fetch(u)
            if r["status"] != 200:
                continue
            c = norm(canonical(r["body"], u) or "")
            seen_k.add(k)
            if c and c != norm(u):
                live_src[u] = content_set(links(r["body"], u, host), boiler)
                picked.append((u, c))
    canon = []
    for u, c in picked:
        src = by_url.get(u)
        a = live_src[u] if u in live_src else content_set([norm(l.get("href") or "") for l in (src.get("internal_links") or [])], boiler)
        tgt = by_url.get(c)
        if tgt:
            b = content_set([norm(l.get("href") or "") for l in (tgt.get("internal_links") or [])], boiler)
            how = "crawl"
        else:
            r = fetch(c)
            if r["status"] != 200:
                canon.append({"url": u, "canonical": c, "verdict": "UNKNOWN", "why": f"canonical target answered {r['status']}"})
                continue
            b = content_set(links(r["body"], c, host), boiler)
            how = "live"
        if not a:
            canon.append({"url": u, "canonical": c, "verdict": "UNKNOWN", "why": "no article links on the page"})
            continue
        shared = len(a & b)
        v = "CANONICAL-MISMATCH" if shared / len(a) < 0.5 else "CANONICAL-MATCH"
        canon.append({"url": u, "canonical": c, "verdict": v, "posts_on_page": len(a), "shared_with_target": shared, "target_read_from": how})
    R["canonical_check"] = canon
    mism = [x for x in canon if x["verdict"] == "CANONICAL-MISMATCH"]
    log(f"TRAP-CANONICAL: {len(mism)} of {len([x for x in canon if x['verdict'] != 'UNKNOWN'])} checked point their canonical "
        f"at a page that lists different posts" + (f" e.g. {mism[0]['url']} -> {mism[0]['canonical']} "
                                                   f"({mism[0]['shared_with_target']} of {mism[0]['posts_on_page']} shared)" if mism else ""))

    # ---------------- C2 search probe
    R["search"] = search_probe(site, host, boiler)

    # ---------------- C5 + C6 probes per listing template
    R["probes"] = listing_probes(pagers, lists, host, boiler)

    # ---------------- C7 targeted index check
    R["index"] = {"status": "skipped", "why": "--no-index"} if NO_INDEX else index_check(host, pagers, R)

    R["requests"] = [{"url": u, "status": s} for u, s in REQS]
    R["robots_disallowed"] = ROBOTS_SKIPPED
    if ROBOTS_SKIPPED:
        log(f"TRAP-ROBOTS: {len(ROBOTS_SKIPPED)} address(es) not tested because robots.txt does not allow them, "
            f"e.g. {ROBOTS_SKIPPED[0]}")
    R["verdicts"] = sorted({v for v in verdicts(R)})
    log("TRAP-VERDICTS: " + (" ".join(R["verdicts"]) or "none"))
    with open(out_path, "w") as f:
        json.dump(R, f, indent=1)
    log(f"TRAP-SCAN: wrote {out_path} ({len([r for r in REQS if r[1] != 'budget'])} live requests)")


def verdicts(R):
    s = R.get("search") or {}
    for v in s.get("verdicts") or []:
        yield v
    if any(x["verdict"] == "CANONICAL-MISMATCH" for x in R.get("canonical_check") or []):
        yield "CANONICAL-MISMATCH"
    for p in R.get("probes") or []:
        for v in p.get("verdicts") or []:
            yield v
    if any(p["over_threshold"] for p in R.get("pagers") or []):
        yield "PAGER-OVER-THRESHOLD"
    if (R.get("index") or {}).get("indexed_urls"):
        yield "TEMPLATES-INDEXED"


def read_page(r, word=None):
    b = r["body"] or ""
    info = {"status": r["status"], "title": title(b)[:160], "canonical": canonical(b, r["final"]),
            "noindex": robots_noindex(b, r["headers"]), "no_results_text": bool(NO_RESULTS.search(re.sub(r"<[^>]+>", " ", b)))}
    if word:
        w = word.lower()
        lb = b.lower()
        inputs = " ".join(re.findall(r"<input\b[^>]*>", lb))
        info["echo"] = {"title": w in info["title"].lower(), "meta_description": w in meta(b, "description").lower(),
                        "og": w in (meta(b, "og:title") + meta(b, "og:description")).lower(),
                        "search_box": w in inputs, "canonical": w in info["canonical"].lower(),
                        "links": any(w in h.lower() for h in HREF.findall(b)), "body": w in lb}
    return info


def find_search_form(body, base):
    for m in re.finditer(r"<form\b([^>]*)>(.*?)</form>", body, re.I | re.S):
        attrs, inner = m.group(1), m.group(2)
        names = re.findall(r"<input\b[^>]*\bname\s*=\s*[\"']([^\"']+)[\"'][^>]*>", inner, re.I)
        is_search = re.search(r"type\s*=\s*[\"']search[\"']", inner, re.I) or re.search(r"search", attrs, re.I)
        field = next((n for n in names if n.lower() in SEARCH_NAMES), None)
        if not field and is_search:
            field = next((n for n in names if not re.search(r"token|csrf|nonce|ACT|params|sig|site_id", n, re.I)), None)
        if not field:
            continue
        act = re.search(r"action\s*=\s*[\"']([^\"']*)[\"']", attrs, re.I)
        meth = re.search(r"method\s*=\s*[\"']?(\w+)", attrs, re.I)
        hidden = {}
        for t in re.findall(r"<input\b[^>]*>", inner, re.I):
            if re.search(r"type\s*=\s*[\"']hidden[\"']", t, re.I):
                n = re.search(r"name\s*=\s*[\"']([^\"']+)", t, re.I)
                v = re.search(r"value\s*=\s*[\"']([^\"']*)", t, re.I)
                if n:
                    hidden[n.group(1)] = v.group(1) if v else ""
        return {"action": up.urljoin(base, (act.group(1) if act else "") or base), "method": (meth.group(1) if meth else "get").upper(),
                "field": field, "hidden": hidden}
    return None


def search_probe(site, host, boiler):
    home = fetch(site + "/")
    if home["status"] != 200:
        log(f"TRAP-SEARCH: not tested (the home page answered {home['status'] or 'nothing'})")
        return {"form": None, "why": "the home page was not read"}
    form = find_search_form(home["body"], site + "/")
    if not form:
        log("TRAP-SEARCH: no search form on the home page")
        return {"form": None}
    word = made_up()
    out = {"form": {k: form[k] for k in ("action", "method", "field")}, "made_up_word": word}
    elsewhere = up.urlsplit(form["action"]).netloc.lower() != host
    if form["method"] != "GET" or elsewhere:
        out["why"] = ("the search form leads to another website" if elsewhere else
                      "the search form posts; this read-only tool never submits a form")
        log(f"TRAP-SEARCH: form found ({form['method']} {form['action']}): not tested, {out['why']}")
        return out
    # the results address a visitor's GET search leads to
    q = up.urlencode({**form["hidden"], form["field"]: word})
    res = form["action"] + ("&" if "?" in form["action"] else "?") + q
    out["results_address"] = res
    s = up.urlsplit(res)
    word_r = fetch(res)
    if word_r["status"] is None:
        out["why"] = ("robots.txt does not allow the search address" if res in ROBOTS_SKIPPED
                      else "the search address gave no answer")
        log(f"TRAP-SEARCH: {res}: not tested, {out['why']}")
        return out
    out["word"] = read_page(word_r, word)
    blank_q = up.urlencode([(k, "" if word in v else v) for k, v in up.parse_qsl(s.query, keep_blank_values=True)])
    blank = up.urlunsplit((s.scheme, s.netloc, s.path, blank_q, ""))
    bare = up.urlunsplit((s.scheme, s.netloc, s.path, "", ""))
    v = []
    for name, u in (("blank", blank), ("bare", bare)):
        r = fetch(u)
        info = read_page(r)
        info["url"] = u
        info["posts_listed"] = len(content_set(links(r["body"], u, host), boiler))
        info["pager_links"] = sorted({l for l in links(r["body"], u, host) if page_num(l) is not None and up.urlsplit(l).path.startswith(s.path)},
                                     key=lambda x: page_num(x) or 0)[-3:]
        out[name] = info
    junk = up.urlunsplit((s.scheme, s.netloc, s.path.rstrip("/") + "/" + made_up("zzseg"), "", ""))
    jr = fetch(junk)
    out["junk_segment"] = dict(read_page(jr), url=junk, posts_listed=len(content_set(links(jr["body"], junk, host), boiler)))
    b = out["bare"] if out["bare"]["status"] == 200 else out["blank"]
    if b["status"] == 200 and b["posts_listed"] >= 5 and not b["no_results_text"]:
        v.append("BLANK-LISTS-ALL")
    if b["status"] == 200 and not b["noindex"] and (not b["canonical"] or norm(b["canonical"]).split("?")[0] == norm(b["url"]).split("?")[0]):
        v.append("SELF-CANONICAL-NO-NOINDEX")
    e = out["word"].get("echo") or {}
    if out["word"]["status"] == 200 and (e.get("title") or e.get("meta_description") or e.get("og")):
        v.append("ECHOES-IN-TITLE")
    if out["junk_segment"]["status"] == 200:
        v.append("JUNK-SEGMENT-200")
    out["verdicts"] = v
    if "BLANK-LISTS-ALL" in v and b.get("pager_links"):
        pl = b["pager_links"]
        st = pager_style(pl[-1])
        step = 0
        for l in pl:
            step = math.gcd(step, page_num(l) or 0)
        if st:
            out["blank_pages"] = last_page(b["url"], st, step or 1, host, boiler, budget=22)
            # an offset pager's step IS the page size (P10, P20 = 10 a page); the link count can
            # miss one post that also sits in a sitewide menu
            out["blank_pages"]["per_page"] = step if st == "P" and step else b["posts_listed"]
            bp = out["blank_pages"]
            if bp.get("pages") and st == "P":
                lr = fetch(bp["last_url"])
                bp["posts_on_last_page"] = len(content_set(links(lr["body"], bp["last_url"], host), boiler))
                bp["posts_total"] = (bp["pages"] - 1) * bp["per_page"] + bp["posts_on_last_page"]
    if out.get("blank_pages"):
        bp = out["blank_pages"]
        log(f"TRAP-SEARCH-PAGES: blank search lists {bp['pages']} pages of about {bp['per_page']} posts "
            f"({'exact' if bp['exact'] else 'lower bound'}, {bp['requests']} requests; last {bp.get('last_url')})")
    log(f"TRAP-SEARCH: {form['method']} {form['action']} -> {res}  verdicts={' '.join(v) or 'none'}  "
        f"blank lists {b['posts_listed']} posts, pager {b['pager_links'][-1:] or 'none'}; word echo "
        f"{','.join(k for k, x in e.items() if x) or 'none'}; junk segment {out['junk_segment']['status']}")
    return out


def has_posts(u, host, boiler):
    r = fetch(u)
    if r["status"] is None:
        return None
    if r["status"] != 200:
        return False
    if read_page(r)["no_results_text"] and not content_set(links(r["body"], u, host), boiler):
        return False
    return bool(content_set(links(r["body"], u, host), boiler))


def last_page(listing, style, step, host, boiler, budget=14):
    """Highest page that still lists posts, by doubling then halving (at most `budget` requests).
    -> dict(pages, last_url, requests, exact). Offset styles: pages = offset/step + 1."""
    offset = style == "P" or (style or "").lower() in ("start", "offset")
    unit = step if offset else 1
    lo, hi, n = (0 if offset else 1), unit * (1 if offset else 2), 0
    while n < budget:
        ok = has_posts(with_page(listing, hi, style), host, boiler); n += 1
        if ok is None:
            return {"pages": None, "requests": n, "exact": False}
        if not ok:
            break
        lo, hi = hi, hi * 2
        if hi > unit * 100000:
            break
    while hi - lo > unit and n < budget:
        mid = (lo + hi) // 2 // unit * unit
        if mid in (lo, hi):
            break
        ok = has_posts(with_page(listing, mid, style), host, boiler); n += 1
        if ok is None:
            return {"pages": None, "requests": n, "exact": False}
        lo, hi = (mid, hi) if ok else (lo, mid)
    pages = lo // unit + 1 if offset else lo
    return {"pages": pages, "last_url": with_page(listing, lo, style) if lo else listing, "requests": n,
            "exact": hi - lo <= unit}


def listing_probes(pagers, lists, host, boiler):
    """C5 + C6: up to 5 listing templates, at most 4 requests each."""
    targets = []
    for p in pagers:
        if p["linked_distinct"] < 3 or not p["examples"]:
            continue
        targets.append(("pager", p))
    # Few pager links seen on a small crawl -> 0 probes. Top up from the linked
    # filter lists (one per path + filter keys), borrowing pager style/step from the same path when known.
    have = {(up.urlsplit(strip_pager(t[1]["examples"][-1])).path,
             tuple(sorted(k for k, _ in up.parse_qsl(up.urlsplit(strip_pager(t[1]["examples"][-1])).query)))) for t in targets}
    for (path, fq), hs in sorted(lists.items(), key=lambda x: -len(x[1])):
        if len(targets) >= 5:
            break
        k = (path, tuple(sorted(x for x, _ in fq)))
        if k in have:
            continue
        have.add(k)
        same = [p for p in pagers if p["template"].split("?")[0].replace("/{PAGE}", "") == path]
        sp = same[0] if same else {}
        u = sorted(hs, key=lambda x: (page_num(x) or 0, len(x)))[0]
        targets.append(("list", {"template": template(u), "examples": [u], "style": sp.get("style"),
                                 "step": sp.get("step") or 1, "max_page": sp.get("max_page"), "linked_distinct": len(hs)}))
    out = []
    for kind, p in targets[:5]:
        ex = p["examples"][-1]
        base = strip_pager(ex)
        style = p["style"]
        res = {"template": p["template"], "listing": base, "verdicts": []}
        br = fetch(base)
        base_posts = content_set(links(br["body"], base, host), boiler)
        res["listing_status"] = br["status"]
        # how many pages this one list really has (its pager only links the next few)
        if style and len(out) < 2:
            res["pages"] = last_page(base, style, p["step"], host, boiler, budget=10)
        # one page past the last page (counted, else the last linked one)
        if style and p["max_page"] is not None:
            lastn = p["max_page"]
            if (res.get("pages") or {}).get("exact"):
                lastn = (res["pages"]["pages"] - 1) * p["step"] if style == "P" else res["pages"]["pages"]
            past = with_page(base, lastn + p["step"] * 2, style)
            r = fetch(past)
            posts = content_set(links(r["body"], past, host), boiler)
            res["past_last"] = {"url": past, "status": r["status"], "posts": len(posts), "no_results_text": read_page(r)["no_results_text"]}
            if r["status"] == 200 and not posts:          # a real later page is not a soft 404
                res["verdicts"].append("SOFT-404-PAST-LAST")
        # junk segment on the listing
        s = up.urlsplit(base)
        junk = up.urlunsplit((s.scheme, s.netloc, s.path.rstrip("/") + "/" + made_up("zzseg"), s.query, ""))
        r = fetch(junk)
        jp = content_set(links(r["body"], junk, host), boiler)
        res["junk_segment"] = {"url": junk, "status": r["status"], "posts": len(jp),
                               "same_as_listing": bool(base_posts) and len(jp & base_posts) >= 0.8 * len(base_posts)}
        if r["status"] == 200:
            res["verdicts"].append("SOFT-404-JUNK-SEGMENT")
        # made-up filter value on a filter the listing uses
        fq = [(k, v) for k, v in up.parse_qsl(s.query, keep_blank_values=True) if v and k.lower() not in PAGE_KEYS]
        fq_f = [(kk, vv) for kk, vv in fq if kk.lower() not in SEARCH_NAMES]   # a search word is not a filter
        if fq_f:
            # the filter id (a number) when there is one; a label parameter is the echo check's job
            k = next((kk for kk, vv in fq_f if vv.isdigit()), fq_f[0][0])
            q = [(kk, ("zzq999" if kk == k else vv)) for kk, vv in up.parse_qsl(s.query, keep_blank_values=True)]
            fu = up.urlunsplit((s.scheme, s.netloc, s.path, up.urlencode(q, safe=":"), ""))
            r = fetch(fu)
            res["made_up_filter"] = {"url": fu, "status": r["status"], "no_results_text": read_page(r)["no_results_text"]}
            if r["status"] == 200:
                res["verdicts"].append("SOFT-404-FILTER-VALUE")
        # TITLE-ECHO: a parameter whose value shows in the page title, swapped for a made-up word
        ttl = title(br["body"] or "").lower()
        for k, v in fq:
            if len(v) >= 4 and v.lower() in ttl:
                w = made_up()
                q = [(kk, (w if kk == k else vv)) for kk, vv in up.parse_qsl(s.query, keep_blank_values=True)]
                tu = up.urlunsplit((s.scheme, s.netloc, s.path, up.urlencode(q, safe=":"), ""))
                r = fetch(tu)
                t2 = title(r["body"] or "")
                res["title_echo"] = {"param": k, "url": tu, "status": r["status"], "title": t2[:160], "echoed": w in t2.lower()}
                if r["status"] == 200 and w in t2.lower():
                    res["verdicts"].append("TITLE-ECHO-PARAM")
                break
        # C6 parameter echo: add zzparam=1, look for it in the pager links
        sep = "&" if s.query else "?"
        eu = base + sep + "zzparam=1"
        r = fetch(eu)
        pl = [l for l in links(r["body"], eu, host) if page_num(l) is not None]
        res["param_echo"] = {"url": eu, "status": r["status"], "pager_links": len(pl),
                             "reflected": any("zzparam=1" in l for l in pl)}
        if res["param_echo"]["reflected"]:
            res["verdicts"].append("PARAM-REFLECTED")
        log(f"TRAP-SOFT404: {p['template']} listing={base} verdicts={' '.join(res['verdicts']) or 'none'}")
        out.append(res)
    return out


def index_check(host, pagers, R):
    """C7: site:host inurl:<template stem> for each template found, through SerpAPI (optional, SERPAPI_KEY).
    Fail-soft: UNKNOWN, never clean."""
    key = os.environ.get("SERPAPI_KEY") or os.environ.get("SERP_API_KEY")
    if os.environ.get("KIT_NO_THIRD_PARTY"):
        key = None
    if not key:
        log("TRAP-INDEX: UNKNOWN (no SERPAPI_KEY)")
        return {"status": "unknown", "why": "no SERPAPI_KEY"}
    stems = []
    for p in pagers[:4]:
        ex = p["examples"][-1]
        s = up.urlsplit(ex)
        segs = s.path.split("/")
        stem = "/".join(x for x in segs if not PAGE_SEG.match(x))
        style = p["style"]
        stems.append(stem + ("/P" if style == "P" else "/page" if style in ("page-", "page/") else ""))
    rs = (R.get("search") or {}).get("results_address")
    if rs:
        stems.append(up.urlsplit(rs).path)
    stems = list(dict.fromkeys(x for x in stems if x and x != "/"))[:5]
    res = {"status": "ok", "queries": [], "indexed_urls": []}
    for st in stems:
        q = f"site:{host} inurl:{st}"
        try:
            j = _tx.search_api({"engine": "google", "q": q, "num": 20}, key)
            org = [x.get("link") for x in j.get("organic_results") or [] if x.get("link")]
            hits = [x for x in org if st in up.urlsplit(x).path]
            est = (j.get("search_information") or {}).get("total_results")
            res["queries"].append({"q": q, "estimate": est, "urls": hits})
            res["indexed_urls"] += hits
            log(f"TRAP-INDEX: {q} est={est} returned={len(hits)}")
        except Exception as e:
            res["queries"].append({"q": q, "error": str(e)[:80]})
            log(f"TRAP-INDEX: {q} -> error {str(e)[:60]}")
    if all("error" in x for x in res["queries"]) and res["queries"]:
        res["status"] = "unknown"
    return res


if __name__ == "__main__":
    main()
