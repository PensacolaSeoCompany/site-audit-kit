"""Crawlability, sitemap and indexing rules.

Each @rule carries its catalog entry; the function below it judges the crawl (rules.context.Ctx).
`overlaps` names the existing check that already ships this fact as a finding: the rule still appears in the
Technical checklist but adds no second finding.
"""
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host, strip_slash_key, page_number, RICH_TYPES, LLMS_TXT

CAT = "Crawlability"


# ---- shared guards -------------------------------------------------------------------------------
def need_robots(ctx):
    if ctx.robots is None:
        raise NotMeasured(ctx.robots_why or "robots.txt was not recorded")


def need_sitemap(ctx):
    if ctx.sitemap is None or not ctx.sitemap.found:
        raise NotMeasured(ctx.sitemap_why or "no sitemap URLs were read")


def need_sitemap_files(ctx):
    if ctx.sitemap is None:
        raise NotMeasured(ctx.sitemap_why or "the sitemap files were not recorded")
    files = [f for f in ctx.sitemap.files if f.get("status") == 200 and f.get("kind")]
    if not files:
        raise NotMeasured(ctx.sitemap_why or "no sitemap file could be read")
    return files


def need_fields(ctx, *names):
    if not ctx.has_fields(*names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 2)")


def need_full_crawl(ctx):
    if ctx.capped:
        raise NotMeasured(ctx.capped_why + ", so links from pages it did not reach are unknown")


def _resolve(base, href):
    try:
        u = urljoin(base, (href or "").strip()).split("#")[0]
    except ValueError:
        return None
    return u if u.startswith(("http://", "https://")) and urlsplit(u).hostname else None


def _non_self_canonicals(ctx, same_site_only=True):
    """-> [(page, canonical url)] for indexable HTML pages whose canonical names another address on this site."""
    out = []
    for p in ctx.html:
        c = ctx.canonical_of(p)
        if not c or ctx.is_self_canonical(p) or ctx.noindex(p):
            continue                       # a noindexed page is not asking to be indexed: its canonical is moot
        if same_site_only and bare_host(c) != ctx.site and not bare_host(c).endswith("." + ctx.site):
            continue                       # canonical to another site: check 1 ships that
        out.append((p, c))
    return out


def _hreflang_pairs(ctx):
    """-> [(page, lang, target url)] from every HTML page's <link rel=alternate hreflang>."""
    need_fields(ctx, "hreflang")
    out = []
    for p in ctx.html:
        if ctx.noindex(p):
            continue                       # a noindexed page's language links are moot
        for h in p.get("hreflang") or []:
            t = _resolve(p.get("final_url") or p["url"], h.get("href"))
            if t:
                out.append((p, (h.get("lang") or "").strip().lower(), t))
    return out


# W3C datetime (the sitemap protocol's lastmod format)
_W3C = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?)?)?$")


def _parse_date(v):
    m = _W3C.match((v or "").strip())
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
    try:
        return datetime(y, mo, d, tzinfo=timezone.utc)
    except ValueError:
        return None


def _crawl_date(ctx):
    for oid in ctx.crawl.get("extract_oids") or []:
        m = re.match(r"(\d{8})T", str(oid))
        if m:
            return datetime.strptime(m.group(1), "%Y%m%d").replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _plural(n, one, many):
    return one if n == 1 else many


# =================================================================================================
@rule(id="cr-schema-on-noindex-page", category=CAT,
      name="Rich-result markup on a page hidden from Google",
      checks="Pages that carry noindex but also carry structured data of a kind Google shows as a rich "
             "result (product, event, FAQ, article, job, review, video ...).",
      why="A hidden page can never show its stars, prices or event dates in search. Usually one of the two "
          "is a mistake: either the page should be visible, or the markup is wasted.",
      fix="Decide per page: remove the noindex if the page should be found, or leave it hidden and ignore "
          "the markup.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 17 (noindex inventory) already lists every noindexed page as a finding",
      false_positives="Pages hidden on purpose (logins, carts, search) are skipped. Organization, "
                      "LocalBusiness and BreadcrumbList are not counted, because templates put them on every page.")
def r_schema_noindex(ctx):
    noidx = [p for p in ctx.html if ctx.noindex(p) and not ctx.hidden_on_purpose(p["url"])]
    items = []
    for p in noidx:
        types = {t.strip() for x in (p.get("jsonld_types") or []) for t in str(x).split(",")}
        rich = sorted(types & RICH_TYPES)
        if rich:
            items.append(Item(p["url"], "noindex + " + ", ".join(rich)))
    return Outcome(len(noidx), items)


@rule(id="cr-paged-canonical-elsewhere", category=CAT,
      name="Page 2, 3 ... of a list names another page as its main version",
      checks="Numbered list pages (/page/2/, ?page=3) whose canonical tag points at a different address, "
             "usually page 1.",
      why="Google is told pages 2 and beyond are copies of page 1, so it may drop them and stop following "
          "the posts or products listed on them.",
      fix="Make every numbered page name itself as its canonical.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="trap-scan.py C3 (canonical content match) ships list pages whose canonical names a page "
               "with different posts",
      false_positives="A 'view all' page that really holds every item is a fair canonical target; the "
                      "rule cannot see that. Form-only differences (slash, www) are ignored here.")
def r_paged_canonical(ctx):
    paged = [p for p in ctx.html if ctx.is_paginated(p)]
    items = []
    for p in paged:
        c = ctx.canonical_of(p)
        if not c or strip_slash_key(c) == strip_slash_key(p["url"]):
            continue
        first = page_number(c) in (None, 1)
        items.append(Item(p["url"], f"canonical -> {c}" + (" (page 1)" if first else ""),
                          "fail" if first else "warn"))
    return Outcome(len(paged), items)


@rule(id="cr-sitemap-offsite-urls", category=CAT,
      name="Sitemap lists addresses on another website",
      checks="Page addresses in your sitemap (read through any sitemap index) whose domain is not this "
             "site. www and non-www count as the same site. Any such address fails; severity follows the share.",
      why="Google ignores sitemap entries for another domain, so those pages are not submitted at all, and "
          "it often means the sitemap was copied from an old or staging site.",
      fix="Regenerate the sitemap from this site so every address is on this domain.",
      needs="crawl", audience="client", scope="sitemap", max_severity="medium",
      false_positives="A subdomain (blog.example.com) counts as another host here, as it does for Google unless both "
                      "are verified in Search Console. www-vs-bare is check 13's job. Partial overlap: when check 13 "
                      "flags that the sitemap lists another host, the items are left to it (covered_by 13:host); a "
                      "sitemap that MIXES this site with another domain is not flagged by check 13, so this rule "
                      "ships it, severity by share.")
