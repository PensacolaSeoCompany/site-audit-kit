"""Core rules: title, description, canonical, viewport, favicon, H1 and robots directives. Ids: co-*.
Not judged (the kit's policy, report-rules.json): the length of a title or a description. Several H1 elements on one
page are never a finding: co-h1-count is an operator note.
"""
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host, strip_slash_key, page_number
from rules.crawl import need_fields, _crawl_date
from rules import directives as D

CAT = "Core"

# subjects of this category a rule of another category measures (rules/catalog.py POINTERS)
POINTERS = [
    {"category": CAT, "subject": "Canonical tags that point in a circle", "points_at": "cr-canonical-loop",
     "why": "It follows real loops through the crawl (A names B, B names A). A canonical that names another address is "
            "ordinary and no fault by itself."},
]


# ---- shared ------------------------------------------------------------------------------------
def _uniq(rows):
    """One row per address, first row kept, compared in url_key's normal form (as Ctx.by_url): a crawl can hold both
    https://example.com and https://example.com/."""
    seen, out = set(), []
    for p in rows:
        k = url_key(p["url"])
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def html_(ctx):
    """ctx.html with each address once (cached on the Ctx)."""
    if not hasattr(ctx, "_memo_html"):
        ctx._memo_html = _uniq(ctx.html)
    return ctx._memo_html


def pages_(ctx):
    """ctx.pages with each address once (cached on the Ctx)."""
    if not hasattr(ctx, "_memo_pages"):
        ctx._memo_pages = _uniq(ctx.pages)
    return ctx._memo_pages


def need3(ctx, *names):
    """Fields added by extract schema 3. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or pages_(ctx)
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 3)")


def indexable(ctx, p):
    return not ctx.noindex(p)


def is_listing(u):
    """build-crawl-report.js isListing: category, tag, author and paged list pages."""
    path = urlsplit(u or "").path or "/"
    return bool(re.search(r"/(category|tag|author)/", path, re.I) or re.search(r"/page/\d+/?$", path, re.I))


def title_of(p):
    """The page's title; from schema 3 a <title> inside an inline SVG icon does not count."""
    if "title_outside_svg" in p:
        return (p.get("title_outside_svg") or "").strip()
    return (p.get("title") or "").strip()


def resolve(p, href):
    try:
        return urljoin(p.get("final_url") or p["url"], (href or "").strip()).split("#")[0]
    except ValueError:
        return ""


def self_canonical_loose(p):
    """build-crawl-report.js selfCanon: no canonical, or it names this address (slash and query ignored)."""
    c = (p.get("canonical") or "").rstrip("/")
    u = p["url"]
    return (not c) or c == u.rstrip("/") or c == u.split("?")[0].rstrip("/")


def is_home(ctx, u):
    return bool(ctx.home) and strip_slash_key(u) == strip_slash_key(ctx.home.get("final_url") or ctx.home["url"])


def on_site(ctx, u):
    h = bare_host(u)
    return h == ctx.site or h.endswith("." + ctx.site)


# =================================================================================================
@rule(id="co-title-missing", category=CAT,
      name="Pages without a title",
      checks="Indexable HTML pages with no <title> or an empty one. A <title> inside an inline SVG icon does "
             "not count as the page's title.",
      why="The title is the blue headline Google shows. Without one Google writes its own from the page text.",
      fix="Give each page a short title that says what the page is about.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="checks-to-findings.py missing-title finding (pages meant to be indexed, client-rendered sites excepted)",
      false_positives="A site that writes its titles with JavaScript shows none to our raw crawl; the existing "
                      "finding handles that case (the client-rendered exception). Noindexed pages are skipped.")
def r_title_missing(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p)]
    return Outcome(len(pages), [Item(p["url"], "no title" if "title_outside_svg" not in p or not p.get("title")
                                     else "only a title inside an inline SVG")
                                for p in pages if not title_of(p)], population=len(html_(ctx)))


