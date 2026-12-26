"""Links rules: broken and odd links, links to redirects and to http://, links no crawler can follow (onclick,
javascript:, other protocols, files on a computer), same-page anchors, and the internal link graph (nofollow, anchor
text, click depth). Ids: lk-*.
OPERATOR ONLY (no search engine publishes these limits): click depth, links per page, external links per page, a single
inbound link; and the advice rules that are no fault on their own (generic anchor text on one link, mixed or nav-only
inbound links, spaces around an href, a paid-looking link without rel=sponsored).
Overlaps: broken internal links (build-crawl-report.js), links to redirects (check 15, check 6), loopback links
(check 10).
"""
import re
from collections import defaultdict
from urllib.parse import urljoin, urlsplit, parse_qsl, unquote

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host, strip_slash_key
from rules.crawl import need_full_crawl
from rules.core_rules import html_, pages_
import crawl_transport as _tx

CAT = "Links"
UNKNOWN_ST = (401, 403, 405, 406, 408, 425, 429, 999)   # a refusal of OUR checker, never "broken"

POINTERS = [
    {"category": CAT, "subject": "Pages no crawled page links to", "points_at": "cr-sitemap-only-pages",
     "why": "It lists sitemap pages no crawled page links to (hack-scan.py's live orphan list is the finding); pages "
            "with one inbound link are lk-single-inbound (operator)."},
]


# ---- shared ---------------------------------------------------------------------------------------
def need5(ctx, *names):
    """Fields added by extract schema 5. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or ctx.pages
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 5)")


def on_site(ctx, u):
    h = bare_host(u)
    return bool(h) and (h == ctx.site or h.endswith("." + ctx.site))


def links_of(p, kind="internal_links"):
    """The page's link rows as dicts {href, anchor, rel, pos ...} (very old crawls stored plain strings)."""
    out = []
    for l in p.get(kind) or []:
        if isinstance(l, dict) and l.get("href"):
            out.append(l)
        elif isinstance(l, str) and l:
            out.append({"href": l})
    return out


def cf_email(u):
    """Cloudflare email protection (/cdn-cgi/l/email-protection#...): a script turns it into a mailto: link in the
    browser; a crawler reads a 404. Never a broken link (crawl_transport.is_cf_email_protection)."""
    return _tx.is_cf_email_protection(u)


_HOST_OK = re.compile(r"^(?:[a-z0-9](?:[a-z0-9_-]{0,62})?\.)*[a-z0-9](?:[a-z0-9-]{0,62})?$|^\[[0-9a-f:.]+\]$", re.I)


def valid_host(u):
    """The address names a real host (http://Retrieving%20data.%20Wait... is a broken address, the
    invalid-href rule's, not a link to another site). Same test as full-extract.py _memo_valid_host."""
    try:
        h = urlsplit(u).netloc.rsplit("@", 1)[-1]
    except ValueError:
        return False
    h = re.sub(r":\d*$", "", h)
    return bool(h) and "%" not in h and bool(_HOST_OK.match(h))


def query_copy(ctx, p):
    """A page fetched at an address with a query string whose canonical
    names the same path with fewer query parameters (usually none) is a copy of that page, not a page of its own.
    Same idea as rules/content.py _names_itself."""
    s = urlsplit(p["url"])
    if not s.query:
        return False
    c = ctx.canonical_of(p)
    if not c or ctx.is_self_canonical(p):
        return False
    cs = urlsplit(c)
    if strip_slash_key(c.split("?")[0]) != strip_slash_key(p["url"].split("?")[0]):
        return False
    have = set(parse_qsl(s.query, keep_blank_values=True))
    return set(parse_qsl(cs.query, keep_blank_values=True)) < have


def sources(ctx):
    """HTML pages whose links count: answered 200, real pages (not CMS endpoints or files), each address once;
    copies at a query address whose canonical names the clean page are left out (their links are the clean
    page's links, counted once)."""
    if not hasattr(ctx, "_memo_src"):
        ctx._memo_src = [p for p in html_(ctx) if _tx.is_page_source(p.get("url"), p.get("content_type"))
                       and not query_copy(ctx, p)]
    return ctx._memo_src


# Typical outbound-redirect paths of affiliate and paid links (/out/partner, /go/x, /recommends/x ...): links there
# leave the site, and rel=sponsored is the right mark on them.
_OUTBOUND_PATH = re.compile(r"/(?:out|go|recommends|refer|aff|link)(?:/|$)", re.I)


def nofollow(l, ctx=None):
    """A link Google does not follow: rel=nofollow, or rel=sponsored on a link to a real page of this
    site. rel=sponsored is the correct mark on affiliate and paid links, so it counts only when the target is not under
    a typical outbound-redirect path (/out/, /go/, /recommends/, /refer/, /aff/, /link/) and, with ctx, is on this site
    and was not seen redirecting to another site. rel=ugc never counts (Google followed it)."""
    rels = set(str(l.get("rel") or "").lower().split())
    if "nofollow" in rels:
        return True
    if "sponsored" not in rels:
        return False
    href = str(l.get("href") or "").split("#")[0]
    try:
        if _OUTBOUND_PATH.search(urlsplit(href).path or ""):
            return False
    except ValueError:
        return False
    if ctx is not None:
        if not on_site(ctx, href):
            return False
        r = ctx.row(href)
        if r and r.get("redirected") and r.get("final_url") and not on_site(ctx, r["final_url"]):
            return False
    return True


def self_keys(p):
    return {strip_slash_key(p["url"]), strip_slash_key(p.get("final_url") or p["url"])}


def _plural(n, one, many):
    return one if n == 1 else many


GENERIC_ANCHORS = {"click here", "here", "click", "read more", "more", "learn more", "link", "this", "this page",
                   "continue", "continue reading", "details", "more info", "more information", "go", "view more",
                   "see more", "find out more", "read", "view", "click this", "this link", "website"}


def generic_text(t):
    t = re.sub(r"[\s\W_]+", " ", (t or "").casefold()).strip()
    return len(t) < 2 or t in GENERIC_ANCHORS


def inbound_edges(ctx):
    """url_key(target) -> {source url: edge}, one edge per source page and target, all its links to that target
    merged: nofollow only when EVERY link from that source carries it (one followed link is enough for Google),
    texts = the texts of its followed links (of all links when all are nofollow), body = one of them sits in page
    text (pos not header/footer), canonical_elsewhere = the source names another address as its canonical. Self
    links are left out."""
    if hasattr(ctx, "_memo_in"):
        return ctx._memo_in
    edges = defaultdict(dict)
    for p in sources(ctx):
        me = self_keys(p)
        away = not ctx.is_self_canonical(p)
        for l in links_of(p):
            href = l["href"].split("#")[0]
            if not href or strip_slash_key(href) in me:
                continue
            k = url_key(href)
            text = (l.get("anchor") or "").strip() or (l.get("img_alt") or "").strip()
            nf = nofollow(l, ctx)
            e = edges[k].get(p["url"])
            if e is None:
                e = edges[k][p["url"]] = {"nofollow": nf, "texts": [], "body": False, "canonical_elsewhere": away}
            elif e["nofollow"] and not nf:
                e["nofollow"], e["texts"] = False, []
            if nf == e["nofollow"]:
                e["texts"].append(text)
            e["body"] = e["body"] or l.get("pos") not in ("header", "footer")
    ctx._memo_in = edges
    return edges


