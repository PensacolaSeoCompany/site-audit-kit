#!/usr/bin/env python3
"""sitemap_reader.py — the ONE sitemap parser every stage uses (full-extract, audit-checks,
hack-scan, url-discovery). Built 2026-10-15 after a report said "Your site has no sitemap at all"
about a site whose robots.txt listed /sitemap.xml, a working <sitemapindex> from a WordPress SEO
plugin with 4 child sitemaps: every <loc> was wrapped in CDATA (<loc><![CDATA[https://...]]></loc>)
and each stage's own `<loc>([^<]+)</loc>` regex read nothing. Five stages had five copies of it.

READ-ONLY: GET requests only, through crawl_transport.request (the bot's user agent, paced,
robots.txt obeyed). A sitemap robots.txt forbids is status None: not measured, never "no sitemap".

What it reads:
  * robots.txt `Sitemap:` lines (any case, any order), falling back to /sitemap.xml and
    /sitemap_index.xml when robots names none;
  * <sitemapindex> -> follows the child sitemaps (bounded by max_files / max_urls);
  * <urlset> page <loc>s only (never image:loc / video:*_loc / xhtml:link);
  * RSS 2.0 <item><link> and Atom <entry><link href> sitemaps (Google accepts both);
  * CDATA, XML entities (&amp; in Shopify child URLs), XSL stylesheet processing instructions,
    comments, a BOM or whitespace before the XML declaration;
  * gzip: a .xml.gz file served as application/x-gzip (no Content-Encoding) or a body that
    starts with the gzip magic bytes.
The kind of a file is decided by its ROOT ELEMENT, not by a ".xml" URL suffix (a child named
sitemap.xml.gz is a sitemap; a page URL ending .xml in a urlset is a page).

API:
  robots_sitemaps(robots_text) -> [url, ...]
  roots(base, robots_text) -> robots lines, or [base/sitemap.xml, base/sitemap_index.xml]
  parse(body) -> (kind, [loc, ...])   kind: 'index' | 'urlset' | 'rss' | 'atom' | None
  walk(fetch, roots, max_files=60, max_urls=200000, keep=None) -> Walk
      fetch(url) -> (status, body str|bytes); status None = transport failure. Never raises.
      keep(url) -> bool filters which CHILD sitemaps are followed (e.g. same site only).
"""
import gzip as _gzip
import html as _html
import re as _re
import xml.etree.ElementTree as _ET
import zlib as _zlib

_ROBOTS_RE = _re.compile(r'(?im)^\s*sitemap\s*:\s*(\S+)')
TRANSIENT = (408, 425, 429, 500, 502, 503, 504, 508)


def robots_sitemaps(robots_text):
    out = []
    for u in _ROBOTS_RE.findall(robots_text or ''):
        u = _html.unescape(u.strip())
        if u not in out:
            out.append(u)
    return out


def roots(base, robots_text):
    base = (base or '').rstrip('/')
    return robots_sitemaps(robots_text) or [base + '/sitemap.xml', base + '/sitemap_index.xml']


def to_text(body):
    """bytes|str -> str, un-gzipping on the magic bytes (a header can be absent or wrong)."""
    if body is None:
        return ''
    if isinstance(body, str):
        # a gzip body that was already decoded as text is unrecoverable mojibake; say nothing
        return body
    raw = bytes(body)
    for _ in range(2):                      # a doubly-gzipped body exists in the wild; stop there
        if raw[:2] == b'\x1f\x8b':
            try:
                raw = _gzip.decompress(raw)
                continue
            except Exception:
                try:
                    raw = _zlib.decompress(raw, 16 + _zlib.MAX_WBITS)
                    continue
                except Exception:
                    break
        break
    if raw[:3] == b'\xef\xbb\xbf':
        raw = raw[3:]
    return raw.decode('utf-8', 'replace')


def _local(tag):
    return tag.rsplit('}', 1)[-1].lower() if isinstance(tag, str) else ''


def _clean(u):
    return _html.unescape((u or '').strip())