@rule(id="co-meta-description-missing", category=CAT,
      name="Pages without a meta description",
      checks="Indexable pages that name themselves as the main version and have no meta description. "
             "Category, tag, author and numbered list pages are left out.",
      why="Without a description Google picks a sentence from the page for the grey text under the headline.",
      fix="Write a one or two sentence description for each page.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="build-crawl-report.js finding for pages missing a meta description (same page set)",
      false_positives="A page whose canonical names another page is a copy whose description belongs to the "
                      "other page: skipped. List pages are skipped.")
def r_meta_description_missing(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and self_canonical_loose(p) and not is_listing(p["url"])]
    return Outcome(len(pages), [Item(p["url"], "no meta description") for p in pages
                                if not (p.get("meta_description") or "").strip()], population=len(html_(ctx)))


@rule(id="co-canonical-missing", category=CAT,
      name="Pages without a canonical tag",
      checks="Indexable pages with no <link rel=canonical>. A warning on its own; a problem when the crawl "
             "also reached the same page under an address with a query string.",
      why="The canonical tells Google which address to keep when one page answers at several addresses "
          "(tracking codes, sort options). Without it Google guesses.",
      fix="Add a canonical tag to every page that names the page's own clean address.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="build-crawl-report.js finding 'reachable at more than one address' (query copies with no canonical)",
      false_positives="A canonical is optional when a page has one address only, so the plain case is a "
                      "warning. Login and account addresses are skipped.")
