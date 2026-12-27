"""Shared HTTP transport for every site-crawler stage.

WHY THIS EXISTS (2026-08-06). Proxy support was added to whichever file the symptom
appeared in — audit-checks.py, full-extract.py, detect-cms.py, render-check.py,
cms/wordpress.py — and NOT to the five other stages that also make HTTP requests. So a
site behind a WAF that rate-limits our crawl IP (Vercel, Sucuri) crawled fine and then died
in stage 9 with an unhandled 403 traceback. That is a fix in the wrong
place: the fix belonged to the transport, not to a caller.

RULE: any stage that makes an HTTP request imports from here. Never build a bare
urlopen()/Request() in a stage script — transport config that lives in one file and not
another is a defect waiting for the next WAF.

Env contract (identical for every stage):
  CRAWL_PROXY   http://user:pass@host:port   routes ALL urllib traffic through the proxy
  CRAWL_UA      override User-Agent          default: DEFAULT_UA below (an honest bot name + repo URL)
  CRAWL_AUDITED_URL  the audited site's address: the only host read with a broken certificate (see
                below); a tool that knows the site calls set_audited() instead

READ-ONLY: this module only sends GET requests (the crawler adds HEAD). It never sends a form,
logs in, or changes anything on a site.

Also here: the robots.txt matcher (RFC 9309) the stage-1 crawl obeys, and the request pacer.
"""
import os
import re as _re_tx
import ssl as _ssl
import urllib.request as _ur
from urllib.parse import urlsplit as _urlsplit, urljoin as _urljoin, quote as _quote

__all__ = ["UA", "DEFAULT_UA", "ROBOTS_TOKEN", "HDRS", "PROXY", "opener", "fetch", "fetch_headers",
           "install", "NOINDEX_RE", "robots_noindex", "wire_url", "url_key", "same_url",
           "Robots", "robots_from_response", "Pacer", "is_real_page", "allowed", "before_request",
           "robots", "mark", "set_robots", "robots_known", "pacer", "PoliteHandler", "RobotsDisallowed", "THIRD_PARTY_HOSTS",
           "CRAWLER_UA", "CRAWL_HDRS", "CHALLENGE_RE", "UNKNOWN_STATUSES", "MAX_REDIRECTS", "REDIRECT_STATUSES",
           "uses_curl", "pace", "request", "body_text", "redirect_target", "status_check", "set_audited",
           "is_audited", "certificate_error", "search_api", "crawl_quality", "fetch_page",
           "NON_PAGE_SOURCE_RE", "is_page_source", "is_cf_email_protection"]


# ---- ONE noindex definition (2026-10-14) ------------------------------------------------
# Three stages disagreed: full-extract said `none` was indexable, audit-checks missed `none`, the
# builder's JS regex was case-sensitive. Google's spec ("Robots meta tag, data-nosnippet, and
# X-Robots-Tag specifications"): directives are comma separated and case-insensitive, `none` equals
# `noindex, nofollow`, a directive may carry a user-agent prefix ("googlebot: noindex"), and several
# tags/headers combine. `max-image-preview: none` is the one directive whose VALUE is the word none,
# so it is removed before the test. Every stage uses THIS pattern (audit-checks keeps a byte-identical
# copy, guarded by the tests; build-crawl-report.js keeps a copy too).
NOINDEX_RE = _re_tx.compile(r"(?:^|[\s,:])(?:noindex|none)(?=[\s,;]|$)", _re_tx.I)
_MAX_IMG_RE = _re_tx.compile(r"max-image-preview\s*:\s*[a-z]+", _re_tx.I)


def robots_noindex(*values):
    """True when ANY meta-robots value or X-Robots-Tag header value says noindex or none.
    Accepts strings and lists of strings (pass every tag and every header, not only the first)."""
    for v in values:
        if v is None:
            continue
        if isinstance(v, (list, tuple, set)):
            if robots_noindex(*v):
                return True
            continue
        if NOINDEX_RE.search(_MAX_IMG_RE.sub(" ", str(v))):
            return True
    return False


# ---- ONE "is this link source a real page?" rule (2026-10-14) -------------------------------------
# A report said "is linked from 11 pages" and listed 14 "Linked from" rows, but 6 to 8 of them were
# WordPress like-button requests (/wp-admin/admin-ajax.php?action=process_simple_like&post_id=...).
# They redirect to the post, so they carried the post's links, but no visitor ever lands on them.
# Only real pages count as "linked from". Not a page: WordPress/CMS endpoints (admin-ajax.php,
# wp-login.php, /wp-admin/, /wp-json/, xmlrpc.php), Cloudflare /cdn-cgi/, any URL with an action=
# query parameter, and non-HTML assets. Every stage uses THIS pattern; build-crawl-report.js keeps a
# copy of the same text.
NON_PAGE_SOURCE_RE = _re_tx.compile(r"(?:/wp-admin/|/wp-json/|/cdn-cgi/|/admin-ajax\.php|/wp-login\.php|/xmlrpc\.php)|[?&]action=|\.(?:jpe?g|png|gif|webp|avif|svg|ico|bmp|tiff?|mp4|webm|mov|avi|mp3|wav|ogg|pdf|docx?|xlsx?|pptx?|zip|gz|rar|7z|css|js|mjs|json|xml|txt|woff2?|ttf|eot|otf)(?:[?#]|$)", _re_tx.I)