def edges_to(ctx, p):
    """Inbound edges of page p: links written to its address or to its final address (merged per source)."""
    edges = inbound_edges(ctx)
    out = {}
    for k in {url_key(p["url"]), url_key(p.get("final_url") or p["url"])}:
        for src, e in edges.get(k, {}).items():
            o = out.get(src)
            if o is None:
                out[src] = dict(e, texts=list(e["texts"]))
            else:
                if o["nofollow"] and not e["nofollow"]:
                    out[src] = dict(e, texts=list(e["texts"]))
                elif o["nofollow"] == e["nofollow"]:
                    o["texts"] += e["texts"]
                out[src]["body"] = o["body"] or e["body"]
    for src in [x for x in out if strip_slash_key(x) in self_keys(p)]:
        del out[src]
    return out


def targets(ctx):
    """Pages the link-graph rules judge: indexable HTML pages that name themselves as the main version, not the
    home page, not numbered list pages (page 2, 3 ...: the pager links them), not hidden on purpose (login, cart,
    search)."""
    home = strip_slash_key(ctx.home.get("final_url") or ctx.home["url"]) if ctx.home else None
    return [p for p in html_(ctx) if not ctx.noindex(p) and ctx.is_self_canonical(p) and not ctx.is_paginated(p)
            and strip_slash_key(p.get("final_url") or p["url"]) != home and not ctx.hidden_on_purpose(p["url"])]