def r_canonical_missing(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not ctx.hidden_on_purpose(p["url"])]
    clean = {strip_slash_key(p["url"]) for p in html_(ctx) if "?" not in p["url"]}
    items = []
    for p in pages:
        hrefs, _ = D.canonical_hrefs(p)
        if hrefs or (p.get("canonical") or "").strip():
            continue                       # a canonical tag, even an empty one (co-canonical-not-absolute's)
        dup = "?" in p["url"] and strip_slash_key(p["url"].split("?")[0]) in clean
        items.append(Item(p["url"], "no canonical; the same page also answers without the query string" if dup
                          else "no canonical", "fail" if dup else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="co-canonical-not-absolute", category=CAT,
      name="Canonical tag that is empty or not a web address",
      checks="The first canonical tag of each page: an empty href, or a value that is not an http(s) address "
             "(javascript:, mailto:, ...), is a problem; a relative address (/page) is a warning.",
      why="Google cannot use an empty or non-web canonical, so the page's main-version hint is lost. A "
          "relative address works but breaks easily when the page is copied or served on another host.",
      fix="Write the full address, starting with https://, in every canonical tag.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Values with spaces, doubled slashes or HTML entities are build-crawl-report.js's 'broken "
                      "official-version address' finding and are not listed here. Crawls before extract schema 2 "
                      "cannot tell an empty href from no canonical, so only written values are judged.")
def r_canonical_not_absolute(ctx):
    checked, items = 0, []
    for p in html_(ctx):
        hrefs, src = D.canonical_hrefs(p)
        if not hrefs:
            continue
        checked += 1
        h = hrefs[0]
        v = (h or "").strip()
        if h is None or not v:
            items.append(Item(p["url"], "canonical tag with no address" if h is None else 'canonical href=""'))
            continue
        if re.search(r"\s", v) or re.match(r"^https?://[^/]+//", v) or re.search(r"&amp;|&#0?38;", v):
            continue                                  # build-crawl-report.js ships these
        sch = urlsplit(v).scheme.lower()
        if sch in ("http", "https"):
            continue
        if sch:
            items.append(Item(p["url"], f"canonical is not a web address: {v[:80]}"))
        else:
            items.append(Item(p["url"], f"relative canonical: {v[:80]}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-viewport-missing", category=CAT,
      name="Pages without a mobile viewport tag",
      checks="HTML pages with no <meta name=viewport> tag.",
      why="Without it phones show the desktop layout shrunk down. Google indexes the mobile version of a site, "
          "so a page that is hard to use on a phone is judged that way.",
      fix='Add <meta name="viewport" content="width=device-width, initial-scale=1"> to the page head.',
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A viewport tag added later by JavaScript is not seen by the raw crawl (the browser render can "
                      "confirm).")
def r_viewport_missing(ctx):
    need_fields(ctx, "viewport")
    return Outcome(len(html_(ctx)), [Item(p["url"], "no viewport tag") for p in html_(ctx)
                                   if not (p.get("viewport") or "").strip()], population=len(html_(ctx)))


@rule(id="co-favicon-missing", category=CAT,
      name="No site icon (favicon) declared on the home page",
      checks="The home page's <link rel=icon> (or 'shortcut icon') tags: none, or only empty ones, is a problem. "
             "When /favicon.ico answers but no tag names it, a warning.",
      why="Google shows the site icon beside your result in search. It reads the icon the home page declares.",
      fix='Add <link rel="icon" href="/favicon.ico"> (or a .png or .svg icon) to the head of every page.',
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="Any icon link type Google reads counts as declared. An icon added by JavaScript is not seen.")
def r_favicon_missing(ctx):
    need3(ctx, "icon_links")
    home = ctx.home if ctx.home and ctx.home.get("status") == 200 and "icon_links" in ctx.home else None
    if home is None:
        raise NotMeasured("the home page was not crawled with a 200 answer")
    icons = [x for x in home.get("icon_links") or [] if (x.get("href") or "").strip()]
    if icons:
        return Outcome(1, [], note=f"{icons[0].get('rel')}: {icons[0].get('href')}")
    ico = ctx.row(urljoin(home.get("final_url") or home["url"], "/favicon.ico"))
    if ico and ico.get("status") == 200:
        return Outcome(1, [Item(home["url"], "no icon tag; /favicon.ico answers but no page names it", "warn")])
    empty = bool(home.get("icon_links"))
    return Outcome(1, [Item(home["url"], "icon tag with an empty address" if empty else "no icon tag")])


@rule(id="co-h1-missing", category=CAT,
      name="Pages without a main headline (H1)",
      checks="Indexable pages with no H1 element. Category, tag, author and numbered list pages are left out.",
      why="The H1 is the page's visible headline; it tells visitors and Google what the page is about.",
      fix="Give each page one clear headline in an H1 element.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="build-crawl-report.js finding for pages missing a main headline (H1), with its page-builder guard",
      false_positives="Some page builders write the headline in markup the raw crawl does not read as an H1; the "
                      "builder's finding asks for a live check when most pages show none.")
def r_h1_missing(ctx):
    need_fields(ctx, "heading_counts")
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not is_listing(p["url"])]
    return Outcome(len(pages), [Item(p["url"], "no H1") for p in pages
                                if not int((p.get("heading_counts") or {}).get("h1") or 0)], population=len(html_(ctx)))


@rule(id="co-h1-count", category=CAT,
      name="H1 elements per page (operator note)",
      checks="Pages whose code holds 2 or more H1 elements, listed for the operator.",
      why="Some guides ask for a single H1. Google has no such rule, so this is never a finding.",
      fix="Nothing for the client. Look only when the H1 elements on a page say different things.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: several H1s are never a finding. "
                      "Hidden H1s in mobile and desktop menus are common and harmless.")
def r_h1_count(ctx):
    need_fields(ctx, "heading_counts")
    return Outcome(len(html_(ctx)), [Item(p["url"], f"{int(p['heading_counts']['h1'])} H1 elements", "warn")
                                   for p in html_(ctx) if int((p.get("heading_counts") or {}).get("h1") or 0) >= 2], population=len(html_(ctx)))


@rule(id="co-canonical-link-header", category=CAT,
      name="Canonical given twice, in the page and in the server header",
      checks="HTML pages whose server answer also carries a canonical in its Link header, and both name the same "
             "address. When they disagree, the next rule (page and server header name different canonicals) reports "
             "it.",
      why="Two places to keep in step: a later change to one of them leaves the page with two different answers.",
      fix="Keep the canonical in the page; use the Link header only for files such as PDFs.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Harmless while both agree, so a warning only.")
def r_canonical_link_header(ctx):
    need3(ctx, "link_header_canonical")
    checked, items = 0, []
    for p in html_(ctx):
        lh = p.get("link_header_canonical")
        if lh is None:
            continue
        checked += 1
        hrefs, _ = D.canonical_hrefs(p)
        html_c = {_ckey(resolve(p, h)) for h in hrefs if (h or "").strip()}
        hdr_c = {_ckey(resolve(p, h)) for h in lh if (h or "").strip()}
        if html_c and hdr_c and html_c == hdr_c:
            items.append(Item(p["url"], f"same canonical in the page and the Link header: {lh[0][:80]}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


def _ckey(u):
    k = url_key(u)
    return k[:-1] if k.endswith("/") and urlsplit(k).path not in ("", "/") else k


@rule(id="co-nosnippet", category=CAT,
      name="Pages that forbid Google to show a text snippet",
      checks="Indexable pages whose robots meta tag or X-Robots-Tag header (for all robots or for Googlebot) "
             "says nosnippet or max-snippet:0.",
      why="Google then shows the page with no description text under the headline, which gets fewer clicks.",
      fix="Remove nosnippet and max-snippet:0 unless the page's text must not appear in search.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="data-nosnippet on a part of the page is fine and not looked at. Login, cart and search "
                      "pages are skipped; noindexed pages are skipped (no result to show).")
def r_nosnippet(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not ctx.hidden_on_purpose(p["url"])]
    items = []
    for p in pages:
        why = D.snippet_blocked(p)
        if why:
            items.append(Item(p["url"], why))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="co-robots-nofollow", category=CAT,
      name="Indexable pages that tell Google not to follow their links",
      checks="Pages without noindex whose robots meta tag or X-Robots-Tag header says nofollow (a problem) or "
             "noimageindex (a warning). noindex and none are listed in the noindex inventory instead.",
      why="nofollow on the whole page stops Google from following any link on it, so the pages it links to "
          "lose that path. noimageindex keeps the page's images out of image search.",
      fix="Remove nofollow from the robots tag; mark single links rel=nofollow instead where needed.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Login, cart and search pages are skipped. noarchive is not judged (Google no longer "
                      "keeps a cache). A rule for another search engine only (bingbot: nofollow) is skipped "
                      "from extract schema 2 on.")
def r_robots_nofollow(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not ctx.hidden_on_purpose(p["url"])]
    items = []
    for p in pages:
        n = D.names(p)
        if "nofollow" in n:
            items.append(Item(p["url"], "nofollow"))
        elif "noimageindex" in n:
            items.append(Item(p["url"], "noimageindex", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="co-title-duplicate", category=CAT,
      name="Pages that share a title",
      checks="Indexable pages that name themselves as the main version and carry the same title as another "
             "such page (case and extra spaces ignored), per language. The first page of each group is not listed.",
      why="Google may treat pages with one title as copies and show the wrong one, or rewrite the titles.",
      fix="Give each page its own title.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="check 8 (placeholder and mass-duplicate titles), with its pagination and language exceptions",
      false_positives="Numbered list pages (page 2, 3 ...) are skipped; pages in different languages are "
                      "compared within their own language only.")
def r_title_duplicate(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and ctx.is_self_canonical(p) and not ctx.is_paginated(p)
             and title_of(p)]
    seen, items, done = {}, [], set()
    for p in pages:
        fk = strip_slash_key(p.get("final_url") or p["url"])
        if fk in done:
            continue                       # the same page fetched twice (x and x/, or its www twin: tc-host-twin-live)
        done.add(fk)
        k = (re.sub(r"\s+", " ", title_of(p)).strip().casefold(), (p.get("lang") or "").lower()[:2])
        if k in seen:
            items.append(Item(p["url"], f"same title as {seen[k]}: {title_of(p)[:70]}"))
        else:
            seen[k] = p["url"]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="co-canonical-header-conflict", category=CAT,
      name="Page and server header name different canonicals",
      checks="Pages whose canonical tag and the canonical in the server's Link header name different addresses "
             "(a trailing slash alone is not a difference).",
      why="Given two different answers, Google may ignore both and pick the main version itself.",
      fix="Name the same address in both places, or remove the Link header canonical from HTML pages.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Only the final answer's headers are read (not those of a redirect on the way).")
def r_canonical_header_conflict(ctx):
    need3(ctx, "link_header_canonical")
    checked, items = 0, []
    for p in html_(ctx):
        lh = [h for h in p.get("link_header_canonical") or [] if (h or "").strip()]
        hrefs, _ = D.canonical_hrefs(p)
        hc = [h for h in hrefs if (h or "").strip()]
        if not lh or not hc:
            continue
        checked += 1
        a, b = {_ckey(resolve(p, h)) for h in hc}, {_ckey(resolve(p, h)) for h in lh}
        if a.isdisjoint(b):
            items.append(Item(p["url"], f"page: {hc[0][:70]}; header: {lh[0][:70]}"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-canonical-to-home", category=CAT,
      name="Inner pages that name the home page as their main version",
      checks="Pages other than the home page whose canonical names the home page.",
      why="Google is told these pages are copies of the home page and may drop them from search.",
      fix="Make each page's canonical name the page itself.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="checks-to-findings.py finding 'inner pages tell Google they are copies of your homepage' (2 or more)",
      false_positives="Addresses with a query string and WordPress attachment pages are skipped: pointing those "
                      "at a parent page is correct.")
def r_canonical_to_home(ctx):
    pages = [p for p in html_(ctx) if not is_home(ctx, p["url"]) and "?" not in p["url"]
             and "attachment_id=" not in p["url"]]
    items = []
    for p in pages:
        c = ctx.canonical_of(p)
        if c and is_home(ctx, c) and indexable(ctx, p):
            items.append(Item(p["url"], f"canonical -> {c}"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="co-canonical-scheme-mismatch", category=CAT,
      name="Canonical on http:// for a page served on https:// (or the reverse)",
      checks="Indexable pages whose canonical names an address on this site with the other scheme (http vs https).",
      why="Google is pointed at the unencrypted copy, which usually redirects: the main-version hint goes through "
          "a redirect or is ignored.",
      fix="Write every canonical with https:// (the scheme the site is served on).",
      needs="crawl", audience="client", max_severity="high",
      overlaps="check 2 (self-canonical mismatch keeps the scheme) and check 2b (canonical that redirects)",
      false_positives="A site that is served on http:// on purpose and names http:// canonicals passes.")
def r_canonical_scheme(ctx):
    checked, items = 0, []
    for p in html_(ctx):
        c = ctx.canonical_of(p)
        if not c or not indexable(ctx, p) or not on_site(ctx, c):
            continue
        checked += 1
        ps = urlsplit(p.get("final_url") or p["url"]).scheme.lower()
        cs = urlsplit(c).scheme.lower()
        if ps in ("http", "https") and cs in ("http", "https") and ps != cs:
            items.append(Item(p["url"], f"page on {ps}, canonical on {cs}: {c[:80]}"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-noindex-with-canonical-elsewhere", category=CAT,
      name="Noindexed pages that also name another page as the main version",
      checks="Pages that carry noindex and whose canonical names a different address.",
      why="The two tags say different things: 'drop this page' and 'count this page as a copy of that one'. "
          "Google may carry the noindex over to the main page.",
      fix="Keep one signal: the canonical (remove noindex) if the page is a copy, or the noindex (canonical to "
          "itself) if it should stay out of search.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Login, cart and search pages are skipped. A warning: it is often harmless.")
def r_noindex_canonical(ctx):
    pages = [p for p in html_(ctx) if ctx.noindex(p) and not ctx.hidden_on_purpose(p["url"])]
    items = [Item(p["url"], f"noindex + canonical -> {ctx.canonical_of(p)[:80]}", "warn")
             for p in pages if ctx.canonical_of(p) and not ctx.is_self_canonical(p)]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="co-canonical-in-body", category=CAT,
      name="Canonical tag placed in the page body",
      checks="Canonical tags found outside the <head>. When the page has none in the head, a problem; when the "
             "head holds one too, a warning.",
      why="Google reads canonical tags only in the head, so a canonical in the body is ignored.",
      fix="Move the canonical tag into the <head>. Check that nothing (an <img>, a <div>, a tracking snippet) "
          "sits in the head before it: that ends the head early.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="We parse with lxml, not a browser's HTML5 parser: a head that a browser closes early "
                      "(an <img> or <div> inside it) may still read as head here, so we can miss cases, but a "
                      "canonical we place in the body is in the body.")
def r_canonical_in_body(ctx):
    need3(ctx, "canonical_tags")
    checked, items = 0, []
    for p in html_(ctx):
        tags = p.get("canonical_tags") or []
        if not tags:
            continue
        checked += 1
        body = [t for t in tags if not t.get("in_head")]
        if body:
            head = [t for t in tags if t.get("in_head")]
            items.append(Item(p["url"], f"canonical in the body: {(body[0].get('href') or '')[:80]}",
                              "warn" if head else "fail"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-canonical-extra-attributes", category=CAT,
      name="Canonical tag with attributes that change its meaning",
      checks="Canonical tags that also carry hreflang, lang, media or type.",
      why="These attributes make the tag read as an alternate version (a language, a screen size) rather than "
          "the main version, and search engines may ignore it.",
      fix="Keep only rel and href on the canonical tag; use separate alternate tags for languages.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Other extra attributes (class, id, data-*) are harmless (SEO plugins add them) and are "
                      "not looked at. A warning.")
def r_canonical_attributes(ctx):
    need3(ctx, "canonical_tags")
    checked, items = 0, []
    for p in html_(ctx):
        tags = p.get("canonical_tags") or []
        if not tags:
            continue
        checked += 1
        bad = sorted({a for t in tags for a in (t.get("extra") or []) if a in ("hreflang", "lang", "media", "type")})
        if bad:
            items.append(Item(p["url"], "canonical tag carries " + ", ".join(bad), "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-canonical-several", category=CAT,
      name="Pages with more than one canonical tag",
      checks="Pages with two or more canonical tags: different addresses are a problem, the same address "
             "repeated is a warning.",
      why="With different canonicals on one page Google ignores all of them and picks the main version itself.",
      fix="Leave one canonical tag per page. Two usually come from a theme and an SEO plugin both adding one.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="A trailing slash alone is not a different address. Crawls before extract schema 2 record "
                      "only the first canonical and are not measured.")
def r_canonical_several(ctx):
    if not any(isinstance(p.get("canonical_tags"), list) or isinstance(p.get("canonical_all"), list) for p in html_(ctx)):
        raise NotMeasured("this crawl recorded only the first canonical tag (made before extract schema 2)")
    checked, items = 0, []
    for p in html_(ctx):
        hrefs, _ = D.canonical_hrefs(p)
        hs = [h for h in hrefs if (h or "").strip()]
        if not hs:
            continue
        checked += 1
        if len(hs) < 2:
            continue
        keys = {_ckey(resolve(p, h)) for h in hs}
        if len(keys) > 1:
            items.append(Item(p["url"], f"{len(hs)} canonicals: " + " | ".join(h[:60] for h in hs[:3])))
        else:
            items.append(Item(p["url"], f"{len(hs)} canonicals, all {hs[0][:70]}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-robots-meta-header-disagree", category=CAT,
      name="Robots meta tag and X-Robots-Tag header disagree",
      checks="Pages whose robots meta tag says index or follow while the X-Robots-Tag header says noindex or "
             "nofollow, or the reverse (a problem); the same restriction written in both places is a warning.",
      why="Google obeys the stricter one, so a page can be hidden while its own code says 'index'. Whoever "
          "edits the page cannot see the header.",
      fix="Set robots rules in one place, and make sure the server header does not override the page.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Pages whose header was not recorded are skipped. A noindex conflict is also listed by "
                      "check 17 (noindex inventory) and is left to it when check 17 measured.")
def r_robots_disagree(ctx):
    need_fields(ctx, "robots_meta_raw")
    checked, items = 0, []
    for p in html_(ctx):
        if p.get("xrobots_headers") is None or ctx.hidden_on_purpose(p["url"]):
            continue
        checked += 1
        m, h = D.names(p, "meta"), D.names(p, "header")
        m_noi, h_noi = bool(m & {"noindex", "none"}), bool(h & {"noindex", "none"})
        m_nof, h_nof = bool(m & {"nofollow", "none"}), bool(h & {"nofollow", "none"})
        if (("index" in m or "all" in m) and h_noi and not m_noi) or (("index" in h or "all" in h) and m_noi and not h_noi):
            items.append(Item(p["url"], f"meta: {', '.join(sorted(m)) or '-'}; header: {', '.join(sorted(h)) or '-'}",
                              covered_by="17"))
        elif (("follow" in m or "all" in m) and h_nof and not m_nof) or (("follow" in h or "all" in h) and m_nof and not h_nof):
            items.append(Item(p["url"], f"meta: {', '.join(sorted(m)) or '-'}; header: {', '.join(sorted(h)) or '-'}"))
        elif (m_noi and h_noi) or (m_nof and h_nof):
            items.append(Item(p["url"], "the same restriction in the meta tag and the header", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-canonical-other-site", category=CAT,
      name="Pages that name a page on another website as their main version",
      checks="Indexable pages whose canonical names an address on another domain (subdomains of this site count "
             "as this site).",
      why="Google is told to index the other site's page instead, and may drop these pages.",
      fix="Make each page's canonical name its own address, unless the page really is a copy of the other site's.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="check 1 (canonical target domain) and build-crawl-report.js 'the real page lives on another "
               "website' finding (critical)",
      false_positives="Syndicated copies and sister sites may point elsewhere on purpose; the existing finding "
                      "asks the owner to confirm. Always serious when it fails (ALWAYS_SERIOUS canonical-other-site).")
def r_canonical_other_site(ctx):
    checked, items = 0, []
    for p in html_(ctx):
        c = ctx.canonical_of(p)
        if not c or not indexable(ctx, p) or not urlsplit(c).hostname:
            continue
        checked += 1
        if not on_site(ctx, c):
            items.append(Item(p["url"], f"canonical -> {c[:90]}", serious="canonical-other-site"))
    return Outcome(checked, items, population=len(html_(ctx)))


def _when(v):
    """unavailable_after date (RFC 822, RFC 850, ISO 8601) -> aware datetime or None."""
    v = (v or "").strip()
    if not v:
        return None
    try:
        d = parsedate_to_datetime(v)
        if d is not None:
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    m = re.match(r"^(?:[A-Za-z]+,\s*)?(\d{1,2})-([A-Za-z]{3})-(\d{2,4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", v)
    if m:                                             # RFC 850: Wednesday, 25-Jun-26 15:00:00 GMT
        try:
            y = int(m.group(3)); y = y + 2000 if y < 100 else y
            return datetime.strptime(f"{m.group(1)} {m.group(2)} {y} {m.group(4)}:{m.group(5)}", "%d %b %Y %H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@rule(id="co-unavailable-after", category=CAT,
      name="Pages set to drop out of Google on a date",
      checks="robots meta tags and X-Robots-Tag headers (for all robots or Googlebot) with unavailable_after: "
             "a date already passed is a problem; a date within 30 days, or one we cannot read, is a warning.",
      why="After that date Google stops showing the page, the same as noindex.",
      fix="Remove unavailable_after, or move its date, on pages that should stay in search.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="'Passed' is measured against the crawl date. Event and offer pages may expire on purpose. "
                      "Noindexed pages are skipped.")
def r_unavailable_after(ctx):
    now = _crawl_date(ctx)
    checked, items = 0, []
    for p in html_(ctx):
        if not indexable(ctx, p):
            continue
        vals = [v for s, k, v in D.directives(p) if k == "unavailable_after"]
        if not vals:
            continue
        checked += 1
        d = _when(vals[0])
        if d is None:
            items.append(Item(p["url"], f"unreadable date: {vals[0][:60]}", "warn"))
        elif d <= now:
            items.append(Item(p["url"], f"date passed: {vals[0][:60]}"))
        elif d <= now + timedelta(days=30):
            items.append(Item(p["url"], f"within 30 days: {vals[0][:60]}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="co-robots-obsolete-words", category=CAT,
      name="Robots tags with words no search engine reads (noodp, noydir)",
      checks="robots meta tags and X-Robots-Tag headers that say noodp or noydir.",
      why="They kept old web-directory descriptions out of results; those directories closed years ago.",
      fix="Remove them when the template is next edited.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Harmless: operator only, a warning.")
def r_obsolete_words(ctx):
    items = []
    for p in html_(ctx):
        old = sorted(D.names(p) & {"noodp", "noydir"})
        if old:
            items.append(Item(p["url"], ", ".join(old), "warn"))
    return Outcome(len(html_(ctx)), items, population=len(html_(ctx)))


@rule(id="co-canonical-has-fragment", category=CAT,
      name="Canonical address with a # part",
      checks="Canonical tags (and Link header canonicals) whose address contains #.",
      why="Search engines drop everything after #, so /page#part and /#!/page both point at the address "
          "without it, often the home page.",
      fix="Name an address without # as the canonical.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A warning: a # on a page's own address is harmless; a #! (old hash-bang app) address "
                      "points the canonical at the bare address.")
def r_canonical_fragment(ctx):
    checked, items = 0, []
    for p in html_(ctx):
        hrefs, _ = D.canonical_hrefs(p)
        hs = [h for h in hrefs if (h or "").strip()] + [h for h in (p.get("link_header_canonical") or []) if h]
        if not hs:
            continue
        checked += 1
        f = next((h for h in hs if "#" in h), None)
        if f:
            items.append(Item(p["url"], f"canonical {f[:90]}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


CLIENT_TITLES = {
    "co-canonical-not-absolute": ("1 page has a canonical tag that is not a full web address",
                                  "{n} pages have a canonical tag that is not a full web address"),
    "co-viewport-missing": ("1 page is not set up for phone screens", "{n} pages are not set up for phone screens"),
    "co-favicon-missing": ("Your home page does not declare a site icon for Google to show",
                           "Your home page does not declare a site icon for Google to show"),
    "co-nosnippet": ("1 page tells Google not to show any text under its headline",
                     "{n} pages tell Google not to show any text under their headlines"),
    "co-robots-nofollow": ("1 page tells Google not to follow its links or not to show its images",
                           "{n} pages tell Google not to follow their links or not to show their images"),
    "co-canonical-header-conflict": ("1 page names two different main versions, one in the page and one in a hidden "
                                     "server header",
                                     "{n} pages name two different main versions, one in the page and one in a hidden "
                                     "server header"),
    "co-canonical-in-body": ("1 page puts its canonical tag where Google ignores it",
                             "{n} pages put their canonical tag where Google ignores it"),
    "co-canonical-several": ("1 page has more than one canonical tag",
                             "{n} pages have more than one canonical tag"),
    "co-robots-meta-header-disagree": ("1 page has robots rules in a hidden server header that contradict the page's "
                                       "own code",
                                       "{n} pages have robots rules in a hidden server header that contradict the "
                                       "page's own code"),
    "co-unavailable-after": ("1 page is set to drop out of Google on a set date",
                             "{n} pages are set to drop out of Google on a set date"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