def r_sitemap_offsite(ctx):
    need_sitemap(ctx)
    urls = ctx.sitemap.urls
    off = [u for u in urls if bare_host(u) != ctx.site]
    return Outcome(len(urls), [Item(u, f"host {bare_host(u) or '?'}", covered_by="13:host") for u in off],
                   population=len(urls))


@rule(id="cr-noindex-in-sitemap", category=CAT,
      name="Sitemap lists pages that tell Google not to index them",
      checks="Sitemap addresses we crawled that answer with noindex (robots meta tag or X-Robots-Tag header).",
      why="The sitemap asks Google to index the page and the page refuses. Google trusts the noindex, "
          "wastes crawl time on it and reports the conflict in Search Console.",
      fix="Remove these pages from the sitemap, or remove the noindex if they should be found.",
      needs="crawl", audience="client", scope="sitemap", max_severity="high",
      overlaps="check 17 (noindex inventory) ships the same noindexed pages",
      false_positives="Only sitemap addresses the crawl fetched are judged; a page that serves noindex "
                      "only to some visitors is judged as our crawler saw it. A sitewide noindex is "
                      "always serious (critical).")
def r_noindex_in_sitemap(ctx):
    need_sitemap(ctx)
    crawled, items = 0, []
    for u in ctx.sitemap.urls:
        p = ctx.row(u)
        if not p or p.get("status") != 200 or p.get("redirected"):
            continue
        crawled += 1
        if ctx.noindex(p):
            items.append(Item(u, "noindex: " + (p.get("meta_robots") or "X-Robots-Tag")[:80],
                              serious="sitewide-noindex" if ctx.sitewide_noindex else ""))
    if not crawled:
        raise NotMeasured("none of the sitemap addresses was crawled with a 200 answer")
    return Outcome(crawled, items, population=len(ctx.sitemap.urls))


@rule(id="cr-robots-blocked-page", category=CAT,
      name="Pages blocked from Google by robots.txt",
      checks="Pages of this site that Googlebot's group in robots.txt disallows (the * group when none names "
             "Googlebot): crawled pages, and addresses the crawl found but did not fetch because robots.txt forbids "
             "them to this audit too. The home page blocked is always serious.",
      why="Google cannot read a blocked page, so it cannot see its content or a noindex on it. A blocked "
          "page that other pages link to can still be listed in Google as a bare address with no description.",
      fix="To keep a page out of Google, let Google fetch it and serve noindex. To have it found, remove "
          "the Disallow line that covers it.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Login, cart, checkout and search pages are skipped (blocking them is normal). An address the "
                      "audit did not fetch may no longer exist (the note says 'not fetched'). "
                      "robots.txt is applied to the seed's host and its www twin only.")
def r_robots_blocked_page(ctx):
    need_robots(ctx)
    pages = [p for p in ctx.html if ctx.robots_host(p["url"]) and not ctx.hidden_on_purpose(p["url"])]
    home = url_key(ctx.home["url"] if ctx.home else ctx.seed)
    # The audit obeys robots.txt, so what it blocks for everyone is known from the file alone, never from a fetch.
    rows = [(p["url"], " + noindex" if ctx.noindex(p) else "") for p in pages]
    out = ctx.kept_out_pages()
    if not ctx.pages and ctx.seed and url_key(ctx.seed) not in {url_key(u) for u in out}:
        out = [ctx.seed] + out                   # the home page itself forbidden: nothing was crawled
    rows += [(u, "; not fetched by this audit") for u in out]
    items = []
    for u, tail in rows:
        pat = ctx.disallowed(u)
        if pat:
            is_home = url_key(u) in (home, url_key(ctx.seed))
            items.append(Item(u, f"Disallow: {pat}" + (" (the home page)" if is_home else "") + tail,
                              "fail" if is_home else "warn", serious="home-blocked" if is_home else ""))
    return Outcome(len(rows), items, population=len(ctx.html) + len(out))


@rule(id="cr-canonical-target-redirects", category=CAT,
      name="Canonical tag points at an address that redirects or fails",
      checks="Pages whose canonical names another address on this site that the crawl found redirecting "
             "(1-2 hops warn, 3 or more fail) or answering 4xx/5xx.",
      why="The canonical should be the final, working address. Google files these as 'Page with redirect' "
          "or ignores the hint.",
      fix="Point each canonical straight at the final address that loads with a 200.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Targets the crawl never fetched are skipped, not passed. Partial overlap: a canonical that "
                      "REDIRECTS is check 2b's (covered_by 2b; it ships when 2b measured live); a canonical that "
                      "answers 4xx/5xx is only this rule's.")
def r_canonical_redirect(ctx):
    pairs = _non_self_canonicals(ctx)
    checked, items = 0, []
    for p, c in pairs:
        t = ctx.row(c)
        if not t:
            continue
        checked += 1
        st = t.get("status")
        if isinstance(st, int) and st >= 400:
            items.append(Item(p["url"], f"canonical {c} answers {st}"))
        elif t.get("redirected"):
            hops = len(t.get("redirect_hops") or []) or 1
            items.append(Item(p["url"], f"canonical {c} redirects ({hops} hop{'s' if hops > 1 else ''}) to "
                              f"{t.get('final_url')}", "fail" if hops >= 3 else "warn", covered_by="2b"))
    if pairs and not checked:
        raise NotMeasured("no canonical target was crawled")
    return Outcome(checked, items)


@rule(id="cr-sitemap-file-too-many-urls", category=CAT,
      name="A sitemap file is near or over the 50,000-address limit",
      checks="Each sitemap file on its own (files behind an index, not the index): over 40,000 entries "
             "warns, over 50,000 fails.",
      why="Google reads at most 50,000 addresses per sitemap file; the rest are not submitted.",
      fix="Split the file into several sitemaps listed in one sitemap index.",
      needs="crawl", audience="client", scope="site", max_severity="medium",
      false_positives="Counts entries as listed, duplicates included.")
def r_sitemap_url_limit(ctx):
    files = [f for f in need_sitemap_files(ctx) if f.get("kind") in ("urlset", "rss", "atom")]
    if not files:
        raise NotMeasured("only sitemap index files were read; none of the listed sitemaps could be fetched")
    items = []
    for f in files:
        n = int(f.get("n_entries") or 0)
        if n > 40000:
            items.append(Item(f["url"], f"{n:,} entries", "fail" if n > 50000 else "warn"))
    return Outcome(len(files), items)


