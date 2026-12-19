"""Technical SEO rules: robots.txt and sitemap presence and format, address format, slash consistency, the www twin,
the 404 page, AMP pairs, soft 404s, status codes, response time, Content-Type, empty pages and GET forms. Ids: tc-*.
Not judged here: duplicate analytics or tag-manager tags and consent mode (tracker and consent matters are
operator-only in this kit, and the crawl does not capture trackers for these rules).
"""
import re
from collections import defaultdict
from urllib.parse import urljoin, urlsplit, parse_qsl

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host, strip_slash_key
from rules.crawl import need_robots
from rules.core_rules import need3, html_, pages_, title_of, is_home
import crawl_transport as _tx

CAT = "Technical SEO"
UNKNOWN_ST = (401, 403, 406, 429)


def _on_site(ctx, u):
    h = bare_host(u)
    return h == ctx.site or h.endswith("." + ctx.site)


def _parsed_200(ctx):
    """Rows that answered 200 (not redirected) and that the crawl parsed as HTML, whatever their Content-Type."""
    return [p for p in pages_(ctx) if p.get("status") == 200 and not p.get("redirected") and not p.get("non_html")
            and _on_site(ctx, p["url"])]


def _dist(a, b):
    """Levenshtein distance (short strings)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# Spellings Google's open-source robots.txt parser accepts (google/robotstxt robots.cc)
_GOOGLE_OK = {"user-agent": "user-agent", "useragent": "user-agent", "user agent": "user-agent",
              "allow": "allow", "disallow": "disallow", "dissallow": "disallow", "dissalow": "disallow",
              "disalow": "disallow", "diasllow": "disallow", "disallaw": "disallow",
              "sitemap": "sitemap", "site-map": "sitemap"}
_OTHER_KNOWN = {"crawl-delay", "host", "clean-param", "request-rate", "visit-time"}
_IGNORED_BY_GOOGLE = {"noindex", "nofollow", "noarchive"}


# =================================================================================================
@rule(id="tc-robots-txt-missing", category=CAT,
      name="No robots.txt file",
      checks="Whether /robots.txt answers 200. A 404 or other 4xx is 'no file'; 401, 403, 429, 5xx or no "
             "answer is unknown here (not measured). A 5xx or 429 answer is tc-robots-txt-error-answer's.",
      why="Without the file every crawler may fetch everything, and there is no place to point them at the sitemap.",
      fix="Publish a robots.txt with a User-agent line, any Disallow lines you need and a Sitemap line.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      overlaps="checks-to-findings.py 'Your site has no robots.txt file' (check 13)",
      false_positives="A WAF that refuses our checker is unknown, never 'no file'.")
def r_robots_missing(ctx):
    need_robots(ctx)
    rt = ctx.crawl.get("robots_txt") or {}
    if ctx.robots.present:
        return Outcome(1, [])
    return Outcome(1, [Item(rt.get("url") or ctx.seed.rstrip("/") + "/robots.txt", f"answers {rt.get('status')}")])


def robots_attempts(ctx):
    """Every answer robots.txt gave during the crawl, oldest first: [{status, at}] (the site-level
    field robots_attempts; up to 3 tries at least 30 s apart when the first answer is 5xx or 429). None when the
    crawl did not record it (older crawls)."""
    a = ctx.crawl.get("robots_attempts")
    if a is None:
        a = (ctx.crawl.get("robots_txt") or {}).get("robots_attempts") if isinstance(ctx.crawl.get("robots_txt"), dict) else None
    if not isinstance(a, list):
        return None
    return [x for x in a if isinstance(x, dict)]


def _robots_err(st):
    return isinstance(st, int) and (st >= 500 or st == 429)


@rule(id="tc-robots-txt-error-answer", category=CAT, name="robots.txt answers a server error or 'too many requests'",
      checks="Every answer /robots.txt gave during the crawl (asked up to three times, at least 30 seconds apart, "
             "when the first answer is a server error). A server error (500 and above) or 429 on two or more tries is "
             "a problem; on one try only, or followed by a normal answer, a warning. A server error or 429 on every "
             "try is always serious (critical) when the audit read the site's pages normally; when it read no page, "
             "or its page requests were refused too, it is a warning. A 404 means 'no file' to crawlers (they crawl "
             "everything) and is tc-robots-txt-missing's.",
      why="Search engines read robots.txt before crawling anything else. When it answers with a server error or 'too "
          "many requests', Google stops crawling your whole site until it can read the file. Crawling comes back "
          "slowly after the fix, and some AI crawlers stay away for much longer.",
      fix="Make /robots.txt a plain file that always answers 200: exclude it from maintenance mode, rate limits and "
          "bot-protection rules at the host and CDN. If you have no rules, a 404 is safer than an error.",
      needs="crawl", audience="client", scope="site", max_severity="high",
      false_positives="Google may resume crawling slowly when a server error lasts for days. A firewall that refuses "
                      "the audit's address can answer 429 or 5xx to it while real crawlers get 200; the server log or "
                      "Search Console's host status settles it. When every try fails the audit obeys and reads no "
                      "page: that is only a warning, because nothing shows how the site answers others. A short "
                      "outage during the audit is the reason for the spaced tries; one failing try is only a warning. "
                      "When the home page or half the pages were refused too, the audit itself was refused: a warning "
                      "for the operator to check, never a problem. Not measured on a crawl that did not record every "
                      "robots.txt answer (an older crawl).")
def r_robots_error(ctx):
    att = robots_attempts(ctx)
    if att is None:
        raise NotMeasured("this crawl did not record every robots.txt answer (robots_attempts; crawls made before "
                          "the robots.txt re-tries)")
    answered = [a for a in att if isinstance(a.get("status"), int) and a["status"] > 0]
    if not answered:
        raise NotMeasured("robots.txt gave no answer on any try")
    rt = ctx.crawl.get("robots_txt") if isinstance(ctx.crawl.get("robots_txt"), dict) else {}
    url = rt.get("url") or ctx.seed.rstrip("/") + "/robots.txt"
    bad = [a for a in answered if _robots_err(a["status"])]
    if not bad:
        return Outcome(1, [], population=1)
    note = "answered " + ", ".join((f"{a['status']}" if isinstance(a.get("status"), int) and a["status"] > 0
                                    else "no answer") + (f" at {a['at']}" if a.get("at") else "") for a in att)
    if not any(isinstance(p.get("status"), int) for p in ctx.pages):      # nothing shows the site answers others better: never a client fail
        return Outcome(1, [Item(url, f"{note}; {NO_PAGE_READ_NOTE}", "warn")], population=1)
    refused = _audit_refused(ctx)
    if refused:                                  # the whole audit was refused: never a client fail
        return Outcome(1, [Item(url, f"{note}; {refused}; {AUDIT_REFUSED_NOTE}", "warn")], population=1)
    if len(bad) >= 2:
        # every try answered 5xx/429 (no normal answer, no try left unanswered) = always serious
        every = len(bad) == len(att)
        return Outcome(1, [Item(url, note + ("; every try failed" if every else ""),
                                serious="robots-error" if every else "")], population=1)
    if len(answered) > 1:
        tail = "; the other try answered normally"
    elif len(att) > 1:
        tail = "; the other tries got no answer"
    else:
        tail = "; asked once only"
    return Outcome(1, [Item(url, note + tail, "warn")], population=1)


NO_PAGE_READ_NOTE = ("the audit obeyed robots.txt and read no page, so it cannot tell a site problem from a firewall "
                     "that refuses only the audit; search engines stop crawling a site whose robots.txt keeps "
                     "failing: the server log or Search Console's host status settles which it is")
AUDIT_REFUSED_NOTE = ("the server refused the audit itself; check the server log or Search Console host status "
                      "before reporting robots.txt")


def _audit_refused(ctx):
    """'' or why the audit's own page requests count as refused: the home page, or at least half of the site's
    page rows, answered 403, 429 or 5xx (then a robots.txt error says more about the audit than about crawlers)."""
    rows = [p for p in pages_(ctx) if _on_site(ctx, p["url"]) and isinstance(p.get("status"), int)]
    bad = lambda st: st in (403, 429) or st >= 500
    if ctx.home and isinstance(ctx.home.get("status"), int) and bad(ctx.home["status"]):
        return f"the home page also answered {ctx.home['status']}"
    n = sum(1 for p in rows if bad(p["status"]))
    if rows and n * 2 >= len(rows):
        return f"{n} of {len(rows)} pages also answered 403, 429 or 5xx"
    return ""


@rule(id="tc-robots-txt-syntax", category=CAT,
      name="robots.txt lines that crawlers misread or ignore",
      checks="Each line of robots.txt: a web page served as robots.txt, Allow/Disallow before any User-agent, "
             "a misspelt directive Google does not accept, and noindex lines (Google ignores them) are problems; "
             "lines with no colon, unknown directives, spellings only Google accepts and a Sitemap line that is "
             "not a full address are warnings.",
      why="A line a crawler cannot read is skipped: pages you meant to block are crawled, or the sitemap is "
          "never found.",
      fix="Correct the listed lines; to keep a page out of Google use a noindex tag on the page, not robots.txt.",
      needs="crawl", audience="client", scope="site", max_severity="medium",
      false_positives="Directives other search engines use (Crawl-delay, Host, Clean-param) are accepted. Only "
                      "the first 512 KB is read.")
def r_robots_syntax(ctx):
    need_robots(ctx)
    if not ctx.robots.present:
        return Outcome(0, [], note="no robots.txt to read")
    url = ctx.robots.url or ctx.seed.rstrip("/") + "/robots.txt"
    text = ctx.robots.text
    if re.search(r"<\s*(!doctype\s+html|html\b|head\b|body\b)", text[:2000], re.I):
        return Outcome(1, [Item(url, "robots.txt answers with a web page, not a robots file")])
    items, in_group, nlines = [], False, 0
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        loc = f"{url} line {n}"
        nlines += 1
        if ":" not in line:
            items.append(Item(loc, f"no colon: {line[:60]}", "warn"))
            continue
        k, v = line.split(":", 1)
        k, v = re.sub(r"\s+", " ", k.strip().lower()), v.strip()
        std = _GOOGLE_OK.get(k)
        if std == "user-agent":
            in_group = True
        if std and std != k and k not in ("useragent", "user agent"):
            items.append(Item(loc, f"'{k}' is read by Google but may not be by other crawlers", "warn"))
        elif k in ("useragent", "user agent"):
            items.append(Item(loc, f"'{k}' is read by Google but may not be by other crawlers", "warn"))
        if std in ("allow", "disallow") and not in_group:
            items.append(Item(loc, f"{k} before any User-agent line: ignored"))
        elif std == "sitemap" and v and not re.match(r"^https?://", v, re.I):
            items.append(Item(loc, f"Sitemap is not a full address: {v[:60]}", "warn"))
        elif std is None:
            if k in _IGNORED_BY_GOOGLE:
                items.append(Item(loc, f"'{k}:' in robots.txt is ignored by Google"))
            elif k in _OTHER_KNOWN:
                continue
            elif any(_dist(k, w) <= 2 for w in ("user-agent", "allow", "disallow", "sitemap")):
                items.append(Item(loc, f"misspelt directive '{k}': Google skips this line"))
            else:
                items.append(Item(loc, f"unknown directive '{k}'", "warn"))
    return Outcome(nlines, items, population=1)


@rule(id="tc-sitemap-missing", category=CAT,
      name="No XML sitemap",
      checks="Whether any sitemap answered 200: robots.txt Sitemap lines, /sitemap.xml, /sitemap_index.xml. "
             "A sitemap that could not be fetched is unknown (not measured).",
      why="The sitemap is the list of pages you ask Google to index; without one Google finds pages only "
          "through links.",
      fix="Publish an XML sitemap of the pages you want in Google and name it in robots.txt.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      overlaps="checks-to-findings.py 'Your site has no sitemap at all' (check 13)",
      false_positives="A sitemap at an unusual address that robots.txt does not name is not found by anyone; "
                      "an empty or broken sitemap is tc-sitemap-format's. A sitemap address answering 401, 403, 429, "
                      "5xx or nothing is unknown (not measured), never 'no sitemap'.")
def r_sitemap_missing(ctx):
    sm = ctx.crawl.get("sitemaps")
    if not isinstance(sm, dict) or ctx.sitemap is None:
        raise NotMeasured(ctx.sitemap_why or "the sitemap files were not recorded")
    if any(f.get("status") == 200 for f in ctx.sitemap.files):
        return Outcome(1, [])
    if ctx.sitemap.transient:
        raise NotMeasured(ctx.sitemap_why or "the sitemap could not be fetched")
    # A sitemap address that answered 401/403 (a WAF or a login in front of it), or no answer, is UNKNOWN, as
    # robots.txt is (rules/robots.py UNKNOWN). sitemap_reader's TRANSIENT list is unchanged.
    refused = sorted({str(f.get("status")) for f in ctx.sitemap.files
                      if f.get("status") is None or f.get("status") in (401, 403, 406, 408, 425, 429)
                      or (isinstance(f.get("status"), int) and f["status"] >= 500)})
    if refused:
        raise NotMeasured("the sitemap address refused our checker or did not answer (" + ", ".join(refused) + ")")
    return Outcome(1, [Item(ctx.seed.rstrip("/") + "/sitemap.xml", "no sitemap answered")])


@rule(id="tc-sitemap-format", category=CAT,
      name="Sitemap files that are broken or list addresses wrongly",
      checks="Every sitemap file that answered 200: a file that is not a sitemap at all, a file that is not "
             "well-formed XML, and entries whose address is not a full http(s) address.",
      why="Google stops reading a sitemap it cannot parse and skips entries that are not full addresses, so "
          "those pages are not submitted.",
      fix="Regenerate the sitemap with your SEO plugin or platform, and check it loads as XML in a browser.",
      needs="crawl", audience="client", scope="sitemap", max_severity="medium",
      false_positives="A guessed address (/sitemap.xml when robots.txt names none) that answers with a web page "
                      "is not a sitemap and is skipped. Our reader is lenient: a file listed here may still give "
                      "some addresses. Leading blank lines before the XML are allowed. Date formats are "
                      "cr-sitemap-lastmod-quality's.")
def r_sitemap_format(ctx):
    if ctx.sitemap is None:
        raise NotMeasured(ctx.sitemap_why or "the sitemap files were not recorded")
    files = [f for f in ctx.sitemap.files if f.get("status") == 200]
    declared = {url_key(u) for u in (ctx.robots.sitemaps if ctx.robots else [])}
    items, checked = [], 0
    for f in files:
        u = f.get("url") or ""
        guess = re.search(r"/sitemap(_index)?\.xml$", urlsplit(u).path or "") and url_key(u) not in declared
        if not f.get("kind"):
            if guess:
                continue
            checked += 1
            items.append(Item(u, "not a sitemap file our reader understands"))
            continue
        checked += 1
        if f.get("xml_error"):
            items.append(Item(u, f"not well-formed XML ({f['xml_error'][:80]})"))
            continue
        bad = [loc for loc, _ in ctx.sitemap.entries.get(u, []) if not re.match(r"^https?://[^/\s]+", loc or "", re.I)]
        if bad:
            items.append(Item(u, f"{len(bad)} entr{'y' if len(bad) == 1 else 'ies'} not a full address, e.g. {bad[0][:60]}"))
    return Outcome(checked, items, population=max(1, checked))


_PAGE_EXT = re.compile(r"\.(s?html?|php\d?|aspx?|jsp|cfm)$", re.I)


@rule(id="tc-url-format", category=CAT,
      name="Page addresses with capitals, underscores or spaces",
      checks="Indexable pages that name themselves as the main version, whose path holds capital letters, "
             "underscores or spaces (%20). File addresses (images, PDFs) are skipped.",
      why="Addresses are case-sensitive, so capitals invite copies (/About and /about); underscores join "
          "words for Google; spaces turn into %20 in shared links.",
      fix="For new pages use lower case words joined by hyphens. Change existing addresses only with a 301 "
          "redirect from the old one.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the fix means renaming live "
                      "addresses, and every page listed here answered 200, so no part of this rule is a fault on its "
                      "own. The real faults have client rules of their own: a page answering in two letter cases is "
                      "rd-case-variant-served, a link with a space (or any other spelling) that does not load is a "
                      "broken link (lk-broken-internal and the broken-link findings). A platform that always writes "
                      "capitals (some .aspx sites) fires on most pages.")
def r_url_format(ctx):
    pages = [p for p in html_(ctx) if not ctx.noindex(p) and ctx.is_self_canonical(p) and _on_site(ctx, p["url"])]
    items = []
    for p in pages:
        path = urlsplit(p["url"]).path or "/"
        last = path.rstrip("/").rsplit("/", 1)[-1]
        if "." in last and not _PAGE_EXT.search(last):
            continue
        why = [w for w, hit in (("capital letters", re.search(r"[A-Z]", re.sub(r"%[0-9A-Fa-f]{2}", "", path))),
                                ("underscores", "_" in path), ("spaces", "%20" in path or " " in path)) if hit]
        if why:
            items.append(Item(p["url"], " and ".join(why), "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="tc-slash-mixed-links", category=CAT,
      name="Same page linked with and without a trailing slash",
      checks="Internal links across the site: paths linked both as /page and /page/. The home page, file "
             "addresses and links with a query string are skipped.",
      why="Each form is a separate address; one of them redirects or serves a copy, and links are split.",
      fix="Link each page in the form the server answers, and redirect the other form to it.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="A warning: check 15 (links to redirects) leaves slash-only redirects out on purpose; a link "
                      "to a form the server really redirects (a recorded 301 or 308 that only adds or removes the "
                      "slash) is lk-link-to-slash-or-host-redirect's, also when only one form is linked. Only links "
                      "on pages the crawl reached are counted.")
def r_slash_mixed(ctx):
    forms = defaultdict(lambda: [0, 0, set()])
    for p in html_(ctx):
        if not _tx.is_page_source(p.get("url"), p.get("content_type")):
            continue
        me = strip_slash_key(p.get("final_url") or p["url"])
        for l in p.get("internal_links") or []:
            href = ((l.get("href") if isinstance(l, dict) else l) or "").split("#")[0]
            s = urlsplit(href)
            if not href or s.query or (s.path or "/") == "/" or not _on_site(ctx, href):
                continue
            last = s.path.rstrip("/").rsplit("/", 1)[-1]
            if "." in last and not _PAGE_EXT.search(last):
                continue
            k = strip_slash_key(href)
            if k == me:
                continue
            f = forms[k]
            f[0 if s.path.endswith("/") else 1] += 1
            f[2].add(href)
    items = []
    for k, (w, wo, hrefs) in forms.items():
        if w and wo:
            served = next((h for h in sorted(hrefs) if (ctx.row(h) or {}).get("status") == 200
                           and not (ctx.row(h) or {}).get("redirected")), None)
            ex = sorted(hrefs)[0]
            items.append(Item(ex.rstrip("/"), f"linked {w} time(s) with a slash, {wo} without"
                              + (f"; the server answers at {served}" if served else ""), "warn"))
    return Outcome(len(forms), items, population=max(1, len(forms)))


@rule(id="tc-host-twin-live", category=CAT,
      name="Site answers on both www and non-www",
      checks="Addresses the crawl reached on the other host form (www. vs bare domain) that answered 200 "
             "instead of redirecting to the main one.",
      why="The whole site can be indexed twice, splitting links between two copies.",
      fix="Redirect (301) every address on the other host form to the same address on the main one.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="check 12 (host duplication: tests both forms live, with an inner-page sample)",
      false_positives="Not measured when the crawl never requested the other form (check 12 tests it live).")
def r_host_twin(ctx):
    # the MAIN host is where the seed landed (a seed example.com that redirects to www.example.com makes www the main one)
    home = ctx.row(ctx.seed)
    main = (urlsplit((home or {}).get("final_url") or ctx.seed).hostname or "").lower()
    if main not in (ctx.site, "www." + ctx.site):
        raise NotMeasured("the site's main address is not its bare or www host; our separate www check tests the other form live")
    twin = ctx.site if main.startswith("www.") else "www." + ctx.site
    rows = [p for p in pages_(ctx) if (urlsplit(p["url"]).hostname or "").lower() == twin]
    if not rows:
        raise NotMeasured(f"the crawl requested no address on {twin}; our separate www check tests it live")
    items = [Item(p["url"], f"answers 200 on {twin}; the main host is {main}") for p in rows
             if p.get("status") == 200 and not p.get("redirected")]
    return Outcome(len(rows), items, population=len(rows))


@rule(id="tc-404-page-bare", category=CAT,
      name="Bare 'not found' page",
      checks="Missing-page answers (404, 410) the crawl met: one with no link and under 30 words is a bare "
             "server error page (a warning).",
      why="A visitor who lands on a missing page has no way back into the site and leaves.",
      fix="Make a 404 page with the site's menu, a search box or links to the main sections (it must still "
          "answer 404).",
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="Not measured when the crawl met no missing page; check 28 tests made-up addresses for "
                      "their status code. A 404 page built by JavaScript reads as bare to the raw crawl.")
def r_404_page(ctx):
    rows = [p for p in pages_(ctx) if p.get("status") in (404, 410) and not p.get("non_html") and "word_count" in p
            and not p.get("redirected") and _on_site(ctx, p["url"])]
    if not rows:
        raise NotMeasured("the crawl met no missing page; our made-up address test checks what missing pages answer")
    items = [Item(p["url"], f"{p.get('status')}: {int(p.get('word_count') or 0)} words, no links", "warn")
             for p in rows if not p.get("internal_links") and int(p.get("word_count") or 0) < 30]
    return Outcome(len(rows), items, population=len(rows))


@rule(id="tc-amp-pairing", category=CAT,
      name="AMP versions that fail or do not point back",
      checks="Pages naming an AMP version (<link rel=amphtml>) that the crawl fetched: an AMP page that does "
             "not load, or whose canonical does not name the original page, is a problem.",
      why="Google pairs the two through those tags; a broken pair shows the wrong page or none.",
      fix="Make the AMP page load and name the original page as its canonical, or remove the amphtml link.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="The crawler follows ordinary links, not amphtml tags: an AMP page it never fetched is "
                      "skipped (not measured when none was fetched).")
def r_amp_pairing(ctx):
    need3(ctx, "amphtml")
    pairs = [(p, urljoin(p.get("final_url") or p["url"], h).split("#")[0]) for p in html_(ctx) for h in (p.get("amphtml") or [])[:1]]
    if not pairs:
        return Outcome(0, [])
    checked, items = 0, []
    for p, a in pairs:
        t = ctx.row(a)
        if not t:
            continue
        checked += 1
        st = t.get("status")
        if st != 200 or t.get("redirected"):
            if st in UNKNOWN_ST or st is None:
                checked -= 1
                continue
            items.append(Item(p["url"], f"AMP page {a[:70]} answers {st}" + (" after a redirect" if t.get("redirected") else "")))
            continue
        c = ctx.canonical_of(t)
        if not c or strip_slash_key(c) != strip_slash_key(p.get("final_url") or p["url"]):
            items.append(Item(p["url"], f"AMP page {a[:70]} names " + (c[:70] if c else "no canonical")))
    if not checked:
        raise NotMeasured(f"{len(pairs)} page(s) name an AMP version and the crawl fetched none of them")
    return Outcome(checked, items, population=checked)


_SOFT404 = re.compile(r"page not found|\b404 not found\b|\berror 404\b|\b404 error\b|^\s*404\b|^\s*not found\b|"
                      r"page (cannot|can't|could not|couldn't) be found|this page (doesn't|does not) exist|"
                      r"^\s*nothing (was )?found\b", re.I)


@rule(id="tc-soft-404-title", category=CAT,
      name="Error pages that answer 200 (soft 404)",
      checks="Pages that answered 200 but whose title or main headline reads as an error ('Page not found', "
             "'404', 'This page does not exist') and that hold under 500 words.",
      why="Google treats them as missing pages ('soft 404') but keeps crawling them, and the links to them are "
          "dead ends for visitors.",
      fix="Make missing addresses answer 404 (or 410), and fix or remove the links to them.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Search result pages ('Nothing found') are skipped. A real article about 404 errors has more "
                      "words and passes. Check 28 tests made-up addresses; this rule judges addresses the site "
                      "itself links to or lists.")
def r_soft404(ctx):
    pages = [p for p in html_(ctx) if not ctx.hidden_on_purpose(p["url"]) and not is_home(ctx, p["url"])]
    items = []
    for p in pages:
        t = title_of(p)
        h1 = ((p.get("headings") or {}).get("h1") or [""])[0] or ""
        hit = next((x for x in (t, h1) if x and _SOFT404.search(x)), None)
        if hit and int(p.get("word_count") or 0) < 500:
            items.append(Item(p["url"], f"answers 200 with '{hit[:60]}'"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="tc-server-error", category=CAT,
      name="Addresses that answered with a server error (5xx)",
      checks="Addresses on this site the crawl requested that answered 500 or above.",
      why="Visitors and Google get an error instead of the page; repeated errors slow Google's crawling.",
      fix="Ask the host to check the server error logs for these addresses.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="checks-to-findings.py server-error finding and the broken-link findings (each 5xx re-checked live)",
      false_positives="A 5xx caused by our own crawl speed passes on the live re-check and is dropped there.")
def r_server_error(ctx):
    rows = [p for p in pages_(ctx) if _on_site(ctx, p["url"]) and isinstance(p.get("status"), int)]
    items = [Item(p["url"], f"answers {p['status']}") for p in rows if p["status"] >= 500]
    return Outcome(len(rows), items, population=len(rows))


@rule(id="tc-4xx-other", category=CAT,
      name="Addresses that answered 4xx other than 404",
      checks="Addresses on this site that answered 400-499 other than 404: 410 (gone) is a warning; 401, 403, 406 "
             "and 429 are refusals and are not counted here: a refusal does not show that a page is missing.",
      why="A link to an address that refuses or fails is a dead end for visitors and Google.",
      fix="Fix or remove links to these addresses; give gone pages a redirect to their nearest replacement.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="build-crawl-report.js broken internal links (non-200 targets, re-checked live; refusals go to "
               "'What we could not check')",
      false_positives="A WAF or rate limit can answer 403/429 to the audit while visitors see the page: those are "
                      "not a client finding here. They are not dropped either: when they persist "
                      "tc-refused-requests lists them for the operator, because a host that refuses the audit often "
                      "refuses search crawlers too.")
def r_4xx_other(ctx):
    rows = [p for p in pages_(ctx) if _on_site(ctx, p["url"]) and isinstance(p.get("status"), int)]
    items, unknown = [], 0
    for p in rows:
        st = p["status"]
        if 400 <= st < 500 and st != 404:
            if st in UNKNOWN_ST:
                unknown += 1
            else:
                items.append(Item(p["url"], f"answers {st}", "warn" if st == 410 else "fail"))
    return Outcome(len(rows), items, population=len(rows),
                   note=f"{unknown} address(es) refused the audit (401/403/406/429, not counted here; 403/429 "
                        f"are in tc-refused-requests)" if unknown else "")


REFUSED_ST = (403, 429)
REFUSED_NOTE = ("the server refused the audit's requests; check whether it also refuses search crawlers "
                "(server log, Search Console host status)")


@rule(id="tc-refused-requests", category=CAT, name="Addresses the server refused (403 or 429)",
      checks="Addresses on this site that answered 403 (forbidden) or 429 (too many requests) to the crawl, listed "
             "when the refusal hit the home page or two or more addresses. One refused address other than the home "
             "page is a note only.",
      why="A host, CDN or firewall that refuses the audit's requests often refuses search crawlers too: every "
          "crawler of one search engine comes from a few addresses, so a rate limit or bot rule meets all of them "
          "at once, and refused pages are not refreshed and can drop out of the index.",
      fix="Check the server log for the same answers to verified search crawlers, and Search Console's crawl stats "
          "for host errors; if crawlers are refused, ask the host to lift the rate limit or bot rule for them.",
      needs="crawl", audience="operator", max_severity="high",
      false_positives="Operator only: a client finding needs the server log, used only when the client gives "
                      "access to it, or a slow re-check from a second network, which the crawl does not make. Bot "
                      "protection often refuses a datacenter address, or the audit's own speed, while verified "
                      "crawlers get the page. Every item is a warning. A 503 answer is tc-server-error's and "
                      "robots.txt is tc-robots-txt-error-answer's.")
def r_refused(ctx):
    rows = [p for p in pages_(ctx) if _on_site(ctx, p["url"]) and isinstance(p.get("status"), int)]
    ref = [p for p in rows if p["status"] in REFUSED_ST]
    home = [p for p in ref if is_home(ctx, p["url"])]
    if len(ref) < 2 and not home:
        return Outcome(len(rows), [], population=len(rows),
                       note=f"1 address refused ({ref[0]['status']}), not repeated" if ref else "")
    items = []
    for p in ref:
        srv = ((p.get("resp_headers") or {}).get("server") or "") if isinstance(p.get("resp_headers"), dict) else ""
        items.append(Item(p["url"], f"answers {p['status']}" + (f" (server: {srv[:40]})" if srv else "")
                          + ("; the home page" if any(p is h for h in home) else "") + "; " + REFUSED_NOTE, "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="tc-slow-response", category=CAT,
      name="Pages that take long to answer",
      checks="Time our crawler waited for each HTML page (request to last byte read): 3 seconds or more is a "
             "warning, over 10 seconds a problem.",
      why="Slow answers make visitors leave and make Google crawl fewer pages per visit.",
      fix="Ask the host about server response time; turn on page caching.",
      needs="crawl", audience="operator", max_severity="medium",
      false_positives="Operator only: it times our own crawl, several requests at once, so a "
                      "fail is a lead for the Lighthouse step, never a client finding. "
                      "The time is our crawler's: it includes our network, several requests at once and, on an "
                      "ssh exit, the ssh step. Through a proxy it is not measured. One slow moment of the host "
                      "can mark a page; Lighthouse in the perf step measures speed properly.")
def r_slow(ctx):
    need3(ctx, "response_ms")
    tr = ctx.crawl.get("transport") or {}
    if tr.get("proxy"):
        raise NotMeasured("the crawl went through a proxy, so its times are the proxy's, not the site's")
    pages = [p for p in html_(ctx) if isinstance(p.get("response_ms"), int)]
    if not pages:
        raise NotMeasured("no page time was recorded")
    items = []
    for p in pages:
        ms = p["response_ms"]
        if ms > 10000:
            items.append(Item(p["url"], f"{ms / 1000:.1f} s"))
        elif ms >= 3000:
            items.append(Item(p["url"], f"{ms / 1000:.1f} s", "warn"))
    ts = sorted(p["response_ms"] for p in pages)
    return Outcome(len(pages), items, population=len(pages),
                   note=f"median {ts[len(ts) // 2] / 1000:.1f} s" + ("; timed through a second server" if tr.get("ssh") else ""))


@rule(id="tc-content-type", category=CAT,
      name="Pages sent with a wrong or missing Content-Type",
      checks="Pages that are HTML but whose Content-Type header does not say text/html (or is missing) are a "
             "problem; text/html with no character set anywhere (header or meta tag) is a warning.",
      why="Browsers and crawlers decide how to read the page from this header; a wrong one can show the code "
          "as text or garble letters.",
      fix="Have the server send Content-Type: text/html; charset=utf-8 for web pages.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="application/xhtml+xml counts as HTML. The character-set warning needs extract schema 3 "
                      "(http-equiv meta tags).")
def r_content_type(ctx):
    rows = _parsed_200(ctx)
    items = []
    for p in rows:
        ct = str(p.get("content_type") or "").strip()
        if "html" not in ct.lower():
            items.append(Item(p["url"], f"Content-Type: {ct or 'none'}"))
        elif "charset" not in ct.lower() and not (p.get("charset") or "").strip() and "http_equiv" in p and not any(
                m.get("name") == "content-type" and "charset" in (m.get("content") or "").lower() for m in p.get("http_equiv") or []):
            items.append(Item(p["url"], f"Content-Type: {ct}; no character set", "warn"))
    return Outcome(len(rows), items, population=max(1, len(rows)))


_EMPTY_TAGS = {"html", "head", "body", "meta", "title", "link", "style", "base"}


@rule(id="tc-empty-200", category=CAT,
      name="Pages that answer 200 with nothing in them",
      checks="Addresses that answered 200 with an empty body, or with a document that holds no text, no title "
             "and nothing but head tags.",
      why="Visitors see a blank page and Google has nothing to index.",
      fix="Find out why the server sends an empty answer (a crashed template, a plugin error), restore the page, "
          "or answer 404 if it should not exist.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Pages built only by JavaScript (a <script> and an empty container) are left to the "
                      "'empty shells until JavaScript runs' finding.")
def r_empty(ctx):
    rows = _parsed_200(ctx)
    items = []
    for p in rows:
        inv = p.get("html_tag_inventory")
        if "body_bytes" in p and p["body_bytes"] == 0:
            items.append(Item(p["url"], "empty answer (0 bytes)"))
        elif isinstance(inv, dict) and "script" not in inv and set(inv) <= _EMPTY_TAGS \
                and not int(p.get("word_count") or 0) and not title_of(p):
            items.append(Item(p["url"], "no text, no title, no content tags"))
    return Outcome(len(rows), items, population=max(1, len(rows)))


@rule(id="tc-get-form-results-indexable", category=CAT,
      name="Search and filter forms whose result addresses Google can index",
      checks="Forms on this site that send typed text in the address (method GET), and result addresses of "
             "those forms that the crawl itself reached and that answered 200 with no noindex.",
      why="Every search typed into such a form makes a new address Google can crawl and index: thin, endless "
          "copies of your pages.",
      fix="Add noindex to the result pages, or block the form's result address in robots.txt.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="trap-scan.py (search, filter and pager traps, tested live) ships the measured problem",
      false_positives="A GET search form is normal; it is listed only when the crawl reached an indexable result "
                      "address. Result pages blocked by robots.txt are skipped.")
def r_get_forms(ctx):
    need3(ctx, "forms")
    forms = {}
    for p in html_(ctx):
        for f in p.get("forms") or []:
            if f.get("method") not in ("", "get") or not [x for x in f.get("text_inputs") or [] if x]:
                continue
            act = urljoin(p.get("final_url") or p["url"], f.get("action") or "").split("#")[0].split("?")[0]
            if not _on_site(ctx, act):
                continue
            forms.setdefault(url_key(act), set()).update(x for x in f["text_inputs"] if x)
    items = []
    for p in html_(ctx):
        s = urlsplit(p["url"])
        if not s.query:
            continue
        names = forms.get(url_key(p["url"].split("?")[0]))
        if not names or not names & {k for k, _ in parse_qsl(s.query, keep_blank_values=True)}:
            continue
        if ctx.noindex(p) or not ctx.is_self_canonical(p):
            continue
        if ctx.robots and ctx.robots_host(p["url"]) and ctx.disallowed(p["url"]):
            continue
        items.append(Item(p["url"], "form result address: 200, no noindex"))
    return Outcome(len(html_(ctx)), items, note=f"{len(forms)} search or filter form(s) seen", population=len(html_(ctx)))


CLIENT_TITLES = {
    "tc-robots-txt-error-answer": ("Your robots.txt file answers with an error",
                                   "Your robots.txt file answers with an error"),
    "tc-robots-txt-syntax": ("Your robots.txt has 1 line crawlers misread or skip",
                             "Your robots.txt has {n} lines crawlers misread or skip"),
    "tc-sitemap-format": ("1 sitemap file is broken or lists addresses wrongly",
                          "{n} sitemap files are broken or list addresses wrongly"),
    "tc-amp-pairing": ("1 page has an AMP version that fails or does not point back",
                       "{n} pages have an AMP version that fails or does not point back"),
    "tc-soft-404-title": ("1 page shows a 'not found' message but tells Google it is a normal page",
                          "{n} pages show a 'not found' message but tell Google they are normal pages"),
    "tc-content-type": ("1 page is sent with a wrong or missing type label",
                        "{n} pages are sent with a wrong or missing type label"),
    "tc-empty-200": ("1 address answers with an empty page", "{n} addresses answer with an empty page"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