def is_page_source(url, content_type=None):
    """True when `url` (a page the crawler found a link on) is a real page a visitor can be on.
    Tests the path + query only (never the host). A known non-HTML content_type also fails."""
    if not url:
        return False
    if content_type and not _re_tx.search(r"html", str(content_type), _re_tx.I):
        return False
    tail = _re_tx.sub(r"^[a-z][a-z0-9+.-]*://[^/?#]*", "", str(url).strip(), flags=_re_tx.I)
    return not NON_PAGE_SOURCE_RE.search(tail)


# ---- URLs exactly as written (2026-10-14) -------------------------------------------------
# aiohttp passes URLs through yarl, which DECODES %26 (and %2F, %3F) in paths: /terms-%26-conditions
# was fetched as /terms-&-conditions (a client site's false 404). RFC 3986 §2.2/§6.2.2.2: %26 and & are
# different URIs; only escapes of UNRESERVED characters may be decoded. wire_url() keeps every
# existing escape and only encodes what a browser would (space, non-ASCII); pass the result to
# yarl.URL(..., encoded=True).
_SAFE = ":/?#[]@!$&'()*+,;=%~-._"


def wire_url(u):
    u = (u or "").strip()
    try:
        host = _urlsplit(u).hostname or ""
        host.encode("ascii")
    except Exception:
        return u          # IDN host: let the client library apply IDNA
    return _quote(u, safe=_SAFE)


_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _norm_escapes(s):
    def fix(m):
        ch = chr(int(m.group(1), 16))
        return ch if ch in _UNRESERVED else "%" + m.group(1).upper()
    return _re_tx.sub(r"%([0-9A-Fa-f]{2})", fix, s or "")


def url_key(u):
    """RFC 3986 §6.2.2 normal form for COMPARISON only: scheme/host lower case, default port
    dropped, empty path = '/', percent-escape hex upper case, unreserved escapes decoded, fragment
    dropped. Never fetch this form."""
    try:
        p = _urlsplit((u or "").strip())
    except Exception:
        return u or ""
    scheme = (p.scheme or "").lower()
    host = (p.hostname or "").lower()
    port = p.port if p.port and not ((scheme == "http" and p.port == 80) or (scheme == "https" and p.port == 443)) else None
    if ":" in host:
        host = f"[{host}]"
    netloc = host + (f":{port}" if port else "")
    path = _norm_escapes(p.path) or "/"
    query = _norm_escapes(p.query)
    return f"{scheme}://{netloc}{path}" + (f"?{query}" if query else "")


def same_url(a, b):
    return url_key(a) == url_key(b)

# The kit says who it is. ROBOTS_TOKEN is the product token matched
# against robots.txt "User-agent:" lines; CRAWL_UA replaces the header but not the token.
ROBOTS_TOKEN = "GrokBot-SiteAudit"
REPO_URL = "https://github.com/PensacolaSeoCompany/site-audit-kit"
DEFAULT_UA = f"{ROBOTS_TOKEN} (+{REPO_URL})"
UA = os.environ.get("CRAWL_UA") or DEFAULT_UA
HDRS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
PROXY = os.environ.get("CRAWL_PROXY") or None


_ORIG_BUILD_OPENER = _ur.build_opener


def opener(*extra):
    """Opener honouring CRAWL_PROXY + the polite layer (bot UA, pacing, robots.txt). Safe to call repeatedly."""
    return _ur.build_opener(*extra)


def install():
    """Make EVERY urllib request in this process polite:
    urllib.request.build_opener is wrapped so every opener (including a tool's private ones) gets
    PoliteHandler and the CRAWL_PROXY handler, and a global opener is installed for bare urlopen()."""
    if _ur.build_opener is not _polite_build_opener:
        _ur.build_opener = _polite_build_opener
    try:
        _ur.install_opener(_polite_build_opener())
        return True
    except Exception:
        return False


class _Undecodable(Exception):
    """A body in a content-encoding this process cannot undo (br without the brotli module)."""


def _brotli():
    try:
        import brotli  # noqa: F401
        return brotli
    except Exception:
        try:
            import brotlicffi as brotli  # noqa: F401
            return brotli
        except Exception:
            return None


def _decode(raw, headers=None):
    """Bytes -> text (UTF-8), decompressing first (see decompress)."""
    if not raw:
        return ""
    if isinstance(raw, str):
        return raw
    return decompress(raw, headers).decode("utf-8", "replace")