# =================================================================================================== client
@rule(id="lk-broken-internal", category=CAT,
      name="Pages that link to addresses on this site that do not exist",
      checks="Every link on every crawled page to an address on this site that the crawl also fetched: an answer "
             "of 404, 410 or 500 and above is broken. 401, 403, 405, 406, 429 and no answer are refusals of our "
             "checker and are not counted; targets the crawl did not fetch are not judged.",
      why="A visitor who clicks lands on an error page, and Google spends its visits on addresses that lead nowhere.",
      fix="Change each link to the page's current address, or remove it.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="build-crawl-report.js broken internal links (every non-200 target, grouped by target, re-checked "
               "live) and the checks-to-findings.py broken-link finding",
      false_positives="A server that failed once under our crawl may answer on a second try; the existing finding "
                      "re-checks every target live before it ships. Cloudflare's email-protection links "
                      "(/cdn-cgi/l/email-protection) answer 404 to crawlers and work in browsers: skipped.")
def r_broken_internal(ctx):
    judged, items, unknown, unfetched = 0, [], 0, 0
    for p in sources(ctx):
        bad, seen_one = [], False
        for l in links_of(p):
            href = l["href"].split("#")[0]
            if not on_site(ctx, href) or cf_email(href):
                continue
            r = ctx.row(href)
            if r is None:
                unfetched += 1
                continue
            st = r.get("status")
            if st is None or st in UNKNOWN_ST:
                unknown += 1
                continue
            seen_one = True
            if st in (404, 410) or st >= 500:
                bad.append(f"{href[:90]} ({st})")
        if seen_one or bad:
            judged += 1
        if bad:
            bad = list(dict.fromkeys(bad))
            items.append(Item(p["url"], f"links to {len(bad)} broken {_plural(len(bad), 'address', 'addresses')}: "
                              + "; ".join(bad[:3])))
    note = "; ".join(x for x in (f"{unknown} link(s) to addresses that refused our checker (not counted)" if unknown else "",
                                 f"{unfetched} link(s) to addresses the crawl did not fetch (not judged)"
                                 + (f": {ctx.capped_why}" if ctx.capped else "") if unfetched else "") if x)
    return Outcome(judged, items, population=max(1, judged), note=note)


@rule(id="lk-external-dead", category=CAT,
      name="Links to other websites' pages that are gone",
      checks="External links the crawl checked (one request per address, redirects followed): 404 or 410 is gone; "
             "500 and above is a warning. 401, 403, 405, 429, 999 and no answer are refusals and are not counted.",
      why="Visitors who follow the link land on an error, and a page full of dead links looks neglected.",
      fix="Point each link at the page's new address, or remove it.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Not measured unless the crawl checked external links (CHECK_EXTERNAL=1). A site that answers "
                      "a quick check with 404 but shows the page to a browser is possible; open the address before "
                      "reporting it.")
def r_external_dead(ctx):
    inv = [x for x in (ctx.crawl.get("external_links") or []) if isinstance(x, dict) and x.get("url")]
    ran = ctx.crawl.get("external_checked") is True or any(x.get("status") is not None for x in inv)
    if not ran:
        raise NotMeasured("links to other websites were not checked on this run (an optional step of the "
                          "crawl, CHECK_EXTERNAL=1)")
    st = {x["url"]: x.get("status") for x in inv}
    judged, items, unknown = 0, [], 0
    for p in sources(ctx):
        gone, err, any_known = [], [], False
        for l in links_of(p, "external_links"):
            s = st.get(l["href"])
            if s is None or s in UNKNOWN_ST:
                unknown += 1
                continue
            any_known = True
            if s in (404, 410):
                gone.append(f"{l['href'][:90]} ({s})")
            elif s >= 500:
                err.append(f"{l['href'][:90]} ({s})")
        if any_known:
            judged += 1
        if gone:
            items.append(Item(p["url"], f"{len(set(gone))} dead: " + "; ".join(sorted(set(gone))[:3])))
        elif err:
            items.append(Item(p["url"], f"{len(set(err))} answered with a server error: " + "; ".join(sorted(set(err))[:3]),
                              "warn"))
    return Outcome(judged, items, population=max(1, judged),
                   note=f"{unknown} external link(s) refused or did not answer our check (not counted)" if unknown else "")


def app_shell(p):
    """A JavaScript app shell, judged page by page: no <a> element at all in the code, a script, and 50
    words or fewer of text. Its links (and content) are built in the browser."""
    inv = p.get("html_tag_inventory")
    words = p.get("visible_words") if isinstance(p.get("visible_words"), int) else (p.get("word_count") or 0)
    if not isinstance(inv, dict):
        return words <= 50
    return not inv.get("a") and bool(inv.get("script")) and words <= 50


def _rendered_links(ctx):
    """url_key -> internal link count of the audit's browser render (rules/renderdata.py); {} without one."""
    from rules import renderdata as R
    from rules.core import NotMeasured as _NM
    try:
        return {url_key(p.url): int(p.desktop.get("links_internal") or 0) for p in R.sample(ctx)}
    except _NM:
        return {}


@rule(id="lk-no-internal-links", category=CAT,
      name="Pages with no link to any other page of the site",
      checks="Indexable HTML pages whose code holds no <a href> link to another page of this site (links to the "
             "page itself do not count). A page that is a JavaScript app shell (no <a> at all, a script, 50 words "
             "or fewer) is a warning with its own count: its links are built in the browser. The shells are listed "
             "only when no other page fails, otherwise counted in the note.",
      why="A page with no links is a dead end: visitors have nowhere to go next, and Google finds and weighs pages "
          "through links.",
      fix="Add the site menu, breadcrumbs or links to related pages to these pages.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Links built by JavaScript after the page loads are not in the code we read: app-shell pages "
                      "are judged one by one and only warn, and so do pages the audit's browser render (render.json) "
                      "shows with site links their code lacks. Login, cart and search pages are skipped, and so are "
                      "?utm copies whose canonical names the clean page.")
def r_no_internal(ctx):
    pages = [p for p in sources(ctx) if not ctx.noindex(p) and not ctx.hidden_on_purpose(p["url"])]
    bare = [p for p in pages if not any(strip_slash_key(l["href"].split("#")[0]) not in self_keys(p)
                                        for l in links_of(p) if l["href"].split("#")[0])]
    # a page the browser render (render.json) shows with more site links than its code has gets
    # its links from JavaScript: a warning like an app shell, never a fail
    js = {k: n for k, n in _rendered_links(ctx).items()}
    def js_links(p):
        n = js.get(url_key(p["url"]))
        return n if n is not None and n > len(links_of(p)) else None
    fails = [Item(p["url"], "no link to another page in the page's code") for p in bare
             if not app_shell(p) and js_links(p) is None]
    shells = [Item(p["url"], "a JavaScript app shell: no links or text in the page's code", "warn")
              for p in bare if app_shell(p)]
    shells += [Item(p["url"], f"no link in the page's code; the browser render shows {js_links(p)} site link(s) "
                              f"built by JavaScript", "warn") for p in bare if not app_shell(p) and js_links(p) is not None]
    # the shells are warnings with their own count: listed only when no page fails, so a finding never counts them
    note = (f"{len(shells)} page(s) are JavaScript app shells (warnings" + (", not listed here" if fails else "") + ")"
            ) if shells else ""
    return Outcome(len(pages), fails or shells, population=len(html_(ctx)), note=note)


@rule(id="lk-http-link-on-https", category=CAT,
      name="Secure pages that link to http:// addresses of the same site",
      checks="Links on https:// pages written with http:// to this site (a problem: every click and every Google "
             "visit goes through a redirect, or lands on the insecure page). Links with http:// to other sites are "
             "counted apart as warnings: listed only when no page links to this site's own http:// addresses, "
             "otherwise counted in the note. Addresses with no real host (http://Retrieving%20data...) are broken "
             "addresses, the invalid-link rule's.",
      why="Browsers mark http:// pages as not secure, and each internal http:// link costs a redirect.",
      fix="Write the links with https:// (or as a path starting with /).",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Pages served on http:// are not judged. An external site that has no https version can only "
                      "be linked with http://; those are warnings and never in the finding.")
def r_http_links(ctx):
    pages = [p for p in sources(ctx) if urlsplit(p.get("final_url") or p["url"]).scheme == "https"]
    own, other = [], []
    for p in pages:
        ins = [l["href"] for l in links_of(p) if l["href"].lower().startswith("http://") and valid_host(l["href"])
               and on_site(ctx, l["href"])]
        ext = [l["href"] for l in links_of(p, "external_links") if l["href"].lower().startswith("http://")
               and valid_host(l["href"]) and not on_site(ctx, l["href"]) and not _loopback(ctx, l["href"])]
        if ins:
            own.append(Item(p["url"], f"{len(ins)} link(s) to http:// addresses on this site, e.g. {ins[0][:90]}"))
        elif ext:
            other.append(Item(p["url"], f"{len(ext)} link(s) to http:// addresses on other sites, e.g. {ext[0][:90]}",
                              "warn"))
    note = (f"{len(other)} page(s) link with http:// only to other sites (warnings"
            + (", not listed here" if own else "") + ")") if other else ""
    return Outcome(len(pages), own or other, population=len(html_(ctx)), note=note)


@rule(id="lk-invalid-href", category=CAT,
      name="Links whose address cannot be followed",
      checks="<a href> values a browser or Google cannot follow as written: an address that starts with http but "
             "has no site in it (http//x, http:/x, https:x) is a problem; an empty href or a javascript: href "
             "(usually a menu or pop-up button) is a warning.",
      why="A broken address in a link goes nowhere for visitors and Google; javascript: links are skipped by "
          "Google's crawler.",
      fix="Write the full address (https://...) or a path starting with /; make buttons <button> elements.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps=None,
      false_positives="Check 10 (malformed hrefs on a live sample) covers '#http...' and 'www.' links without "
                      "https://; this rule leaves those to it. javascript: buttons that open a menu are no fault, so "
                      "they only warn.")
def r_invalid_href(ctx):
    need5(ctx, "href_odd_n")
    pages = sources(ctx)
    items = []
    for p in pages:
        n = p.get("href_odd_n") or {}
        mal = [x["href"] for x in p.get("href_odd") or [] if x.get("kind") == "malformed"]
        if n.get("malformed"):
            items.append(Item(p["url"], f"{n['malformed']} link(s) with a broken address"
                              + (f", e.g. {mal[0][:80]}" if mal else "")))
        elif n.get("empty") or n.get("javascript"):
            parts = [f"{n[k]} {w}" for k, w in (("empty", "empty href"), ("javascript", "javascript: href")) if n.get(k)]
            items.append(Item(p["url"], ", ".join(parts), "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


_TEL_OK = re.compile(r"^\+?[\d\s().\-]+(?:(?:;ext=|;|,|\s*(?:ext\.?|x)\s*)[\d#*]+)?$", re.I)
_MAIL_OK = re.compile(r"^[^@\s,;<>()]+@[^@\s,;<>()]+\.[^@\s,;<>()]{2,}$")


def _contact_bad(href):
    """-> why a tel:/mailto: link is not a usable address, or ''."""
    sc, _, rest = href.partition(":")
    rest = unquote(rest).strip()
    if sc.lower() == "tel":
        num = rest.split("?")[0]
        digits = re.sub(r"\D", "", num.split(";")[0])
        if not digits:
            return "tel: link with no number"
        if not _TEL_OK.match(num):
            return f"tel: number with letters or odd characters ({num[:30]})"
        if len(digits) < 3 or len(digits) > 15:
            return f"tel: number with {len(digits)} digits ({num[:30]})"
        return ""
    addr, q, _ = rest.partition("?")
    if not addr.strip():
        return "" if q else "mailto: link with no address"   # mailto:?subject=..&body=.. is a share link
    bad = [a.strip() for a in addr.split(",") if a.strip() and not _MAIL_OK.match(a.strip())]
    return f"mailto: address not valid ({bad[0][:40]})" if bad else ""


@rule(id="lk-contact-link-format", category=CAT,
      name="Email and phone links that do not work",
      checks="Every mailto: and tel: link: an email address that is not an address (no @, no domain, spaces) is a "
             "problem; a tel: number with no digits, letters, or fewer than 3 or more than 15 digits (the "
             "international maximum) is a warning. A mailto: with no address but a subject (a share link) is fine.",
      why="Tapping a broken email or phone link does nothing, so a visitor who wanted to reach you gives up.",
      fix="Write mailto:name@example.com and tel:+15125550100 (digits, with the country code).",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Check 9 (contact integrity, live sample) judges phone numbers further (area codes, numbers "
                      "shown but not linked); phone problems here are warnings so they do not ship twice.")
def r_contact_links(ctx):
    need5(ctx, "contact_links")
    pages = [p for p in sources(ctx) if p.get("contact_links")]
    items = []
    for p in pages:
        whys = [(h["href"], _contact_bad(h.get("href") or "")) for h in p.get("contact_links") or []]
        mail = [w for h, w in whys if w.startswith("mailto")]
        tel = [w for h, w in whys if w.startswith("tel")]
        if mail:
            items.append(Item(p["url"], "; ".join(dict.fromkeys(mail))[:200]))
        elif tel:
            items.append(Item(p["url"], "; ".join(dict.fromkeys(tel))[:200], "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


def _real_redirect(r):
    """check 15's test: a redirect whose path, query, scheme or bare host changes (slash-only is not a hop)."""
    if not r.get("redirected"):
        return False
    a, b = urlsplit((r.get("url") or "").split("#")[0]), urlsplit((r.get("final_url") or "").split("#")[0])
    return not ((a.path.rstrip("/") or "/") == (b.path.rstrip("/") or "/") and a.query == b.query
                and (a.hostname or "").replace("www.", "") == (b.hostname or "").replace("www.", "")
                and a.scheme == b.scheme)


@rule(id="lk-link-to-redirect", category=CAT,
      name="Links to addresses that redirect",
      checks="Links on crawled pages to addresses on this site that the crawl saw redirect: one hop is a warning, "
             "two or more hops (a chain) a problem. A redirect that only adds or removes a trailing slash or www is "
             "lk-link-to-slash-or-host-redirect's.",
      why="Every click and every Google visit pays an extra round trip, and a chain may be cut short.",
      fix="Change each link to the final address.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="check 15 (internal links pointing at redirects, the template-wide pattern) and check 6 (links to "
               "the other www form)",
      false_positives="Login, account, cart and search addresses, and redirects that hand over to another site, are "
                      "by design and left out. Language "
                      "redirects that depend on the visitor are counted; read the target.")
def r_link_to_redirect(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        one, chain = [], []
        for l in links_of(p):
            href = l["href"].split("#")[0]
            r = ctx.row(href) if on_site(ctx, href) and not ctx.hidden_on_purpose(href) else None
            if not r or not _real_redirect(r) or not on_site(ctx, r.get("final_url") or ""):
                continue                               # a hand-off to another site (login, payment) is by design
            hops = len(r.get("redirect_hops") or []) or 1
            (chain if hops >= 2 else one).append(f"{href[:80]} -> {str(r.get('final_url'))[:80]} ({hops} hop{'s' if hops > 1 else ''})")
        if chain:
            items.append(Item(p["url"], f"{len(set(chain))} link(s) into redirect chains, e.g. {sorted(set(chain))[0]}"))
        elif one:
            items.append(Item(p["url"], f"{len(set(one))} link(s) to redirects, e.g. {sorted(set(one))[0]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


def _slash_or_host_only(r):
    """-> what a redirect changed ('slash added', 'www removed' ...) when the crawl recorded a real
    network hop (redirect_hops not empty) and the address changed only by a trailing slash and/or www; else None.
    A row whose address differs from its final address only as text, with no hop, is the crawler's own
    normalisation and is never counted. The same changes are what _real_redirect leaves out."""
    if not isinstance(r.get("redirect_hops"), list) or not r["redirect_hops"] or _real_redirect(r):
        return None
    a, b = urlsplit((r.get("url") or "").split("#")[0]), urlsplit((r.get("final_url") or "").split("#")[0])
    what = []
    pa, pb = a.path or "/", b.path or "/"
    if pa != pb:
        what.append("slash added" if pb.endswith("/") and not pa.endswith("/") else "slash removed")
    ha, hb = (a.hostname or "").lower(), (b.hostname or "").lower()
    if ha != hb:
        what.append("www added" if hb.startswith("www.") else "www removed")
    return " and ".join(what) or None


@rule(id="lk-link-to-slash-or-host-redirect", category=CAT,
      name="Links, sitemap entries and canonicals that redirect only to add or remove a slash or www",
      checks="Internal links, sitemap entries and canonical tags that point at an address the server answers with a "
             "real redirect (301, 302, 307 or 308) that only adds or removes a trailing slash or www. Only redirects "
             "the crawl received count; two spellings the crawler treats as one address without any request are not "
             "counted. One item per redirecting address, with the number of pages linking to it. A problem when a "
             "sitemap entry or a canonical tag points at it, or when it is linked 10 or more times (a menu or "
             "footer link); otherwise a warning.",
      why="These links point at a form of the address that the server redirects. Search and AI crawlers keep "
          "requesting the redirecting form, so many of their visits are spent on redirects instead of your pages.",
      fix="Change links, the sitemap and canonical tags to the exact address the server answers with (same trailing "
          "slash, same www form, https).",
      needs="crawl", audience="client", scope="site", max_severity="medium",
      false_positives="A campaign or tracking address that redirects to the clean page on purpose is fine when the "
                      "site's own pages do not link it. Login, cart and account addresses are left out. A host-only "
                      "link item is left to check 6 (links to the other www form) when that check measured.")
def r_link_to_slash_or_host_redirect(ctx):
    if not any(isinstance(p.get("redirect_hops"), list) for p in pages_(ctx)):
        raise NotMeasured("this crawl did not record redirect hops")
    found, checked = {}, set()

    def hit(addr, src_kind, src=None):
        if not addr or not on_site(ctx, addr) or ctx.hidden_on_purpose(addr):
            return
        r = ctx.row(addr)
        if not r:
            return
        checked.add(url_key(addr))
        what = _slash_or_host_only(r)
        if not what:
            return
        e = found.setdefault(url_key(r["url"]), {"url": r["url"], "final": r.get("final_url") or "", "what": what,
                                                  "pages": set(), "links": 0, "sitemap": False, "canon": set()})
        if src_kind == "link":
            e["links"] += 1
            e["pages"].add(src)
        elif src_kind == "canonical":
            e["canon"].add(src)
        else:
            e["sitemap"] = True

    for p in sources(ctx):
        for l in links_of(p):
            hit(l["href"].split("#")[0], "link", p["url"])
    if ctx.sitemap is not None:
        for loc in ctx.sitemap.urls:
            hit(loc.split("#")[0], "sitemap")
    for p in html_(ctx):
        c = ctx.canonical_of(p)
        if c:
            hit(c, "canonical", p["url"])
    items, touched = [], set()
    for k in sorted(found):
        e = found[k]
        bits = []
        kinds = {k for k, on in (("link", e["links"]), ("sitemap", e["sitemap"]), ("canonical", e["canon"])) if on}
        if e["links"]:
            bits.append(f"linked {e['links']} time(s) from {len(e['pages'])} page(s)")
        if e["sitemap"]:
            bits.append("listed in the sitemap")
        if e["canon"]:
            bits.append(f"the canonical of {len(e['canon'])} page(s)")
        fail = e["sitemap"] or bool(e["canon"]) or e["links"] >= 10
        touched |= e["pages"] | e["canon"]
        # an existing check ships the item when it measured: a canonical that redirects is check 2b's, a sitemap
        # entry on the other www form check 13's host test, a link to the other www form check 6's
        cov = ("2b" if kinds == {"canonical"} else
               "13:host" if kinds == {"sitemap"} and "www" in e["what"] else
               "6" if kinds == {"link"} and "www" in e["what"] else None)
        items.append(Item(e["url"], f"{e['what']} (-> {str(e['final'])[:90]}); " + "; ".join(bits),
                          "fail" if fail else "warn", covered_by=cov))
    return Outcome(len(checked), items, pages_affected=len(touched))


_LOOP_HOST = re.compile(r"^(localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[?::1\]?)$|\.(localhost|local|test|invalid)$", re.I)
_DEV_PORTS = {3000, 3001, 4200, 5000, 5173, 5500, 8000, 8080, 8081, 8888, 9000}


def _loopback(ctx, href):
    try:
        s = urlsplit(href)
        h, port = (s.hostname or ""), s.port
    except ValueError:
        return ""
    if _LOOP_HOST.search(h):
        return f"{h}{':' + str(port) if port else ''}"
    if port in _DEV_PORTS and on_site(ctx, href):
        return f"{h}:{port}"
    return ""


@rule(id="lk-localhost", category=CAT,
      name="Links to a developer's own computer",
      checks="Links to localhost, 127.0.0.1, 0.0.0.0, ::1, .local and .test hosts, or to this site on a "
             "development port (:3000, :8080, :5173 ...).",
      why="These addresses only work on the developer's machine: visitors and Google get an error.",
      fix="Replace them with the live site's address (or a path starting with /).",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="check 10 (malformed hrefs: loopback, test and staging hosts, on a live sample)",
      false_positives="Staging subdomains of the site are left to check 10.")
def r_localhost(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        hits = [l["href"] for l in links_of(p) + links_of(p, "external_links") if _loopback(ctx, l["href"])]
        if hits:
            items.append(Item(p["url"], f"{len(hits)} link(s), e.g. {hits[0][:90]}"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-local-file-ref", category=CAT,
      name="Links and images that point at a file on someone's computer",
      checks="href, src, srcset, poster and data-src values that name a file on a computer: file:, a drive letter "
             "(C:\\ or C:/), /Users/<name>/Desktop, Documents or Downloads, /home/<name>/... or a web server's folder.",
      why="The file exists only on that computer: visitors see a broken link or a missing image.",
      fix="Upload the file to the site and use its web address.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A site whose own pages live under /Users/<name>/Documents/ would match; such paths are rare "
                      "and the note shows the value.")
def r_local_file(ctx):
    need5(ctx, "local_file_refs")
    pages = sources(ctx)
    items = [Item(p["url"], f"{p['local_file_refs'][0]['attr']}=\"{p['local_file_refs'][0]['value'][:90]}\""
                  + (f" and {len(p['local_file_refs']) - 1} more" if len(p["local_file_refs"]) > 1 else ""))
             for p in pages if p.get("local_file_refs")]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-broken-fragment", category=CAT,
      name="Jump links to a spot on the page that does not exist",
      checks="Links to a #name on the same page where no element carries that id (or <a name>). '#', '#top', "
             "'#!...', '#/...' and fragments holding = or & are not judged.",
      why="The click does nothing, and Google cannot use the jump link for the page's sections.",
      fix="Give the target element the matching id, or correct the link.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Ids added by JavaScript (tabs, accordions, sliders) are not in the code we read. A warning.")
def r_broken_fragment(ctx):
    need5(ctx, "fragment_links")
    pages = [p for p in sources(ctx) if (p.get("fragment_links") or {}).get("n")]
    items = [Item(p["url"], "no element for #" + ", #".join(p["fragment_links"]["missing"][:4]), "warn")
             for p in pages if p["fragment_links"].get("missing")]
    return Outcome(len(pages), items, population=len(html_(ctx)))


_ONCLICK_NEVER = {"button", "input", "p", "li"}       # Google never fetched an onclick address on these
_ONCLICK_SOMETIMES = {"span", "div", "td", "a"}       # Google fetched these; crawlers that do not run scripts did not
_API_PATH = re.compile(r"/api/", re.I)


def page_like(u):
    """An address that can be a page: not an image, media, font, PDF, script, stylesheet, JSON or XML
    file and not a CMS, API or CDN endpoint (crawl_transport.NON_PAGE_SOURCE_RE, plus /api/). Same test as
    full-extract.py page_like, which keeps the others out of click_attr_urls (click_attr_other)."""
    path = re.sub(r"^(?:[a-z][a-z0-9+.-]*:)?//[^/?#]*", "", str(u or "").strip(), flags=re.I)
    return _tx.is_page_source(path) and not _API_PATH.search(path.split("?")[0].split("#")[0])


@rule(id="lk-onclick-navigation", category=CAT,
      name="Pages reached only through click handlers, not plain links",
      checks="Pages of this site that no crawled page links to with a normal <a href>, reached only through a click "
             "control: an element whose onclick sends the browser to the address (location.href = ..., "
             "window.open(...)) and has no working href, or an address held for a script in data-href, data-url, "
             "data-link or a button's value. Only addresses that can be pages count (files such as images, PDFs, "
             "scripts or JSON, and CMS, API or CDN endpoints, are left out). Graded by the carrier: an onclick on a "
             "button, input, p or li, or an address only in data-href, data-url, data-link or a button value, is a "
             "problem; an onclick on a span, div, td, an a without a real href or another element is a warning. A "
             "script click to a page that is also linked normally, or to another site, is not listed.",
      why="Search engines do not click. Google fetches an address written in an onclick on some elements (span, div, "
          "td, an a without href) but never on a button, input, p or li, and no crawler fetches an address held "
          "only in data-href, data-url or a button value. Crawlers that do not run scripts, some AI crawlers among them, "
          "fetch none of them.",
      fix="Make each such control an ordinary link (<a href=\"/page\">), or add an ordinary link to the same page in "
          "the menu or the page text; keep onclick for behaviour.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="On a capped crawl the normal link may sit on a page the crawl did not reach: such items are "
                      "warnings. A value attribute holding a site address that is not navigation (a form default) can "
                      "be listed: read the element. Login, cart and account addresses are meant to stay out of search "
                      "and are left out. The crawl keeps the first 10 onclick controls of a page (the note says when "
                      "a page had more). The grading by element follows what Google fetches today and can change. Not "
                      "measured on crawls made before extract schema 9 (they did not record data-href, data-url or "
                      "button values).")
def r_onclick(ctx):
    need5(ctx, "onclick_nav")
    rows = html_(ctx) or ctx.pages
    if not rows or not any("click_attr_urls" in p for p in rows):
        raise NotMeasured("this crawl did not record click_attr_urls (made before extract schema 9)")
    pages = sources(ctx)
    items = []
    for p in pages:
        fails, warns = [], []
        carriers = [(o.get("tag"), "onclick", o.get("target")) for o in p.get("onclick_nav") or []]
        carriers += [(o.get("tag"), o.get("attr"), o.get("target")) for o in p.get("click_attr_urls") or []]
        for tag, attr, target in carriers:
            try:
                t = urljoin(p.get("final_url") or p["url"], target or "").split("#")[0]
            except ValueError:
                continue
            if not on_site(ctx, t) or not page_like(t) or ctx.inlinks.get(url_key(t)) \
                    or strip_slash_key(t) in self_keys(p) or ctx.hidden_on_purpose(t):
                continue
            tag = str(tag or "").lower()
            desc = f"<{tag}> onclick -> {t[:80]}" if attr == "onclick" else f"<{tag} {attr}> -> {t[:80]}"
            (warns if attr == "onclick" and tag not in _ONCLICK_NEVER else fails).append(desc)
        if fails or warns:
            ex = (fails or warns)[0]
            kinds = []
            if fails:
                kinds.append(f"{len(set(fails))} on controls no search engine follows")
            if warns:
                kinds.append(f"{len(set(warns))} in onclick on elements Google may follow, AI crawlers do not")
            note = (f"{len(set(fails + warns))} page(s) reached only by a click handler ({'; '.join(kinds)}), "
                    f"e.g. {ex}" + (f" ({ctx.capped_why})" if ctx.capped else ""))
            items.append(Item(p["url"], note, "warn" if (ctx.capped or not fails) else "fail"))
    # the crawl keeps the first 10 onclick and 30 data-address controls of a page (onclick_nav_n, click_attr_urls_n
    # count them all): say when some were not judged
    cut = sum(1 for p in pages if _more(p, "onclick_nav") or _more(p, "click_attr_urls"))
    return Outcome(len(pages), items, population=len(html_(ctx)),
                   note=f"{cut} page(s) have more click controls than the crawl recorded; only the recorded ones "
                        f"were judged" if cut else "")


def _more(p, field):
    n = p.get(field + "_n")
    return isinstance(n, int) and n > len(p.get(field) or [])


_APP_SCHEMES = {"sms", "mms", "whatsapp", "skype", "viber", "tg", "facetime", "facetime-audio", "callto", "fax",
                "geo", "maps", "webcal", "itms-apps", "itms-services", "market", "waze", "comgooglemaps", "zoommtg",
                "zoomus", "msteams", "slack", "spotify", "fb-messenger", "signal", "sgnl", "ms-word", "ms-excel",
                "ms-powerpoint", "bitcoin", "ethereum", "lightning", "magnet", "steam", "discord", "teams",
                "x-apple-data-detectors"}


@rule(id="lk-non-http-link", category=CAT,
      name="Links that use another protocol than the web",
      checks="<a href> values with a protocol other than http, https, tel, mailto or javascript: ftp:, data:, "
             "intent:, chrome:, about: and the like. App links that are normal on business sites (sms:, whatsapp:, "
             "skype:, geo:, maps:, webcal: ...) and file: (the local-file rule's) are not counted.",
      why="Browsers hand these to another program or refuse them; Google cannot follow them.",
      fix="Link to a web address, unless the other protocol is what you want.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Some are deliberate (an ftp download). A warning.")
def r_non_http(ctx):
    need5(ctx, "href_odd")
    pages = sources(ctx)
    items = []
    for p in pages:
        odd = [x["href"] for x in p.get("href_odd") or [] if x.get("kind") == "scheme"
               and x["href"].split(":", 1)[0].lower() not in _APP_SCHEMES | {"file"}]
        if odd:
            items.append(Item(p["url"], f"{len(odd)} link(s), e.g. {odd[0][:80]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-inbound-all-nofollow", category=CAT,
      name="Pages whose every internal link carries nofollow or sponsored",
      checks="Indexable pages (not the home page, not login, cart or search) that other crawled pages link to, "
             "where every one of those links carries rel=nofollow, or rel=sponsored on a link to a page of this site "
             "(rel=sponsored on affiliate and paid links that leave the site, such as /out/ or /go/ addresses, and "
             "rel=ugc are not counted).",
      why="Google does not follow internal links marked nofollow or sponsored, and some AI crawlers skip nofollow "
          "links, so the page gets no help from the rest of the site and may not be found at all.",
      fix="Remove rel=nofollow from links to pages you want found, and rel=sponsored where it sits on a plain link "
          "between your own pages. Keep rel=sponsored on affiliate and paid links: it is the right mark there.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Not measured on a capped crawl: a followed link may sit on a page we did not reach. Pages no "
                      "crawled page links to are the sitemap-only rule's.")
def r_in_all_nofollow(ctx):
    need_full_crawl(ctx)
    pages = targets(ctx)
    items = []
    for p in pages:
        e = edges_to(ctx, p)
        if e and all(x["nofollow"] for x in e.values()):
            items.append(Item(p["url"], f"all {len(e)} linking page(s) use nofollow or sponsored, e.g. {sorted(e)[0]}"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-inbound-no-equity", category=CAT,
      name="Pages linked only from pages that name another page as their main version",
      checks="Indexable pages whose every followed internal link comes from pages whose canonical names a "
             "different address (copies). Pages whose links are all nofollow are the rule above's.",
      why="Google keeps the main versions and visits the copies less, so these pages depend on links Google "
          "rarely reads.",
      fix="Link to these pages from main-version pages (menus, hub pages, related posts).",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Not measured on a capped crawl. A warning: Google may still follow links on copies.")
def r_in_no_equity(ctx):
    need_full_crawl(ctx)
    pages = targets(ctx)
    items = []
    for p in pages:
        e = edges_to(ctx, p)
        fol = [s for s, x in e.items() if not x["nofollow"]]
        if fol and all(e[s]["canonical_elsewhere"] for s in fol):
            items.append(Item(p["url"], f"its {len(fol)} followed link(s) are on copies, e.g. {sorted(fol)[0]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-inbound-generic-anchor", category=CAT,
      name="Pages every link calls 'click here' or 'read more'",
      checks="Indexable pages whose every followed internal link has generic text ('click here', 'read more', "
             "'learn more', 'here', one character) or no text at all (an image link without alt text).",
      why="Link text tells Google what the linked page is about; when every link says 'read more', it learns "
          "nothing.",
      fix="Make at least one link to each page say what the page is (for example 'roof repair prices').",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Not measured on a capped crawl or before extract schema 5 (image link alt text). A warning.")
def r_in_generic(ctx):
    need5(ctx, "href_odd")
    need_full_crawl(ctx)
    pages = targets(ctx)
    items = []
    for p in pages:
        fol = [x for x in edges_to(ctx, p).values() if not x["nofollow"]]
        if fol and all(generic_text(t) for x in fol for t in x["texts"]):
            t = sorted({t or "(no text)" for x in fol for t in x["texts"]})
            items.append(Item(p["url"], f"{len(fol)} link(s), all generic: " + ", ".join(f"'{x[:30]}'" for x in t[:3]),
                              "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


_UGC = re.compile(r"/(comments?|forums?|discussion|users?|profiles?|members?|reviews?|login|log-in|signin|sign-in|"
                  r"register|signup|sign-up|account|my-account|cart|checkout|wp-login\.php|feed)(/|$|\?)|[?&]replytocom=",
                  re.I)


@rule(id="lk-nofollow-internal", category=CAT,
      name="Internal links that carry nofollow or sponsored",
      checks="Links to pages of this site with rel=nofollow, or with rel=sponsored when the target is a page of this "
             "site (rel=sponsored on affiliate and paid links that leave the site through /out/, /go/, /recommends/, "
             "/refer/, /aff/ or /link/ addresses or a redirect to another site is the right mark and is not counted; "
             "rel=ugc is not counted). Links to "
             "login, account, cart, checkout, comment, forum, user and review addresses are left out (nofollow is "
             "normal there).",
      why="Google does not follow your own links marked nofollow or sponsored, and some AI crawlers skip nofollow "
          "links, so pages linked only that way may never be crawled.",
      fix="Remove rel=nofollow from links to your own pages, and rel=sponsored where it sits on a plain link between "
          "your own pages. Keep rel=sponsored on affiliate and paid links: it is the right mark there.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A warning; a whole page left without followed links is lk-inbound-all-nofollow.")
def r_nofollow_internal(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        nf = [l["href"] for l in links_of(p) if nofollow(l, ctx) and on_site(ctx, l["href"])
              and not _UGC.search(urlsplit(l["href"]).path + ("?" + urlsplit(l["href"]).query if urlsplit(l["href"]).query else ""))
              and not ctx.hidden_on_purpose(l["href"]) and not cf_email(l["href"])]
        if nf:
            items.append(Item(p["url"], f"{len(nf)} nofollow or sponsored link(s) to own pages, e.g. {nf[0][:90]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


# ================================================================================================= operator
_PAID = re.compile(r"\b(sponsor(?:ed|s)?|advertisement|paid (?:link|post|partner(?:ship)?)|affiliate link)\b", re.I)


@rule(id="lk-paid-link-unmarked", category=CAT,
      name="Links to other sites that look paid but are not marked",
      checks="External links whose text says sponsor(ed), advertisement, paid link/post/partner or affiliate link and "
             "whose rel has neither "
             "sponsored nor nofollow. (nofollow on internal links is lk-nofollow-internal.)",
      why="Google asks for rel=sponsored on paid links.",
      fix="Add rel=\"sponsored\" to paid links.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a word in the link text does not prove the link was paid for.")
def r_paid_link(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        hits = [l["href"] for l in links_of(p, "external_links")
                if _PAID.search(l.get("anchor") or "") and not {"sponsored", "nofollow"} & set(str(l.get("rel") or "").lower().split())]
        if hits:
            items.append(Item(p["url"], f"{len(hits)} link(s), e.g. {hits[0][:90]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-generic-anchor", category=CAT,
      name="Links with generic text ('click here', 'read more')",
      checks="Internal links whose text is a generic phrase ('click here', 'read more', 'learn more', 'here').",
      why="Descriptive link text helps visitors and Google understand the target.",
      fix="Say what the linked page is in the link text.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: 'Read more' under a post title is normal and fires on most blogs; the client "
                      "rule is lk-inbound-generic-anchor (a page that EVERY link describes generically). Pager "
                      "numbers (1, 2, 3) are not counted.")
def r_generic_anchor(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        g = [l.get("anchor") for l in links_of(p) if (l.get("anchor") or "").strip() and generic_text(l.get("anchor"))
             and not (l.get("anchor") or "").strip().isdigit()]          # pager numbers (1 2 3) are not prose
        if g:
            items.append(Item(p["url"], f"{len(g)} link(s), e.g. '{g[0][:30]}'", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-click-depth", category=CAT,
      name="Pages more than 3 clicks from the home page",
      checks="Shortest path from the home page through <a href> links of crawled pages (redirects followed): more "
             "than 3 clicks is listed. Pages no path reaches are the sitemap-only rule's.",
      why="Deep pages are found and revisited later.",
      fix="Link important pages from the menu, hub pages or the home page.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 3-click line is a convention, not a search engine's limit. Not measured on "
                      "a capped crawl.")
def r_click_depth(ctx):
    need_full_crawl(ctx)
    if not ctx.home:
        raise NotMeasured("the crawl has no home page row")
    fwd = defaultdict(set)
    for p in sources(ctx):
        k = url_key(p.get("final_url") or p["url"])
        for l in links_of(p):
            r = ctx.page(l["href"].split("#")[0])
            if r is not None:
                fwd[k].add(url_key(r.get("final_url") or r["url"]))
    start = url_key(ctx.home.get("final_url") or ctx.home["url"])
    depth, front = {start: 0}, [start]
    while front:
        nxt = []
        for k in front:
            for t in fwd.get(k, ()):
                if t not in depth:
                    depth[t] = depth[k] + 1
                    nxt.append(t)
        front = nxt
    pages = [p for p in html_(ctx) if not ctx.noindex(p) and url_key(p.get("final_url") or p["url"]) in depth]
    items = [Item(p["url"], f"{depth[url_key(p.get('final_url') or p['url'])]} clicks", "warn") for p in pages
             if depth[url_key(p.get("final_url") or p["url"])] > 3]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-many-external-links", category=CAT,
      name="Pages with more than 100 links to other sites",
      checks="Pages with more than 100 external <a href> links.",
      why="A page made mostly of outgoing links can look like a link list.",
      fix="Keep the links that help the visitor.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the line of 100 is a convention, not a limit; directories and resource pages are "
                      "made of links on purpose.")
def r_many_external(ctx):
    pages = sources(ctx)
    items = [Item(p["url"], f"{len(links_of(p, 'external_links'))} external links", "warn") for p in pages
             if len(links_of(p, "external_links")) > 100]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-too-many-links", category=CAT,
      name="Pages with more than 100 links",
      checks="All <a href> links on the page (internal and external): more than 100 is a warning, more than 300 a "
             "problem in the operator file.",
      why="Very long link lists dilute what each link passes on and are hard to use.",
      fix="Trim menus and footers to the links visitors use.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the lines of 100 and 300 are conventions; Google has no link limit.")
def r_too_many_links(ctx):
    pages = sources(ctx)
    items = []
    for p in pages:
        n = len(links_of(p)) + len(links_of(p, "external_links"))
        if n > 100:
            items.append(Item(p["url"], f"{n} links", "fail" if n > 300 else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-href-whitespace", category=CAT,
      name="Link addresses with spaces before or after them",
      checks="<a href> values with leading or trailing spaces.",
      why="Untidy code; browsers and Google strip the spaces and follow the link.",
      fix="Trim the spaces in the template.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: browsers trim the spaces, so the link works.")
def r_href_ws(ctx):
    need5(ctx, "href_odd_n")
    pages = sources(ctx)
    items = [Item(p["url"], f"{p['href_odd_n']['whitespace']} link(s)", "warn") for p in pages
             if (p.get("href_odd_n") or {}).get("whitespace")]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-inbound-mixed-follow", category=CAT,
      name="Pages linked both with and without nofollow",
      checks="Indexable pages that some crawled pages link to normally and others with rel=nofollow.",
      why="Mixed signals usually mean a template adds nofollow by accident.",
      fix="Decide whether links to the page should be nofollow and apply it everywhere.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a followed link is enough for Google. Not measured on a capped crawl.")
def r_in_mixed(ctx):
    need_full_crawl(ctx)
    pages = targets(ctx)
    items = []
    for p in pages:
        e = edges_to(ctx, p)
        nf = [s for s, x in e.items() if x["nofollow"]]
        if nf and len(nf) < len(e):
            items.append(Item(p["url"], f"{len(nf)} of {len(e)} linking pages use nofollow, e.g. {sorted(nf)[0]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-single-inbound", category=CAT,
      name="Pages with one followed internal link",
      checks="Indexable pages (not the home page) that exactly one crawled page links to with a followed link.",
      why="One link is a thin path in; if it goes, the page is orphaned.",
      fix="Link the page from a second relevant page.",
      needs="crawl", audience="operator", max_severity="low",
      overlaps=None,
      false_positives="Operator only: 'one link' is a lead, not a limit. interlink-map.py lists weak "
                      "pages (1-2 links) in linkmap.html. Not measured on a capped crawl.")
def r_single_inbound(ctx):
    need_full_crawl(ctx)
    pages = targets(ctx)
    items = []
    for p in pages:
        fol = [s for s, x in edges_to(ctx, p).items() if not x["nofollow"]]
        if len(fol) == 1:
            items.append(Item(p["url"], f"only from {fol[0]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="lk-inbound-nav-only", category=CAT,
      name="Pages linked only from the menu, header or footer",
      checks="Indexable pages whose every internal link sits in the site header, footer or menu (the pos the crawl "
             "recorded per link), none in page text.",
      why="Links in page text tell Google more about a page than menu links repeated on every page.",
      fix="Link the page from the text of a related page.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice, not a fault; interlink-map.py shows menu and in-text links apart. Not "
                      "measured on a capped crawl or on crawls that did not record where a link sits.")
def r_in_nav_only(ctx):
    need_full_crawl(ctx)
    if not any("pos" in l for p in sources(ctx) for l in links_of(p)):
        raise NotMeasured("this crawl did not record where each link sits (header, footer, body)")
    pages = targets(ctx)
    items = []
    for p in pages:
        e = edges_to(ctx, p)
        if e and not any(x["body"] for x in e.values()):
            items.append(Item(p["url"], f"{len(e)} linking page(s), all in the header, footer or menu", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


# ---- client finding titles: (one, many); {n} = the number of listed items ---------------------------
CLIENT_TITLES = {
    "lk-broken-internal": ("1 page links to an address on your site that does not exist",
                           "{n} pages link to addresses on your site that do not exist"),
    "lk-external-dead": ("1 page links to a page on another website that is gone",
                         "{n} pages link to pages on other websites that are gone"),
    "lk-no-internal-links": ("1 page has no link to any other page of your site",
                             "{n} pages have no link to any other page of your site"),
    "lk-http-link-on-https": ("1 secure page links to insecure http:// addresses of your own site",
                              "{n} secure pages link to insecure http:// addresses of your own site"),
    "lk-invalid-href": ("1 page has links whose address is broken", "{n} pages have links whose address is broken"),
    "lk-contact-link-format": ("1 page has an email link that does not work",
                               "{n} pages have email links that do not work"),
    "lk-link-to-redirect": ("1 page links into chains of redirects", "{n} pages link into chains of redirects"),
    "lk-localhost": ("1 page links to a developer's own computer", "{n} pages link to a developer's own computer"),
    "lk-local-file-ref": ("1 page points at a file on someone's computer",
                          "{n} pages point at files on someone's computer"),
    "lk-onclick-navigation": ("1 page reaches other pages only through click handlers, not plain links",
                              "{n} pages reach other pages only through click handlers, not plain links"),
    "lk-link-to-slash-or-host-redirect": ("1 address your pages, sitemap or canonical tags point at redirects just "
                                          "to add or remove a slash or www",
                                          "{n} addresses your pages, sitemap or canonical tags point at redirect just "
                                          "to add or remove a slash or www"),
    "lk-inbound-all-nofollow": ("1 page is linked from your site only with nofollow or sponsored links",
                                "{n} pages are linked from your site only with nofollow or sponsored links"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
