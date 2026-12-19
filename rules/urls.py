"""URL Structure rules: addresses that create copies or traps (double slashes, a repeated folder, session ids,
tracking codes in the site's own links, internal search results open to Google) and address style. Ids: ur-*.
OPERATOR ONLY: the rules whose fix means renaming live addresses (capitals, underscores, spaces, stop words, non-ASCII
letters, slugs without words) unless they cause a real fault, and the rules that judge a length or count no search
engine publishes (address length, number of parameters). The real faults of those styles have their own rules: an
address answering in two letter cases is rd-case-variant-served, a link with a raw space that breaks is a broken-link
finding.
"""
import re
from urllib.parse import urlsplit, parse_qsl, unquote

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, strip_slash_key
from rules.core_rules import html_, pages_
from rules.links import on_site, sources, links_of

CAT = "URL Structure"

POINTERS = [
    {"category": CAT, "subject": "The same page on http:// and https://", "points_at": "co-canonical-scheme-mismatch",
     "why": "It compares the canonical's protocol with the page's (checks 2 and 2b ship the findings)."},
]


def own(ctx):
    """HTML pages on this site, each address once."""
    return [p for p in html_(ctx) if on_site(ctx, p["url"])]


def path_of(p):
    return urlsplit(p["url"]).path or "/"


_FILE = re.compile(r"\.(jpe?g|png|gif|webp|avif|svg|ico|pdf|css|js|xml|txt|zip|mp4|mp3|woff2?)$", re.I)


# =================================================================================================== client
@rule(id="ur-double-slash", category=CAT,
      name="Pages served at an address with a double slash (//) in the path",
      checks="HTML pages that answered 200 at an address whose path holds '//' (not the https:// part).",
      why="/a//b and /a/b are two addresses for one page: a copy for Google, usually made by a template that glues "
          "two slashes together.",
      fix="Fix the template or link that writes '//', and redirect (301) the double-slash form to the clean one.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A page whose canonical names the clean address is a warning: Google is told which one to "
                      "keep.")