def decompress(raw, headers=None):
    """Bytes -> the decompressed bytes (gzip/deflate/br), NOT decoded, so a caller can apply the page's
    own character set (onpage/fetch.py does, with textutil.decode_html). Raises _Undecodable for br it
    cannot undo.

    A restoration-company site (2026-08-07). Some origins/CDNs (Sucuri and friends) send
    `content-encoding: gzip` UNCONDITIONALLY — even when the client sends no Accept-Encoding,
    and even when it explicitly asks for `identity`. urlopen does NOT decompress, so decoding
    the raw bytes as UTF-8 yields mojibake: every regex misses, and checks report "no schema" /
    "no title" about a page that has both. That looked exactly like a WAF poisoning the render,
    and was misdiagnosed as one for two days.

    "urlopen sends no Accept-Encoding, so it receives plain bytes" is false against such an origin.

    Fixed HERE, in the shared transport, not at each call site: one stage had its own copy of this
    logic and five had none.

    Never trust the header alone: it can be absent or wrong, so sniff the magic bytes too.
    """
    if not raw:
        return b""
    if isinstance(raw, str):
        return raw.encode("utf-8")
    enc = ""
    if headers is not None:
        try:
            enc = (headers.get("content-encoding") or "").strip().lower()
        except Exception:
            enc = ""
    # magic-byte sniff wins over a missing/lying header
    if raw[:3] == b"\x1f\x8b\x08":
        enc = "gzip"
    elif enc == "br":
        # brotli has no magic bytes; trust the header
        _b = _brotli()
        if _b is None:
            raise _Undecodable("br")
        try:
            return _b.decompress(raw)
        except Exception:
            if raw.lstrip()[:1] in (b"<", b"{", b"["):
                return raw                                 # header lied, body is plain
            raise _Undecodable("br")
    elif enc not in ("gzip", "x-gzip", "deflate"):
        enc = ""
    if enc:
        import gzip as _gz, zlib as _zl
        for attempt in ((_gz.decompress,) if enc in ("gzip", "x-gzip")
                        else (_zl.decompress, lambda b: _zl.decompress(b, -_zl.MAX_WBITS))):
            try:
                raw = attempt(raw)
                break
            except Exception:
                continue
    return raw


def fetch(url, timeout=25, max_bytes=2_000_000, headers=None):
    """-> (status, body_text). status None = transport failure (never raises).

    Error bodies are returned too, so a caller can tell a WAF challenge page from a real
    404 instead of getting an unhandled HTTPError traceback (the property-valuation site
    stage-9 crash).
    """
    h = dict(HDRS)
    if headers:
        h.update(headers)
    # CHALLENGE-SHELL RETRY (a garage-door site 2026-09-22). Through a ROTATING residential proxy a
    # single fetch can land on a flagged exit and get SiteGround's 202 sg-captcha shell while the
    # next rotation gets the real page (url-discovery read "1 URL across 3 sitemap files" once,
    # 46 on replay). Same rule full-extract.fetch_curl applies: retry a MARKED 202 with backoff.
    import re as _re, time as _time
    for _attempt in range(3):
        try:
            r = opener().open(_ur.Request(url, headers=h), timeout=timeout)
            st, body = getattr(r, "status", r.getcode()), _decode(r.read(max_bytes), r.headers)
        except Exception as e:
            body = ""
            try:
                body = _decode(e.read(max_bytes), getattr(e, "headers", None))
            except Exception:
                pass
            st = getattr(e, "code", None)
        if st == 202 and _attempt < 2 and _re.search(r"sgcaptcha|sg-captcha|Robot Challenge", body or "", _re.I):
            _time.sleep(3 * (_attempt + 1))
            continue
        return st, body
    return st, body


def fetch_headers(url, timeout=20, headers=None):
    """-> (status, headers_obj_or_None). Never raises."""
    h = dict(HDRS)
    if headers:
        h.update(headers)
    try:
        r = opener().open(_ur.Request(url, headers=h), timeout=timeout)
        return getattr(r, "status", r.getcode()), r.headers
    except Exception as e:
        return getattr(e, "code", None), getattr(e, "headers", None)


def is_real_page(url, content_type=None):
    """The kit's older name for is_page_source (same rule)."""
    return is_page_source(url, content_type)


# ---- THE CRAWL'S OWN TRANSPORT, for status re-checks and sitemap reads (2026-10-15) ------------
# A shop's crawl (Accept */*) read 11 product links as 404; the re-check used another Accept header
# (text/html,...) and FOLLOWED redirects. Some platforms vary on Accept: with text/html a missing
# product answers 302 -> /, so the re-check landed on the homepage, read 200 and dropped all 11
# ("re-verified OK"). Rules:
#   * send what the crawler sends: its UA, Accept */* (aiohttp's and curl's default), its proxy, and
#     curl when the crawl ran on curl (CRAWL_CURL, or CRAWL_PROXY which implies curl in
#     full-extract), through the CRAWL_CURL_SSH exits when set;
#   * never follow a redirect when judging a status: the FIRST answer is the status;
#   * 401/403/406/408/425/429, 202, a challenge page or no answer is UNKNOWN, never OK;
#   * every request, and every redirect hop, waits its turn and obeys the host's robots.txt. An
#     address robots.txt forbids is not requested: status None and robots_disallowed True, which
#     every caller reads as "not measured", never as a broken address.
CRAWLER_UA = UA
CRAWL_HDRS = {"User-Agent": CRAWLER_UA, "Accept": "*/*"}
CHALLENGE_RE = _re_tx.compile(r"Just a moment|Checking your browser|cf-chl|challenge-platform|Attention Required|"
                              r"sgcaptcha|sg-captcha|Robot Challenge|captcha|Verifying you are human|Access Denied",
                              _re_tx.I)
UNKNOWN_STATUSES = (202, 401, 403, 406, 408, 425, 429)
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
# Redirects followed per request. Google follows 20 while crawling; 25 lets the audit see longer
# chains to their end. One number for the crawl (full-extract.py) and for request() below.
MAX_REDIRECTS = 25