def _parse_xml(text):
    t = text.lstrip('﻿ \t\r\n')
    root = _ET.fromstring(t.encode('utf-8'))
    kind = _local(root.tag)
    locs = []
    if kind == 'sitemapindex':
        for sm in root:
            if _local(sm.tag) == 'sitemap':
                for c in sm:
                    if _local(c.tag) == 'loc' and (c.text or '').strip():
                        locs.append(_clean(c.text))
        return 'index', locs
    if kind == 'urlset':
        for u in root:
            if _local(u.tag) == 'url':
                for c in u:
                    # only the sitemap-namespace <loc> (or un-namespaced); never image:loc etc.
                    if _local(c.tag) == 'loc' and (c.tag == 'loc' or c.tag.startswith('{http://www.sitemaps.org/')
                                                   or c.tag.startswith('{http://www.google.com/schemas/sitemap/')) \
                            and (c.text or '').strip():
                        locs.append(_clean(c.text))
        return 'urlset', locs
    if kind == 'rss':
        for ch in root:
            if _local(ch.tag) != 'channel':
                continue
            for it in ch:
                if _local(it.tag) != 'item':
                    continue
                for c in it:
                    if c.tag == 'link' and (c.text or '').strip():
                        locs.append(_clean(c.text))
        return 'rss', locs
    if kind == 'feed':
        for e in root:
            if _local(e.tag) != 'entry':
                continue
            for c in e:
                if _local(c.tag) == 'link' and c.get('href') and (c.get('rel') or 'alternate') == 'alternate':
                    locs.append(_clean(c.get('href')))
        return 'atom', locs
    return None, []


_CDATA = r'(?:<!\[CDATA\[\s*(.*?)\s*\]\]>|([^<]*?))'


def _parse_regex(text):
    """Fallback for malformed XML (stray '&', junk before the declaration, truncated files)."""
    body = _re.sub(r'<!--.*?-->', '', text, flags=_re.S)
    m = _re.search(r'<\s*(?:[\w-]+:)?(sitemapindex|urlset|rss|feed)\b', body, _re.I)
    if not m:
        return None, []
    root = m.group(1).lower()
    out = []
    if root in ('sitemapindex', 'urlset'):
        blk = 'sitemap' if root == 'sitemapindex' else 'url'
        for b in _re.findall(rf'<\s*(?:[\w-]+:)?{blk}\b[^>]*>(.*?)</\s*(?:[\w-]+:)?{blk}\s*>', body, _re.S | _re.I):
            lm = _re.search(r'<loc\s*>\s*' + _CDATA + r'\s*</loc\s*>', b, _re.S | _re.I)   # un-prefixed <loc> only
            if lm:
                v = lm.group(1) if lm.group(1) is not None else lm.group(2)
                if v and v.strip():
                    out.append(_clean(v))
        return ('index' if root == 'sitemapindex' else 'urlset'), out
    if root == 'rss':
        for b in _re.findall(r'<item\b[^>]*>(.*?)</item\s*>', body, _re.S | _re.I):
            lm = _re.search(r'<link\s*>\s*' + _CDATA + r'\s*</link\s*>', b, _re.S | _re.I)
            if lm:
                v = lm.group(1) if lm.group(1) is not None else lm.group(2)
                if v and v.strip():
                    out.append(_clean(v))
        return 'rss', out
    for b in _re.findall(r'<entry\b[^>]*>(.*?)</entry\s*>', body, _re.S | _re.I):
        lm = _re.search(r'<link\b[^>]*\bhref\s*=\s*["\']([^"\']+)', b, _re.I)
        if lm:
            out.append(_clean(lm.group(1)))
    return 'atom', out


def parse(body):
    """-> (kind, locs). kind None = not a sitemap (HTML page, challenge shell, empty)."""
    text = to_text(body)
    if not text.strip():
        return None, []
    try:
        kind, locs = _parse_xml(text)
        if kind:
            return kind, locs
    except Exception:
        pass
    return _parse_regex(text)


def entries(body):
    """For the rule catalog: -> (kind, [(loc, lastmod or None), ...]) for ONE sitemap file, with
    duplicates KEPT (parse() keeps them too; walk() de-duplicates across files). Same loc selection as
    parse(); lastmod is the <lastmod> text of a urlset <url> or an index <sitemap>, as written.
    RSS/Atom entries carry no lastmod here (None)."""
    text = to_text(body)
    if not text.strip():
        return None, []
    try:
        root = _ET.fromstring(text.lstrip('﻿ \t\r\n').encode('utf-8'))
        kind = _local(root.tag)
        if kind in ('urlset', 'sitemapindex'):
            blk = 'url' if kind == 'urlset' else 'sitemap'
            out = []
            for u in root:
                if _local(u.tag) != blk:
                    continue
                loc = lm = None
                for c in u:
                    t = _local(c.tag)
                    if t == 'loc' and loc is None and (c.text or '').strip() and (
                            kind == 'sitemapindex' or c.tag == 'loc'
                            or c.tag.startswith('{http://www.sitemaps.org/')
                            or c.tag.startswith('{http://www.google.com/schemas/sitemap/')):
                        loc = _clean(c.text)
                    elif t == 'lastmod' and (c.text or '').strip():
                        lm = c.text.strip()
                if loc:
                    out.append((loc, lm))
            return ('urlset' if kind == 'urlset' else 'index'), out
    except Exception:
        pass
    kind, locs = parse(body)
    if kind in ('urlset', 'index'):
        # malformed XML: pair each block's <loc> with its <lastmod> by regex, same blocks as _parse_regex
        blk = 'url' if kind == 'urlset' else 'sitemap'
        bodyc = _re.sub(r'<!--.*?-->', '', text, flags=_re.S)
        out = []
        for b in _re.findall(rf'<\s*(?:[\w-]+:)?{blk}\b[^>]*>(.*?)</\s*(?:[\w-]+:)?{blk}\s*>', bodyc, _re.S | _re.I):
            lm_ = _re.search(r'<loc\s*>\s*' + _CDATA + r'\s*</loc\s*>', b, _re.S | _re.I)
            if not lm_:
                continue
            v = lm_.group(1) if lm_.group(1) is not None else lm_.group(2)
            if not (v and v.strip()):
                continue
            d = _re.search(r'<lastmod\s*>\s*([^<]*?)\s*</lastmod\s*>', b, _re.I)
            out.append((_clean(v), (d.group(1) or None) if d else None))
        return kind, out
    return kind, [(u, None) for u in locs]