def r_double_slash(ctx):
    pages = own(ctx)
    items = []
    for p in pages:
        if "//" in path_of(p):
            clean = re.sub(r"/{2,}", "/", path_of(p))
            ok = (ctx.canonical_of(p) and "//" not in (urlsplit(ctx.canonical_of(p)).path or ""))
            items.append(Item(p["url"], f"the clean address would be {clean[:80]}"
                              + ("; the canonical names a clean address" if ok else ""), "warn" if ok else "fail"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-repeated-segment", category=CAT,
      name="Pages served at an address that repeats a folder (/blog/blog/)",
      checks="HTML pages that answered 200 at an address with the same path part twice in a row (case ignored).",
      why="A repeated folder is almost always a relative link resolved against the wrong folder; each click can "
          "add another one, an endless set of copies.",
      fix="Write the links from the site root (/blog/post) and redirect (301) the repeated form.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A real slug that repeats its folder name (/tag/tag/) is possible: read the address. A page "
                      "whose canonical names another address is a warning.")
def r_repeated(ctx):
    pages = own(ctx)
    items = []
    for p in pages:
        segs = [s.lower() for s in path_of(p).split("/") if s]
        rep = next((a for a, b in zip(segs, segs[1:]) if a == b), None)
        if rep:
            items.append(Item(p["url"], f"'{rep}/{rep}'" + ("; the canonical names another address"
                                                            if not ctx.is_self_canonical(p) else ""),
                              "fail" if ctx.is_self_canonical(p) else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


_SESSION_KEYS = re.compile(r"^(phpsessid|jsessionid|sessionid|session_id|sessid|aspsessionid\w*|cfid|cftoken|zenid|"
                           r"oscsid|sid)$", re.I)


def _session(u):
    s = urlsplit(u)
    if re.search(r";jsessionid=", s.path or "", re.I):
        return "jsessionid in the path"
    for k, v in parse_qsl(s.query, keep_blank_values=True):
        if _SESSION_KEYS.match(k) and (k.lower() != "sid" or re.fullmatch(r"[A-Za-z0-9]{16,}", v or "")):
            return f"{k}={v[:12]}..."
    return ""


@rule(id="ur-session-id", category=CAT,
      name="Pages reached at addresses that carry a session id",
      checks="Crawled HTML pages whose address holds a session id (PHPSESSID, jsessionid, sessionid, sid with a "
             "long random value, CFID/CFTOKEN, zenid, osCsid).",
      why="Every visit gets a new address for the same page: endless copies for Google, and a shared link can hand "
          "over a visitor's session.",
      fix="Keep sessions in cookies; stop the site from writing session ids into links.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="A short 'sid' value (a store or section number) is not counted.")
def r_session(ctx):
    pages = own(ctx)
    items = [Item(p["url"], _session(p["url"])) for p in pages if _session(p["url"])]
    return Outcome(len(pages), items, population=len(html_(ctx)))


_TRACK = re.compile(r"^(utm_[a-z]+|gclid|gclsrc|dclid|wbraid|gbraid|fbclid|msclkid|yclid|igshid|mc_cid|mc_eid|_hsenc|"
                    r"_hsmi|__hstc|__hssc|__hsfp|hsctatracking|_ga|_gl|mkt_tok|vero_id|oly_enc_id|oly_anon_id)$", re.I)


def tracking(u):
    return [k for k, _ in parse_qsl(urlsplit(u).query, keep_blank_values=True) if _TRACK.match(k)]


@rule(id="ur-tracking-params", category=CAT,
      name="The site's own links carry tracking codes (utm_, gclid ...)",
      checks="Links on crawled pages to this site whose address holds tracking codes (utm_source, gclid, fbclid, "
             "_hsenc ...). A problem when the tracked address does not name the clean address as its canonical (a "
             "copy Google can index); a warning when it does, or when the crawl did not fetch it.",
      why="Each tracking code makes a new address for the same page, and clicks on your own links overwrite where "
          "the visitor really came from in your analytics.",
      fix="Link to the clean address; keep tracking codes for links on other sites, emails and ads.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Campaign landing pages linked from the site on purpose are possible; the canonical case is "
                      "only a warning.")
def r_tracking(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        bad, soft = [], []
        for l in links_of(p):
            href = l["href"].split("#")[0]
            if not on_site(ctx, href) or not tracking(href):
                continue
            r = ctx.page(href)
            clean = strip_slash_key(href.split("?")[0])
            c = ctx.canonical_of(r) if r else ""
            if r is None or r.get("status") != 200:
                soft.append(href)
            elif c and strip_slash_key(c) == clean or (c and not tracking(c) and strip_slash_key(c) != strip_slash_key(href)):
                soft.append(href)
            else:
                bad.append(href)
        if bad:
            items.append(Item(p["url"], f"{len(set(bad))} tracked link(s) with no clean canonical, e.g. {sorted(set(bad))[0][:90]}"))
        elif soft:
            items.append(Item(p["url"], f"{len(set(soft))} tracked link(s), e.g. {sorted(set(soft))[0][:90]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


_SEARCH_KEYS = re.compile(r"^(q|s|query|search|keyword|keywords|search_query|searchterm|search_term|term|terme|buscar|"
                          r"recherche|suche|k|kw)$", re.I)
_SEARCH_PATH = re.compile(r"/(search|results|search-results|site-search|zoeken|suche|recherche|buscar)/?$", re.I)


def search_url(u):
    s = urlsplit(u)
    qs = parse_qsl(s.query, keep_blank_values=True)
    hit = next((f"{k}={v[:30]}" for k, v in qs if _SEARCH_KEYS.match(k) and (v or "").strip()), "")
    if hit and (k := hit.split("=")[0].lower()) in ("k", "kw", "term") and not _SEARCH_PATH.search(s.path or ""):
        return ""                                    # short ambiguous keys count only on a search path
    if hit:
        return hit
    if _SEARCH_PATH.search(s.path or "") and s.query:
        return (s.path or "")[-30:] + "?" + s.query[:30]
    return ""


@rule(id="ur-internal-search-indexable", category=CAT,
      name="Search-result pages of the site open to Google",
      checks="Crawled HTML pages whose address is a site search (?s=, ?q=, ?search=, /search?...) that carry no "
             "noindex, are not blocked in robots.txt and name themselves as the main version.",
      why="Search results are endless thin copies of other pages; Google asks sites to keep them out of its index.",
      fix="Add noindex to search-result pages (or block the search path in robots.txt).",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="trap-scan.py (search, filter and pager traps, tested live) and tc-get-form-results-indexable",
      false_positives="A page that uses q= for something else (a product filter) can match; read the address.")
def r_search(ctx):
    pages = own(ctx)
    items = []
    for p in pages:
        hit = search_url(p["url"])
        if not hit or ctx.noindex(p) or not ctx.is_self_canonical(p):
            continue
        if ctx.robots is not None and ctx.robots_host(p["url"]) and ctx.disallowed(p["url"]):
            continue
        items.append(Item(p["url"], f"search address ({hit}) without noindex"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


# ================================================================================================= operator
def _style_pages(ctx):
    """Indexable pages that name themselves as the main version, not files, not numbered list pages (/page/2/):
    the addresses Google would show."""
    return [p for p in own(ctx) if not ctx.noindex(p) and ctx.is_self_canonical(p) and not _FILE.search(path_of(p))
            and not ctx.is_paginated(p)]


_GENERIC_SLUG = [re.compile(x, re.I) for x in (r"^\d+$", r"^(p|post|page|article|product|item|id|node)[-_]?\d+$",
                                               r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
                                               r"^[0-9a-f]{16,}$", r"^untitled(-\d+)?$", r"^new-page(-\d+)?$",
                                               r"^copy(-of)?(-\d+)?$", r"^sample-page$")]


@rule(id="ur-slug-not-descriptive", category=CAT,
      name="Page addresses without words (/p=123, /node/45, a number or a code)",
      checks="Indexable pages whose last path part is only a number, an id (p-123, node/45), a long hex code or a "
             "default name (untitled, new-page, copy-of, sample-page), or whose address is ?p=123 / ?page_id=.",
      why="Words in the address tell visitors and Google what the page is about.",
      fix="Give new pages a short address made of words; change old ones only with a 301 redirect.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the fix means renaming live addresses. Check 22 already reports slugs that "
                      "describe a different page.")
def r_slug(ctx):
    pages = _style_pages(ctx)
    items = []
    for p in pages:
        s = urlsplit(p["url"])
        last = (s.path or "/").rstrip("/").rsplit("/", 1)[-1]
        q = {k.lower() for k, _ in parse_qsl(s.query)}
        if ({"p", "page_id"} & q and s.path in ("", "/")) or (last and any(rx.search(last) for rx in _GENERIC_SLUG)):
            items.append(Item(p["url"], f"'{last or s.query}'", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


_STOP = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "at", "by", "from", "is", "are", "be",
         "it", "its", "this", "that", "your", "you", "our", "we"}


@rule(id="ur-stop-words", category=CAT,
      name="Page addresses made mostly of small words (the, of, and)",
      checks="Indexable pages whose path words are more than 40% stop words (a, the, of, and, to ...), with 3 words "
             "or more.",
      why="Short addresses of the words that matter are easier to read and share.",
      fix="Leave the small words out of new addresses.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: renaming live addresses, and 40% is a convention, not a limit.")
def r_stop(ctx):
    pages = _style_pages(ctx)
    items = []
    for p in pages:
        w = [x for x in re.split(r"[/\-_.]+", unquote(path_of(p)).lower()) if x and not x.isdigit()]
        st = [x for x in w if x in _STOP]
        if len(w) >= 3 and len(st) / len(w) > 0.4:
            items.append(Item(p["url"], f"{len(st)} of {len(w)} words: {', '.join(st[:4])}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-uppercase", category=CAT,
      name="Page addresses with capital letters",
      checks="Indexable pages whose path holds capital letters (percent codes like %2F aside).",
      why="Addresses are case-sensitive: /About and /about can become two pages.",
      fix="Use lower case for new addresses; change old ones only with a 301 redirect.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: renaming live addresses. The real fault, a page answering in two letter cases, "
                      "is rd-case-variant-served; tc-url-format (operator only too) lists capitals, underscores and "
                      "spaces together.")
def r_upper(ctx):
    pages = _style_pages(ctx)
    items = [Item(p["url"], "capital letters in the path", "warn") for p in pages
             if re.search(r"[A-Z]", re.sub(r"%[0-9A-Fa-f]{2}", "", path_of(p)))]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-underscores", category=CAT,
      name="Page addresses with underscores",
      checks="Indexable pages whose path holds an underscore.",
      why="Google reads hyphens as word breaks; underscores join words.",
      fix="Use hyphens in new addresses.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: renaming live addresses works against them.")
def r_underscore(ctx):
    pages = _style_pages(ctx)
    items = [Item(p["url"], "underscore in the path", "warn") for p in pages if "_" in path_of(p)]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-spaces", category=CAT,
      name="Page addresses with spaces (%20)",
      checks="Indexable pages whose path holds a space (written as %20).",
      why="Spaces become %20 in shared links and break when a link is copied by hand.",
      fix="Use hyphens in new addresses.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: renaming live addresses. A link with a raw space that fails is a broken-link "
                      "finding.")
def r_spaces(ctx):
    pages = _style_pages(ctx)
    items = [Item(p["url"], "space in the path", "warn") for p in pages
             if "%20" in path_of(p) or " " in path_of(p)]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-non-ascii", category=CAT,
      name="Page addresses with non-English letters",
      checks="Indexable pages whose path, decoded, holds letters outside plain ASCII (é, ü, ñ, Cyrillic ...).",
      why="Such addresses turn into long %-codes when copied.",
      fix="Nothing for working pages; transliterate new addresses if you prefer plain letters.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Google reads UTF-8 addresses and sites in other languages use them on "
                      "purpose.")
def r_non_ascii(ctx):
    pages = _style_pages(ctx)
    items = [Item(p["url"], unquote(path_of(p))[:60], "warn") for p in pages if not unquote(path_of(p)).isascii()]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-long", category=CAT,
      name="Page addresses over 75 characters",
      checks="Full addresses (https:// and host included): over 75 characters is a warning, over 200 a problem in "
             "the operator file.",
      why="Long addresses are cut off in search results and hard to share.",
      fix="Keep new addresses short.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the lines are conventions, not limits; renaming live addresses.")
def r_long(ctx):
    pages = _style_pages(ctx)
    items = [Item(p["url"], f"{len(p['url'])} characters", "fail" if len(p["url"]) > 200 else "warn")
             for p in pages if len(p["url"]) > 75]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ur-many-parameters", category=CAT,
      name="Addresses with many or repeated parameters",
      checks="Crawled HTML pages whose address has 3 to 5 query parameters (a warning), more than 5, the same "
             "parameter twice, or a second '?' (problems in the operator file).",
      why="Parameter combinations multiply addresses for one page.",
      fix="Fix the links that build these addresses; give filtered pages a canonical.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the counts are conventions, not limits. filter-url-scan.py and trap-scan.py "
                      "test the real parameter traps.")
def r_params(ctx):
    pages = own(ctx)
    items = []
    for p in pages:
        q = urlsplit(p["url"]).query
        if not q:
            continue
        names = [k for k, _ in parse_qsl(q, keep_blank_values=True)]
        rep = sorted({k for k in names if names.count(k) > 1})
        if q.count("?") or rep or len(names) > 5:
            items.append(Item(p["url"], f"{len(names)} parameters" + (f", repeated: {', '.join(rep)}" if rep else "")
                              + (", a second '?'" if q.count("?") else "")))
        elif len(names) >= 3:
            items.append(Item(p["url"], f"{len(names)} parameters", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


CLIENT_TITLES = {
    "ur-double-slash": ("1 page answers at an address with a double slash, a copy of itself",
                        "{n} pages answer at addresses with a double slash, copies of themselves"),
    "ur-repeated-segment": ("1 page answers at an address that repeats a folder",
                            "{n} pages answer at addresses that repeat a folder"),
    "ur-session-id": ("1 page is reachable at an address that carries a session id",
                      "{n} pages are reachable at addresses that carry session ids"),
    "ur-tracking-params": ("1 page links to your own pages with tracking codes in the address",
                           "{n} pages link to your own pages with tracking codes in the address"),
    "ur-internal-search-indexable": ("1 search-result page of your site is open to Google",
                                     "{n} search-result pages of your site are open to Google"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