@rule(id="cr-sitemap-file-too-big", category=CAT,
      name="A sitemap file is near or over the 50 MB limit",
      checks="Each sitemap file's size uncompressed: over 40 MB warns, over 50 MB fails.",
      why="Google stops reading a sitemap file at 50 MB uncompressed; what follows is not submitted.",
      fix="Split the file into several sitemaps listed in one sitemap index.",
      needs="crawl", audience="client", scope="site", max_severity="medium",
      false_positives="The crawl reads at most 60 MB of a file, so a larger file shows as 60 MB.")
def r_sitemap_size_limit(ctx):
    files = need_sitemap_files(ctx)
    items = []
    for f in files:
        b = f.get("bytes") or 0
        if b > 40 * 1024 * 1024:
            items.append(Item(f["url"], f"{b / 1048576:.1f} MB", "fail" if b > 50 * 1024 * 1024 else "warn"))
    return Outcome(len(files), items)


@rule(id="cr-sitemap-duplicate-entries", category=CAT,
      name="Sitemap lists the same address more than once",
      checks="Page addresses that appear more than once across all sitemap files read.",
      why="Harmless to Google (it de-duplicates) but a sign the sitemap generator is misconfigured.",
      fix="List each address once.",
      needs="crawl", audience="operator", scope="sitemap", max_severity="low",
      false_positives="Addresses that differ only in a trailing slash are different entries and are not "
                      "counted as duplicates.")
def r_sitemap_dupes(ctx):
    need_sitemap(ctx)
    cnt = Counter(url_key(loc) for ents in ctx.sitemap.entries.values() for loc, _ in ents)
    items = [Item(u, f"listed {cnt[url_key(u)]} times", "warn") for u in ctx.sitemap.urls if cnt[url_key(u)] > 1]
    if not items and ctx.sitemap.entries_truncated:
        raise NotMeasured("the sitemap was read only in part (over 60,000 entries)")
    return Outcome(len(ctx.sitemap.urls), items, population=len(ctx.sitemap.urls))


@rule(id="cr-sitemap-only-pages", category=CAT,
      name="Pages reachable only through the sitemap",
      checks="Sitemap addresses that answered 200 but no crawled page links to.",
      why="Pages nothing links to get little weight and are often dropped from Google over time.",
      fix="Link to each page from a related page, or remove it from the sitemap if it is not wanted.",
      needs="crawl", audience="client", scope="sitemap", max_severity="medium",
      overlaps="hack-scan.py orphan list ships 'pages only reachable through the sitemap' with a live sample",
      false_positives="Not measured on a capped crawl: an unvisited page's links are unknown.")
def r_sitemap_orphans(ctx):
    need_sitemap(ctx)
    need_full_crawl(ctx)
    home = url_key(ctx.home["url"]) if ctx.home else None
    checked, items = 0, []
    for u in ctx.sitemap.urls:
        p = ctx.row(u)
        if not p or p.get("status") != 200 or p.get("redirected") or p.get("non_html"):
            continue
        checked += 1
        if url_key(u) == home:
            continue
        if not ctx.inlinks.get(url_key(u)) and not ctx.inlinks.get(url_key(p.get("final_url") or u)):
            items.append(Item(u, "no crawled page links here", "warn"))
    return Outcome(checked, items, population=len(ctx.sitemap.urls))


@rule(id="cr-indexable-page-missing-from-sitemap", category=CAT,
      name="Indexable pages missing from the sitemap",
      checks="Pages that answer 200, are indexable and name themselves as canonical, but are not in the "
             "sitemap. Numbered list pages and addresses with a query string are skipped.",
      why="The sitemap is how you tell Google which pages matter; a page left out is found later or not at all.",
      fix="Make the sitemap generator include every page you want in Google.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Advisory (a warning, never a finding). Not measured when the sitemap was read only "
                      "in part. Tag and author archives left out on purpose show here.")
def r_indexable_not_in_sitemap(ctx):
    need_sitemap(ctx)
    if not ctx.sitemap.complete:
        raise NotMeasured("the sitemap was read only in part (a file could not be fetched, or the read was bounded)")
    cands = [p for p in ctx.html if not ctx.noindex(p) and ctx.is_self_canonical(p)
             and not ctx.is_paginated(p) and not urlsplit(p["url"]).query
             and not ctx.hidden_on_purpose(p["url"]) and bare_host(p["url"]) == ctx.site]
    items = [Item(p["url"], "not in the sitemap", "warn") for p in cands
             if strip_slash_key(p["url"]) not in ctx.sitemap.loose
             and strip_slash_key(p.get("final_url") or p["url"]) not in ctx.sitemap.loose]
    return Outcome(len(cands), items)


def _blocked_resources(ctx, kind, agent):
    need_robots(ctx)
    need_fields(ctx, "resources")
    users = defaultdict(list)
    for p in ctx.html:
        for u in (p.get("resources") or {}).get(kind) or []:
            if ctx.robots_host(u):
                users[u].append(p["url"])
    items, pages = [], set()
    for u, srcs in users.items():
        pat = ctx.disallowed(u, agent)
        if pat:
            pages.update(srcs)
            items.append(Item(u, f"Disallow: {pat}; loaded by {len(srcs)} page{'s' if len(srcs) != 1 else ''}, "
                                 f"e.g. {srcs[0]}"))
    return Outcome(len(users), items, population=len(users), pages_affected=len(pages))


