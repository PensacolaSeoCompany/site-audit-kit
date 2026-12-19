"""The crawl, read once for every rule.

Ctx(crawl) indexes the crawl record (reports/<slug>-full.json, read with crawl_io.load_crawl):
  pages           every row
  html            HTML rows that answered 200 and were not redirected (the pages a rule judges)
  by_key          url_key(url) -> row, and url_key(final_url) -> row for 200 destinations
  robots          rules.robots.Robots or None (with robots_why) when the crawl did not record it
  sitemap         Sitemap view or None (with sitemap_why)
  inlinks         url_key(target) -> [source page urls] from <a href> links of real pages
  kept_out        addresses the crawl found and did not fetch because robots.txt forbids them to this audit (the
                  crawl's robots_disallowed list): never rows, never a fault by themselves
Helpers decide noindex, canonical target, pagination shape, same host, in one place, so two rules
never disagree about what a word means.
"""
import os
import re
import sys
from collections import defaultdict
from urllib.parse import urljoin, urlsplit, parse_qsl

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import crawl_transport as _tx          # url_key, robots_noindex, NON_PAGE_SOURCE_RE (one definition each)
import site_identity as _si            # is_hidden_on_purpose (login, cart, search ... noindex on purpose)
from rules.robots import Robots

url_key = _tx.url_key

# Paginated address shapes (their list: ?page=N ?p=N ?pg=N ?offset=N ?start=N ?paged=N /page/N; plus
# WordPress' /page/N/ and a trailing -N? no: a trailing number is too often a product id).
PAGE_PARAM = re.compile(r"^(page|p|pg|paged|offset|start|_paged|pagenum|page_no)$", re.I)
PAGE_PATH = re.compile(r"/page/(\d+)/?$", re.I)
LLMS_TXT = re.compile(r"/llms(-full)?\.txt$", re.I)   # never judged: listing it is intentional

# JSON-LD types Google shows as rich results (search gallery, 2026). A noindexed page cannot show them.
RICH_TYPES = {"Product", "ProductGroup", "Recipe", "FAQPage", "HowTo", "Event", "JobPosting", "Course",
              "Review", "VideoObject", "QAPage", "SoftwareApplication", "Book", "Dataset", "Movie",
              "EmployerAggregateRating", "ClaimReview", "Article", "NewsArticle", "BlogPosting",
              "ProfilePage", "DiscussionForumPosting", "Vehicle"}
# Not counted: Organization, LocalBusiness, WebSite, WebPage, BreadcrumbList, ImageObject. Site templates put
# them on every page (logins and tag archives included), so they say nothing about a page's own rich result.