def uses_curl():
    return bool(os.environ.get("CRAWL_CURL") or os.environ.get("CRAWL_PROXY"))


_SSH_EXITS = None


def _next_exit():
    global _SSH_EXITS
    spec = os.environ.get("CRAWL_CURL_SSH") or ""
    hosts = [h.strip() for h in spec.split(",") if h.strip()]
    if not hosts:
        return None
    if _SSH_EXITS is None:
        import itertools
        _SSH_EXITS = itertools.cycle(hosts)
    h = next(_SSH_EXITS)
    return None if h == "local" else h


def pace():
    """Kept for callers written before the polite layer: request() and every urllib call already wait
    for their host's slot (Pacer), so an extra sleep here would only double the wait."""


class _NoRedirect(_ur.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _hdr_dict(items):
    d = {}
    for k, v in items:
        d.setdefault(k.strip().lower(), []).append(v.strip())
    return d


# ---- certificates --------------------------------------------------------------------------------
# Every host's certificate is verified, with ONE exception: the audited site itself (its host without www.,
# and its subdomains), so a site with a broken certificate can still be read. That is never silent: the
# crawl's TLS check reports the certificate. A tool names the site with set_audited(url), or the pipeline
# with env CRAWL_AUDITED_URL; when nobody did, everything is verified. Decided per request, so a redirect
# that leaves the audited site is verified again. Third-party APIs are always verified.
_AUDITED = None


def set_audited(url):
    """Name the audited site (its address) for this process."""
    global _AUDITED
    _AUDITED = url or None


def is_audited(url):
    """True when url is on the audited site or one of its subdomains. False when no site was named."""
    def host(u):
        try:
            h = (_urlsplit(u if "://" in u else "https://" + u).hostname or "").lower().rstrip(".")
        except ValueError:
            return ""
        return h[4:] if h.startswith("www.") else h
    site, h = host(_AUDITED or os.environ.get("CRAWL_AUDITED_URL") or ""), host(url or "")
    if not site or not h or _third_party(h):
        return False
    return h == site or ("." in site and h.endswith("." + site))


def certificate_error(e):
    """'certificate: <why>' when an exception (urllib, ssl or aiohttp) is a refused certificate, else ''."""
    seen = 0
    while e is not None and seen < 6:
        if isinstance(e, _ssl.SSLCertVerificationError):
            return f"certificate: {e.verify_message or 'not trusted'}"[:200]
        nxt = getattr(e, "certificate_error", None) or getattr(e, "reason", None)
        e, seen = (nxt if isinstance(nxt, BaseException) else e.__cause__), seen + 1
    return ""


def _request_urllib(url, timeout, max_bytes, h):
    """One GET, no redirect followed. The caller has already checked robots.txt and waited."""
    ctx = _ssl.create_default_context()
    if is_audited(url):
        ctx.check_hostname, ctx.verify_mode = False, _ssl.CERT_NONE
    handlers, err = [_NoRedirect(), _ur.HTTPSHandler(context=ctx)], ""
    if PROXY:
        handlers.append(_ur.ProxyHandler({"http": PROXY, "https": PROXY}))
    try:
        r = _ORIG_BUILD_OPENER(*handlers).open(_ur.Request(wire_url(url), headers=h), timeout=timeout)
        st, hd, body = getattr(r, "status", r.getcode()), r.headers, r.read(max_bytes)
    except Exception as e:
        st, hd, body = getattr(e, "code", None), getattr(e, "headers", None), b""
        try:
            body = e.read(max_bytes)
        except Exception:
            pass
        if st is None:
            err = certificate_error(e) or type(e).__name__
    return st, _hdr_dict(hd.items() if hd is not None else []), body or b"", err


def _request_curl(url, timeout, max_bytes, h):
    """One GET through curl, no redirect followed. The caller has already checked robots.txt and waited. curl
    verifies every certificate, the audited site's too."""
    import subprocess, shlex
    cmd = ["curl", "-s", "-m", str(int(timeout)), "-A", h.get("User-Agent", CRAWLER_UA), "-D", "-", "-o", "-",
           "-w", "\n===CURLMETA===%{http_code}"]
    for k, v in h.items():
        if k.lower() != "user-agent":
            cmd[1:1] = ["-H", f"{k}: {v}"]
    if not os.environ.get("CRAWL_NO_AE"):
        cmd[1:1] = ["--compressed"]
    if PROXY:
        cmd[1:1] = ["-x", PROXY]
    cmd.append(wire_url(url))
    ex = _next_exit()
    if ex:
        cmd = ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", ex, " ".join(shlex.quote(c) for c in cmd)]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout + 20, stdin=subprocess.DEVNULL)
        raw = r.stdout
    except Exception as e:
        return None, {}, b"", type(e).__name__
    raw, _, meta = raw.rpartition(b"\n===CURLMETA===")
    code = meta.decode("ascii", "replace").strip()
    st = int(code) if code.isdigit() and code != "000" else None
    # header blocks: 1xx and proxy CONNECT blocks, then the answer's own
    blocks = []
    while raw.startswith(b"HTTP/"):
        cands = [(raw.find(sep), len(sep)) for sep in (b"\r\n\r\n", b"\n\n") if raw.find(sep) >= 0]
        if not cands:
            break
        i, n = min(cands)
        blk = raw[:i].decode("latin-1", "replace")
        blocks.append(blk)
        raw = raw[i + n:]
        first = blk.split("\n", 1)[0]
        parts = first.split()
        bst = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        if 100 <= bst < 200 or "connection established" in first.lower():
            continue
        break
    items = []
    if blocks:
        for line in blocks[-1].splitlines()[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                items.append((k, v))
    err = "" if st is not None else ("certificate: curl could not verify it" if r.returncode in (51, 60)
                                     else f"curl error {r.returncode}")
    return st, _hdr_dict(items), raw[:max_bytes], err


def redirect_target(base, location):
    """The absolute address a Location header names (fragment dropped), or None when it is not one the
    kit can request (mailto:, an app scheme, an unreadable address)."""
    try:
        loc = (location or "").strip().encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        u = _urljoin(base, loc).split("#", 1)[0]
        sp = _urlsplit(u)
    except ValueError:
        return None
    return u if loc and sp.scheme in ("http", "https") and sp.netloc else None


def request(url, follow=False, timeout=20, max_bytes=2_000_000, headers=None, robots_file=False):
    """One GET on the CRAWL's transport. -> dict(status, headers {lower: [values]}, body bytes (raw; may
    be gzip, sitemap_reader.to_text un-gzips), location, transport, final_url, robots_disallowed, error).
    status None = no answer, or an address robots.txt forbids (robots_disallowed True). Never raises.
    Redirects are followed here, hop by hop, so each hop is paced and checked against robots.txt.
    robots_file=True is for /robots.txt itself: paced, never checked against itself."""
    h = dict(CRAWL_HDRS)
    if headers:
        h.update(headers)
    if UA not in (h.get("User-Agent") or ""):
        h["User-Agent"] = UA                      # the bot never hides who it is
    curl = uses_curl()
    cur, seen = url, set()
    out = {"status": None, "headers": {}, "body": b"", "location": "", "transport": "curl" if curl else "urllib",
           "final_url": url, "robots_disallowed": False, "error": ""}
    while True:
        if not robots_file and not allowed(cur):
            return dict(out, status=None, headers={}, body=b"", location="", final_url=cur, robots_disallowed=True,
                        error=robots(cur).error)
        pacer(cur).wait()
        seen.add(cur)
        st, hd, body, err = (_request_curl if curl else _request_urllib)(cur, timeout, max_bytes, h)
        loc = (hd.get("location") or [""])[0]
        out.update(status=st, headers=hd, body=body, location=loc, final_url=cur, error=err)
        nxt = redirect_target(cur, loc) if follow and st in REDIRECT_STATUSES and loc else None
        if not nxt or nxt in seen or len(seen) > MAX_REDIRECTS:
            return out
        cur = nxt


def status_check(url, timeout=20):
    """Re-check ONE URL's status the way the crawl fetched it, WITHOUT following redirects.
    -> dict(url, status, location, challenged, verdict, transport, robots_disallowed). verdict is one of
    'ok' (2xx), 'redirect' (3xx, first status kept), 'not_found' (404/410), 'server_error' (5xx
    without a challenge), 'unknown' (no answer, robots.txt forbids it, 202/401/403/406/408/425/429,
    challenge page), 'other'. Never raises."""
    r = request(url, follow=False, timeout=timeout, max_bytes=65536)
    st = r["status"]
    hd = r["headers"]
    challenged = (hd.get("cf-mitigated") or [""])[0].lower() == "challenge"
    if not challenged and st in (202, 403, 429, 503):
        try:
            txt = _decode(r["body"], {"content-encoding": (hd.get("content-encoding") or [""])[0]})
        except Exception:
            txt = ""
        challenged = bool(CHALLENGE_RE.search(txt or ""))
    if st is None or challenged or st in UNKNOWN_STATUSES:
        verdict = "unknown"
    elif 200 <= st < 300:
        verdict = "ok"
    elif 300 <= st < 400:
        verdict = "redirect"
    elif st in (404, 410):
        verdict = "not_found"
    elif st >= 500:
        verdict = "server_error"
    else:
        verdict = "other"
    return {"url": url, "status": st, "location": r["location"], "challenged": challenged,
            "verdict": verdict, "transport": r["transport"], "robots_disallowed": r["robots_disallowed"]}


def crawl_quality(pages):
    """-> dict(real, blocked, server_error, total) over crawl rows. blocked = 401/403/429, or any status
    whose page is a challenge (title test, CHALLENGE_RE): the site or its WAF refused US. server_error =
    5xx WITHOUT a challenge marker: the SITE failed, and that is a finding for the site owner, never
    "blocked" (a site behind Cloudflare answered 1102 "Worker exceeded resource limits", 503 on 34 of 60
    pages, and was filed as a bot block). run-full-audit.sh's crawl guard and checks-to-findings both
    read this one function."""
    real = blocked = server = 0
    rows = [p for p in (pages or []) if isinstance(p, dict)]
    for p in rows:
        st = p.get("status")
        chal = bool(CHALLENGE_RE.search(p.get("title") or ""))
        if st == 200 and not chal and (p.get("word_count") or 0) > 50 and ".xml" not in (p.get("url") or ""):
            real += 1
        elif st in (401, 403, 429) or (chal and st != 200):
            blocked += 1
        elif isinstance(st, int) and st >= 500:
            server += 1
    return {"real": real, "blocked": blocked, "server_error": server, "total": len(rows)}


# Cloudflare's email obfuscation endpoint. With JavaScript the link becomes a working mailto:; a
# crawler without JS reads a 404 at /cdn-cgi/l/email-protection. It is never a broken link and never a
# finding (it was dropped as false on three sites of three).
_CF_EMAIL_RE = _re_tx.compile(r"/cdn-cgi/l/email-protection", _re_tx.I)


def is_cf_email_protection(url):
    return bool(_CF_EMAIL_RE.search(url or ""))


def fetch_page(url, timeout=25, max_bytes=4_000_000):
    """Raw HTML of one page, DECODED. -> (status, text). A raw fetch once read compressed bytes as the
    page ("81% blank", "pricing only after JS"): some origins compress whatever the request says. Sends
    Accept-Encoding for what _decode can undo (gzip, deflate, and br when the brotli module is present)
    and decodes by header AND magic bytes. Bytes it still cannot decode are not returned as a page:
    status None, text "" (the caller says NOT MEASURED or falls back to curl --compressed)."""
    ae = "gzip, deflate" + (", br" if _brotli() else "")
    h = dict(HDRS)
    h["Accept-Encoding"] = ae
    try:
        r = opener().open(_ur.Request(wire_url(url), headers=h), timeout=timeout)
        st, hd, raw = getattr(r, "status", r.getcode()), r.headers, r.read(max_bytes)
    except Exception as e:
        st, hd, raw = getattr(e, "code", None), getattr(e, "headers", None), b""
        try:
            raw = e.read(max_bytes)
        except Exception:
            pass
    try:
        txt = _decode(raw, hd)
    except _Undecodable:
        return None, ""
    return st, txt


# ---- robots.txt (RFC 9309) ---------------------------------------------------------------------
# urllib.robotparser takes the FIRST matching rule, has no "*" / "$" patterns, and reads only the
# first group for an agent, so it is wrong on five ordinary RFC 9309 cases (tests/test_robots.py).
# Rules here: pick the groups whose User-agent equals our token (case-insensitive), else the "*"
# groups; groups for the same agent merge; the LONGEST matching pattern wins; Allow wins a tie;
# "*" matches any run of characters and a final "$" anchors the end; an empty Disallow is no rule.
def _robots_norm(s):
    """Percent-encode non-ASCII, uppercase %xx, decode unreserved escapes (RFC 3986 §6.2.2)."""
    s = _quote(s, safe=_SAFE + "*$")
    return _norm_escapes(s)


def _robots_pattern(p):
    p = _robots_norm(p)
    anchored = p.endswith("$")
    if anchored:
        p = p[:-1]
    rx = ".*".join(_re_tx.escape(part) for part in p.split("*"))
    return _re_tx.compile(rx + ("$" if anchored else ""), _re_tx.S)


class Robots:
    """Parsed robots.txt for one product token. .allowed(url_or_path) / .crawl_delay / .state"""

    def __init__(self, text, token=ROBOTS_TOKEN, state="ok"):
        self.state = state
        self.error = ""          # why robots.txt could not be read ("certificate: ...", an error name), or ""
        self.rules = []          # (length, allow, compiled, raw)
        self.crawl_delay = None
        groups, cur, last_was_agent = [], None, False
        for line in (text or "").splitlines():
            line = line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k, v = k.strip().lower(), v.strip()
            if k == "user-agent":
                if not last_was_agent:
                    cur = {"agents": [], "lines": []}
                    groups.append(cur)
                cur["agents"].append(v.lower())
                last_was_agent = True
            elif cur is not None:
                last_was_agent = False
                cur["lines"].append((k, v))
        tok = token.lower()
        mine = [g for g in groups if tok in g["agents"]]
        chosen = mine or [g for g in groups if "*" in g["agents"]]
        for g in chosen:
            for k, v in g["lines"]:
                if k in ("allow", "disallow") and v:
                    self.rules.append((len(_robots_norm(v)), k == "allow", _robots_pattern(v), v))
                elif k == "crawl-delay":
                    try:
                        d = float(v)
                        if d >= 0:
                            self.crawl_delay = max(self.crawl_delay or 0.0, d)
                    except ValueError:
                        pass

    def allowed(self, url):
        if self.state == "unreachable":
            return False
        if self.state == "missing":
            return True
        sp = _urlsplit(url)
        path = (sp.path or "/") + (("?" + sp.query) if sp.query else "")
        if not url.startswith(("http://", "https://")):
            path = url if url.startswith("/") else "/" + url
        path = _robots_norm(path)
        best = None                      # (length, allow)
        for ln, allow, rx, _raw in self.rules:
            if rx.match(path):
                if best is None or ln > best[0] or (ln == best[0] and allow and not best[1]):
                    best = (ln, allow)
        return True if best is None else best[1]


def robots_from_response(status, body, token=ROBOTS_TOKEN):
    """RFC 9309 §2.3.1: 2xx = parse; 4xx = no rules (allow all); 5xx or no answer = crawl nothing.
    429 counts with the 5xx answers (Google reads it the same way): the site says "too many requests"."""
    if status is not None and 200 <= status < 300:
        return Robots(body or "", token, "ok")
    if status is not None and 400 <= status < 500 and status != 429:
        return Robots("", token, "missing")
    return Robots("", token, "unreachable")


def _pace_file():
    return os.path.join(os.environ.get("KIT_WORK") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "work"),
                        "pace.json")


def _shared_slot(host, ahead, interval):
    """The next free slot of host across PROCESSES. ahead = seconds from now this process wants to send at ->
    seconds from now it may send at; the slot after it is written back. Each stage of an audit is its own process:
    with the slot in memory only, a stage's first request followed the last one of the stage before by 0.2 to
    0.6 s. $KIT_WORK/pace.json = {host: wall-clock time of the next free slot}, read and written under a file lock;
    past entries are dropped. A file that cannot be used changes nothing: the process keeps its own spacing."""
    import fcntl
    import json
    import time
    try:
        path = _pace_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            try:
                d = json.load(f)
            except ValueError:
                d = {}
            now = time.time()
            # a slot more than an hour away is a changed clock, not a wait
            d = {k: v for k, v in (d.items() if isinstance(d, dict) else ())
                 if isinstance(v, (int, float)) and now < v < now + 3600}
            ahead = max(ahead, d.get(host, 0) - now)
            d[host] = now + ahead + interval
            f.seek(0)
            f.truncate()
            json.dump(d, f)
    except (OSError, ImportError):
        pass
    return ahead


class Pacer:
    """One shared time slot per request: a caller RESERVES the next slot under a lock, then waits
    for it, so N concurrent workers can never fire together (the old per-worker sleep let every
    worker wake at the same moment). interval = seconds between any two request starts.
    What is spaced is the moment a request is let go. How long it then takes to leave (setting up the connection, a
    busy machine) is not waited for, so two requests can ARRIVE closer together than the interval when the first
    was slow to leave; the rate over time stays the same.
    host: also share the slot with the kit's other processes (_shared_slot); None = this process only."""

    def __init__(self, interval, host=None):
        import threading
        self.interval = max(0.0, float(interval or 0))
        self.host = host
        self._lock = threading.Lock()
        self._next = 0.0

    def raise_interval(self, interval):
        """Lengthen the gap (e.g. robots.txt Crawl-delay), including the slot already reserved."""
        with self._lock:
            if interval > self.interval:
                more = interval - self.interval
                self.interval = float(interval)
                if self._next:
                    self._next += more
                    if self.host:
                        _shared_slot(self.host, 0.0, more)      # the slot other processes wait for moves too

    def reserve(self):
        """-> seconds the caller must wait before sending."""
        import time
        with self._lock:
            now = time.monotonic()
            ahead = max(0.0, self._next - now)
            if self.host and self.interval:
                ahead = _shared_slot(self.host, ahead, self.interval)
            self._next = now + ahead + self.interval
            return ahead

    def mark(self):
        """A request that no slot was reserved for ended just now (the files a page loads in the browser): the next
        one, in this process or another, waits a full interval from here."""
        import time
        with self._lock:
            self._next = max(self._next, time.monotonic() + self.interval)
            if self.host and self.interval:
                _shared_slot(self.host, 0.0, self.interval)

    def wait(self):
        import time
        d = self.reserve()
        if d > 0:
            time.sleep(d)

    async def await_slot(self):
        import asyncio
        d = self.reserve()
        if d > 0:
            await asyncio.sleep(d)


# ---- the polite layer: bot UA + pacing + robots.txt for EVERY request ------------------------
# Every request any kit tool sends to the audited site carries the
# GrokBot-SiteAudit user agent, waits its turn (CRAWL_DELAY, default 1 s per host, raised by the
# host's robots.txt Crawl-delay; the spacing holds from one stage of an audit to the next) and skips
# URLs the host's robots.txt disallows. urllib tools get
# it through PoliteHandler (installed by importing this module); curl and Chrome tools call
# before_request(url) themselves and send UA. Third-party APIs (THIRD_PARTY_HOSTS) are paced and
# carry the UA but are not robots-checked (their robots.txt is about crawling, not their API).
import threading as _threading
import urllib.error as _ue
CRAWL_DELAY = float(os.environ.get("CRAWL_DELAY") or 1)
THIRD_PARTY_HOSTS = ("serpapi.com", "crt.sh", "web.archive.org", "archive.org")
_ROBOTS_CACHE, _ROBOTS_LOCKS, _PACERS = {}, {}, {}
_POLITE_LOCK = _threading.Lock()


class RobotsDisallowed(_ue.URLError):
    """Raised instead of sending a request robots.txt disallows (callers see a failed fetch)."""


def _host_key(url):
    sp = _urlsplit(url)
    return (sp.scheme or "http").lower(), (sp.netloc or "").lower()


def _third_party(netloc):
    h = netloc.split(":")[0]
    return any(h == t or h.endswith("." + t) for t in THIRD_PARTY_HOSTS)


def pacer(url):
    _, net = _host_key(url)
    with _POLITE_LOCK:
        if net not in _PACERS:
            _PACERS[net] = Pacer(CRAWL_DELAY, net)
        return _PACERS[net]


def _cache_key(url):
    scheme, net = _host_key(url)
    return scheme, net


def robots_known(url):
    """True when this process already holds the robots.txt of url's host (no request needed)."""
    with _POLITE_LOCK:
        return _cache_key(url) in _ROBOTS_CACHE


def set_robots(url, rb):
    """Record the parsed robots.txt of url's host (the crawl reads it itself, with its spaced re-asks)."""
    if rb.crawl_delay:
        pacer(url).raise_interval(rb.crawl_delay)
    with _POLITE_LOCK:
        _ROBOTS_CACHE[_cache_key(url)] = rb


def body_text(r):
    """The body of a request() answer as text, decompressed, or None when its bytes cannot be read."""
    try:
        return _decode(r["body"], {"content-encoding": (r["headers"].get("content-encoding") or [""])[0]})
    except _Undecodable:
        return None


def robots(url):
    """Robots for url's host, fetched once per process on the crawl's transport (2xx parse, 4xx other
    than 429 allow all, else deny all)."""
    key = _cache_key(url)
    with _POLITE_LOCK:
        hit = _ROBOTS_CACHE.get(key)
        lock = _ROBOTS_LOCKS.setdefault(key, _threading.Lock())
    if hit is not None:
        return hit
    with lock:                                # several workers, one request
        with _POLITE_LOCK:
            hit = _ROBOTS_CACHE.get(key)
        if hit is not None:
            return hit
        r = request(f"{key[0]}://{key[1]}/robots.txt", follow=True, max_bytes=500_000, robots_file=True)
        text = body_text(r)
        rb = robots_from_response(None if text is None else r["status"], text)
        rb.error = r["error"]
        set_robots(url, rb)
        return rb


def allowed(url):
    """True if robots.txt lets the kit fetch url (robots.txt itself and third-party APIs: always)."""
    sp = _urlsplit(url)
    if sp.scheme not in ("http", "https") or sp.path == "/robots.txt" or _third_party((sp.netloc or "").lower()):
        return True
    return robots(url).allowed(url)


def before_request(url):
    """Call before any non-urllib request (curl, Chrome): raises RobotsDisallowed, else waits its turn."""
    if not allowed(url):
        raise RobotsDisallowed(f"robots-disallowed: robots.txt disallows {url}")
    pacer(url).wait()


def mark(url):
    """Call when a browser that had url open has closed (Pacer.mark)."""
    pacer(url).mark()


class PoliteHandler(_ur.BaseHandler):
    handler_order = 100          # before the HTTP handlers add their defaults

    def http_request(self, req):
        # A caller's user agent is kept only when it still carries the bot's own name (onpage/fetch.py
        # adds phone tokens around it); anything else is replaced, so the bot never hides who it is.
        mine = req.get_header("User-agent") or req.unredirected_hdrs.get("User-agent") or ""
        if UA in mine:
            before_request(req.full_url)
            return req
        for k in [k for k in req.headers if k.lower() == "user-agent"]:
            del req.headers[k]
        for k in [k for k in req.unredirected_hdrs if k.lower() == "user-agent"]:
            del req.unredirected_hdrs[k]
        req.add_header("User-Agent", UA)
        before_request(req.full_url)
        return req

    https_request = http_request


def search_api(params, key, timeout=40):
    """One SerpAPI lookup -> the parsed JSON; raises on any failure (no message holds the key). The key is in
    the address, so this request alone: goes to https://serpapi.com (env SERPAPI_BASE may name another base,
    https only unless it is this machine), always verifies the certificate, follows no redirect, and never goes
    through CRAWL_PROXY (that proxy is for the audited site)."""
    import ipaddress
    import json
    from urllib.parse import urlencode
    base = (os.environ.get("SERPAPI_BASE") or "https://serpapi.com").rstrip("/")
    sp = _urlsplit(base)
    try:
        loopback = sp.hostname == "localhost" or ipaddress.ip_address(sp.hostname or "").is_loopback
    except ValueError:
        loopback = False
    if not sp.hostname or (sp.scheme != "https" and not (sp.scheme == "http" and loopback)):
        raise ValueError("SERPAPI_BASE must be an https address")
    o = _ORIG_BUILD_OPENER(_NoRedirect(), _ur.ProxyHandler({}), _ur.HTTPSHandler(context=_ssl.create_default_context()))
    pacer(base).wait()
    with o.open(_ur.Request(f"{base}/search.json?" + urlencode(dict(params, api_key=key)), headers=HDRS), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def _polite_build_opener(*handlers):
    hs = list(handlers)
    if not any(isinstance(h, PoliteHandler) or h is PoliteHandler for h in hs):
        hs.append(PoliteHandler())
    if PROXY and not any(isinstance(h, _ur.ProxyHandler) or h is _ur.ProxyHandler for h in hs):
        hs.append(_ur.ProxyHandler({"http": PROXY, "https": PROXY}))
    return _ORIG_BUILD_OPENER(*hs)


# Importing this module makes every urllib request in the process polite and proxied.
install()


if __name__ == "__main__":
    # `python3 crawl_transport.py allowed <url>` -> exit 0 allowed, 3 disallowed (used by click-test.js)
    import sys as _sys
    if len(_sys.argv) == 3 and _sys.argv[1] == "allowed":
        ok = allowed(_sys.argv[2])
        print("allowed" if ok else f"robots-disallowed ({robots(_sys.argv[2]).state})")
        _sys.exit(0 if ok else 3)
    print("usage: crawl_transport.py allowed <url>")
    _sys.exit(2)