class Walk:
    def __init__(self):
        self.urls = []           # page URLs in first-seen order, de-duplicated, as listed
        self.files = []          # [(sitemap_url, status, kind, n_locs)]
        self.transient = {}      # sitemap_url -> status (None/408/429/5xx): could not MEASURE
        self.any_ok = False      # at least one sitemap file was fetched and parsed
        self.truncated = False   # a bound (max_files / max_urls) stopped the walk

    def __repr__(self):
        return (f'Walk(urls={len(self.urls)}, files={len(self.files)}, transient={self.transient}, '
                f'truncated={self.truncated})')


def walk(fetch, roots_, max_files=60, max_urls=200000, keep=None):
    w = Walk()
    queue = list(dict.fromkeys(roots_ or []))
    seen = set()
    seen_urls = set()
    while queue:
        u = queue.pop(0)
        if u in seen:
            continue
        if len(seen) >= max_files:
            w.truncated = True
            break
        seen.add(u)
        try:
            st, body = fetch(u)
        except Exception:
            st, body = None, ''
        if st is None or st in TRANSIENT:
            w.transient[u] = st
            w.files.append((u, st, None, 0))
            continue
        kind, locs = parse(body) if st == 200 else (None, [])
        w.files.append((u, st, kind, len(locs)))
        if not kind:
            continue
        w.any_ok = True
        if kind == 'index':
            for c in locs:
                if c not in seen and (keep is None or keep(c)):
                    queue.append(c)
            continue
        for loc in locs:
            if loc in seen_urls:
                continue
            if len(w.urls) >= max_urls:
                w.truncated = True
                break
            seen_urls.add(loc)
            w.urls.append(loc)
    if queue and len(seen) >= max_files and any(q not in seen for q in queue):
        w.truncated = True
    return w


def crawl_fetch(url, timeout=25, retries=0, robots_file=False):
    """fetch() for walk(): the CRAWL's transport (crawl_transport.request: same UA, Accept, proxy,
    curl when the crawl used curl; each request and each redirect hop paced and checked against
    robots.txt), redirects followed (/sitemap.xml often 301s to /sitemap_index.xml), raw bytes so gzip
    survives. Transient answers (429/5xx/no answer) are retried `retries` times with backoff; an address
    robots.txt forbids is not. robots_file=True reads /robots.txt itself. -> (status, body bytes)."""
    import time
    import crawl_transport as tx
    st, body = None, b''
    for attempt in range(retries + 1):
        r = tx.request(url, follow=True, timeout=timeout, max_bytes=60_000_000, robots_file=robots_file)
        st, body = r['status'], r['body']
        if (st is None or st in TRANSIENT) and not r['robots_disallowed'] and attempt < retries:
            time.sleep(4 * (attempt + 1))
            continue
        break
    return st, body


def collect(base, fetch=None, robots_text=None, max_files=60, max_urls=200000, keep=None, retries=0):
    """robots.txt -> roots -> walk. -> Walk with extra fields .roots, .robots_status, .robots_text."""
    base = (base or '').rstrip('/')
    fetch = fetch or (lambda u: crawl_fetch(u, retries=retries, robots_file=(u == base + '/robots.txt')))
    rst = None
    if robots_text is None:
        rst, rb = fetch(base + '/robots.txt')
        robots_text = to_text(rb) if rst == 200 else ''
    rts = roots(base, robots_text)
    w = walk(fetch, rts, max_files=max_files, max_urls=max_urls, keep=keep)
    w.roots, w.robots_status, w.robots_text = rts, rst, robots_text
    return w