def bare_host(u):
    h = (urlsplit(u or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def strip_slash_key(u):
    """url_key with the trailing slash and www. dropped: 'the same page' for sitemap/canonical comparisons
    where check 12/13 already report www and slash form drift."""
    k = url_key(u)
    k = re.sub(r"^(https?://)www\.", r"\1", k)
    k = re.sub(r"^https?://", "//", k)
    p = urlsplit("http:" + k)
    path = p.path.rstrip("/") or "/"
    return f"//{p.netloc}{path}" + (f"?{p.query}" if p.query else "")


def page_number(u):
    """-> int page number when the URL has a pagination shape, else None. ?offset=0 / page 1 = 1."""
    p = urlsplit(u or "")
    m = PAGE_PATH.search(p.path or "")
    if m:
        return int(m.group(1))
    for k, v in parse_qsl(p.query, keep_blank_values=True):
        if PAGE_PARAM.match(k) and re.fullmatch(r"\d{1,6}", v or ""):
            return int(v)
    return None


class SitemapView:
    """What the crawl recorded about the sitemaps: per-file rows and every entry (duplicates kept)."""

    def __init__(self, sm):
        self.files = [f for f in (sm.get("files") or []) if isinstance(f, dict)]
        self.entries = {k: [tuple(x) for x in v] for k, v in (sm.get("entries") or {}).items()}
        self.entries_truncated = bool(sm.get("entries_truncated"))
        self.walk = sm.get("walk") or {}
        self.errors = sm.get("errors") or []
        self.truncated = bool(self.walk.get("truncated")) or self.entries_truncated
        self.transient = self.walk.get("transient") or {}
        self.urls = []                       # every page loc, duplicates removed, first-seen order
        self.files_of = defaultdict(list)    # url_key(loc) -> [file urls listing it]
        self.lastmod = {}                    # url_key(loc) -> first lastmod seen
        seen = set()
        for f, ents in self.entries.items():
            for loc, lm in ents:
                if LLMS_TXT.search(loc or ""):
                    continue                 # llms.txt in a sitemap is intentional, never a finding
                k = url_key(loc)
                self.files_of[k].append(f)
                if lm and k not in self.lastmod:
                    self.lastmod[k] = lm
                if k not in seen:
                    seen.add(k)
                    self.urls.append(loc)
        self.keys = seen
        self.loose = {strip_slash_key(u) for u in self.urls}

    @property
    def found(self):
        return bool(self.urls)

    @property
    def complete(self):
        """Every sitemap file was read and every entry kept."""
        return not self.truncated and not self.transient


class Ctx:
    def __init__(self, crawl):
        self.crawl = crawl or {}
        self.pages = [p for p in (self.crawl.get("pages") or []) if isinstance(p, dict) and p.get("url")]
        self.seed = self.crawl.get("seed") or (self.pages[0]["url"] if self.pages else "")
        self.site = bare_host(self.seed) or (self.crawl.get("site") or "")
        self.schema = int(self.crawl.get("extract_schema") or 1)
        self.partial = bool(self.crawl.get("partial"))
        # CAPPED (a crawl that stopped at its 1,000-page limit without recording it once let three link rules
        # pass). Capped = partial, or any budget drop, or pages_crawled reached the recorded max_pages
        # (schema 2), or the crawl did not record its counters at all (unknown, so never "complete").
        sc = self.crawl.get("stage_counters")
        mx = self.crawl.get("max_pages")
        n = self.crawl.get("pages_crawled") or len(self.pages)
        self.capped_why = ""
        if self.partial:
            self.capped_why = "the crawl was stopped by its time limit (partial crawl)"
        elif not isinstance(sc, dict):
            self.capped_why = "this crawl did not record whether it stopped at its page limit"
        elif int(sc.get("stage1.budget") or 0) + int(sc.get("stage1.budget_queued") or 0) > 0:
            self.capped_why = (f"the crawl stopped at its page limit with "
                               f"{int(sc.get('stage1.budget') or 0) + int(sc.get('stage1.budget_queued') or 0):,} "
                               f"addresses left")
        elif isinstance(mx, int) and n >= mx:
            self.capped_why = f"the crawl reached its page limit ({mx:,} pages)"
        self.capped = bool(self.capped_why)
        self.html = [p for p in self.pages if p.get("status") == 200 and not p.get("redirected")
                     and not p.get("non_html") and "html" in str(p.get("content_type") or "html").lower()]
        self.by_url = {}                     # exact: the row fetched at this address (its status, redirect)
        for p in self.pages:
            self.by_url.setdefault(url_key(p["url"]), p)
        self.by_key = dict(self.by_url)      # lenient: also a redirect's 200 destination (its content)
        for p in self.pages:                 # a 200 destination is reachable under its final address too
            if p.get("status") == 200 and p.get("final_url"):
                self.by_key.setdefault(url_key(p["final_url"]), p)
        self.home = self.by_key.get(url_key(self.seed)) or (self.pages[0] if self.pages else None)
        self.sitewide_noindex, self.sitewide_noindex_why = sitewide_noindex(self.crawl)
        # inlinks from <a href> of real pages (not CMS endpoints, not assets), keyed by target
        self.inlinks = defaultdict(list)
        for p in self.pages:
            if p.get("status") != 200 or not _tx.is_page_source(p.get("url"), p.get("content_type")):
                continue
            for l in p.get("internal_links") or []:
                href = (l.get("href") if isinstance(l, dict) else l) or ""
                if href:
                    self.inlinks[url_key(href.split("#")[0])].append(p["url"])
        # robots.txt
        rt = self.crawl.get("robots_txt")
        self.robots, self.robots_why = None, ""
        if not isinstance(rt, dict):
            self.robots_why = "this crawl did not record robots.txt (made before extract schema 2)"
        elif not Robots("", rt.get("status")).known:
            self.robots_why = f"robots.txt could not be read (answer: {rt.get('status') or 'none'})"
        else:
            self.robots = Robots(rt.get("text") or "", rt.get("status"), rt.get("url") or "")
            if rt.get("truncated"):
                self.robots_why = "robots.txt is over 512 KB; only the first 512 KB was read"
        # The audit obeys robots.txt: what it forbids is listed, not fetched (see kept_out above).
        self.kept_out, seen = [], set()
        for r in self.crawl.get("robots_disallowed") or []:
            u = r.get("url") if isinstance(r, dict) else r
            if isinstance(u, str) and u.startswith(("http://", "https://")) and url_key(u) not in seen \
                    and url_key(u) not in self.by_url:
                seen.add(url_key(u))
                self.kept_out.append(u)
        # A page closed to this audit but open to Google can hold links Google sees and we do not: the link picture
        # is then incomplete, as on a capped crawl. (A page closed to Google too hides its links from both.)
        if not self.capped and self.robots is not None:
            n_open = sum(1 for u in self.kept_out_pages() if not self.disallowed(u))
            if n_open:
                self.capped_why = (f"robots.txt keeps this audit, but not Google, out of {n_open:,} "
                                   f"address{'' if n_open == 1 else 'es'}")
                self.capped = True
        # sitemaps
        sm = self.crawl.get("sitemaps")
        self.sitemap, self.sitemap_why = None, ""
        if not isinstance(sm, dict) or sm.get("walk") is None:
            self.sitemap_why = ("this crawl did not record the sitemap files (made before extract schema 2)"
                                if not isinstance(sm, dict) else
                                "the sitemap could not be read during the crawl: " + "; ".join(sm.get("errors") or ["unknown "
                                                                                                                    "error"]))
        else:
            self.sitemap = SitemapView(sm)
            if not self.sitemap.found:
                if self.sitemap.transient:
                    self.sitemap_why = ("the sitemap could not be fetched (" + ", ".join(
                        sorted({str(v) for v in self.sitemap.transient.values()})) + ")")
                else:
                    self.sitemap_why = "no sitemap was found (robots.txt Sitemap lines, /sitemap.xml, /sitemap_index.xml)"

    # ---- one meaning per word ------------------------------------------------------------------
    def has_fields(self, *names):
        """True when the crawl recorded these per-page fields (schema 2 rows carry them)."""
        rows = self.html or self.pages
        return bool(rows) and all(any(n in p for p in rows) for n in names)

    @staticmethod
    def noindex(p):
        if isinstance(p.get("noindex"), bool):
            return p["noindex"]
        return _tx.robots_noindex(p.get("meta_robots") or "")

    @staticmethod
    def hidden_on_purpose(u):
        return _si.is_hidden_on_purpose(u)

    def page(self, u):
        """The row whose CONTENT is at u (requested there, or a redirect that landed there with a 200)."""
        return self.by_key.get(url_key(u))

    def row(self, u):
        """The row fetched AT u: its status and redirect flag belong to u itself."""
        return self.by_url.get(url_key(u))

    def canonical_of(self, p):
        """The page's canonical resolved against its final address, or '' when it declares none."""
        c = (p.get("canonical") or "").strip()
        if not c:
            return ""
        try:
            return urljoin(p.get("final_url") or p["url"], c).split("#")[0]
        except ValueError:
            return ""

    def is_self_canonical(self, p):
        c = self.canonical_of(p)
        return (not c) or url_key(c) in (url_key(p["url"]), url_key(p.get("final_url") or p["url"]))

    def robots_host(self, u):
        """robots.txt was read from the seed's host; it is applied to that host and its www twin only."""
        return bare_host(u) == bare_host(self.robots.url or self.seed) if self.robots else False

    def kept_out_pages(self):
        """The kept-out addresses on the main host that look like pages meant to be found (no files, no CMS
        endpoints, no login, cart or search)."""
        return [u for u in self.kept_out if self.robots_host(u) and not self.hidden_on_purpose(u)
                and _tx.is_page_source(u, None)]

    def disallowed(self, u, agent="googlebot"):
        """-> matched Disallow pattern when robots.txt blocks u for agent, else None. Caller checks robots."""
        ok, pat = self.robots.verdict(u, agent)
        return None if ok else (pat or "?")

    def is_paginated(self, p):
        n = page_number(p["url"])
        return (n is not None and n >= 2) or bool(p.get("rel_prev"))


def sitewide_noindex(crawl):
    """ALWAYS_SERIOUS 'sitewide-noindex': the home page carries noindex, or 90% or more of the HTML pages that
    answered 200 do (pages hidden on purpose and hidden subdomains left out; 3 pages at least). One definition
    for the rules and for check 17 in checks-to-findings.py. -> (bool, why)."""
    pages = [p for p in (crawl or {}).get("pages") or [] if isinstance(p, dict) and p.get("url")]
    seed = (crawl or {}).get("seed") or (pages[0]["url"] if pages else "")
    noi = lambda p: p["noindex"] if isinstance(p.get("noindex"), bool) else _tx.robots_noindex(p.get("meta_robots") or "")
    home = next((p for p in pages if url_key(p["url"]) == url_key(seed)), None)
    if home and home.get("status") == 200 and noi(home):
        return True, "the home page carries noindex"
    hid = _si.hidden_subdomains(crawl, None) if pages else {}
    html = [p for p in pages if p.get("status") == 200 and not p.get("redirected") and not p.get("non_html")
            and "html" in str(p.get("content_type") or "html").lower() and not _si.is_hidden_on_purpose(p["url"])
            and bare_host(p["url"]) not in {bare_host("https://" + h) for h in hid}]
    k = sum(1 for p in html if noi(p))
    if len(html) >= 3 and k / len(html) >= 0.9:
        return True, f"{k} of {len(html)} pages carry noindex"
    return False, ""