@rule(id="cr-robots-blocks-css-js", category=CAT,
      name="robots.txt blocks the site's own style or script files",
      checks="Stylesheets and scripts on this site's host that the pages load and Googlebot's robots.txt "
             "group disallows.",
      why="Google renders pages like a browser. Without the CSS and JavaScript it may see a broken or "
          "empty page and judge it on that.",
      fix="Remove the Disallow lines that cover style and script files (often /wp-includes/, /assets/ or "
          "/js/).",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Files on other hosts (CDNs) are not judged: their own robots.txt applies and was not read.")
def r_blocked_css_js(ctx):
    a = _blocked_resources(ctx, "css", "googlebot")
    b = _blocked_resources(ctx, "js", "googlebot")
    pages = (a.pages_affected or 0) + (b.pages_affected or 0)
    return Outcome(a.checked + b.checked, a.items + b.items, population=a.checked + b.checked,
                   pages_affected=min(pages, len(ctx.html)))


@rule(id="cr-robots-blocks-images", category=CAT,
      name="robots.txt blocks the site's images",
      checks="Images on this site's host that the pages show and Google's image crawler may not fetch "
             "(Googlebot-Image group, then Googlebot, then *).",
      why="A blocked image never appears in Google Images and cannot be the picture in a search result.",
      fix="Remove the Disallow lines that cover the image folders, or move the images to an allowed path.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Images on CDNs are not judged. Lazy-loaded images are read from data-src when src "
                      "is a placeholder.")
def r_blocked_images(ctx):
    return _blocked_resources(ctx, "img", "googlebot-image")


@rule(id="cr-robots-crawl-delay-high", category=CAT,
      name="robots.txt asks crawlers to wait more than 10 seconds between requests",
      checks="Crawl-delay above 10 seconds in the group for *, Googlebot or Bingbot.",
      why="Google ignores Crawl-delay, but Bing (which also feeds ChatGPT and Copilot search) obeys it: "
          "at 10+ seconds per page a large site takes days to be re-read.",
      fix="Remove the Crawl-delay line or set it to a few seconds at most.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="A delay set on purpose for a weak server is a trade-off, not an error.")
def r_crawl_delay(ctx):
    need_robots(ctx)
    if not ctx.robots.present:
        return Outcome(0, [], note="no robots.txt: no delay asked")
    items = []
    for agent in ("*", "googlebot", "bingbot"):
        gs = [g for g in ctx.robots.groups if agent in g.agents]
        for g in gs:
            if g.crawl_delay is not None and g.crawl_delay > 10:
                items.append(Item(f"{ctx.robots.url}#{agent}", f"Crawl-delay: {g.crawl_delay:g} for {agent}", "warn"))
    return Outcome(3, items)


@rule(id="cr-robots-no-sitemap-line", category=CAT,
      name="robots.txt does not name the sitemap",
      checks="robots.txt has no 'Sitemap:' line.",
      why="Every crawler reads robots.txt first; a Sitemap line is how crawlers other than Google (Bing, "
          "AI search) find your page list without being told in a webmaster tool.",
      fix="Add one line to robots.txt: Sitemap: followed by the full sitemap address.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="When robots.txt is missing altogether, check 13 reports that instead.")
def r_sitemap_in_robots(ctx):
    need_robots(ctx)
    url = ctx.robots.url or (ctx.seed.rstrip("/") + "/robots.txt")
    if not ctx.robots.present:
        return Outcome(1, [Item(url, "no robots.txt at all", "warn")])
    if ctx.robots.sitemaps:
        return Outcome(1, [])
    found = ctx.sitemap is not None and ctx.sitemap.found
    return Outcome(1, [Item(url, "no Sitemap: line" + (" (a sitemap exists at the standard address)" if found else ""),
                            "warn")])


@rule(id="cr-sitemap-lastmod-quality", category=CAT,
      name="Sitemap dates are missing or not believable",
      checks="Sitemap lastmod values: none at all, not a valid date, in the future, or 90% or more on "
             "the same day (a generator stamping 'today' on everything).",
      why="Google uses lastmod only when it proves accurate; once it does not, the dates are ignored and "
          "changed pages are re-read later.",
      fix="Have the sitemap give each page the date its content last really changed.",
      needs="crawl", audience="client", scope="sitemap", max_severity="low",
      false_positives="A site whose pages were all rebuilt on one day really has one date; the 90% test "
                      "needs at least 20 dated entries.")
def r_sitemap_lastmod(ctx):
    need_sitemap(ctx)
    ents = [(loc, lm) for f, es in ctx.sitemap.entries.items() for loc, lm in es if not LLMS_TXT.search(loc or "")]
    dated = [(loc, lm) for loc, lm in ents if lm]
    items = []
    if not dated:
        first = next(iter(ctx.sitemap.entries), ctx.seed)
        return Outcome(len(ents), [Item(first, "no entry has a lastmod", "warn")], population=len(ctx.sitemap.urls))
    now = _crawl_date(ctx) + timedelta(days=1)
    days = Counter()
    for loc, lm in dated:
        d = _parse_date(lm)
        if d is None:
            items.append(Item(loc, f"lastmod '{lm[:40]}' is not a valid date", "warn"))
        elif d > now:
            items.append(Item(loc, f"lastmod {lm[:25]} is in the future", "warn"))
        else:
            days[d.date()] += 1
    if len(dated) >= 20 and days:
        day, n = days.most_common(1)[0]
        if n / len(dated) >= 0.9:
            items.append(Item(next(iter(ctx.sitemap.entries)), f"{n} of {len(dated)} dated entries say {day}", "warn"))
    return Outcome(len(ents), items, population=len(ctx.sitemap.urls))


def _pager_links(ctx):
    need_fields(ctx, "rel_next", "rel_prev")
    return [p for p in ctx.html if p.get("rel_next") or p.get("rel_prev")]


@rule(id="cr-rel-next-prev-unparseable", category=CAT,
      name="rel=next / rel=prev tag holds an address that cannot be read",
      checks="<link rel=next> or <link rel=prev> whose href does not resolve to a web address.",
      why="Google has not used these tags since 2019; Bing and some other crawlers still read them.",
      fix="Fix the template that prints the tag, or remove the tag.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: no ranking effect on Google.")
def r_pager_unparseable(ctx):
    pages = _pager_links(ctx)
    items = []
    for p in pages:
        for rel in ("rel_next", "rel_prev"):
            for h in p.get(rel) or []:
                if not _resolve(p.get("final_url") or p["url"], h) or re.search(r"\s", h.strip()):
                    items.append(Item(p["url"], f"{rel.replace('_', '=')} '{h[:80]}'"))
    return Outcome(len(pages), items)


@rule(id="cr-rel-next-prev-self", category=CAT,
      name="rel=next / rel=prev points at the page itself",
      checks="A page whose rel=next or rel=prev names its own address.",
      why="A series that loops on itself tells crawlers there is no next page.",
      fix="Print the real next and previous page numbers in the template.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Google ignores these tags.")
def r_pager_self(ctx):
    pages = _pager_links(ctx)
    items = []
    for p in pages:
        me = {url_key(p["url"]), url_key(p.get("final_url") or p["url"])}
        for rel in ("rel_next", "rel_prev"):
            for h in p.get(rel) or []:
                t = _resolve(p.get("final_url") or p["url"], h)
                if t and url_key(t) in me:
                    items.append(Item(p["url"], f"{rel.replace('_', '=')} -> itself"))
    return Outcome(len(pages), items)


@rule(id="cr-rel-next-equals-prev", category=CAT,
      name="rel=next and rel=prev point at the same page",
      checks="A page whose rel=next and rel=prev name the same address.",
      why="The series has no order a crawler can follow.",
      fix="Print the real next and previous page numbers in the template.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Google ignores these tags.")
def r_pager_sequence(ctx):
    pages = _pager_links(ctx)
    items = []
    for p in pages:
        base = p.get("final_url") or p["url"]
        n = {url_key(t) for t in (_resolve(base, h) for h in p.get("rel_next") or []) if t}
        v = {url_key(t) for t in (_resolve(base, h) for h in p.get("rel_prev") or []) if t}
        if n & v:
            items.append(Item(p["url"], "rel=next and rel=prev both -> " + sorted(n & v)[0]))
    return Outcome(len(pages), items)


@rule(id="cr-paged-page-noindex", category=CAT,
      name="Page 2, 3 ... of a list is hidden from Google",
      checks="Numbered list pages (by address shape or a rel=prev tag) that carry noindex.",
      why="Google eventually stops following links on noindexed pages, so posts or products reachable only "
          "from page 2 onwards can drop out of Google.",
      fix="Let numbered list pages be indexed (each naming itself as canonical).",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 17 (noindex inventory) lists these pages among the noindexed ones",
      false_positives="Some sites noindex page 2+ on purpose and link every item elsewhere; a warning only.")
def r_paged_noindex(ctx):
    paged = [p for p in ctx.html if ctx.is_paginated(p) or p.get("rel_next")]
    return Outcome(len(paged), [Item(p["url"], "noindex on a numbered list page", "warn")
                                for p in paged if ctx.noindex(p)])


@rule(id="cr-paged-url-no-rel-tags", category=CAT,
      name="Numbered list page without rel=next / rel=prev tags",
      checks="Addresses shaped like page 2+ of a list (?page=N, /page/N ...) with neither tag.",
      why="Only Bing and a few crawlers use the tags; Google does not. Informational.",
      fix="Optional: add <link rel=prev> and <link rel=next> to list pages.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only. ?start= and ?p= also match non-list parameters on some sites.")
def r_paged_no_rel(ctx):
    need_fields(ctx, "rel_next", "rel_prev")
    paged = [p for p in ctx.html if (page_number(p["url"]) or 0) >= 2]
    return Outcome(len(paged), [Item(p["url"], "no rel=next / rel=prev", "warn")
                                for p in paged if not p.get("rel_next") and not p.get("rel_prev")])


@rule(id="cr-paged-url-no-anchor-links", category=CAT,
      name="Numbered list page that no link points to",
      checks="Page 2+ of a list that no ordinary <a href> link on the crawled pages points to (found "
             "through the sitemap or a tag only).",
      why="A crawler that lands on page 1 cannot reach page 2 without a real link; everything listed from "
          "page 2 onwards is cut off. Often the page buttons are JavaScript, not links.",
      fix="Make each page number an ordinary link (<a href>).",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="hack-scan.py orphan list (and its JavaScript-pagination cause) ships pages no link points to",
      false_positives="Not measured on a capped crawl.")
def r_paged_isolated(ctx):
    need_full_crawl(ctx)
    paged = [p for p in ctx.html if ctx.is_paginated(p)]
    return Outcome(len(paged), [Item(p["url"], "no <a href> points here") for p in paged
                                if not ctx.inlinks.get(url_key(p["url"]))])


@rule(id="cr-sitemap-url-not-200", category=CAT,
      name="Sitemap lists addresses that redirect or fail",
      checks="Sitemap addresses the crawl fetched: 4xx/5xx fail; a redirect or no answer warns. 401, 403 "
             "and 429 are skipped (a block, not the page).",
      why="Google is asked to index addresses that do not load as pages.",
      fix="List only final addresses that load with a 200.",
      needs="crawl", audience="client", scope="sitemap", max_severity="high",
      overlaps="check 13 (sitemap integrity) ships redirecting and dead sitemap addresses",
      false_positives="Sitemap addresses the crawl never reached carry no reading.")
def r_sitemap_non200(ctx):
    need_sitemap(ctx)
    checked, items = 0, []
    for u in ctx.sitemap.urls:
        p = ctx.row(u)
        if not p:
            continue
        st = p.get("status")
        if st in (401, 403, 429):
            continue
        checked += 1
        if st is None:
            items.append(Item(u, "no answer", "warn"))
        elif st >= 400:
            items.append(Item(u, f"HTTP {st}"))
        elif p.get("redirected"):
            items.append(Item(u, f"redirects to {p.get('final_url')}", "warn"))
    if not checked:
        raise NotMeasured("none of the sitemap addresses was crawled")
    return Outcome(checked, items, population=len(ctx.sitemap.urls))


@rule(id="cr-sitemap-url-canonicalised-away", category=CAT,
      name="Sitemap lists pages that name a different page as the main version",
      checks="Sitemap addresses we crawled whose canonical tag names another address (differences only "
             "in www or a trailing slash are reported separately).",
      why="The sitemap says 'index this', the page says 'index that instead'. Google follows the "
          "canonical, so the sitemap entry is wasted and the signals conflict.",
      fix="List only the canonical address of each page in the sitemap.",
      needs="crawl", audience="client", scope="sitemap", max_severity="high",
      false_positives="Only crawled sitemap addresses are judged.")
def r_sitemap_noncanonical(ctx):
    need_sitemap(ctx)
    checked, items = 0, []
    for u in ctx.sitemap.urls:
        p = ctx.row(u)
        if not p or p.get("status") != 200 or p.get("redirected") or p.get("non_html"):
            continue
        checked += 1
        c = ctx.canonical_of(p)
        if c and strip_slash_key(c) != strip_slash_key(u):
            other = bare_host(c) != ctx.site and not bare_host(c).endswith("." + ctx.site)
            items.append(Item(u, f"canonical -> {c}" + (" (another website)" if other else ""),
                              serious="canonical-other-site" if other else "", covered_by="1" if other else None))
    if not checked:
        raise NotMeasured("none of the sitemap addresses was crawled with a 200 answer")
    return Outcome(checked, items, population=len(ctx.sitemap.urls))


@rule(id="cr-sitemap-url-robots-blocked", category=CAT,
      name="Sitemap lists pages that robots.txt blocks",
      checks="Sitemap addresses on this host that Googlebot's robots.txt group disallows.",
      why="The sitemap invites Google in and robots.txt shuts the door. Google may list the address with "
          "no description, or not at all.",
      fix="Remove these addresses from the sitemap, or remove the Disallow line if they should be found.",
      needs="crawl", audience="client", scope="sitemap", max_severity="high",
      false_positives="robots.txt is applied to the seed's host and its www twin only.")
def r_sitemap_disallowed(ctx):
    need_sitemap(ctx)
    need_robots(ctx)
    mine = [u for u in ctx.sitemap.urls if ctx.robots_host(u)]
    items = []
    for u in mine:
        pat = ctx.disallowed(u)
        if pat:
            items.append(Item(u, f"Disallow: {pat}"))
    return Outcome(len(mine), items, population=len(ctx.sitemap.urls))


@rule(id="cr-url-in-several-sitemaps", category=CAT,
      name="Address listed in more than one sitemap file",
      checks="Page addresses declared by two or more sitemap files.",
      why="Crawlers de-duplicate; it only shows unclear sitemap ownership (two plugins, two generators).",
      fix="Let one generator own each address.",
      needs="crawl", audience="operator", scope="sitemap", max_severity="low",
      false_positives="Operator only.")
def r_sitemap_cross_dupes(ctx):
    need_sitemap(ctx)
    items = []
    for u in ctx.sitemap.urls:
        files = sorted(set(ctx.sitemap.files_of.get(url_key(u), [])))
        if len(files) > 1:
            items.append(Item(u, f"in {len(files)} files: " + ", ".join(files[:3]), "warn"))
    return Outcome(len(ctx.sitemap.urls), items, population=len(ctx.sitemap.urls))


@rule(id="cr-canonical-target-noindex", category=CAT,
      name="Canonical tag points at a page that is hidden from Google",
      checks="Pages whose canonical names another crawled page on this site that carries noindex.",
      why="The page hands its place in Google to a page that refuses to be indexed, so neither may show.",
      fix="Point the canonical at an indexable page, or remove the noindex from the target.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Targets the crawl did not fetch are skipped; none fetched = not measured.")
def r_canonical_to_noindex(ctx):
    pairs = _non_self_canonicals(ctx)
    checked, items = 0, []
    for p, c in pairs:
        t = ctx.page(c)
        if not t or t.get("status") != 200:
            continue
        checked += 1
        if ctx.noindex(t):
            items.append(Item(p["url"], f"canonical {c} is noindex"))
    if pairs and not checked:
        raise NotMeasured("no canonical target was crawled")
    return Outcome(checked, items)


@rule(id="cr-canonical-target-robots-blocked", category=CAT,
      name="Canonical tag points at a page robots.txt blocks",
      checks="Pages whose canonical names an address on this host that Googlebot's robots.txt group disallows.",
      why="Google cannot fetch the page it is told is the main version, so the hint cannot be confirmed.",
      fix="Point the canonical at a page Google may fetch, or remove the Disallow line.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="robots.txt is applied to the seed's host and its www twin only.")
def r_canonical_to_disallowed(ctx):
    need_robots(ctx)
    pairs = [(p, c) for p, c in _non_self_canonicals(ctx) if ctx.robots_host(c)]
    items = []
    for p, c in pairs:
        pat = ctx.disallowed(c)
        if pat:
            items.append(Item(p["url"], f"canonical {c} blocked by Disallow: {pat}"))
    return Outcome(len(pairs), items)


def _canon_next(ctx, u):
    """-> the canonical of the page at u when it names another address, '' when self, None when unknown."""
    t = ctx.page(u)
    if not t or t.get("status") != 200:
        return None
    c = ctx.canonical_of(t)
    if not c or url_key(c) in (url_key(u), url_key(t["url"]), url_key(t.get("final_url") or t["url"])):
        return ""
    return c


@rule(id="cr-canonical-chain", category=CAT,
      name="Canonical points at a page that names yet another page",
      checks="Page A names B as canonical, and B names C (A -> B -> C).",
      why="Each hop weakens the hint and the final page may not be the one intended.",
      fix="Point every canonical straight at the final page.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Loops are reported by the canonical loop rule instead. Uncrawled targets are skipped.")
def r_canonical_chain(ctx):
    pairs = _non_self_canonicals(ctx)
    checked, items = 0, []
    for p, c in pairs:
        n = _canon_next(ctx, c)
        if n is None:
            continue
        checked += 1
        if n and url_key(n) not in (url_key(p["url"]), url_key(c)):
            items.append(Item(p["url"], f"{c} -> {n}", "warn"))
    if pairs and not checked:
        raise NotMeasured("no canonical target was crawled")
    return Outcome(checked, items)


@rule(id="cr-canonical-loop", category=CAT,
      name="Canonical tags that point in a circle",
      checks="Following canonical tags from a page leads back to a page already visited (A -> B -> A).",
      why="Google is given no final page to index, so it picks one itself or drops them.",
      fix="Make every page in the circle name one and the same final page.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Followed at most 10 hops, through crawled pages only.")
def r_canonical_loop(ctx):
    pairs = _non_self_canonicals(ctx)
    checked, items = 0, []
    for p, c in pairs:
        seen, cur, loop, known = [url_key(p["url"])], c, False, True
        for _ in range(10):
            if url_key(cur) in seen:
                loop = True
                break
            seen.append(url_key(cur))
            n = _canon_next(ctx, cur)
            if n is None:
                known = False
                break
            if not n:
                break
            cur = n
        if not known and len(seen) <= 2:
            continue
        checked += 1
        if loop:
            items.append(Item(p["url"], "canonical circle via " + c))
    if pairs and not checked:
        raise NotMeasured("no canonical target was crawled")
    return Outcome(checked, items)


@rule(id="cr-hreflang-target-noindex", category=CAT,
      name="Language links point at pages hidden from Google",
      checks="hreflang links whose target page (crawled) carries noindex.",
      why="Google is told to show the other-language page to those searchers, but the page refuses to be "
          "indexed, so the language set can break down.",
      fix="Remove the noindex from the language versions, or drop the hreflang links to them.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Targets the crawl did not fetch are skipped; none fetched = not measured.")
def r_hreflang_noindex(ctx):
    pairs = _hreflang_pairs(ctx)
    checked, items = 0, []
    for p, lang, t in pairs:
        r = ctx.page(t)
        if not r or r.get("status") != 200:
            continue
        checked += 1
        if ctx.noindex(r):
            items.append(Item(p["url"], f"hreflang {lang} -> {t} is noindex"))
    if pairs and not checked:
        raise NotMeasured("no hreflang target was crawled")
    return Outcome(checked, items)


@rule(id="cr-hreflang-target-robots-blocked", category=CAT,
      name="Language links point at pages robots.txt blocks",
      checks="hreflang links whose target address on this host is disallowed for Googlebot.",
      why="Google cannot fetch the other-language page, so it cannot confirm the pair.",
      fix="Remove the Disallow line for the language versions, or drop the hreflang links to them.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="robots.txt is applied to the seed's host and its www twin only.")
def r_hreflang_disallowed(ctx):
    need_robots(ctx)
    pairs = [(p, l, t) for p, l, t in _hreflang_pairs(ctx) if ctx.robots_host(t)]
    items = []
    for p, lang, t in pairs:
        pat = ctx.disallowed(t)
        if pat:
            items.append(Item(p["url"], f"hreflang {lang} -> {t} blocked by Disallow: {pat}"))
    return Outcome(len(pairs), items)


@rule(id="cr-robots-blocked-page-has-hreflang-in", category=CAT,
      name="A page robots.txt blocks is named by other pages' language links",
      checks="The mirror view of the rule above: blocked addresses that crawled pages point hreflang at.",
      why="The blocked page's return links can never be read, so the language pair is never confirmed.",
      fix="Remove the Disallow line for this address, or remove the hreflang links that point at it.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="cr-hreflang-target-robots-blocked ships the same fact listed by source page",
      false_positives="Same as the rule above.")
def r_hreflang_disallowed_target(ctx):
    need_robots(ctx)
    tgt = defaultdict(list)
    for p, lang, t in _hreflang_pairs(ctx):
        if ctx.robots_host(t) and url_key(t) != url_key(p["url"]):
            tgt[t].append(p["url"])
    items = []
    for t, srcs in tgt.items():
        pat = ctx.disallowed(t)
        if pat:
            items.append(Item(t, f"Disallow: {pat}; named by {len(srcs)} page(s), e.g. {srcs[0]}"))
    return Outcome(len(tgt), items, population=max(1, len(tgt)))


@rule(id="cr-hreflang-incoming-codes-disagree", category=CAT,
      name="Pages disagree about which language a page is",
      checks="An address that other crawled pages annotate with different hreflang codes (x-default is "
             "a fallback and never conflicts).",
      why="Google cannot tell which searchers the page is for, and may ignore the whole set.",
      fix="Make every page in the set name each address with one and the same language code.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Only different LANGUAGES conflict: one page named for several regions of one language "
                      "(en-gb and en-ie) is allowed by Google. Codes compare case-insensitively.")
def r_hreflang_incoming_conflict(ctx):
    codes = defaultdict(lambda: defaultdict(set))
    for p, lang, t in _hreflang_pairs(ctx):
        if lang and lang != "x-default" and url_key(t) != url_key(p["url"]):
            codes[url_key(t)][lang].add(p["url"])
    names = {url_key(t): t for _, _, t in _hreflang_pairs(ctx)}
    items = [Item(names[k], "named as " + ", ".join(sorted(v))) for k, v in codes.items()
             if len({c.split("-")[0].split("_")[0] for c in v}) > 1]
    return Outcome(len(codes), items, population=max(1, len(codes)))


@rule(id="cr-hreflang-no-return-link", category=CAT,
      name="Language links that are not returned",
      checks="Page A names B as its other-language version, B was crawled, and B does not name A back.",
      why="Google only uses hreflang pairs that confirm each other; a one-way link is ignored.",
      fix="Add the return hreflang links on each language version (every version lists every version).",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Usually one template gap. Targets the crawl did not fetch are skipped.")
def r_hreflang_reciprocity(ctx):
    pairs = _hreflang_pairs(ctx)
    checked, items = 0, []
    for p, lang, t in pairs:
        if url_key(t) == url_key(p["url"]):
            continue
        r = ctx.page(t)
        if not r or r.get("status") != 200 or "hreflang" not in r:
            continue
        checked += 1
        back = {strip_slash_key(x) for x in (_resolve(r.get("final_url") or r["url"], h.get("href"))
                                             for h in r.get("hreflang") or []) if x}
        if strip_slash_key(p["url"]) not in back and strip_slash_key(p.get("final_url") or p["url"]) not in back:
            items.append(Item(p["url"], f"{t} ({lang}) does not link back", "warn"))
    if pairs and not checked:
        raise NotMeasured("no hreflang target was crawled")
    return Outcome(checked, items)


@rule(id="cr-reachable-only-through-noindex", category=CAT,
      name="Pages linked only from pages hidden from Google",
      checks="Pages whose every incoming link comes from a noindexed page, or from pages that are "
             "themselves in this list (one pass). Pages with no incoming link at all are the sitemap-only "
             "list's job.",
      why="Google drops noindexed pages and in time stops following their links, so these pages lose "
          "their only path in.",
      fix="Link to these pages from ordinary, indexable pages (a menu, a hub page, related posts).",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Not measured on a capped crawl. The home page always passes. Pages whose canonical "
                      "names another address are not judged.")
def r_isolated(ctx):
    need_full_crawl(ctx)
    home = url_key(ctx.home["url"]) if ctx.home else None
    noidx = {url_key(p["url"]) for p in ctx.pages if ctx.noindex(p)}
    # only pages that ask to be indexed under their own address: a ?from=board copy whose canonical names
    # the real page is not lost when its links die
    cands = [p for p in ctx.html if url_key(p["url"]) != home and not ctx.noindex(p) and ctx.is_self_canonical(p)]
    iso = set()
    for p in cands:
        srcs = {url_key(s) for s in ctx.inlinks.get(url_key(p["url"]), [])} - {url_key(p["url"])}
        if srcs and srcs <= noidx:
            iso.add(url_key(p["url"]))
    second = set()
    for p in cands:
        k = url_key(p["url"])
        srcs = {url_key(s) for s in ctx.inlinks.get(k, [])} - {k}
        if k not in iso and srcs and srcs <= (noidx | iso):
            second.add(k)
    items = [Item(p["url"], "linked only from noindexed pages" if url_key(p["url"]) in iso
                  else "linked only from pages in this list") for p in cands
             if url_key(p["url"]) in iso | second]
    return Outcome(len(cands), items)


@rule(id="cr-canonical-form-mixed", category=CAT,
      name="Canonical tags disagree on the address form",
      checks="Across all canonical tags: http vs https, www vs no www, and a trailing slash vs none. The "
             "minority form is listed.",
      why="Mixed forms mean some pages name an address that redirects, and Google sees two spellings of "
          "the site.",
      fix="Print canonicals from one setting so every page uses the site's one address form.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Addresses ending in a file name (.html, .php) are left out of the slash test. Needs "
                      "two canonicals or more.")
def r_canonical_form(ctx):
    cans = []
    for p in ctx.html:
        c = ctx.canonical_of(p)
        if c and (bare_host(c) == ctx.site or bare_host(c).endswith("." + ctx.site)):
            cans.append((p["url"], c))
    if len(cans) < 2:
        return Outcome(len(cans), [], note="fewer than two canonicals on this site")
    def forms(c):
        s = urlsplit(c)
        last = (s.path or "/").rsplit("/", 1)[-1]
        slash = None if (s.path in ("", "/") or "." in last) else s.path.endswith("/")
        # www is compared only on the main host: a subdomain (careers.example.com) never has www
        www = (s.hostname or "").startswith("www.") if bare_host(c) == ctx.site else None
        return {"scheme": s.scheme, "www": www, "slash": slash}
    words = {"scheme": {"https": "https://", "http": "http://"},
             "www": {True: "www.", False: "no www."},
             "slash": {True: "a trailing slash", False: "no trailing slash"}}
    fs = [(u, c, forms(c)) for u, c in cans]
    items = []
    for key in ("scheme", "www", "slash"):
        vals = Counter(f[key] for _, _, f in fs if f[key] is not None)
        if len(vals) < 2:
            continue
        major = vals.most_common(1)[0][0]
        for u, c, f in fs:
            if f[key] is not None and f[key] != major:
                w = words[key]
                items.append(Item(u, f"{c} uses {w.get(f[key], f[key])}; most canonicals use {w.get(major, major)}",
                                  "warn"))
    return Outcome(len(cans), items)


@rule(id="cr-sitemap-lastmod-vs-schema-date", category=CAT,
      name="Sitemap date and the page's own modified date disagree",
      checks="Sitemap lastmod against the page's structured-data dateModified, for pages that have both: "
             "more than one day apart warns.",
      why="Two dates for one change make both less trusted.",
      fix="Feed the sitemap and the page markup from the same last-changed date.",
      needs="crawl", audience="operator", scope="sitemap", max_severity="low",
      false_positives="Operator only. Time zones can move a date by one day; one day is allowed.")
def r_sitemap_date_drift(ctx):
    need_sitemap(ctx)
    need_fields(ctx, "jsonld_date_modified")
    checked, items = 0, []
    for u in ctx.sitemap.urls:
        lm = _parse_date((ctx.sitemap.lastmod.get(url_key(u)) or "")[:10])
        p = ctx.row(u)
        if not lm or not p or not p.get("jsonld_date_modified"):
            continue
        dm = _parse_date(str(p["jsonld_date_modified"][0])[:10])
        if not dm:
            continue
        checked += 1
        if abs((lm - dm).days) > 1:
            items.append(Item(u, f"lastmod {lm.date()} vs dateModified {dm.date()}", "warn"))
    if not checked:
        raise NotMeasured("no crawled sitemap page has both a lastmod and a dateModified")
    return Outcome(checked, items, population=len(ctx.sitemap.urls))


@rule(id="cr-linked-pdf-over-10mb", category=CAT,
      name="Linked PDF files over 10 MB",
      checks="PDF files on this site that the crawl reached through links or the sitemap, by their "
             "Content-Length header. A missing length is skipped.",
      why="Large PDFs load slowly on phones and Google may read only part of a very large file.",
      fix="Compress the PDF (reduce image resolution) or split it.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="PDFs on other hosts are not fetched. A server that sends no Content-Length is skipped.")
def r_pdf_size(ctx):
    pdfs = [p for p in ctx.pages if p.get("status") == 200 and ("pdf" in str(p.get("content_type") or "").lower()
                                                               or urlsplit(p["url"]).path.lower().endswith(".pdf"))]
    if pdfs and not any("content_length" in p for p in pdfs):
        raise NotMeasured("this crawl did not record Content-Length (made before extract schema 2)")
    items, checked = [], 0
    for p in pdfs:
        try:
            n = int(p.get("content_length") or "")
        except ValueError:
            continue
        checked += 1
        if n > 10 * 1024 * 1024:
            items.append(Item(p["url"], f"{n / 1048576:.1f} MB", "warn"))
    if pdfs and not checked:                 # PDFs found, none measurable = unknown, not pass
        raise NotMeasured(f"{len(pdfs)} PDF file(s) crawled, none answered with a Content-Length")
    return Outcome(checked, items, population=max(1, len(pdfs)))


# ---- client finding titles: (one, many); {n} = the number of listed items ---------------------------
# A title states a count only of what the finding lists in full (VERIFY-AGENT-BRIEF.md COUNTS rule).
CLIENT_TITLES = {
    "cr-sitemap-offsite-urls": ("Your sitemap lists 1 address on another website",
                                "Your sitemap lists {n} addresses on another website"),
    "cr-noindex-in-sitemap": ("Your sitemap lists 1 page that tells Google not to index it",
                              "Your sitemap lists {n} pages that tell Google not to index them"),
    "cr-robots-blocked-page": ("robots.txt blocks Google from your home page",
                               "robots.txt blocks Google from {n} of your pages, the home page included"),
    "cr-robots-blocks-css-js": ("robots.txt blocks 1 style or script file Google needs to see your pages",
                                "robots.txt blocks {n} style or script files Google needs to see your pages"),
    "cr-robots-blocks-images": ("robots.txt keeps 1 of your images out of Google",
                                "robots.txt keeps {n} of your images out of Google"),
    "cr-sitemap-file-too-many-urls": ("1 sitemap file lists more addresses than Google reads",
                                      "{n} sitemap files list more addresses than Google reads"),
    "cr-sitemap-file-too-big": ("1 sitemap file is bigger than Google reads",
                                "{n} sitemap files are bigger than Google reads"),
    "cr-sitemap-url-canonicalised-away": ("Your sitemap lists 1 page that names a different page as the main version",
                                          "Your sitemap lists {n} pages that name a different page as the main version"),
    "cr-sitemap-url-robots-blocked": ("Your sitemap lists 1 page that robots.txt blocks",
                                      "Your sitemap lists {n} pages that robots.txt blocks"),
    "cr-canonical-target-noindex": ("1 page names a main version that is hidden from Google",
                                    "{n} pages name a main version that is hidden from Google"),
    "cr-canonical-target-robots-blocked": ("1 page names a main version that robots.txt blocks",
                                           "{n} pages name a main version that robots.txt blocks"),
    "cr-canonical-loop": ("1 page has canonical tags that point in a circle",
                          "{n} pages have canonical tags that point in a circle"),
    "cr-hreflang-target-noindex": ("1 page links to a language version that is hidden from Google",
                                   "{n} pages link to language versions that are hidden from Google"),
    "cr-hreflang-target-robots-blocked": ("1 page links to a language version that robots.txt blocks",
                                          "{n} pages link to language versions that robots.txt blocks"),
    "cr-hreflang-incoming-codes-disagree": ("Your pages disagree about the language of 1 page",
                                            "Your pages disagree about the language of {n} pages"),
    "cr-reachable-only-through-noindex": ("1 page is linked only from pages hidden from Google",
                                          "{n} pages are linked only from pages hidden from Google"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
