#!/usr/bin/env python3
"""full-extract.py: FULL per-URL extraction of one website (stage 1 of the audit).

Crawls every internal URL it may fetch (sitemaps + internal links) and records nearly every technical
and on-page fact per page, plus every external link found across the site.

Per URL: status, redirect hops, content type, indexability, robots (meta + header), title, meta
description, canonical, lang, charset, viewport, OpenGraph and Twitter tags, H1-H6 text, word count,
HTML tag counts, images, structured data, links, forms, scripts, styles, answer headers, sizes. The
field groups are described above the code that fills them; "extract_schema" names the version.

  .venv/bin/python full-extract.py <seedURL> [--max N] [--check-external] [--check-images N] --out <slug>-full.json

Writes the crawl twice: rows under <dir>/<slug>/ (see crawl_io.py, what the kit's stages read) and the
whole crawl as plain JSON at --out.

POLITE BY DEFAULT, on both the aiohttp and the curl transport:
  pages        --max          env CRAWL_MAXP         default 500
  concurrency  --concurrency  env CRAWL_CONCURRENCY  default 2
  delay        --delay        env CRAWL_DELAY        default 1 s between ANY two requests to a host
                              (a shared, reserved time slot, so it holds at concurrency > 1);
                              robots.txt Crawl-delay raises it: max(Crawl-delay, CRAWL_DELAY)
  user agent   env CRAWL_UA   default "GrokBot-SiteAudit (+https://github.com/PensacolaSeoCompany/site-audit-kit)"
ROBOTS.TXT IS OBEYED: read once per host before any other request to it, on every request and every
redirect hop; the group for "GrokBot-SiteAudit" (else "*") applies, RFC 9309 matching
(crawl_transport.Robots). robots.txt 4xx = no rules. 5xx, 429 or no answer on the seed host is asked
again, up to 3 times 30 s apart (every answer is kept in "robots_attempts"); if it still fails the run
crawls NOTHING, writes a complete record with no pages, and ends with exit 4 and
summary.robots_txt="unreachable". Disallowed URLs are not fetched: they are listed in
"robots_disallowed" (status null, note "robots-disallowed") and counted in summary.robots_disallowed,
never as errors.
READ-ONLY: GET requests only (plus HEAD for --check-external and --check-images, and one TLS handshake
per https host). Never submits a form or logs in.
"""
import asyncio, json, re, argparse, sys, os
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlparse, urldefrag, parse_qsl, unquote
import aiohttp
import yarl
from bs4 import BeautifulSoup
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit_env
import crawl_transport as _tx   # ONE noindex definition, URL equivalence, robots.txt and pacing
import crawl_io, gzip, secrets, time, hashlib

# URLS GO ON THE WIRE EXACTLY AS WRITTEN (a client site 2026-10-14). aiohttp re-quotes through
# yarl, which decoded /terms-%26-conditions to /terms-&-conditions (a different URI; false 404,
# false redirect). encoded=True keeps every escape; wire_url() only encodes space/non-ASCII.
def _wire(u):
    try:
        return yarl.URL(_tx.wire_url(u), encoded=True)
    except Exception:
        return u

# Sitemap reading lives in sitemap_reader.py (one parser for every stage); it keeps the rule a shop
# taught us (2026-09-22): child URLs like sitemap_products_1.xml?from=…&amp;to=… are unescaped.

ap = argparse.ArgumentParser()
ap.add_argument("seed")
ap.add_argument("--max", type=int, default=int(os.environ.get("CRAWL_MAXP") or 500))
ap.add_argument("--concurrency", type=int, default=int(os.environ.get("CRAWL_CONCURRENCY") or 2))
ap.add_argument("--check-external", action="store_true", help="HEAD-check unique external links for status (each host's "
                "robots.txt is obeyed; a host that answers 429 or 503 is not asked again)")
ap.add_argument("--curl", action="store_true", default=bool(os.environ.get("CRAWL_CURL")), help="fetch via curl subprocess instead of aiohttp — for sites "
                "(Shopify/Cloudflare) that TLS-fingerprint and 429 Python HTTP clients while serving curl/browsers fine")
ap.add_argument("--delay", type=float, default=float(os.environ.get("CRAWL_DELAY") or 1), help="minimum seconds between any two "
                "requests to one host (both transports; robots.txt Crawl-delay can raise it)")
ap.add_argument("--curl-ssh", default=os.environ.get("CRAWL_CURL_SSH") or None,
                help="run the curl on a remote host over ssh (e.g. user@second-host.example) — "
                "fresh IP when this machine is velocity-throttled (429) by the target; env CRAWL_CURL_SSH sets the default")
ap.add_argument("--proxy", default=os.environ.get("CRAWL_PROXY") or None,
                help="route curl through this proxy (e.g. http://user:pass@proxy.example:80) — a RESIDENTIAL "
                "proxy defeats IP-reputation WAFs (SiteGround sg-captcha 202) that datacenter IPs can't pass. "
                "Implies --curl. env CRAWL_PROXY sets the default. (a client site, 2026-08-04)")
ap.add_argument("--check-images", type=int, default=int(os.environ.get("CHECK_IMAGES") or 0),
                help="after the crawl, check up to N same-site image addresses with one HEAD each (most used "
                "first, one at a time, paced, robots.txt obeyed, 90 s at most) for the broken-image rule. 0 = off "
                "(default); env CHECK_IMAGES sets the default")
ap.add_argument("--out", default=None, help="<slug>-full.json (must end in .json)")
ap.add_argument("--no-reuse", action="store_true", help="ignore the previous crawl; fetch and parse every page")
A = ap.parse_args()
if A.proxy:
    A.curl = True     # proxy routing only applies to the curl transport
A.concurrency = max(1, A.concurrency)
A.delay = max(0.0, A.delay)
SEED = A.seed if A.seed.startswith("http") else "https://" + A.seed
HOST = urlparse(SEED).hostname
REG = HOST[4:] if HOST.lower().startswith("www.") else HOST   # strip a LEADING www. only
OUT = A.out or str(kit_env.CRAWL_DIR / f"{REG}-full-extract.json")
if not OUT.endswith(".json"):
    ap.error("--out must end in .json")
# The rows file: each page is one gzip JSONL row of <dir>/<slug>/<oid>.pages.jsonl.gz as it finishes; at the end
# one crawl_meta row (the top-level keys, pages=None, + inlinks per row). link() appends the oid to
# <dir>/<slug>/crawls.jsonl only when the file reads back with as many page rows as were crawled; else exit 1.
# The same crawl is then written as plain JSON at --out (write_plain), in one step.
OID = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(4)
os.makedirs(crawl_io.crawl_dir(OUT), exist_ok=True)
ROWS = os.path.join(crawl_io.crawl_dir(OUT), OID + crawl_io.ROWS)
RW = gzip.open(ROWS, "wt", encoding="utf-8")
def _line(r): return json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
def row(r): RW.write(_line(r))
def write_plain(out):
    """<slug>-full.json: the whole crawl as one JSON file, for tools that read it directly."""
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, OUT)
def _write_rows(rows_, meta):
    """The whole rows file written again, atomically: a new file replaces the old one in one step."""
    tmp = ROWS + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        for r in rows_:
            f.write(_line(r))
        f.write(_line(meta))
    os.replace(tmp, ROWS)
def link(out, inlinks=None, written=False):      # written: the rows file is already complete (_write_rows)
    if not written:
        row({"crawl_meta": dict(out, pages=None), **({"inlinks": inlinks} if inlinks is not None else {})}); RW.close()
    try: n = len(crawl_io.load_crawl(ROWS)["pages"])
    except Exception as e:
        print(f"FATAL: {ROWS} does not read back ({e}); oid {OID} NOT linked", file=sys.stderr); return 1
    with open(os.path.join(crawl_io.crawl_dir(OUT), "crawls.jsonl"), "a") as f:
        f.write(json.dumps({"crawl_oid": OID, "pages": n, "bytes": os.path.getsize(ROWS), "seed": SEED}) + "\n")
    print(f"[rows] {n} pages -> {ROWS} ({os.path.getsize(ROWS)} bytes), linked in crawls.jsonl", file=sys.stderr); return 0
_REWRITING = []
def _rewrite_meta(out, inlinks):
    """Replace the meta row of the already written and linked crawl (results of the optional checks that ran after
    it) and the plain JSON, each atomically."""
    _REWRITING.append(1)
    try:
        _write_rows([r for r in crawl_io.rows(ROWS) if "crawl_meta" not in r],
                    {"crawl_meta": dict(out, pages=None), "inlinks": inlinks})
        n = len(crawl_io.load_crawl(ROWS)["pages"])
        print(f"[rows] meta row updated after the optional checks ({n} pages) -> {ROWS}", file=sys.stderr)
        write_plain(out)
    except Exception as e:
        print(f"[rows] meta row NOT updated ({type(e).__name__}: {e}); the crawl written before the optional checks "
              f"stands", file=sys.stderr)
    finally:
        _REWRITING.clear()
    return 0
# env CRAWL_UA overrides (some WAFs hard-403 a "bot"-named UA); the default names the kit honestly
UA = _tx.CRAWLER_UA     # one definition: crawl_transport.status_check re-checks with the same UA
# The crawl's transport settings go into the env and the module so crawl_transport (robots.txt, sitemap reads,
# re-checks) uses the SAME transport, pace and proxy as the crawl, whether set by flag or by env. Pacing and
# robots.txt have ONE state per host for the whole process: crawl_transport's.
_tx.set_audited(SEED)      # the one site read even when its certificate is broken (the TLS check reports that)
_tx.CRAWL_DELAY = A.delay
os.environ["CRAWL_DELAY"] = str(A.delay)
if A.curl: os.environ["CRAWL_CURL"] = "1"
if A.curl_ssh: os.environ["CRAWL_CURL_SSH"] = A.curl_ssh
if A.proxy:
    os.environ["CRAWL_PROXY"] = A.proxy
    _tx.PROXY = A.proxy
    _tx.install()

# in-scope = the audited host OR any SUBDOMAIN of it (same registrable domain). A subdomain of the
# audited site (studio./blog./uat./phpmyadmin. …) IS part of the site and must be crawled — a report
# that only sees www. is blind to duplicate staging apps, exposed admin panels, orphaned blogs, etc.
# (2026-08-04). We derive scope from the KNOWN seed host, so no Public Suffix List guessing is
# needed: REG is the literal registrable host from the seed (www. stripped), and multi-part TLDs
# (example.co.uk, example.ca) scope correctly because we match against that literal, not a guessed eTLD+1.
def same_site(u):
    h = (urlparse(u).hostname or "").lower().lstrip(".")
    if h.startswith("www."):
        h = h[4:]
    return h == REG or h.endswith("." + REG)

def norm(u):
    u, _ = urldefrag(u)
    return u.rstrip("/") if urlparse(u).path not in ("", "/") else u

# RE-RUNS: a re-run reads the slug's last linked crawl (same seed only) as PREV. A page is fetched with
# If-None-Match/If-Modified-Since; a 304 or an equal content_hash reuses the old row (no parse) only when its
# extractor_version equals XV (the sha of this file: any code change re-parses everything).
XV = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12]
PREV, PREV_OID, PREV_FIND = {}, None, []
if not A.no_reuse and crawl_io.linked(OUT):
    try:
        _pc = crawl_io.load_crawl(crawl_io.linked(OUT))
        if _pc.get("seed") == SEED:
            PREV_OID, PREV_FIND = os.path.basename(crawl_io.linked(OUT))[:-len(crawl_io.ROWS)], _pc.get("crawl_findings") or []
            PREV = {p.get("url_norm") or norm(p["url"]): p for p in _pc["pages"]}
    except Exception as e:                      # failure-closed: no previous rows = a full crawl
        print(f"[reuse] previous crawl unreadable ({e}): full crawl", file=sys.stderr)

# Addresses robots.txt forbids (norm key -> record): never fetched, never errors, listed in the output.
DISALLOWED = {}
def note_disallowed(u, why="", **more):
    rec = {"url": u, "status": None, "note": "robots-disallowed", "reason": why or not_asked(u), **more}
    if DISALLOWED.setdefault(norm(u), rec) is rec: drop("stage1", "robots", u)

def not_asked(u):
    """Why the crawl may not fetch u: a robots.txt rule, or a host whose robots.txt could not be read."""
    rb = _tx.robots(u)
    return "robots.txt Disallow" if rb.state != "unreachable" else (
        "robots.txt unreachable" + (f" ({rb.error})" if rb.error else ""))

def ssl_for(u):
    """aiohttp's ssl= for one request: True = verify the certificate, False = the audited site itself."""
    return not _tx.is_audited(u)

async def may_fetch(u):
    """True when the host's robots.txt lets the crawl fetch u (the file is read once per host, off the event loop)."""
    if _tx.robots_known(u):
        return _tx.allowed(u)
    return await asyncio.get_event_loop().run_in_executor(None, _tx.allowed, u)

# ORDERED PREDICATE PIPELINE: stage 1 URL predicates at enqueue, stage 2 response
# headers before the body, stage 3 extract(), stage 4 one row. Every drop counts in STAGES (written to
# the output as "stage_counters") with up to 5 example URLs per reason in DROPPED.
# Body cap = 15 MiB: the AUDIT's own read cap (env overrides), not Google's. Google keeps only the first
# 2,000,000 bytes (decimal) of an HTML response, counted after decompression with the response headers
# included. The cap stays far above that so the audit can see what lies past Google's cut (header_bytes,
# body_bytes_raw and past_cut below).
BODY_CAP = int(os.environ.get("CRAWL_BODY_CAP", 15 * 1024 * 1024))
# Redirects followed per address. aiohttp's default limit (10) stored a non-repeating 10-hop chain as "too many
# redirects", which was reported as a loop. Google follows 20 redirects while crawling; 25 lets the audit see
# chains up to 24 hops end to end. fetch() follows them itself, on both transports: every hop waits its turn and
# is checked against robots.txt.
MAX_REDIRECTS = _tx.MAX_REDIRECTS
GOOGLE_HTML_CUT = 2_000_000
STAGES, DROPPED = Counter(), defaultdict(list)
def drop(stage, reason, u):
    STAGES[f"{stage}.{reason}"] += 1
    if len(DROPPED[f"{stage}.{reason}"]) < 5: DROPPED[f"{stage}.{reason}"].append(u)
# Trap fingerprint = crawler/trap_detector.py templates (loaded by path: the package __init__ pulls the
# storage engine). Only DATE-SHAPED templates (calendar loops) are capped: real sites hold legitimate numeric
# templates with hundreds of URLs (/search-results/page/{N}), and no date-shaped one over 20 was seen in 211
# crawls. Sitemap URLs are never dropped.
import importlib.util as _ilu
_tds = _ilu.spec_from_file_location("trap_detector", os.path.join(os.path.dirname(os.path.abspath(__file__)), "crawler", "trap_detector.py"))
_TD = _ilu.module_from_spec(_tds); _tds.loader.exec_module(_TD)
TRAP_N, _tmpl = _TD.DEFAULT_TRAP_THRESHOLD, Counter()
_DATE_KEY = re.compile(r"^(month|date|day|year|week|cal|calendar|ical|eventdate|tribe-bar-date)$", re.I)
_DATE_VAL = re.compile(r"^\d{4}-\d{1,2}(-\d{1,2})?$")
def stage1(u):
    """URL predicates -> drop reason or None. Static extensions are NOT dropped: a linked .jpg/.png/.pdf
    that answers 404 is a real finding; stage 2 keeps their bodies unread."""
    try:
        if not same_site(u): return "offsite"
        q = parse_qsl(urlparse(u).query, keep_blank_values=True)
        if re.search(r"/\d{4}-\d{2}-\d{2}(/|$)", urlparse(u).path) or any(_DATE_KEY.match(k) or _DATE_VAL.match(v) for k, v in q):
            t = _TD._url_to_template(u); _tmpl[t] += 1
            if _tmpl[t] > TRAP_N: return "trap"
        return None
    except Exception as e:                      # failure-closed: an error drops the URL, never parses it
        return f"predicate_error:{type(e).__name__}"

import itertools as _it
_RR_EXITS = _it.cycle([h.strip() for h in (A.curl_ssh or "").split(",") if h.strip()]) if A.curl_ssh else None

def fetch_curl(url, cond=None):
    """One request on the curl transport (subprocess), no redirect followed (fetch() does that). Used with --curl
    for hosts that 429 Python clients. Retries 429 with backoff (shop platforms' velocity limits); every attempt
    waits for the host's reserved slot."""
    import subprocess, time
    for attempt in range(4):
        _tx.pacer(url).wait()        # reserved slot: holds at any concurrency
        try:
            # ACCEPT-ENCODING WALL (2026-08-10, a carpet-cleaning site). Some WAFs
            # ("Checking your browser before accessing. Just a moment...") fingerprint on the
            # PRESENCE of an Accept-Encoding header — curl --compressed sends one, so every page
            # came back as the challenge shell while the SAME curl without --compressed returned
            # the real HTML (deterministic 3/3 both ways). CRAWL_NO_AE=1 drops --compressed so
            # curl sends NO Accept-Encoding at all. The raw-gzip guard below still applies: an
            # origin that gzips unconditionally would abort the run rather than ship mojibake.
            # -D - puts the answer's header block on stdout ahead of the body.
            cmd = ["curl", "-s", "-m", "25", "-A", UA, "-D", "-",
                   "-o", "-", "-w", "\n===CURLMETA===%{http_code}\t%{url_effective}\t%{content_type}", url]
            if not os.environ.get("CRAWL_NO_AE"):
                cmd[2:2] = ["--compressed"]
            for k, v in (cond or {}).items(): cmd[2:2] = ["-H", f"{k}: {v}"]
            if A.proxy:
                cmd[1:1] = ["-x", A.proxy]     # residential proxy to pass IP-reputation WAFs
            # MULTI-EXIT ROUND-ROBIN (a shop 2026-09-22: a second crawl host was available).
            # --curl-ssh accepts a comma list; "local" means run curl here. Each request takes
            # the next exit, so a per-IP velocity limit is shared between the exits. The pace per
            # site (pacer) is unchanged.
            _exit = next(_RR_EXITS) if _RR_EXITS else None
            if _exit and _exit != "local":
                import shlex
                cmd = ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", _exit, " ".join(shlex.quote(c) for c in cmd)]
            _t0 = time.monotonic()               # this attempt only (the wait for the slot is before it)
            _hdr_blocks, _raw, _cut = _curl_stream(cmd)
            _ms = int((time.monotonic() - _t0) * 1000)
            # BINARY/COMPRESSED-BODY GUARD (2026-08-05). curl must send --compressed or an origin
            # that gzips unconditionally hands back raw gzip, which decodes to mojibake: the parser
            # then records a page with a WORD COUNT but no title, no canonical, no headings — and
            # the audit ships "66 pages have no title tag" as a client finding. A WAF behind a
            # proxy does exactly this (it gzips even with no Accept-Encoding, because the proxy
            # downgrades to HTTP/1.0 + `vary: Accept-Encoding`). --compressed is set above; this
            # guard catches any future path that loses it, loudly.
            if _raw[:3] == b"\x1f\x8b\x08" and not _cut:
                print(f"[FATAL] {url}: response is RAW GZIP — curl lost --compressed. Every page "
                      f"would parse as titleless mojibake. Aborting rather than shipping false "
                      f"'missing title/canonical' findings.", file=sys.stderr)
                sys.exit(3)
            out = _raw.decode("utf-8", "replace")
            body, _, meta = out.rpartition("\n===CURLMETA===")
            if _cut:     # curl was stopped before -w: the final header block is the answer
                _fl = _hdr_blocks[-1].split("\n", 1)[0].split() + ["", ""]
                meta = "\t".join([_fl[1], url, _hdr(_hdr_blocks[-1], "content-type")])
                body = "" if _cut == "non_html" else _raw[:BODY_CAP].decode("utf-8", "replace")
            if not meta:
                return _failed(url, "curl no output")
            code, final, ct = (meta.split("\t") + ["", ""])[:3]
            status = int(code) if code.isdigit() else None
            if status == 429 and attempt < 3:
                time.sleep(5 * (2 ** attempt))   # 5s, 10s, 20s
                continue
            # CHALLENGE-PAGE RETRY (a garage-door site 2026-09-22). SiteGround's sg-captcha
            # answers HTTP 202 with a 167-byte meta-refresh to /.well-known/sgcaptcha/. Even through
            # a residential pool 2 of 49 pages drew a flagged exit IP and came back as that shell;
            # the SAME URLs re-fetched 200 on the next rotation. Un-retried, each shell becomes a
            # titleless 0-word row that ships as "missing title / H1 / meta description". Retry with
            # backoff exactly like a 429 — a rotating proxy hands us a new exit each attempt.
            if status == 202 and attempt < 3 and re.search(r"sgcaptcha|sg-captcha|Robot Challenge", body, re.I):
                print(f"[challenge] {url}: 202 sg-captcha shell, retry {attempt+1}/3", file=sys.stderr)
                time.sleep(5 * (2 ** attempt))
                continue
            last = _hdr_blocks[-1] if _hdr_blocks else None
            return {"status": status, "final_url": final or url, "ct": ct, **{k: _hdr(last, h) or None
                    for k, h in (("etag", "etag"), ("last_modified", "last-modified"),
                                 ("content_length", "content-length")) if last is not None},
                    "location": _hdr(last, "location") if last is not None else "",
                    # every X-Robots-Tag of the answer; None = not recorded
                    "xrobots_headers": (None if last is None else
                                        [m.strip() for m in re.findall(r"(?im)^x-robots-tag:\s*(.*?)\s*$", last)]),
                    "redirect_hops": None if last is None else [], "body": body, "body_cut": _cut,
                    **_b1_headers(last, _ms), **_b4_hdr_curl(last),
                    # bytes of the answer's header block (CRLF CRLF included) and of the body as received after
                    # decompression, before text decoding (None = not read: a non-HTML body)
                    "header_bytes": (len(last.encode("latin-1", "replace")) + 4) if last is not None else None,
                    "body_bytes_raw": (None if _cut == "non_html" else
                                       len(_raw) if _cut else len(_raw.rpartition(b"\n===CURLMETA===")[0]))}
        except Exception as e:
            return _failed(url, str(e))

def _failed(url, error, **more):
    """The row of a request that got no answer. None = not recorded."""
    return {"status": None, "error": error, "final_url": url, "ct": "", "xrobots_headers": None,
            "redirect_hops": None, "body": "", "redirected": False, **more}

def _hdr(blk, name):
    m = re.search(rf"(?im)^{name}:\s*(.*?)\s*$", blk)
    return m.group(1) if m else ""

def _b1_headers(blk, ms):
    """From the answer's header block (curl path): every Link header, the Refresh header, and this attempt's
    time. blk None = no header block recorded (the fields stay None = not recorded)."""
    if blk is None:
        return {"link_headers": None, "refresh_header": None, "response_ms": ms}
    return {"link_headers": [m.strip() for m in re.findall(r"(?im)^link:\s*(.*?)\s*$", blk)],
            "refresh_header": _hdr(blk, "refresh") or None, "response_ms": ms}

def _interim(blk):
    """A 1xx or proxy CONNECT block: not the answer itself."""
    first = blk.split("\n", 1)[0]
    parts = first.split()
    st = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    return bool(100 <= st < 200 or "connection established" in first.lower())

def _curl_stream(cmd):
    """Stage 2 on the curl transport: read the header blocks first, then stop curl before a non-HTML
    body or once an HTML body passes BODY_CAP. -> (header blocks, rest, cut: None|'non_html'|'cap')"""
    import subprocess, time
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    buf, cut, end = b"", None, time.time() + 45
    try:
        while True:
            if time.time() > end: raise TimeoutError("curl stream over 45 s")
            ch = p.stdout.read1(65536)
            if not ch: break
            buf += ch
            blocks, rest = _split_curl_headers(buf)
            if blocks and not _interim(blocks[-1]):
                ct = _hdr(blocks[-1], "content-type")
                if ct and "html" not in ct.lower(): cut = "non_html"; break
                if len(rest) > BODY_CAP + 4096: cut = "cap"; break
    finally:
        if p.poll() is None: p.kill()
        p.wait()
    blocks, rest = _split_curl_headers(buf)
    if not cut and blocks and len(rest.rpartition(b"\n===CURLMETA===")[0]) > BODY_CAP: cut = "cap"
    return blocks, rest, cut

def _split_curl_headers(raw):
    """curl -D - output -> ([header blocks], rest). Consumes 1xx blocks and proxy CONNECT blocks, then exactly
    one block of the answer; the rest is body + -w meta."""
    blocks = []
    while raw.startswith(b"HTTP/"):
        cands = [(raw.find(sep), len(sep)) for sep in (b"\r\n\r\n", b"\n\n") if raw.find(sep) >= 0]
        if not cands:
            break
        i, n = min(cands)
        blk = raw[:i].decode("latin-1", "replace")
        blocks.append(blk)
        raw = raw[i + n:]
        if not _interim(blk):
            break                                   # the answer: what follows is the body
    return blocks, raw

def _aio_header_bytes(r):
    """Byte length of the answer's header block as sent: the status line, every header line
    (name, ': ', value, CRLF) and the closing CRLF. None when aiohttp kept no raw headers."""
    try:
        raw = r.raw_headers
        line = f"HTTP/{r.version.major}.{r.version.minor} {r.status} {r.reason or ''}\r\n".encode("latin-1", "replace")
        return len(line) + sum(len(k) + len(v) + 4 for k, v in raw) + 2
    except Exception:
        return None

async def fetch_aio(session, url, cond=None):
    """One request on the aiohttp transport, no redirect followed (fetch() does that)."""
    await _tx.pacer(url).await_slot()
    try:
        _t0 = time.monotonic()                     # response time of this request (after the wait)
        async with session.get(_wire(url), allow_redirects=False, headers=cond, ssl=ssl_for(url),
                               timeout=aiohttp.ClientTimeout(total=25)) as r:
            ct, cut, buf = r.headers.get("content-type", ""), None, bytearray()
            loc = r.headers.get("location", "")
            if ct and "html" not in ct.lower():
                cut = "non_html"                      # stage 2: a non-HTML body is never read
            elif not (loc and r.status in _tx.REDIRECT_STATUSES):
                async for ch in r.content.iter_chunked(65536):
                    buf += ch
                    if len(buf) > BODY_CAP: cut = "cap"; break
            r._body = bytes(buf[:BODY_CAP])           # same decode path as r.text() (aiohttp 3.13)
            body = await r.text(errors="ignore")
            return {"status": r.status, "final_url": str(r.url), "ct": ct, "location": loc,
                    # EVERY X-Robots-Tag header (.get returned only the first)
                    "xrobots_headers": list(r.headers.getall("x-robots-tag", [])), "body": body,
                    "redirect_hops": [], "body_cut": cut,
                    "etag": r.headers.get("etag"), "last_modified": r.headers.get("last-modified"),
                    "content_length": r.headers.get("content-length"),
                    # Link headers (canonical), Refresh header, time to the full (capped) body
                    "link_headers": list(r.headers.getall("link", [])),
                    "refresh_header": r.headers.get("refresh"),
                    "response_ms": int((time.monotonic() - _t0) * 1000),
                    # security, caching and software headers + Set-Cookie of the answer
                    "b4_hdr": _b4_hdr_aio(r.headers), "http_version": None,
                    # bytes of the answer's header block and of the body as received (after decompression,
                    # before text decoding; None = not read: a non-HTML body)
                    "header_bytes": _aio_header_bytes(r),
                    "body_bytes_raw": None if cut == "non_html" else len(buf)}
    except Exception as e:
        return _failed(url, _tx.certificate_error(e) or str(e))

async def fetch(session, url, cond=None):
    """url and the redirects behind it -> the final answer + redirect_hops. The caller has checked url itself against
    robots.txt; every further hop is checked and paced here. Three ways a chain can end without a page:
      robots.txt forbids the next address   {"robots_stop": next address, "redirect_hops": hops}: not measured
      MAX_REDIRECTS, or an address that redirects a second time (no cookies are kept, so it is a loop)
                                            aiohttp: a failed fetch with loop_hops; curl: the last 3xx as the answer
      the next address is not http(s)       a failed fetch"""
    hops, cur, ms, asked = [], url, 0, Counter()
    while True:
        if A.curl:
            r = await asyncio.get_event_loop().run_in_executor(None, fetch_curl, cur, cond)
        else:
            r = await fetch_aio(session, cur, cond)
        ms += r.get("response_ms") or 0
        asked[cur] += 1
        if r["status"] in _tx.REDIRECT_STATUSES and r.get("location"):
            nxt = _tx.redirect_target(cur, r["location"])
            stop = len(hops) >= MAX_REDIRECTS if A.curl else len(hops) + 1 >= MAX_REDIRECTS
            if stop or asked[cur] > 1:
                if not A.curl:
                    hops.append({"url": r["final_url"], "status": r["status"]})
                    return _failed(url, f"too many redirects ({len(hops)} hops)", loop_hops=hops)
            elif nxt is None:
                return _failed(url, f"the address sends visitors to one that is not a web page: {r['location'][:200]}")
            elif not await may_fetch(nxt):
                return {"robots_stop": nxt, "redirect_hops": hops + [{"url": r["final_url"], "status": r["status"]}]}
            else:
                hops.append({"url": r["final_url"], "status": r["status"]})
                cur = nxt
                continue
        if r["status"] is None:
            return dict(r, final_url=url)
        # a redirect is a real hop, not a string difference (on one crawl 74 of 451 rows were encoding-only
        # "redirects" that dropped 200 pages out of content checks)
        return dict(r, redirect_hops=hops if r.get("redirect_hops") is not None else (hops or None),
                    response_ms=ms if r.get("response_ms") is not None else None,
                    redirected=bool(hops) or not _tx.same_url(r["final_url"], url))

def _cutflag(resp):
    """stage 2 flag on the row: body_cut = non_html (header row only) or cap (body cut at BODY_CAP)."""
    c = resp.get("body_cut")
    if c: STAGES[f"stage2.{c}"] += 1
    return {"body_cut": c} if c else {}

# ---- PER-PAGE FIELDS, IN GROUPS -------------------------------------------------------------------------------
# Each group raised extract_schema by one when it was added, and added fields only: an older field never changed
# its name or meaning. rules/ reads them; a crawl whose extract_schema is too old for a rule makes that rule
# report "not measured", never pass. EXTRACT_SCHEMA below is the version this file writes.
EXTRACT_SCHEMA = 9
# ---- schema 2 (crawlability) ---------------------------------------------------------------------------------
#   content_length       the Content-Length header as sent (string) or None (HTML and non-HTML rows)
#   robots_meta_raw      every <meta name=robots|googlebot*|bingbot|...> as written: [{name, content}]
#   canonical_all        every <link rel=canonical> href as written (canonical keeps the first, as before)
#   rel_next / rel_prev  every <link rel=next|prev> href as written
#   hreflang             every <link rel=alternate hreflang> as written: [{lang, href}]
#   jsonld_date_modified dateModified values found in parseable JSON-LD (max 10, as written)
#   resources            same-site CSS / JS / image URLs the page loads, resolved: {css, js, img} (max 100 each)
_RES_CAP = 100
_ROBOTS_META_RX = re.compile(r"^(robots|googlebot(-[a-z]+)?|bingbot|msnbot|slurp|duckduckbot|yandex)$", re.I)

def _clen(resp):
    v = resp.get("content_length")
    return str(v).strip() if v not in (None, "") else None

def _rels(tag):
    r = tag.get("rel")
    return [x.lower() for x in (r if isinstance(r, list) else str(r or "").split())]

def _date_modified(nodes, out, depth=0):
    if depth > 8 or len(out) >= 10:
        return out
    if isinstance(nodes, dict):
        v = nodes.get("dateModified")
        if isinstance(v, str) and v.strip() and len(out) < 10:
            out.append(v.strip()[:40])
        for x in nodes.values():
            if isinstance(x, (dict, list)):
                _date_modified(x, out, depth + 1)
    elif isinstance(nodes, list):
        for x in nodes:
            _date_modified(x, out, depth + 1)
    return out

def _b0_fields(soup, resp, jsonld_nodes):
    base = resp["final_url"]
    links = soup.find_all("link", href=True)
    def hrefs(rel):
        return [l["href"].strip()[:500] for l in links if rel in _rels(l)]
    res = {"css": [], "js": [], "img": []}
    def add(kind, raw):
        raw = (raw or "").strip()
        if not raw or raw.startswith(("data:", "javascript:", "#", "blob:")) or len(res[kind]) >= _RES_CAP:
            return
        u = urldefrag(urljoin(base, raw.replace(" ", "%20")))[0]
        if u.startswith("http") and same_site(u) and u not in res[kind]:
            res[kind].append(u)
    for l in links:
        if "stylesheet" in _rels(l):
            add("css", l["href"])
    for s_ in soup.find_all("script", src=True):
        add("js", s_["src"])
    for i in soup.find_all("img"):
        src = i.get("src") or ""
        add("img", i.get("data-lazy-src") or i.get("data-src") if src.startswith("data:") or not src else src)
    return {
        "robots_meta_raw": [{"name": (m.get("name") or "")[:40], "content": (m.get("content") or "")[:300]}
                            for m in soup.find_all("meta", attrs={"name": _ROBOTS_META_RX})],
        "canonical_all": hrefs("canonical"),
        "rel_next": hrefs("next"), "rel_prev": hrefs("prev"),
        "hreflang": [{"lang": (l.get("hreflang") or "").strip()[:40], "href": l["href"].strip()[:500]}
                     for l in links if "alternate" in _rels(l) and l.get("hreflang") is not None],
        "jsonld_date_modified": _date_modified(jsonld_nodes, []),
        "resources": res,
        "content_length": _clen(resp),
    }

# ---- schema 3 (core, redirects, technical) -------------------------------------------------------------------
# None = not recorded (a transport error).
#   canonical_tags        every <link rel=canonical>: [{href (None = no href attribute), in_head, extra}] (max 10)
#                         extra = its attributes other than rel and href, sorted
#   link_header_canonical canonical URLs named by the HTTP Link header(s) of the final answer, as written
#   refresh_header        the HTTP Refresh header of the final answer, or None
#   http_equiv            every <meta http-equiv>: [{name (lower case), content}] (max 10)
#   js_redirects          inline-script statements that send the browser to a written address (max 3)
#   http_resources        stylesheets, scripts and images loaded from http:// (any host): {css, js, img} (max 20 each)
#   icon_links            every <link> whose rel names an icon: [{rel, href}] (max 10)
#   amphtml               every <link rel=amphtml> href, as written
#   forms                 every <form>: [{method ('' = not set), action (None = not set), text_inputs}] (max 20)
#   title_outside_svg     the first <title> that is not inside an inline <svg> ('' = none)
#   body_bytes            size of the body we read (bytes, after decoding)
#   response_ms           time of the request that gave this row (ms; our crawler's clock and transport)
#   fetch_error           the transport's error text when the request failed (status None), else None
#   loop_hops             (failed rows only) the redirects followed before the transport gave up on a loop;
#                         redirect_hops and redirected keep their old values there (None, False)
_JS_REDIR = re.compile(r"""(?:\b(?:window|document|top|self)\s*\.\s*)?\blocation(?:\s*\.\s*href)?\s*=\s*["']([^"'\s]{1,300})["']"""
                       r"""|\blocation\s*\.\s*(?:replace|assign)\s*\(\s*["']([^"'\s]{1,300})["']\s*\)""")
_TEXT_INPUT = {"", "text", "search"}

def _b1_link_canonicals(resp):
    vals = resp.get("link_headers")
    if vals is None:
        return None
    out = []
    for v in vals:
        for m in re.finditer(r"<([^>]*)>\s*((?:;\s*[^;,<]*)*)", v or ""):
            if re.search(r"""\brel\s*=\s*"?[^";,]*\bcanonical\b""", m.group(2) or "", re.I):
                out.append(m.group(1).strip()[:500])
    return out

def _b1_fields(soup, resp, html):
    base = resp["final_url"]
    links = soup.find_all("link")
    def in_svg(t):
        return any(getattr(a, "name", None) == "svg" for a in t.parents)
    titles = [t for t in soup.find_all("title") if not in_svg(t)]
    httpres = {"css": [], "js": [], "img": []}
    def hres(kind, raw):
        raw = (raw or "").strip()
        if raw.lower().startswith("http://") and len(httpres[kind]) < 20 and raw[:300] not in httpres[kind]:
            httpres[kind].append(raw[:300])
    for l in links:
        if "stylesheet" in _rels(l):
            hres("css", l.get("href"))
    for s_ in soup.find_all("script", src=True):
        hres("js", s_["src"])
    for i in soup.find_all("img"):
        hres("img", i.get("src"))
    jsr = []
    for s_ in soup.find_all("script", src=False):
        if s_.get("type") and not re.search(r"javascript|ecmascript|module", s_.get("type"), re.I):
            continue
        for m in _JS_REDIR.finditer(s_.string or ""):
            if len(jsr) < 3:
                jsr.append(m.group(0)[:200])
    forms = []
    for f in soup.find_all("form")[:20]:
        forms.append({"method": (f.get("method") or "").strip().lower()[:10],
                      "action": (f.get("action").strip()[:300] if f.get("action") is not None else None),
                      "text_inputs": [((x.get("name") or "")[:60]) for x in f.find_all(["input", "textarea"])
                                      if x.name == "textarea" or (x.get("type") or "").strip().lower() in _TEXT_INPUT][:10]})
    return {
        "canonical_tags": [{"href": (l.get("href").strip()[:500] if l.get("href") is not None else None),
                            "in_head": bool(l.find_parent("head")),
                            "extra": sorted(a.lower() for a in l.attrs if a.lower() not in ("rel", "href"))[:10]}
                           for l in links if "canonical" in _rels(l)][:10],
        "link_header_canonical": _b1_link_canonicals(resp),
        "refresh_header": resp.get("refresh_header"),
        "http_equiv": [{"name": (m.get("http-equiv") or "").strip().lower()[:40], "content": (m.get("content") or "")[:300]}
                       for m in soup.find_all("meta", attrs={"http-equiv": True})][:10],
        "js_redirects": jsr,
        "http_resources": httpres,
        "icon_links": [{"rel": " ".join(_rels(l))[:60], "href": (l.get("href") or "").strip()[:300]}
                       for l in links if any("icon" in r for r in _rels(l))][:10],
        "amphtml": [l["href"].strip()[:500] for l in links if "amphtml" in _rels(l) and l.get("href")],
        "forms": forms,
        "title_outside_svg": (titles[0].get_text(strip=True) if titles else ""),
        "body_bytes": len((html or "").encode("utf-8", "replace")),
        "response_ms": resp.get("response_ms"),
        "fetch_error": resp.get("error"),
    }

# ---- schema 4 (structured data, HTML validation, content) ----------------------------------------------------
# jsonld_types above still lists only blocks that parse.
#   jsonld_blocks       every <script type=ld+json>: [{ok, error, lenient, bytes, in_head}] (max 30). ok False =
#                       the block does not parse even leniently (HTML comment / CDATA wrapper and raw control
#                       characters tolerated: lenient True); error = the parser's message ('empty' for no text)
#   jsonld_data         the parsed value of every block that parsed, as a list, kept in page order while the
#                       list stays within 20 KB (JSON text); a block that does not fit is left out and
#                       jsonld_data_cut is True (absent = nothing left out)
#   microdata_types     itemtype names (last path part), sorted, max 20;  rdfa_types: typeof names, max 20
#   markup_breadcrumb_items  itemListElement count of a microdata/RDFa BreadcrumbList (largest), None = none
#   doctype             the <!DOCTYPE ...> text when the document starts with one ('' = it does not)
#   charset_meta        <meta charset> and http-equiv content-type charsets in the source: [{charset, offset
#                       (bytes from the start, as UTF-8), how}] (max 5)
#   head_scan           the served source read as text (comments and script/style/template content left out):
#                       {heads, bodies, htmls (start-tag counts), explicit_head, body_before_html, before_head
#                       (tags or '#text' between <html> and <head> that open the body), invalid_in_head (elements
#                       that end the head early, in order), moved (title/canonical/robots/description/viewport/
#                       hreflang tags written after the first of them), noscript_bad (tags other than link,
#                       style, meta inside a <noscript> in the head)}
#   title_tags          every <title> not inside an inline <svg>: [{in_head, text}] (max 5)
#   meta_descriptions   every <meta name=description>: [{content, in_head}] (max 5)
#   base_tags           every <base>: [{href (None = no href), in_head}] (max 5)
#   body_head_tags      head-only tags found outside the head (meta without itemprop or RDFa property, icon
#                       links): [{tag, what}] (max 10)
#   heading_seq         heading levels in document order (max 300)
#   visible_words / visible_chars   words and characters of the text a visitor sees (no script, style,
#                       noscript, template, svg); text_hash: sha1 of that text (lower case, spaces collapsed),
#                       None for no text; text_simhash: 64-bit simhash of the main text (header, footer, nav and
#                       aside left out), hex, None under 20 words
#   readability         {flesch, words, sentences} (Flesch reading ease of the main text) or {flesch: None, why}
#   top_words           the 5 most used words of the main text (English stop words left out): [[word, n]]
#   text_markers        visible-text samples (max 3 each, 60 chars): mojibake, template ({{ }}, {% %}, <% %>,
#                       [object Object]), todo (TODO: / FIXME:), markdown (**bold**, [label](url)), lorem
#                       (count); code, pre, kbd, samp and textarea are left out of template/todo/markdown
#   client_template     True when the page carries a client-side template framework's attributes (v-, ng-,
#                       x-, :, @, data-bind): its {{ }} are filled by JavaScript
#   copyright_years     years named with (c)/copyright in <footer> or role=contentinfo, the end of a range
#                       taken ([] = a footer without one; None = no footer element)
#   time_first          the first <time datetime> inside the first <article> (else <main>), or None
#   hidden_text         {count, samples: [{chars, how, tag}]} blocks of 80+ characters hidden by an inline style
#                       (display:none, visibility:hidden, font-size:0, text-indent <= -999, opacity:0), not
#                       inside nav, dialogs, details, [hidden] menus or screen-reader-only classes (max 5)
#   id_dupes            id values used more than once: [[id, n]] (max 10)
_JSONLD_CAP = 20 * 1024        # per page
_HEAD_OK = {"meta", "title", "link", "script", "style", "base", "noscript", "template", "basefont", "bgsound", "noframes"}
_SKIP_VISIBLE = {"script", "style", "noscript", "template", "svg", "head", "title", "iframe", "object"}
_SKIP_CODE = {"code", "pre", "kbd", "samp", "textarea"}
_CHROME_TAGS = {"header", "footer", "nav", "aside"}
_MOJIBAKE = re.compile("â€[\u0080-¿ŒœŠšŸŽžƒˆ˜–—"
                       "‘’‚“”„†‡•…‰‹›€™]"
                       "|â„¢|[ÂÃ][ -¿ŒœŠšŸŽžƒˆ˜–—"
                       "‘’‚“”„†‡•…‰‹›€™]")
_TEMPLATE = re.compile(r"\{\{[^{}\n]{0,80}\}\}|\{%[^\n]{0,80}?%\}|<%[^\n]{0,80}?%>|\[object Object\]")
_TODO = re.compile(r"\b(?:TODO|FIXME):")
_MARKDOWN = re.compile(r"\*\*[^*\s][^*\n]{0,80}?\*\*|\[[^\[\]\n]{1,80}\]\((?:https?://|/)[^)\s]{1,200}\)")
_LOREM = re.compile(r"\blorem ipsum\b", re.I)
_HIDE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|"
                   r"text-indent\s*:\s*-\s*\d{3,}|opacity\s*:\s*0(?![.\d])", re.I)
_SR_ONLY = re.compile(r"sr-only|screen-reader|visually-hidden|visuallyhidden|screen_reader|a11y|skip", re.I)
_COPYRIGHT = re.compile(r"(?:©|\(c\)|copyright)[^0-9]{0,30}?((?:19|20)\d{2})(?:\s*[-–—/]\s*((?:19|20)\d{2}))?", re.I)
_STOP = set("a about above after again against all also am an and any are as at be because been before being below "
            "between both but by can could did do does doing down during each few for from further had has have "
            "having he her here hers him his how i if in into is it its just me more most my no nor not now of off on "
            "once only or other our ours out over own same she should so some such than that the their theirs them "
            "then there these they this those through to too under until up very was we were what when where which "
            "while who whom why will with you your yours us get got one can may".split())

def _b2_jsonld_parse(raw):
    """-> (value, error, lenient). Lenient: an HTML comment or CDATA wrapper and raw control characters inside
    strings, which Google's reader accepts; anything else that json cannot read is broken."""
    t = (raw or "").strip()
    if not t:
        return None, "empty", False
    try:
        return json.loads(t), None, False
    except Exception as e:
        err = f"{type(e).__name__}: {e}"[:200]
    t2 = re.sub(r"^(?:<!--|//\s*<!\[CDATA\[|<!\[CDATA\[)\s*", "", t)
    t2 = re.sub(r"\s*(?:-->|//\s*\]\]>|\]\]>)$", "", t2).strip()
    try:
        return json.loads(t2, strict=False), None, True
    except Exception:
        return None, err, False

def _b2_head_scan(html):
    src = html or ""
    src = re.sub(r"<!--.*?(?:-->|$)", " ", src, flags=re.S)
    src = re.sub(r"(<(script|style|template|textarea|title|xmp)\b[^>]*>).*?(</\2\s*>)", r"\1\3", src, flags=re.S | re.I)
    src = re.sub(r"^\ufeff?\s*(?:<\?xml[^>]*>\s*)?(?:<!doctype[^>]*>)?", "", src, flags=re.I)
    def first(rx, at=0):
        m = re.compile(rx, re.I).search(src, at)
        return m.start() if m else None
    out = {"heads": len(re.findall(r"<head[\s>/]", src, re.I)), "bodies": len(re.findall(r"<body[\s>/]", src, re.I)),
           "htmls": len(re.findall(r"<html[\s>/]", src, re.I)), "explicit_head": False, "body_before_html": False,
           "before_head": [], "invalid_in_head": [], "moved": [], "noscript_bad": []}
    hb, hh = first(r"<body[\s>/]"), first(r"<html[\s>/]")
    out["body_before_html"] = hb is not None and hh is not None and hb < hh
    h0 = first(r"<head[\s>/]")
    if h0 is not None:                                   # noscript in the head: what it holds, then its content out
        h1 = first(r"</head\s*>|<body[\s>/]", h0)
        h1 = len(src) if h1 is None else h1
        for m in re.finditer(r"<noscript\b[^>]*>(.*?)</noscript\s*>", src[h0:h1], re.S | re.I):
            for t in re.findall(r"<([a-zA-Z][\w-]*)", m.group(1)):
                if t.lower() not in ("link", "style", "meta") and t.lower() not in out["noscript_bad"] and len(out["noscript_bad"]) < 5:
                    out["noscript_bad"].append(t.lower())
    src = re.sub(r"(<noscript\b[^>]*>).*?(</noscript\s*>)", r"\1\2", src, flags=re.S | re.I)
    state, bad = "start", False
    for m in re.finditer(r"<(/?)([a-zA-Z][\w:-]*)([^>]*)>|([^<]+)", src):
        end, name, attrs, text = m.group(1), (m.group(2) or "").lower(), (m.group(3) or "").lower(), m.group(4)
        if state == "done":
            break
        if text is not None:
            if not text.strip(" \t\n\r\f") or text.lstrip().startswith("!"):
                continue
            if state == "in_head":
                if "#text" not in out["invalid_in_head"]:
                    out["invalid_in_head"].append("#text")
                bad = True
            elif "#text" not in out["before_head"]:
                out["before_head"].append("#text")
            continue
        if end:
            if state == "in_head" and name == "head":
                state = "done"
            continue
        if state in ("start", "in_html"):
            if name == "html":
                state = "in_html"
            elif name == "head":
                state, out["explicit_head"] = "in_head", True
            elif name == "body":
                state = "done"
            elif name not in _HEAD_OK and len(out["before_head"]) < 5 and name not in out["before_head"]:
                out["before_head"].append(name)
            continue
        if name == "body":
            break
        if name in ("html", "head"):
            continue
        if name not in _HEAD_OK:
            if name not in out["invalid_in_head"] and len(out["invalid_in_head"]) < 10:
                out["invalid_in_head"].append(name)
            bad = True
            continue
        if bad:
            kind = None
            if name == "title":
                kind = "title"
            elif name == "link":
                rel = re.search(r"""\brel\s*=\s*["']?([^"'>]+)""", attrs)
                rel = rel.group(1) if rel else ""
                kind = "canonical" if "canonical" in rel else "hreflang" if "alternate" in rel and "hreflang" in attrs else None
            elif name == "meta":
                nm = re.search(r"""\bname\s*=\s*["']?([\w-]+)""", attrs)
                nm = nm.group(1) if nm else ""
                kind = {"robots": "robots", "googlebot": "robots", "description": "description", "viewport": "viewport"}.get(nm)
            if kind and kind not in out["moved"]:
                out["moved"].append(kind)
    if not out["explicit_head"]:
        out["before_head"] = []                         # no <head> tag: the browser opens one itself
    return out

def _b2_types(vals):
    out = []
    for v in vals or []:
        for x in str(v).split():
            x = x.rstrip("/").rsplit("/", 1)[-1].split(":")[-1]
            if x and x not in out:
                out.append(x)
    return sorted(out)[:20]

def _b2_simhash(words):
    if len(words) < 20:
        return None
    v = [0] * 64
    for i in range(len(words) - 2):
        h = int(hashlib.md5(" ".join(words[i:i + 3]).encode("utf-8")).hexdigest()[:16], 16)
        for b in range(64):
            v[b] += 1 if h >> b & 1 else -1
    return "%016x" % sum(1 << b for b in range(64) if v[b] > 0)

def _b2_syllables(w):
    w = w.lower()
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)

def _b2_fields(soup, resp, html):
    from bs4 import Comment, Doctype, CData, ProcessingInstruction, Declaration
    in_head = lambda t: bool(t.find_parent("head"))
    in_svg = lambda t: any(getattr(a, "name", None) == "svg" for a in t.parents)
    # structured data
    blocks, data = [], []
    for s_ in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)})[:30]:
        raw = s_.string if s_.string is not None else s_.get_text()
        val, err, len_ = _b2_jsonld_parse(raw)
        blocks.append({"ok": err is None, "error": err, "lenient": len_, "bytes": len((raw or "").encode("utf-8", "replace")),
                       "in_head": in_head(s_)})
        if err is None:
            data.append(val)
    kept, size, cut = [], 2, False
    for val in data:                              # whole blocks, in order, while the list fits the cap
        n = len(json.dumps(val, ensure_ascii=False).encode("utf-8", "replace")) + 2
        if size + n > _JSONLD_CAP:
            cut = True
            continue
        kept.append(val)
        size += n
    md = soup.find_all(attrs={"itemtype": True})
    rd = soup.find_all(attrs={"typeof": True})
    bc = []
    for el in md:
        if "breadcrumblist" in str(el.get("itemtype")).lower():
            bc.append(len(el.find_all(attrs={"itemprop": re.compile(r"\bitemListElement\b", re.I)})))
    for el in rd:
        if "breadcrumblist" in str(el.get("typeof")).lower():
            bc.append(len(el.find_all(attrs={"property": re.compile(r"\bitemListElement\b", re.I)})))
    # document structure (the served source)
    dt = re.match(r"^\ufeff?\s*(?:<\?xml[^>]*>\s*)?(?:<!--.*?-->\s*)*<!doctype\b\s*([^>]*)>", html or "", re.I | re.S)
    cms = []
    for m in re.finditer(r"<meta\b[^>]*>", html or "", re.I):
        t = m.group(0)
        c = re.search(r"""\bcharset\s*=\s*["']?\s*([\w:.-]+)""", t, re.I)
        if not c:
            continue
        how = "http-equiv" if re.search(r"http-equiv", t, re.I) else "charset"
        cms.append({"charset": c.group(1)[:40], "offset": len(html[:m.start()].encode("utf-8", "replace")), "how": how})
        if len(cms) >= 5:
            break
    titles = [t for t in soup.find_all("title") if not in_svg(t)]
    bht = []
    for m in soup.find_all("meta"):
        if in_head(m) or m.get("itemprop") is not None:
            continue
        if m.get("property") is not None and (m.find_parent(attrs={"typeof": True}) or m.find_parent(attrs={"vocab": True})):
            continue
        what = (m.get("name") or m.get("http-equiv") or ("charset" if m.get("charset") else "") or m.get("property") or "").strip().lower()
        if what and len(bht) < 10:
            bht.append({"tag": "meta", "what": what[:40]})
    for l in soup.find_all("link"):
        if not in_head(l) and any("icon" in r for r in _rels(l)) and len(bht) < 10:
            bht.append({"tag": "link", "what": "icon"})
    # visible text
    vis, main, marks, codeless = [], [], [], []
    for s_ in soup.find_all(string=True):
        if isinstance(s_, (Comment, Doctype, CData, ProcessingInstruction, Declaration)):
            continue
        names = {getattr(a, "name", None) for a in s_.parents}
        if names & _SKIP_VISIBLE:
            continue
        t = str(s_)
        if not t.strip():
            continue
        vis.append(t)
        if not names & _CHROME_TAGS:
            main.append(t)
        if not names & _SKIP_CODE:
            codeless.append(t)
    vtext = re.sub(r"\s+", " ", " ".join(vis)).strip()
    mtext = re.sub(r"\s+", " ", " ".join(main)).strip()
    ctext = re.sub(r"\s+", " ", " ".join(codeless)).strip()
    vwords = re.findall(r"\b\w+\b", vtext)
    mwords = [w.lower() for w in re.findall(r"[A-Za-zÀ-ɏ']+", mtext)]
    lang = (soup.html.get("lang", "") if soup.html else "").strip().lower()
    ascii_share = (sum(1 for w in mwords if w.isascii()) / len(mwords)) if mwords else 0
    english = lang.startswith("en") or (not lang and ascii_share >= 0.9)
    if not mwords:
        read = {"flesch": None, "why": "no text"}
    elif not english:
        read = {"flesch": None, "why": f"not English (lang={lang or 'none'})"}
    else:
        sents = max(1, len(re.findall(r"[.!?]+(?:\s|$)", mtext)))
        syl = sum(_b2_syllables(w) for w in mwords)
        read = {"flesch": round(206.835 - 1.015 * len(mwords) / sents - 84.6 * syl / len(mwords), 1),
                "words": len(mwords), "sentences": sents}
    top = Counter(w for w in mwords if len(w) >= 3 and w not in _STOP).most_common(5) if english and mwords else []
    def samples(rx, text):
        out = []
        for m in rx.finditer(text):
            out.append(text[max(0, m.start() - 20):m.end() + 20][:60])
            if len(out) >= 3:
                break
        return out
    markers = {"mojibake": samples(_MOJIBAKE, vtext), "template": samples(_TEMPLATE, ctext),
               "todo": samples(_TODO, ctext), "markdown": samples(_MARKDOWN, ctext), "lorem": len(_LOREM.findall(vtext))}
    fw = any(k.startswith(("v-", "ng-", "x-", ":", "@", "data-ng-")) or k == "data-bind"
             for t in soup.find_all(True) for k in t.attrs)
    feet = soup.find_all(lambda t: t.name == "footer" or (t.get("role") or "").lower() == "contentinfo")
    years = None
    if feet:
        years = []
        for f in feet:
            for m in _COPYRIGHT.finditer(f.get_text(" ", strip=True)):
                y = int(m.group(2) or m.group(1))
                if y not in years:
                    years.append(y)
    art = soup.find("article") or soup.find("main")
    tm = art.find("time", attrs={"datetime": True}) if art else None
    hid, hcount = [], 0
    for el in soup.find_all(style=_HIDE):
        if el.name in ("script", "style", "template", "noscript") or el.find_parent(style=_HIDE):
            continue
        anc = [el] + list(el.parents)
        if any(getattr(a, "name", None) in ("nav", "dialog", "details", "menu") or
               (hasattr(a, "get") and ((a.get("role") or "").lower() in ("dialog", "alertdialog", "navigation", "menu")
                                       or a.get("aria-modal") is not None
                                       or _SR_ONLY.search(" ".join(a.get("class") or []) + " " + (a.get("id") or ""))))
               for a in anc):
            continue
        tx = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if len(tx) >= 80:
            hcount += 1
            if len(hid) < 5:
                hid.append({"chars": len(tx), "how": _HIDE.search(el.get("style") or "").group(0)[:40], "tag": el.name})
    ids = Counter(t.get("id") for t in soup.find_all(id=True) if isinstance(t.get("id"), str) and t.get("id").strip())
    return {
        "jsonld_blocks": blocks,
        "jsonld_data": kept,
        **({"jsonld_data_cut": True} if cut else {}),
        "microdata_types": _b2_types(el.get("itemtype") for el in md),
        "rdfa_types": _b2_types(el.get("typeof") for el in rd),
        "markup_breadcrumb_items": max(bc) if bc else None,
        "doctype": (dt.group(1).strip()[:100] or "(no name)") if dt else "",
        "charset_meta": cms,
        "head_scan": _b2_head_scan(html),
        "title_tags": [{"in_head": in_head(t), "text": t.get_text(" ", strip=True)[:120]} for t in titles[:5]],
        "meta_descriptions": [{"content": (m.get("content") or "")[:300], "in_head": in_head(m)}
                              for m in soup.find_all("meta", attrs={"name": re.compile(r"^description$", re.I)})[:5]],
        "base_tags": [{"href": (b.get("href").strip()[:300] if b.get("href") is not None else None), "in_head": in_head(b)}
                      for b in soup.find_all("base")[:5]],
        "body_head_tags": bht,
        "heading_seq": [int(h.name[1]) for h in soup.find_all(re.compile(r"^h[1-6]$"))][:300],
        "visible_words": len(vwords), "visible_chars": len(vtext),
        "text_hash": hashlib.sha1(vtext.lower().encode("utf-8", "replace")).hexdigest()[:20] if vwords else None,
        "text_simhash": _b2_simhash(mwords),
        "readability": read, "top_words": [[w, n] for w, n in top],
        "text_markers": markers, "client_template": fw,
        "copyright_years": years,
        "time_first": (tm.get("datetime") or "").strip()[:40] if tm else None,
        "hidden_text": {"count": hcount, "samples": hid},
        "id_dupes": [[k[:60], n] for k, n in ids.most_common(10) if n > 1],
    }


# ---- schema 5 (links, images, URL structure) -----------------------------------------------------------------
# internal_links / external_links rows gain one new
# key: img_alt = the alt text of the image inside a link that has no text of its own (absent otherwise).
#   href_odd        <a href> values the link lists leave out or that a browser cannot use: [{kind, href, text}]
#                   (max 30). kind: empty (href="" or only spaces), javascript (javascript:...), whitespace (spaces
#                   before or after the address; the link still works), scheme (another protocol: ftp:, file:,
#                   intent:, data:, sms:, whatsapp: ... never http, https, tel, mailto), malformed (http/https with
#                   no host, http:/x, http//x, http:\\x)
#   href_odd_n      {kind: count} over the whole page (the list above is capped, the counts are not)
#   contact_links   every tel: and mailto: href as written: [{href, text}] (max 30); contact_links_n = all of them
#   fragment_links  {n: same-page #fragment links judged, missing: [fragments no element id or <a name> carries]
#                   (max 20)}; '#', '#top', '#!..', '#/..' and fragments with = or & (script state) are not judged
#   onclick_nav     elements whose onclick sends the browser to an address (location.href = '..', location.assign(..),
#                   location.replace(..), window.open(..)) and that have no working href of their own:
#                   [{tag, href (the element's href as written, None = none), target, text}] (max 10)
#   local_file_refs href / src / srcset / poster / data-src values naming a file on a computer (file:, C:\ or C:/,
#                   /Users/<name>/Desktop|Documents|Downloads..., /home/<name>/Desktop|Documents|public_html...,
#                   a web server's own folder): [{attr, value}] (max 10)
#   img_tags        the content images images_total counts (tracking pixels and lazy-load stubs left out):
#                   [{src (resolved; the lazy-load source when src is a data: stub; '' = none), alt (None = no alt
#                   attribute), w, h (attribute values as written, None = not set), loading, lazy (bool), srcset
#                   (bool: srcset or data-srcset), pic (inside <picture>)}] (max 100); img_tags_cut = images left out
#   picture_no_img  <picture> elements with no <img> inside
#   figures         {n: <figure> elements, no_caption: those without <figcaption>}
#   inline_svg      {n: outermost inline <svg> elements, bytes: their markup sizes, the 10 largest}
#   bg_images       {n: elements whose inline style sets a background image url(...) (not data:), samples (max 5)}
# Site level: external_checked (the --check-external pass ran to the end), image_checks (None = off; else
#   {cap, candidates, checked: [{url, status, content_type, bytes, final}], stopped}).
_B3_ODD_CAP = 30
_B3_SCHEME = re.compile(r"^([a-z][a-z0-9+.\-]*):", re.I)
_B3_NAV = re.compile(r"""(?:\blocation(?:\s*\.\s*href)?\s*=\s*|\blocation\s*\.\s*(?:assign|replace)\s*\(\s*|"""
                     r"""\bwindow\s*\.\s*open\s*\(\s*)["']([^"'\s]{1,300})["']""", re.I)
_B3_LOCAL = re.compile(r"^(?:file:|[a-z]:[\\/]|/Users/[^/]+/(?:Desktop|Documents|Downloads|Library|Pictures|Dropbox|"
                       r"OneDrive|Sites|Projects|projects)/|/home/[^/]+/(?:Desktop|Documents|Downloads|public_html|"
                       r"htdocs|www|projects|Pictures)/|/var/(?:www)/)", re.I)
_B3_BG = re.compile(r"""background(?:-image)?\s*:[^;]*?url\(\s*['"]?([^'")\s]+)""", re.I)

_B3_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9_-]{0,62})?\.)*[a-z0-9](?:[a-z0-9-]{0,62})?$|^\[[0-9a-f:.]+\]$", re.I)

def _b3_valid_host(u):
    """http://Retrieving%20data.%20Wait... is a broken address, not a link to a site."""
    try:
        h = urlparse(u).netloc.rsplit("@", 1)[-1]
        h = re.sub(r":\d*$", "", h)
    except ValueError:
        return False
    return bool(h) and "%" not in h and bool(_B3_HOST.match(h))

def _b3_href_kind(raw):
    """-> (kind or None, stripped href). None = an ordinary link (http(s), relative, #fragment, tel:, mailto:)."""
    s = (raw or "").strip()
    if not s:
        return "empty", s
    low = s.lower()
    if low.startswith("javascript:"):
        return "javascript", s
    if re.match(r"^https?(?://|:\\|:/?[^/\\])", low):
        return "malformed", s                            # http//x, http:\x, http:/x, https:x
    m = _B3_SCHEME.match(s)
    if m:
        sc = m.group(1).lower()
        if sc in ("http", "https"):
            return ("malformed", s) if not _b3_valid_host(s) else (None, s)
        if sc not in ("tel", "mailto"):
            return "scheme", s
    return None, s

def _b3_fields(soup, resp, imgs):
    base = resp["final_url"]
    me = urldefrag(base)[0]
    odd, odd_n, contacts, n_contacts = [], Counter(), [], 0
    frags, n_frag = [], 0
    ids = {t.get("id") for t in soup.find_all(id=True) if isinstance(t.get("id"), str)}
    ids |= {t.get("name") for t in soup.find_all("a", attrs={"name": True}) if isinstance(t.get("name"), str)}
    for a in soup.find_all("a", href=True):
        raw = a["href"] if isinstance(a["href"], str) else ""
        text = a.get_text(" ", strip=True)[:60]
        if raw and raw != raw.strip() and raw.strip():
            odd_n["whitespace"] += 1
            if len(odd) < _B3_ODD_CAP:
                odd.append({"kind": "whitespace", "href": raw[:150], "text": text})
        kind, s = _b3_href_kind(raw)
        if kind:
            odd_n[kind] += 1
            if len(odd) < _B3_ODD_CAP:
                odd.append({"kind": kind, "href": s[:150], "text": text})
            continue
        low = s.lower()
        if low.startswith(("tel:", "mailto:")):
            n_contacts += 1
            if len(contacts) < 30:
                contacts.append({"href": s[:150], "text": text})
            continue
        if "#" not in s:
            continue
        try:
            absu, frag = urldefrag(urljoin(base, s))
        except ValueError:
            continue
        if not s.startswith("#") and not _tx.same_url(absu, me):
            continue
        frag = frag.strip()
        if (not frag or frag.lower() == "top" or frag.startswith(("!", "/")) or "=" in frag or "&" in frag):
            continue
        n_frag += 1
        if frag not in ids and unquote(frag) not in ids and frag not in frags and len(frags) < 20:
            frags.append(frag[:80])
    onclick = []
    for el in soup.find_all(attrs={"onclick": True}):
        code = el.get("onclick") if isinstance(el.get("onclick"), str) else ""
        m = _B3_NAV.search(code or "")
        if not m:
            continue
        href = el.get("href") if el.name == "a" and isinstance(el.get("href"), str) else None
        if href is not None and _b3_href_kind(href)[0] is None and href.strip() not in ("", "#"):
            continue                                       # a working href: Google follows that
        if len(onclick) < 10:
            onclick.append({"tag": el.name, "href": (href[:150] if href is not None else None),
                            "target": m.group(1)[:150], "text": el.get_text(" ", strip=True)[:60]})
    local = []
    for attr in ("href", "src", "srcset", "poster", "data-src"):
        for el in soup.find_all(attrs={attr: True}):
            v = el.get(attr)
            v = v.strip() if isinstance(v, str) else ""
            if v and _B3_LOCAL.match(v) and len(local) < 10:
                local.append({"attr": attr, "value": v[:150]})
    tags = []
    for i in imgs[:100]:
        src = (i.get("src") or "").strip()
        if not src or src.startswith("data:"):
            src = (i.get("data-lazy-src") or i.get("data-src") or "").strip()
        try:
            src = urljoin(base, src.replace(" ", "%20")) if src and not src.startswith("data:") else ""
        except ValueError:
            src = ""
        alt = i.get("alt") if i.has_attr("alt") else None
        tags.append({"src": src[:300], "alt": (alt.strip()[:300] if isinstance(alt, str) else ("" if alt is not None else None)),
                     "w": (str(i.get("width"))[:10] if i.get("width") is not None else None),
                     "h": (str(i.get("height"))[:10] if i.get("height") is not None else None),
                     "loading": str(i.get("loading") or "").strip().lower()[:10],
                     "lazy": bool(str(i.get("loading") or "").strip().lower() == "lazy" or i.get("data-lazy-src")
                                  or i.get("data-src") or "lazyload" in " ".join(i.get("class") or []).lower()),
                     "srcset": bool(i.get("srcset") or i.get("data-srcset")),
                     "pic": bool(i.find_parent("picture"))})
    svgs = [s_ for s_ in soup.find_all("svg") if not s_.find_parent("svg")]
    bg_n, bg = 0, []
    for el in soup.find_all(style=True):
        st = el.get("style") if isinstance(el.get("style"), str) else ""
        us = [u for u in _B3_BG.findall(st or "") if not u.lower().startswith("data:")]
        if us:
            bg_n += 1
            if len(bg) < 5:
                bg.append(us[0][:150])
    figs = soup.find_all("figure")
    return {
        "href_odd": odd, "href_odd_n": dict(odd_n),
        "contact_links": contacts, "contact_links_n": n_contacts,
        "fragment_links": {"n": n_frag, "missing": frags},
        "onclick_nav": onclick,
        "local_file_refs": local,
        "img_tags": tags, **({"img_tags_cut": len(imgs) - 100} if len(imgs) > 100 else {}),
        "picture_no_img": sum(1 for p_ in soup.find_all("picture") if not p_.find("img")),
        "figures": {"n": len(figs), "no_caption": sum(1 for f in figs if not f.find("figcaption"))},
        "inline_svg": {"n": len(svgs), "bytes": sorted((len(str(s_).encode("utf-8", "replace")) for s_ in svgs),
                                                     reverse=True)[:10]},
        "bg_images": {"n": bg_n, "samples": bg},
    }


# ---- schema 6 (security, performance) ------------------------------------------------------------------------
# None = not recorded (a transport error, no header block).
#   resp_headers      the final answer's security, caching and software headers: {lower-case name: value} for the
#                     names in _B4_HDRS that were sent (a repeated header joined with ', '; 500 characters at most)
#   set_cookies       cookies the final answer set: [{name, secure, httponly, samesite ('' = not set), max_age (None =
#                     not set), expires (as written, None = not set), domain, path}] (max 20; set_cookies_n = all).
#                     A cookie's VALUE is never stored.
#   http_version      HTTP version of the final answer on the curl transport ('2', '1.1' ...); None on aiohttp, which
#                     speaks HTTP/1.1 only (its version says nothing about the server)
#   scripts_ext       <script src>: [{src (resolved), head, async, defer, module, nomodule, integrity}] (max 60;
#                     scripts_ext_n = all)
#   inline_js         inline scripts that run (no src, a JavaScript type): {n, bytes, ws_share (share of whitespace;
#                     None under 500 bytes), block_comments (/* */ that are not /*! licences), sourcemap (scripts that
#                     name a sourceMappingURL), obfuscated: [{bytes, entropy, calls}] (max 3; 1 KB+ scripts with a
#                     200+ character run of one token and eval / Function / atob / fromCharCode / unescape or a packer)}
#   stylesheets       <link rel=stylesheet>: [{href (resolved), head, integrity, media}] (max 40; stylesheets_n = all)
#   inline_css        <style> blocks: {n, bytes, ws_share, sourcemap, font_face (@font-face rules), font_display (those
#                     with font-display)}
#   hints             {preconnect: [origins], dns_prefetch: [origins], preload: [{href, as, fetchpriority}]} (max 20 each)
#   blank_links       {n: links to other sites that open a new tab (target=_blank), unsafe: those without rel noopener
#                     or noreferrer, samples (max 5)}
#   forms_sec         every <form>: [{action (resolved; '' = this page), method, password (holds a password field)}]
#                     (max 20)
#   password_inputs   <input type=password> on the page
#   paste_blocked     inputs whose onpaste attribute returns false or calls preventDefault: {n, samples (max 5)}
#   protocol_relative src / href values that start with // (no protocol): {n, samples (max 5)}
#   secrets           credentials written in the page's code: [{kind, masked, where (script, comment, html), level}]
#                     (max 10; secrets_n = all). MASKED HERE: the full value never leaves _b4_secrets.
#   signin_links      links whose text says 'sign in / log in / continue with <brand>': [{brand, text, href}] (max 10)
#   dom               {nodes, depth, max_children}
#   meta_referrer     <meta name=referrer> content, or None
# Site level: crawled_at (UTC start of this crawl), accept_encoding (what our page requests offered: '' = nothing,
#   None = unknown, e.g. curl on an ssh exit), tls (None = off (CHECK_TLS=0); else {hosts: [{host, port, ok (None =
#   no answer), error, version, alpn, not_after, not_before, issuer, days_left}], budget_s, stopped}): ONE TLS
#   handshake per https host of the crawl (4 hosts at most, 6 s each, 20 s in all), after the crawl is complete.
_B4_HDRS = ("strict-transport-security", "content-security-policy", "content-security-policy-report-only",
            "x-frame-options", "x-content-type-options", "referrer-policy", "permissions-policy", "feature-policy",
            "cross-origin-opener-policy", "server", "x-powered-by", "x-aspnet-version", "x-aspnetmvc-version",
            "x-generator", "content-encoding", "cache-control", "expires", "alt-svc", "sourcemap", "x-sourcemap",
            "vary")
_B4_JS_TYPE = re.compile(r"javascript|ecmascript|^module$|^text/babel$", re.I)
_B4_CALLS = (("eval", re.compile(r"\beval\s*\(")), ("Function", re.compile(r"\bnew\s+Function\s*\(|\bFunction\s*\(")),
             ("atob", re.compile(r"\batob\s*\(")), ("fromCharCode", re.compile(r"fromCharCode")),
             ("unescape", re.compile(r"\bunescape\s*\(")))
_B4_PACKER = re.compile(r"eval\s*\(\s*function\s*\(\s*p\s*,\s*a\s*,\s*c\s*,\s*k\s*,\s*e\s*,", re.I)
_B4_RUN = re.compile(r"[A-Za-z0-9+/=_\\%$-]{200,}")
_B4_SIGNIN = re.compile(r"\b(?:sign|log)\s*-?\s*in\s+(?:with|using|via)\s+(google|microsoft|apple|facebook|paypal|amazon|"
                        r"github|linkedin|twitter|x)\b|\bcontinue\s+with\s+(google|microsoft|apple|facebook|paypal|"
                        r"amazon|github|linkedin|twitter|x)\b", re.I)
# Credentials only: keys that are public by design (Google Maps/Firebase browser keys AIza..., Stripe pk_live_,
# Mapbox pk., Supabase anon JWTs, reCAPTCHA / Turnstile site keys, Sentry DSNs, Algolia search keys) are never listed.
# (kind, pattern with one group (or a group named v = the value), level). A key must not continue a longer word: every
# prefix pattern starts with (?<![\w-]) (\b fired inside cache-key-<md5> after the hyphen).
_NW = r"(?<![\w-])"
_B4_SECRETS = [
    ("private key", re.compile(r"(-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----)"), "fail"),
    ("AWS secret access key", re.compile(r"""(?i)aws.{0,20}?(?:secret|private).{0,20}?['"\s:=]+([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"""), "fail"),
    ("AWS access key ID", re.compile(_NW + r"((?:AKIA|ASIA)[0-9A-Z]{16})(?![\w-])"), "warn"),
    ("Stripe secret key", re.compile(_NW + r"((?:sk|rk)_live_[0-9A-Za-z]{20,})"), "fail"),
    ("Stripe test secret key", re.compile(_NW + r"(sk_test_[0-9A-Za-z]{20,})"), "warn"),
    ("GitHub token", re.compile(_NW + r"(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})"), "fail"),
    ("Slack token", re.compile(_NW + r"(xox[abposr]-[0-9A-Za-z-]{10,})"), "fail"),
    ("Slack webhook", re.compile(r"(https://hooks\.slack\.com/services/T[0-9A-Z]{6,}/B[0-9A-Z]{6,}/[0-9A-Za-z]{20,})"), "fail"),
    ("OpenAI key", re.compile(_NW + r"(sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}T3BlbkFJ[A-Za-z0-9_-]{20,}|sk-proj-[A-Za-z0-9_-]{48,})"), "fail"),
    ("Anthropic key", re.compile(_NW + r"(sk-ant-(?:api|admin)\d{2}-[A-Za-z0-9_-]{80,})"), "fail"),
    ("SendGrid key", re.compile(_NW + r"(SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43})"), "fail"),
    ("Mailgun key", re.compile(_NW + r"(key-[0-9a-f]{32})(?![\w-])"), "fail"),
    ("Google OAuth client secret", re.compile(_NW + r"(GOCSPX-[A-Za-z0-9_-]{28})"), "fail"),
    ("Shopify token", re.compile(_NW + r"(shp(?:at|ss|ca|pa)_[a-fA-F0-9]{32})(?![\w-])"), "fail"),
    ("npm token", re.compile(_NW + r"(npm_[A-Za-z0-9]{36})(?![\w-])"), "fail"),
    ("Mapbox secret token", re.compile(_NW + r"(sk\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,})"), "fail"),
    ("Telegram bot token", re.compile(r"(?<![\w:])(\d{8,10}:AA[A-Za-z0-9_-]{33})(?![\w-])"), "fail"),
    ("Square secret", re.compile(_NW + r"(sq0csp-[0-9A-Za-z_-]{43})"), "fail"),
    ("Braintree/PayPal token", re.compile(r"(access_token\$production\$[0-9a-z]{16}\$[0-9a-f]{32})"), "fail"),
    ("database address with password", re.compile(
        _NW + r"""((?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|amqps?|mssql|sqlserver)://[^\s:/@'"<>]{1,64}:"""
        r"""[^\s@'"<>/]{1,128}@[^\s/'"<>?]{1,200})"""), "fail"),
    # Passwords in configuration. A quoted value after a password key in JavaScript / JSON
    # (password: "...", "db_password": "...", smtpPass = '...'), an environment line (DB_PASSWORD=..., APP_SECRET=...:
    # upper-case names only) and wp-config.php defines. Form fields (name="password", type="password") are attributes,
    # never assignments, so they do not match; placeholders and labels are left out in _b4_value_ok.
    ("password in code", re.compile(
        r"""(?<![\w$-])["']?(?:[A-Za-z]{1,20}[_-]?)?(?i:password|passwd|pwd)["']?\s*[:=]\s*(?P<q>["'])(?P<v>[^"'\s]{6,128})(?P=q)"""), "fail"),
    ("password in a settings line", re.compile(
        r"""(?<![\w-])(?:export\s+)?(?:[A-Z][A-Z0-9_]{0,40})?(?:PASSWORD|PASSWD|_PWD|SECRET)(?:_[A-Z0-9]+)*\s*=\s*["']?(?P<v>[^\s"'<>]{6,200})"""), "fail"),
    ("WordPress config secret", re.compile(
        r"""define\(\s*['"](?:DB_PASSWORD|AUTH_KEY|SECURE_AUTH_KEY|LOGGED_IN_KEY|NONCE_KEY|AUTH_SALT|SECURE_AUTH_SALT|"""
        r"""LOGGED_IN_SALT|NONCE_SALT)['"]\s*,\s*(?P<q>['"])(?P<v>[^'"]{6,200})(?P=q)"""), "fail"),
]
_B4_PASSWORD_KINDS = ("password in code", "password in a settings line", "WordPress config secret")
_B4_PLACEHOLDER = re.compile(r"example|xxxx|\*\*\*|•|your[_-]?|<[^>]*>|\$\{|\{\{|%\(|changeme|placeholder|dummy|sample|"
                             r"_here$|unique phrase|^(?:password|pass|passwd|secret|pwd|test)$", re.I)
_B4_MASKED = re.compile(r"… \(length \d+\)|•••")      # what a masked value looks like (never fetched, never re-masked)


def _b4_value_ok(kind, v):
    """False for a placeholder or a label, never a credential."""
    if _B4_MASKED.search(v):
        return False
    if kind in _B4_PASSWORD_KINDS:
        low = v.lower()
        if _B4_PLACEHOLDER.search(v) or "passw" in low or len(set(v)) < 4:
            return False
        if kind == "WordPress config secret":
            return True                                    # salts are free text; only the template's text is left out
        if v[0] in "#./[(:@!%&*" or low.startswith(("http", "www.")) or re.search(r"[\[\](){}<>=/\\]", v):
            return False                                   # a selector, address, template or code, not a password
        return bool(re.search(r"[A-Za-z]", v)) and bool(re.search(r"[\d\W_]", v))   # a word alone is a label
    return kind == "private key" or not _B4_PLACEHOLDER.search(v)


def _b4_find(text):
    """Every credential in a text: [(kind, value, level, position)], placeholders and public keys left out. The values
    live only in memory: the callers store _b4_mask(kind, value)."""
    out, seen = [], set()
    for kind, rx, level in _B4_SECRETS:
        for m in rx.finditer(text or ""):
            v = m.group("v") if "v" in rx.groupindex else m.group(1)
            if not v or v in seen:
                continue
            lvl = level
            if kind == "AWS access key ID":
                if "EXAMPLE" in v or re.search(r"(X-Amz-Credential=|AWSAccessKeyId=)\s*$", text[max(0, m.start() - 30):m.start()], re.I):
                    continue                       # AWS's documented example key; a pre-signed address names its key on purpose
            elif kind == "database address with password":
                mm = re.match(r"[a-z+]+://([^:]*):([^@]*)@([^/:?]*)", v, re.I)
                if not mm or _B4_PLACEHOLDER.search(mm.group(2)) or _B4_PLACEHOLDER.search(mm.group(1)) or _B4_MASKED.search(v):
                    continue                       # user:password@ ..., <user>:<password>@ ... in documentation
                if re.match(r"(localhost|127\.|0\.0\.0\.0|\[?::1)", mm.group(3) or "", re.I):
                    lvl = "warn"
            elif not _b4_value_ok(kind, v):
                continue
            seen.add(v)
            out.append((kind, v, lvl, m.start()))
    return out


def _b4_scrub(obj, *texts):
    """ONE masking step at the point of storing. Every credential found in the record (any field: link
    addresses, script addresses, redirects, text samples) or in the page source it came from is replaced by its masked
    form in every string of the record, so no stored or printed value holds it whole."""
    found = {}
    for t in (json.dumps(obj, ensure_ascii=False),) + texts:
        for kind, v, _l, _p in _b4_find(t):
            found.setdefault(v, _b4_mask(kind, v))
    if not found:
        return obj
    vals = sorted(found, key=len, reverse=True)

    def walk(x):
        if isinstance(x, str):
            for v in vals:
                if v in x:
                    x = x.replace(v, found[v])
            return x
        if isinstance(x, list):
            return [walk(y) for y in x]
        if isinstance(x, dict):
            return {k: walk(y) for k, y in x.items()}
        return x
    return walk(obj)


def _b4_hdr_aio(h):
    """aiohttp: the _B4_HDRS subset + every Set-Cookie of the final answer (name -> [values])."""
    out = {}
    for n in _B4_HDRS + ("set-cookie",):
        v = h.getall(n, [])
        if v:
            out[n] = [str(x) for x in v]
    return out


def _b4_hdr_curl(blk):
    """curl: the same from the final header block, and the HTTP version of its status line. blk None = not recorded."""
    if blk is None:
        return {"b4_hdr": None, "http_version": None}
    out = {}
    for m in re.finditer(r"(?im)^([a-z0-9-]+):[ \t]*(.*?)\s*$", blk):
        n = m.group(1).lower()
        if n in _B4_HDRS or n == "set-cookie":
            out.setdefault(n, []).append(m.group(2))
    mv = re.match(r"HTTP/([\d.]+)", blk.split("\n", 1)[0].strip())
    return {"b4_hdr": out, "http_version": mv.group(1) if mv else None}


def _b4_cookie(raw):
    """One Set-Cookie header -> its name and attributes. The value is dropped here and never stored."""
    parts = [x.strip() for x in str(raw or "").split(";")]
    if not parts or "=" not in parts[0]:
        return None
    attrs = {}
    for x in parts[1:]:
        k, _, v = x.partition("=")
        attrs[k.strip().lower()] = v.strip()
    try:
        ma = int(attrs["max-age"]) if attrs.get("max-age") not in (None, "") else None
    except ValueError:
        ma = None
    return {"name": parts[0].split("=", 1)[0].strip()[:80], "secure": "secure" in attrs, "httponly": "httponly" in attrs,
            "samesite": attrs.get("samesite", "").lower()[:10], "max_age": ma,
            "expires": (attrs.get("expires") or None) and attrs["expires"][:40],
            "domain": attrs.get("domain", "")[:100], "path": attrs.get("path", "")[:100]}


def _b4_mask(kind, v):
    """What the crawl record keeps of a credential: never the whole of it."""
    if kind in _B4_PASSWORD_KINDS:
        return f"••• (length {len(v)})"            # nothing of a password is kept
    if kind == "private key":
        return v                                   # the BEGIN line only; the key itself is never matched
    if kind == "database address with password":
        m = re.match(r"([a-z+]+)://([^:]*):([^@]*)@(.*)", v, re.I)
        if m:
            return f"{m.group(1)}://{m.group(2)[:2]}…:•••@{m.group(4)[:60]}"
    keep = min(8, max(2, len(v) // 4))
    return f"{v[:keep]}… (length {len(v)})"


def _b4_secrets(html):
    """Credentials in the page's own code (passive: the HTML the crawl already fetched; never tried, never stored
    whole). -> ([{kind, masked, where, level}] max 10, count)."""
    spans = {"comment": [(m.start(), m.end()) for m in re.finditer(r"<!--[\s\S]*?-->", html)],
             "script": [(m.start(), m.end()) for m in re.finditer(r"<script\b[\s\S]*?</script\s*>", html, re.I)]}

    def where(i):
        for w in ("comment", "script"):
            if any(a <= i < b for a, b in spans[w]):
                return w
        return "html"
    out, n = [], 0
    for kind, v, lvl, pos in _b4_find(html):
        n += 1
        if len(out) < 10:
            out.append({"kind": kind, "masked": _b4_mask(kind, v), "where": where(pos), "level": lvl})
    return out, n


def _b4_entropy(s):
    import math
    if not s:
        return 0.0
    c = Counter(s)
    return -sum(k / len(s) * math.log2(k / len(s)) for k in c.values())


def _b4_ws(text):
    return round(sum(1 for ch in text if ch.isspace()) / len(text), 3) if len(text.encode("utf-8", "replace")) >= 500 else None


def _b4_origin(u):
    try:
        p = urlparse(u)
    except ValueError:
        return ""
    return f"{p.scheme + ':' if p.scheme else ''}//{(p.netloc or '').lower()}" if p.netloc else ""


def _b4_fields(soup, resp, html):
    base = resp["final_url"]
    hb = resp.get("b4_hdr")
    if hb is None:
        rh, ck, ckn = None, None, None
    else:
        rh = {n: ", ".join(v)[:500] for n, v in hb.items() if n != "set-cookie"}
        raw_ck = hb.get("set-cookie") or []
        ck = [c for c in (_b4_cookie(x) for x in raw_ck[:20]) if c]
        ckn = len(raw_ck)

    def head_of(t):
        return t.find_parent("head") is not None

    def res(u):
        u = (u or "").strip()
        try:
            return urljoin(base, u)[:300] if u else ""
        except ValueError:
            return u[:300]
    sx, n_sx = [], 0
    ijs = {"n": 0, "bytes": 0, "ws_share": None, "block_comments": 0, "sourcemap": 0, "obfuscated": []}
    js_text = []
    for s_ in soup.find_all("script"):
        if s_.get("src") is not None:
            n_sx += 1
            if len(sx) < 60:
                sx.append({"src": res(s_.get("src")), "head": head_of(s_), "async": s_.has_attr("async"),
                           "defer": s_.has_attr("defer"), "module": (s_.get("type") or "").strip().lower() == "module",
                           "nomodule": s_.has_attr("nomodule"), "integrity": bool(s_.get("integrity"))})
            continue
        typ = (s_.get("type") or "").strip()
        if typ and not _B4_JS_TYPE.search(typ):
            continue                                  # JSON-LD, templates, JSON data
        code = s_.string if s_.string is not None else s_.get_text()
        code = code or ""
        ijs["n"] += 1
        ijs["bytes"] += len(code.encode("utf-8", "replace"))
        js_text.append(code)
        ijs["block_comments"] += len(re.findall(r"/\*(?!!)[\s\S]*?\*/", code))
        if re.search(r"[#@]\s*sourceMappingURL=", code):
            ijs["sourcemap"] += 1
        if len(code) >= 1000 and len(ijs["obfuscated"]) < 3:
            calls = [n for n, rx in _B4_CALLS if rx.search(code)] + (["packer"] if _B4_PACKER.search(code) else [])
            runs = _B4_RUN.findall(code) if calls else []
            if runs:
                top = max(runs, key=len)
                e = _b4_entropy(top)
                if e >= 4.5 or "packer" in calls:
                    ijs["obfuscated"].append({"bytes": len(code.encode("utf-8", "replace")), "entropy": round(e, 2),
                                              "calls": calls})
    ijs["ws_share"] = _b4_ws("".join(js_text)) if js_text else None
    links = soup.find_all("link")
    css, n_css = [], 0
    hints = {"preconnect": [], "dns_prefetch": [], "preload": []}
    for l in links:
        rels = _rels(l)
        if "stylesheet" in rels:
            n_css += 1
            if len(css) < 40:
                css.append({"href": res(l.get("href")), "head": head_of(l), "integrity": bool(l.get("integrity")),
                            "media": (l.get("media") or "").strip().lower()[:40]})
        for r_, k in (("preconnect", "preconnect"), ("dns-prefetch", "dns_prefetch")):
            if r_ in rels and l.get("href"):
                o = _b4_origin(res(l.get("href")))
                if o and o not in hints[k] and len(hints[k]) < 20:
                    hints[k].append(o)
        if "preload" in rels and len(hints["preload"]) < 20:
            hints["preload"].append({"href": res(l.get("href")), "as": (l.get("as") or "").strip().lower()[:20],
                                     "fetchpriority": (l.get("fetchpriority") or "").strip().lower()[:10]})
    css_text = [st.get_text() or "" for st in soup.find_all("style")]
    allcss = "".join(css_text)
    ffs = re.findall(r"@font-face\s*\{[^}]*\}", allcss, re.I)
    icss = {"n": len(css_text), "bytes": len(allcss.encode("utf-8", "replace")), "ws_share": _b4_ws(allcss) if allcss else None,
            "sourcemap": len(re.findall(r"[#@]\s*sourceMappingURL=", allcss)),
            "font_face": len(ffs), "font_display": sum(1 for f in ffs if re.search(r"font-display\s*:", f, re.I))}
    bl = {"n": 0, "unsafe": 0, "samples": []}
    for a in soup.find_all("a", href=True):
        if str(a.get("target") or "").strip().lower() != "_blank":
            continue
        u = res(a.get("href"))
        if not u.lower().startswith(("http://", "https://")) or same_site(u):
            continue
        bl["n"] += 1
        rel = [x.lower() for x in (a.get("rel") if isinstance(a.get("rel"), list) else str(a.get("rel") or "").split())]
        if "noopener" not in rel and "noreferrer" not in rel:
            bl["unsafe"] += 1
            if len(bl["samples"]) < 5:
                bl["samples"].append(u[:150])
    fs = []
    for f in soup.find_all("form")[:20]:
        act = f.get("action")
        act = act.strip() if isinstance(act, str) else ""
        fs.append({"action": res(act) if act else "", "method": (f.get("method") or "get").strip().lower()[:10],
                   "password": f.find("input", attrs={"type": re.compile(r"^\s*password\s*$", re.I)}) is not None})
    pb = {"n": 0, "samples": []}
    for el in soup.find_all(attrs={"onpaste": True}):
        if re.search(r"return\s+false|preventDefault", str(el.get("onpaste") or "")):
            pb["n"] += 1
            if len(pb["samples"]) < 5:
                pb["samples"].append(f"{el.name} {(el.get('name') or el.get('id') or el.get('type') or '')}".strip()[:80])
    pr = {"n": 0, "samples": []}
    for attr in ("src", "href"):
        for el in soup.find_all(attrs={attr: True}):
            v = el.get(attr)
            v = v.strip() if isinstance(v, str) else ""
            if v.startswith("//") and not v.startswith("///"):
                pr["n"] += 1
                if len(pr["samples"]) < 5:
                    pr["samples"].append(f"{el.name} {attr}={v[:120]}")
    sec, n_sec = _b4_secrets(html or "")
    si = []
    for a in soup.find_all("a", href=True):
        t = a.get_text(" ", strip=True)[:80]
        m = _B4_SIGNIN.search(t or "")
        if m and len(si) < 10:
            si.append({"brand": (m.group(1) or m.group(2)).lower(), "text": t, "href": res(a.get("href"))})
    nodes, depth, maxc = 0, 0, 0
    root = soup.html or soup
    stack = [(root, 1)]
    while stack:
        el, d = stack.pop()
        nodes += 1
        depth = max(depth, d)
        kids = [c for c in el.children if getattr(c, "name", None)]
        maxc = max(maxc, len(kids))
        stack.extend((c, d + 1) for c in kids)
    mr = soup.find("meta", attrs={"name": re.compile(r"^referrer$", re.I)})
    return {
        "resp_headers": rh, "set_cookies": ck, "set_cookies_n": ckn, "http_version": resp.get("http_version"),
        "scripts_ext": sx, "scripts_ext_n": n_sx, "inline_js": ijs,
        "stylesheets": css, "stylesheets_n": n_css, "inline_css": icss, "hints": hints,
        "blank_links": bl, "forms_sec": fs,
        "password_inputs": len(soup.find_all("input", attrs={"type": re.compile(r"^\s*password\s*$", re.I)})),
        "paste_blocked": pb, "protocol_relative": pr,
        "secrets": sec, "secrets_n": n_sec, "signin_links": si,
        "dom": {"nodes": nodes, "depth": depth, "max_children": maxc},
        "meta_referrer": ((mr.get("content") or "").strip()[:60] if mr else None),
    }


# ---- schema 7 (JavaScript rendering, mobile) -----------------------------------------------------------------
# viewport above still holds the FIRST viewport tag's content.
# The rendered facts (title, links, console, file requests, the phone-width render) are not crawl fields: render-check.py
# records them for its small page sample in <case>/render.json (rules/renderdata.py reads it).
#   viewport_tags    every <meta name=viewport> content as written (max 5; 300 characters each)
#   image_maps       {n: <map> elements holding an <area> with an href, usemap: <img usemap> elements}
#   hashbang         {n: <a href> values on this site that hold a '#!' route ('#!/page', '/#!page'; a bare '#!' is a
#                    do-nothing link and not counted): the retired AJAX crawling scheme, samples (max 5)}
#   meta_fragment    True when the page carries <meta name=fragment content="!"> (same scheme)
#   document_write   inline scripts that run and call document.write( or document.writeln(
#   media_alternates every <link rel=alternate media=...> (separate mobile addresses): [{href (resolved), media}] (max 5)
_B5_DOCWRITE = re.compile(r"\bdocument\s*\.\s*write(?:ln)?\s*\(")
_B5_HASHBANG = re.compile(r"#!/?[A-Za-z0-9_%-]")


def _b5_fields(soup, resp, html):
    base = resp["final_url"]

    def res(u):
        u = (u or "").strip()
        try:
            return urljoin(base, u)[:300] if u else ""
        except ValueError:
            return u[:300]
    maps = [m for m in soup.find_all("map") if m.find("area", href=True) is not None]
    hb = {"n": 0, "samples": []}
    for a in soup.find_all("a", href=True):
        h = (a.get("href") or "").strip()
        if not _B5_HASHBANG.search(h):
            continue                                  # a bare href="#!" is a do-nothing link (Materialize), not a route
        u = res(h)
        if u.lower().startswith(("http://", "https://")) and not same_site(u):
            continue
        hb["n"] += 1
        if len(hb["samples"]) < 5:
            hb["samples"].append(h[:150])
    frag = any((m.get("content") or "").strip() == "!"
               for m in soup.find_all("meta", attrs={"name": re.compile(r"^fragment$", re.I)}))
    dw = 0
    for s_ in soup.find_all("script"):
        if s_.get("src") is not None:
            continue
        typ = (s_.get("type") or "").strip()
        if typ and not _B4_JS_TYPE.search(typ):
            continue
        code = (s_.string if s_.string is not None else s_.get_text()) or ""
        if _B5_DOCWRITE.search(code):
            dw += 1
    ma = []
    for l in soup.find_all("link", href=True):
        if "alternate" in _rels(l) and (l.get("media") or "").strip() and len(ma) < 5:
            ma.append({"href": res(l.get("href")), "media": (l.get("media") or "").strip()[:120]})
    return {
        "viewport_tags": [(m.get("content") or "").strip()[:300]
                          for m in soup.find_all("meta", attrs={"name": re.compile(r"^viewport$", re.I)})][:5],
        "image_maps": {"n": len(maps), "usemap": len(soup.find_all("img", attrs={"usemap": True}))},
        "hashbang": hb, "meta_fragment": frag, "document_write": dw, "media_alternates": ma,
    }


# ---- schema 8 (languages, social, trust, AI readiness) -------------------------------------------------------
# open_graph and twitter above still merge property= and name= tags, the last value of a name winning; lang is
# still the <html lang> as written. Every string goes through the row's
# _b4_scrub like every other field.
#   social_meta          every <meta> whose property or name starts with og:, twitter:, article: or fb:, in page order:
#                        [{attr ('property' | 'name'), key (lower case), content (300 characters at most)}] (max 40;
#                        social_meta_n = all of them)
#   link_header_hreflang hreflang entries of the HTTP Link header(s) of the final answer, as written: [{lang, href}]
#                        (max 20); None = no header block recorded
#   geo_meta             <meta name=geo.position|geo.placename|geo.region|ICBM>: {lower-case name: content} (max 5)
#   llms_refs            references to an llms.txt file: <link rel=llms> and <meta name=llms> values, and <link> or <a>
#                        hrefs ending in /llms.txt or /llms-full.txt, as written (max 5)
#   author_signals       {meta: <meta name=author> content (100 characters; None = no tag), rel_author: <a>/<link>
#                        rel=author count, byline: elements whose class, id or itemprop names an author or byline}
#   text_flags           words in the visible text: {affiliate_disclosure: bool, disclaimer: bool}
#   b7_error             (only when the capture above failed on this page) the error; the fields above are then absent
_B7_SOCIAL = re.compile(r"^(og|twitter|article|fb):", re.I)
_B7_GEO = re.compile(r"^(geo\.(position|placename|region)|icbm)$", re.I)
_B7_LLMS = re.compile(r"/llms(-full)?\.txt$", re.I)
_B7_BYLINE = re.compile(r"(?:^|[\s_-])(author|byline|post-author|entry-author)(?:$|[\s_-])", re.I)
_B7_AFFILIATE = re.compile(r"\b(affiliate (links?|commissions?|disclosure|programs?|partners?)|as an amazon associate|"
                           r"(we|i) (may )?earn (a )?(small )?commissions?|earns? (a )?commission|paid (partnership|"
                           r"promotion)|sponsored (post|content)|contains? affiliate links?)\b", re.I)
_B7_DISCLAIMER = re.compile(r"\b(disclaimer|not (intended as |a substitute for )?(professional )?(medical|legal|"
                            r"financial|tax|investment) advice|for (general )?informational purposes only|consult (a|"
                            r"your) (doctor|physician|attorney|lawyer|financial (advisor|adviser)|healthcare provider|"
                            r"tax professional|licensed)|does not constitute (legal|financial|medical) advice)\b", re.I)


def _b7_link_hreflang(resp):
    vals = resp.get("link_headers")
    if vals is None:
        return None
    out = []
    for v in vals:
        for m in re.finditer(r"<([^>]*)>\s*((?:;\s*[^;,<]*)*)", v or ""):
            params = m.group(2) or ""
            hl = re.search(r"""\bhreflang\s*=\s*"?([^";,\s]*)""", params, re.I)
            if hl and re.search(r"""\brel\s*=\s*"?[^";,]*\balternate\b""", params, re.I) and len(out) < 20:
                out.append({"lang": hl.group(1).strip()[:40], "href": m.group(1).strip()[:500]})
    return out


def _b7_fields(soup, resp, html):
    sm = []
    n_sm = 0
    geo = {}
    meta_author = None
    llms = []
    for m in soup.find_all("meta"):
        prop, name = (m.get("property") or "").strip(), (m.get("name") or "").strip()
        attr, key = ("property", prop) if _B7_SOCIAL.match(prop) else ("name", name) if _B7_SOCIAL.match(name) else (None, "")
        if attr:
            n_sm += 1
            if len(sm) < 40:
                sm.append({"attr": attr, "key": key.lower()[:60], "content": (m.get("content") or "")[:300]})
        if _B7_GEO.match(name) and len(geo) < 5:
            geo[name.lower()] = (m.get("content") or "")[:120]
        if name.lower() == "author" and meta_author is None:
            meta_author = (m.get("content") or "")[:100]
        if name.lower() == "llms" and len(llms) < 5:
            llms.append((m.get("content") or "")[:200])
    rel_author = 0
    for t in soup.find_all(["a", "link"]):
        rels = _rels(t)
        h = (t.get("href") or "").strip()
        if "author" in rels:
            rel_author += 1
        if len(llms) < 5 and h and ("llms" in rels or (_B7_LLMS.search(h.split("?")[0].split("#")[0]))):
            llms.append(h[:200])
    byline = 0
    for t in soup.find_all(True):
        if byline >= 20:
            break
        cls = t.get("class") or []
        idv = t.get("id") if isinstance(t.get("id"), str) else ""
        if (str(t.get("itemprop") or "").strip().lower() == "author"
                or _B7_BYLINE.search(" ".join(cls if isinstance(cls, list) else [str(cls)]) + " " + idv)):
            byline += 1
    from bs4 import Comment, Doctype, CData, ProcessingInstruction, Declaration
    vis = []
    for s_ in soup.find_all(string=True):
        if isinstance(s_, (Comment, Doctype, CData, ProcessingInstruction, Declaration)):
            continue
        if any(getattr(a, "name", None) in _SKIP_VISIBLE for a in s_.parents):
            continue
        if str(s_).strip():
            vis.append(str(s_))
    vtext = re.sub(r"\s+", " ", " ".join(vis))
    return {
        "social_meta": sm, "social_meta_n": n_sm,
        "link_header_hreflang": _b7_link_hreflang(resp),
        "geo_meta": geo, "llms_refs": llms,
        "author_signals": {"meta": meta_author, "rel_author": rel_author, "byline": byline},
        "text_flags": {"affiliate_disclosure": bool(_B7_AFFILIATE.search(vtext)),
                       "disclaimer": bool(_B7_DISCLAIMER.search(vtext))},
    }


def _b7_safe(soup, resp, html):
    """A later capture must never cost the existing row. An error leaves these fields out (the rules then say not
    measured for this page) and records why."""
    try:
        return _b7_fields(soup, resp, html)
    except Exception as e:
        return {"b7_error": f"{type(e).__name__}: {e}"[:200]}


# ---- schema 9 (what a crawler cannot reach: past the size cut, long chains, click handlers) ------------------
# None = not recorded.
#   header_bytes       byte length of the final answer's header block (status line, header lines, closing blank line)
#   body_bytes_raw     body bytes as received, after decompression and before decoding to text (None = body not read:
#                      a non-HTML answer). body_bytes (schema 3) stays the decoded text re-encoded as UTF-8.
#   past_cut           only when body_bytes_raw (or body_bytes) + header_bytes is over 2,000,000: Google keeps the first
#                      2,000,000 bytes of an HTML response, counted after decompression, response headers included.
#                      {cut_at: body byte offset of the cut (2,000,000 - header_bytes), total: body + header bytes,
#                      headers_known: header_bytes was recorded, links_n: internal <a href> tags that start at or after
#                      the cut, links: their addresses (max 20), links_only_here_n: of those, distinct addresses no
#                      link before the cut points at, jsonld_n: <script type=application/ld+json> blocks starting past
#                      the cut, head_close: the closing </head> starts past the cut, head_tags: {canonical, robots,
#                      hreflang} tags starting past the cut (counts), words: visible words past the cut (scripts,
#                      styles, comments and markup left out), scripts_n: <script> and <style> elements that start past
#                      the cut or that the cut falls inside}. Offsets are in the decoded text re-encoded as UTF-8.
#   redirect_hops_n    redirects of this address: len(redirect_hops), or len(loop_hops) when the transport stopped at
#                      MAX_REDIRECTS (25) or on a loop; None = the fetch failed for another reason
#   onclick_nav_n      every element onclick_nav would list (onclick_nav keeps the first 10)
#   click_attr_urls    addresses held for a script, not in an href: data-href, data-url or data-link on any element, and
#                      the value of a <button> or <input type=button|submit>, when the value looks like a web address
#                      (http(s)://, //, /, ./ or ../): [{tag, attr, target, text}] (max 30)
#   click_attr_urls_n  all of them
#   click_attr_other   the same kind of values that do not name a page: an image, media, font,
#                      PDF, script, stylesheet, JSON or XML file, or a CMS, API or CDN endpoint (crawl_transport
#                      NON_PAGE_SOURCE_RE, or /api/): [{tag, attr, target}] (max 30); click_attr_other_n = all. Never a
#                      finding: kept so a reader can see what was left out.
#   limits_error       (only when this capture failed on this page) the error
# Site level: robots_attempts [{status, at}] (every robots.txt answer the crawl got, see _robots_fetch) and
#   transport.max_redirects.
_CLICK_ADDR = re.compile(r"^(?:https?://|//|/|\./|\.\./)\S*$", re.I)
_A_HREF = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+))""", re.I)
_LD_SCRIPT = re.compile(r"""<script\b[^>]*\btype\s*=\s*["']?application/ld\+json""", re.I)
_HEAD_TAG_RX = {"canonical": re.compile(r"""<link\b[^>]*\brel\s*=\s*["']?[^"'>]*\bcanonical\b""", re.I),
              "robots": re.compile(r"""<meta\b[^>]*\bname\s*=\s*["']?(?:robots|googlebot)\b""", re.I),
              "hreflang": re.compile(r"""<link\b[^>]*\bhreflang\s*=""", re.I)}


_API_PATH = re.compile(r"/api/", re.I)


def page_like(u):
    """An address that can be a page (not a file, a CMS/API/CDN endpoint). One definition with the
    crawl's non-page list (crawl_transport.NON_PAGE_SOURCE_RE) plus /api/; rules/links.py uses the same test."""
    path = re.sub(r"^(?:[a-z][a-z0-9+.-]*:)?//[^/?#]*", "", str(u or "").strip(), flags=re.I)
    return _tx.is_page_source(path) and not _API_PATH.search(path.split("?")[0].split("#")[0])


def _hrefs_in(txt, base):
    out = []
    for m in _A_HREF.finditer(txt):
        h = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        if not h or h.lower().startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        try:
            u = urljoin(base, h).split("#")[0].replace(" ", "%20")
        except ValueError:
            continue
        if u.startswith("http") and same_site(u):
            out.append(u)
    return out


def _past_cut(html, header_bytes, base, total):
    """What starts at or after Google's 2,000,000-byte cut (body offset 2,000,000 - header bytes)."""
    b = (html or "").encode("utf-8", "replace")
    cut = max(0, GOOGLE_HTML_CUT - (header_bytes or 0))
    rec = {"cut_at": cut, "total": total, "headers_known": isinstance(header_bytes, int), "links_n": 0, "links": [],
           "links_only_here_n": 0, "jsonld_n": 0, "head_close": False,
           "head_tags": {k: 0 for k in _HEAD_TAG_RX}, "words": 0, "scripts_n": 0}
    if len(b) <= cut:
        return rec
    before, tail = b[:cut].decode("utf-8", "ignore"), b[cut:].decode("utf-8", "ignore")
    # the cut can fall inside a script, a style, a comment or a tag: what is left of it is not content
    low = before.lower()
    inside = 0
    for op, cl in (("<script", "</script"), ("<style", "</style"), ("<!--", "-->")):
        if low.rfind(op) > low.rfind(cl):
            inside += op != "<!--"
            i = tail.lower().find(cl)
            tail = tail[i:] if i >= 0 else ""
    if before.rfind("<") > before.rfind(">"):
        i = tail.find(">")
        tail = tail[i + 1:] if i >= 0 else ""
    links = _hrefs_in(tail, base)
    seen = {_tx.url_key(u) for u in _hrefs_in(before, base)}
    rec["links_n"] = len(links)
    rec["links"] = [u[:200] for u in list(dict.fromkeys(links))[:20]]
    rec["links_only_here_n"] = len({_tx.url_key(u) for u in links} - seen)
    rec["jsonld_n"] = len(_LD_SCRIPT.findall(tail))
    rec["head_close"] = not re.search(r"</head\s*>", before, re.I) and bool(re.search(r"</head\s*>", tail, re.I))
    rec["head_tags"] = {k: len(rx.findall(tail)) for k, rx in _HEAD_TAG_RX.items()}
    vis = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1\s*>|<!--.*?-->|<[^>]*>", " ", tail)
    rec["words"] = len(re.findall(r"\w+", vis))
    rec["scripts_n"] = inside + len(re.findall(r"<(?:script|style)\b", tail, re.I))
    return rec


def _hops_n(resp):
    if isinstance(resp.get("redirect_hops"), list):
        return len(resp["redirect_hops"])
    if isinstance(resp.get("loop_hops"), list):
        return len(resp["loop_hops"])
    return None if resp.get("status") is None else 0


def _limits_transport(resp):
    """Fields every row carries, HTML or not."""
    return {"header_bytes": resp.get("header_bytes"), "body_bytes_raw": resp.get("body_bytes_raw"),
            "redirect_hops_n": _hops_n(resp)}


def _limits_fields(soup, resp, html):
    base = resp["final_url"]
    hb, raw = resp.get("header_bytes"), resp.get("body_bytes_raw")
    body_n = raw if isinstance(raw, int) else len((html or "").encode("utf-8", "replace"))
    total = body_n + (hb or 0)
    n_onclick = 0
    for el in soup.find_all(attrs={"onclick": True}):
        code = el.get("onclick") if isinstance(el.get("onclick"), str) else ""
        if not _B3_NAV.search(code or ""):
            continue
        href = el.get("href") if el.name == "a" and isinstance(el.get("href"), str) else None
        if href is not None and _b3_href_kind(href)[0] is None and href.strip() not in ("", "#"):
            continue
        n_onclick += 1
    attrs, n_attrs, other, n_other = [], 0, [], 0
    def _add(el, attr, v):
        nonlocal n_attrs, n_other
        v = v.strip() if isinstance(v, str) else ""
        if not v or not _CLICK_ADDR.match(v):
            return
        if not page_like(v):
            n_other += 1
            if len(other) < 30:
                other.append({"tag": el.name, "attr": attr, "target": v[:150]})
            return
        n_attrs += 1
        if len(attrs) < 30:
            attrs.append({"tag": el.name, "attr": attr, "target": v[:150], "text": el.get_text(" ", strip=True)[:60]})
    for attr in ("data-href", "data-url", "data-link"):
        for el in soup.find_all(attrs={attr: True}):
            _add(el, attr, el.get(attr))
    for el in soup.find_all(["button", "input"], attrs={"value": True}):
        if el.name == "input" and str(el.get("type") or "").strip().lower() not in ("button", "submit"):
            continue
        _add(el, "value", el.get("value"))
    return {**_limits_transport(resp),
            "past_cut": _past_cut(html, hb, base, total) if total > GOOGLE_HTML_CUT else None,
            "onclick_nav_n": n_onclick, "click_attr_urls": attrs, "click_attr_urls_n": n_attrs,
            "click_attr_other": other, "click_attr_other_n": n_other}


def _limits_safe(soup, resp, html):
    """A later capture must never cost the existing row: on an error the soup-based fields are left out (the rules
    then say not measured) and the reason is kept."""
    try:
        return _limits_fields(soup, resp, html)
    except Exception as e:
        return {**_limits_transport(resp), "limits_error": f"{type(e).__name__}: {e}"[:200]}


def extract(url, resp):
    html = resp["body"]
    _xr = resp.get("xrobots_headers")          # list; None = not recorded (transport error)
    if "html" not in resp["ct"] and not html.lstrip().lower().startswith("<!doctype html"):
        # a PDF's X-Robots-Tag: noindex was never stored (non-HTML rows returned first)
        return {"url": url, "final_url": resp["final_url"], "status": resp["status"],
                "redirected": resp["redirected"], "redirect_hops": resp.get("redirect_hops"),
                "content_type": resp["ct"], "non_html": True, **_cutflag(resp),
                "xrobots_headers": _xr, "noindex": _tx.robots_noindex(_xr or []),
                "content_length": _clen(resp),            # PDF size rule
                # a PDF may name its canonical in a Link header; failures keep their reason
                "link_header_canonical": _b1_link_canonicals(resp), "refresh_header": resp.get("refresh_header"),
                "response_ms": resp.get("response_ms"), "fetch_error": resp.get("error"),
                **({"loop_hops": resp["loop_hops"]} if resp.get("loop_hops") is not None else {}),
                **_limits_transport(resp),
                "internal_links": [], "external_links": []}
    soup = BeautifulSoup(html, "lxml")
    def metas(attr, pref):
        out = {}
        for m in soup.find_all("meta"):
            k = (m.get(attr) or "").lower()
            if k.startswith(pref): out[k] = m.get("content", "")
        return out
    title = (soup.title.get_text(strip=True) if soup.title else "")
    md = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    meta_desc = md.get("content","") if md else ""
    mk = soup.find("meta", attrs={"name": re.compile("^keywords$", re.I)})
    # every <meta name=robots|googlebot> (a page may carry several)
    robots_tags = [m.get("content", "") for m in soup.find_all("meta", attrs={"name": re.compile(r"^(robots|googlebot)$", re.I)})]
    canon = soup.find("link", attrs={"rel": re.compile("canonical", re.I)})
    vp = soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)})
    charset = ""
    cm = soup.find("meta", charset=True)
    if cm: charset = cm.get("charset","")
    headings = {h: [t.get_text(" ", strip=True) for t in soup.find_all(h)] for h in ["h1","h2","h3","h4","h5","h6"]}
    text = soup.get_text(" ", strip=True)
    wc = len(re.findall(r"\b\w+\b", text))
    tag_inv = dict(Counter(t.name for t in soup.find_all(True)))
    imgs = soup.find_all("img")
    # tracking pixels (FB noscript 1x1 etc.) are not content images — an empty alt on them is
    # CORRECT, so exclude them from the missing-alt audit (a title-company site false-positive 2026-07-18:
    # "41 images missing alt" was the facebook.com/tr pixel once per page)
    def _is_pixel(i):
        src = i.get("src") or ""
        return ("facebook.com/tr" in src or "google-analytics.com/collect" in src
                or (i.get("width") == "1" and i.get("height") == "1"))
    imgs = [i for i in imgs if not _is_pixel(i)]
    # Lazy-load placeholder pairs (WP Rocket etc., a roofing site 2026-07-31): the real image sits in
    # data-lazy-src while src holds a data: URI stub — counting both DOUBLED the missing-alt
    # number. A data:-src image WITH a data-lazy-src twin is the same image; keep one.
    def _is_lazy_stub(i):
        return (i.get("src") or "").startswith("data:") and (i.get("data-lazy-src") or i.get("data-src"))
    imgs = [i for i in imgs if not _is_lazy_stub(i)]
    jsonld, jsonld_nodes = [], []
    street = False      # any JSON-LD node carries a streetAddress (site type, site_identity.py)
    def _has_street(o, depth=0):
        if depth > 8:
            return False
        if isinstance(o, dict):
            v = o.get("streetAddress")
            if isinstance(v, str) and v.strip():
                return True
            return any(_has_street(x, depth + 1) for x in o.values())
        if isinstance(o, list):
            return any(_has_street(x, depth + 1) for x in o)
        return False
    for s in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            data = json.loads(s.string or "{}")
            nodes = data if isinstance(data, list) else [data]
            # @graph wrapper: nodes live one level down (missed a title-company site's homepage
            # LocalBusiness 2026-07-18 — the top-level dict has no @type, only @graph)
            expanded = []
            for d in nodes:
                if isinstance(d, dict) and isinstance(d.get("@graph"), list):
                    expanded.extend(d["@graph"])
                else:
                    expanded.append(d)
            for d in expanded:
                t = d.get("@type") if isinstance(d, dict) else None
                if t: jsonld.append(t if isinstance(t,str) else ",".join(t))
            street = street or _has_street(expanded)
            jsonld_nodes.extend(expanded)
        except Exception: pass
    internal, external = [], []
    # Where a link sits (the link map shows the links that are not main header and footer navigation). pos = header | footer | body, pos_by = the rule that decided it. Header/footer = the
    # SITE-WIDE chrome: <header>/<footer>/role=banner/role=contentinfo, a <nav> that is not a breadcrumb,
    # or a wrapper whose id/class names the site header/footer/navbar. Anything inside <main>, <article>
    # or <aside> before such an ancestor is page content, so an article's own <header>/<footer> stays body.
    _CHROME_RX = re.compile(r"(?:^|[\s_-])(site-header|masthead|navbar|main-nav|primary-nav|top-bar|site-footer|footer|header)(?:$|[\s_-])", re.I)
    def link_pos(a):
        for anc in a.parents:
            nm = getattr(anc, "name", None)
            if nm in (None, "[document]", "body", "html"): break
            if nm in ("main", "article", "aside"): return "body", nm
            role = (anc.get("role") or "").lower()
            if nm == "header" or role == "banner": return "header", nm if nm == "header" else "role=banner"
            if nm == "footer" or role == "contentinfo": return "footer", nm if nm == "footer" else "role=contentinfo"
            if nm == "nav":
                lab = " ".join([anc.get("aria-label") or "", " ".join(anc.get("class", [])), anc.get("id") or ""]).lower()
                if "breadcrumb" not in lab: return "header", "nav"
            idc = " ".join([anc.get("id") or "", " ".join(anc.get("class", []))])
            m = _CHROME_RX.search(idc)
            if m: return ("footer" if "footer" in m.group(1).lower() else "header"), "class:" + m.group(1)
        return "body", "default"
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:","tel:","javascript:","#")): continue
        absu = urljoin(resp["final_url"], href)
        # Browsers percent-encode a literal space before requesting; curl exits 3 on it, so
        # every href with a space became a status-0 "broken link" (a shop, 2026-09:
        # quick-search links like /search?q=door hinges). Encode like a browser would.
        absu = absu.replace(" ", "%20")
        if not absu.startswith("http"): continue
        rec = {"href": absu, "anchor": a.get_text(" ", strip=True)[:80], "rel": " ".join(a.get("rel", []))}
        rec["pos"], rec["pos_by"] = link_pos(a)
        # the href as literally written in the source — resolved URLs (e.g. a protocol-less
        # href="www.x.com" becoming /blog/www.x.com) never appear verbatim in the code,
        # so reports must show the raw string to make the link findable
        if href != absu: rec["raw_href"] = href[:200]
        cls = " ".join(a.get("class", []))[:80]
        if cls and not rec["anchor"]: rec["cls"] = cls
        if not rec["anchor"]:                       # an image link's text is its image's alt text
            _im = a.find("img", alt=True)
            if _im is not None and isinstance(_im.get("alt"), str) and _im["alt"].strip():
                rec["img_alt"] = _im["alt"].strip()[:80]
        (internal if same_site(absu) else external).append(rec)
    # ONE noindex definition (crawl_transport.robots_noindex): meta tags AND every header.
    # meta_robots keeps its old shape (tags + headers joined) for older readers; meta_robots_tag is
    # the page's own tag only, xrobots_headers the server's headers only (None = not recorded).
    meta_tag_val = ", ".join(t for t in robots_tags if t)
    robots_val = meta_tag_val + (" " + ", ".join(_xr) if _xr else "")
    noindex = _tx.robots_noindex(robots_tags, _xr or [])
    indexable = not noindex and resp["status"] == 200
    return {
        "url": url, "final_url": resp["final_url"], "status": resp["status"], "redirected": resp["redirected"],
        "redirect_hops": resp.get("redirect_hops"),
        "content_type": resp["ct"], "indexable": indexable, "noindex": noindex, **_cutflag(resp),
        "meta_robots_tag": meta_tag_val, "xrobots_headers": _xr,
        "title": title, "title_len": len(title),
        "meta_description": meta_desc, "meta_desc_len": len(meta_desc),
        "meta_keywords": (mk.get("content","") if mk else ""),
        "meta_robots": robots_val.strip(), "canonical": (canon.get("href","") if canon else ""),
        "lang": (soup.html.get("lang","") if soup.html else ""), "charset": charset,
        "viewport": (vp.get("content","") if vp else ""),
        "open_graph": metas("property","og:") | metas("name","og:"),
        "twitter": metas("name","twitter:") | metas("property","twitter:"),
        "headings": headings,
        "heading_counts": {h: len(v) for h,v in headings.items()},
        # ⚠️ FIELD-NAME TRAP GUARD (2026-08-05). There is NO scalar "h1" key — headings live in
        # `headings.h1` (list) and `heading_counts.h1` (int). Two independent clean agents probed
        # `p.get("h1")`, got None on every row, and nearly reported a fabricated sitewide
        # "no page has an H1" critical. A dict `.get()` on a missing key is indistinguishable from
        # a real "no H1" answer, so we make the absence SPEAK: anything reading the obvious name
        # gets a string telling it where the data actually is, which cannot be mistaken for "none".
        "h1": "USE headings.h1 (list) or heading_counts.h1 (int) — this key is not the H1 data",
        "word_count": wc,
        "html_tag_inventory": dict(sorted(tag_inv.items(), key=lambda x:-x[1])),
        "images_total": len(imgs),
        # alt="" is valid, deliberate markup for DECORATIVE images (screen readers skip them) —
        # counting it sent an owner off to caption icon frames (a roofing site 2026-07-31, ~2x overcount).
        # Only an ABSENT alt attribute is the accessibility/SEO defect.
        "images_missing_alt": sum(1 for i in imgs if not i.has_attr("alt")),
        "images_lazy": sum(1 for i in imgs if i.get("loading", "") == "lazy"
                           or i.get("data-lazy-src") or i.get("data-src")),
        "jsonld_types": sorted(set(jsonld)),
        "jsonld_street_address": street,
        "internal_links": internal, "external_links": external,
        **_b0_fields(soup, resp, jsonld_nodes),   # extract schema 2
        **_b1_fields(soup, resp, html),           # 3
        **_b2_fields(soup, resp, html),           # 4
        **_b3_fields(soup, resp, imgs),           # 5
        **_b4_fields(soup, resp, html),           # 6
        **_b5_fields(soup, resp, html),           # 7
        **_b7_safe(soup, resp, html),             # 8
        **_limits_safe(soup, resp, html),         # 9
    }

# SITE-LEVEL FIELDS. Site files the crawl already reads (robots.txt, every sitemap file), kept for rules/; max_pages
# (--max), so rules/ can tell a crawl that reached its page limit; transport {curl, proxy, ssh, delay, concurrency}:
# response times measured through a proxy or an ssh exit are not the site's own.
#   robots_txt: {url, status, text (first 512 KB), truncated, bytes}; status None = no answer
#   sitemaps:   {files: [{url, status, kind, n_entries, bytes, xml_error}], entries: {file url: [[loc, lastmod], ...]},
#                entries_truncated, walk: {roots, truncated, any_ok, n_urls, transient, robots_status}, errors}
SITE_FILES = {"robots_txt": None, "files": [], "entries": {}, "entries_truncated": False, "walk": None, "errors": []}
_ENTRY_CAP, _ROBOTS_CAP = 60000, 512 * 1024
def _b0_site_record(u, st, body, base):
    import sitemap_reader as _smr
    if u == base.rstrip("/") + "/robots.txt" and SITE_FILES["robots_txt"] is None:
        t = _smr.to_text(body) if st == 200 else ""
        SITE_FILES["robots_txt"] = {"url": u, "status": st, "text": t[:_ROBOTS_CAP],
                                    "truncated": len(t) > _ROBOTS_CAP, "bytes": len(t.encode("utf-8"))}
        return
    rec = {"url": u, "status": st, "kind": None, "n_entries": 0, "bytes": None}
    if st == 200:
        t = _smr.to_text(body)
        rec["bytes"] = len(t.encode("utf-8"))
        kind, ents = _smr.entries(body)
        rec["kind"], rec["n_entries"] = kind, len(ents)
        rec["xml_error"] = _xml_error(t)          # None = well-formed XML
        if kind in ("urlset", "rss", "atom"):
            have = sum(len(v) for v in SITE_FILES["entries"].values())
            room = max(0, _ENTRY_CAP - have)
            if len(ents) > room:
                SITE_FILES["entries_truncated"] = True
            SITE_FILES["entries"][u] = [[a, b] for a, b in ents[:room]]
    SITE_FILES["files"].append(rec)

# THE SEED HOST'S robots.txt. A 5xx or 429 answer stops Google crawling the whole site. One such answer can be a
# blip, so it is asked again, up to 2 more times at least ROBOTS_RETRY_S (30 s) apart, stopping at any answer that is
# not 5xx or 429 (a 200, a 404 ...). No answer at all counts as an error too (Google treats an unreachable robots.txt
# like a 5xx). The spacing is start to start; the first request keeps the usual 25 s timeout, each retry at most
# ROBOTS_RETRY_TIMEOUT_S (10 s), so the worst case is about 95 s. Every answer is kept with its time in ROBOTS_ATTEMPTS
# (site field robots_attempts: [{status, at}], at = UTC ISO time; status None = no answer), on every crawl: one entry
# when the first answer settles it. robots_txt.status is the last answer. CRAWL_ROBOTS_RETRY_S changes the wait (for
# tests on a local server only). Other hosts of the site are asked once (crawl_transport.robots).
ROBOTS_ATTEMPTS, ROBOTS_TRIES = [], 3
ROBOTS_RETRY_S = float(os.environ.get("CRAWL_ROBOTS_RETRY_S", 30))
ROBOTS_RETRY_TIMEOUT_S = 10

def _robots_error(st):
    return st is None or st == 429 or 500 <= st <= 599

def robots_first(base):
    """Read the seed host's robots.txt, record it, and make it the rules this process obeys. -> crawl_transport.Robots.
    Runs before any other request to the site."""
    u = base.rstrip("/") + "/robots.txt"
    r, t_last = None, None
    for i in range(ROBOTS_TRIES):
        if i:
            time.sleep(max(0.0, ROBOTS_RETRY_S - (time.monotonic() - t_last)))
        t_last = time.monotonic()
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        r = _tx.request(u, follow=True, timeout=ROBOTS_RETRY_TIMEOUT_S if i else 25, max_bytes=_ROBOTS_CAP * 4,
                        robots_file=True)
        ROBOTS_ATTEMPTS.append({"status": r["status"], "at": at})
        if not _robots_error(r["status"]):
            break
    text = _tx.body_text(r)
    _b0_site_record(u, r["status"], text if text is not None else "", base)
    rb = _tx.robots_from_response(None if text is None else r["status"], text)
    _tx.set_robots(u, rb)
    if urlparse(r["final_url"]).path == "/robots.txt" and not _tx.robots_known(r["final_url"]):
        _tx.set_robots(r["final_url"], rb)      # http -> https or bare -> www: the same file, not asked twice
    print(f"[robots] {urlparse(base).netloc}: robots.txt {rb.state} (HTTP {r['status']}, {len(ROBOTS_ATTEMPTS)} "
          f"request(s)), {len(rb.rules)} rule(s), crawl-delay {rb.crawl_delay}", file=sys.stderr)
    return rb

def _xml_error(text):
    """None when the sitemap text is well-formed XML, else the parser's message (sitemap_reader
    reads a broken file leniently by regex; Google's reader may not)."""
    import xml.etree.ElementTree as _ET
    try:
        _ET.fromstring((text or "").lstrip("\ufeff \t\r\n").encode("utf-8"))
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"[:200]

def _b0_site_meta():
    return {"extract_schema": EXTRACT_SCHEMA, "max_pages": A.max, "robots_txt": SITE_FILES["robots_txt"],
            # every robots.txt answer with its time (None = robots.txt was never asked)
            "robots_attempts": list(ROBOTS_ATTEMPTS) or None,
            # addresses robots.txt forbids: listed, never requested, never an error
            "robots_disallowed": sorted(DISALLOWED.values(), key=lambda x: x["url"]),
            # how this crawl fetched (response times through a proxy or ssh exit are not the site's);
            # max_redirects = redirects followed per address before the crawl gives up
            "transport": {"curl": bool(A.curl), "proxy": bool(A.proxy), "ssh": bool(A.curl_ssh),
                          "delay": A.delay, "concurrency": A.concurrency, "max_redirects": MAX_REDIRECTS},
            "sitemaps": {k: SITE_FILES[k] for k in ("files", "entries", "entries_truncated", "walk", "errors")},
            # whether the external-link check ran to the end, and the capped image check (None = off)
            "external_checked": B3_SITE["external_checked"], "image_checks": B3_SITE["image_checks"],
            # when this crawl started, what our requests offered as Accept-Encoding, the TLS handshakes
            "crawled_at": B4_SITE["crawled_at"], "accept_encoding": B4_SITE["accept_encoding"], "tls": B4_SITE["tls"]}

def _polite_summary(page_cap_hit):
    """What limited this crawl."""
    rb = _tx.robots(SEED)
    return {"robots_txt": rb.state, "robots_disallowed": len(DISALLOWED), "crawl_delay_s": rb.crawl_delay,
            "max_pages": A.max, "concurrency": A.concurrency, "delay_s": A.delay, "user_agent": UA,
            "page_cap_hit": page_cap_hit}

B3_SITE = {"external_checked": False, "image_checks": None}


def _b4_accept_encoding():
    """What our page requests offered (compression rules). '' = nothing (CRAWL_NO_AE), None = unknown."""
    if A.curl:
        if os.environ.get("CRAWL_NO_AE"):
            return ""
        if A.curl_ssh and any(h.strip() not in ("", "local") for h in A.curl_ssh.split(",")):
            return None                     # the curl of another machine: its build decides
        try:
            import subprocess
            v = subprocess.run(["curl", "-V"], capture_output=True, text=True, timeout=5,
                               stdin=subprocess.DEVNULL).stdout.lower()
        except Exception:
            return None
        return ", ".join(["deflate", "gzip"] + (["br"] if "brotli" in v else []) + (["zstd"] if "zstd" in v else []))
    try:
        from aiohttp.client_reqrep import _gen_default_accept_encoding
        return _gen_default_accept_encoding()
    except Exception:
        return "gzip, deflate"


B4_SITE = {"crawled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "accept_encoding": _b4_accept_encoding(),
           "tls": None}
TLS_BUDGET_S = float(os.environ.get("CHECK_TLS_BUDGET_S") or 20)   # every handshake together (tests set it lower)
TLS_REQ_CAP_S = 6.0                                                # one handshake at most
TLS_MAX_HOSTS = 4


def _b4_connect(host, port, end):
    """The DNS lookup runs inside the host's time budget (getaddrinfo has no timeout of its own, so
    it runs in a daemon thread we stop waiting for), then each address gets what is left of the budget."""
    import socket, threading
    res = {}

    def look():
        try:
            res["a"] = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except Exception as e:
            res["e"] = e
    th = threading.Thread(target=look, daemon=True)
    th.start()
    th.join(max(0.0, end - time.monotonic()))
    if th.is_alive():
        raise TimeoutError("the DNS lookup did not finish within the time limit")
    if "e" in res:
        raise res["e"]
    err = None
    for af, st, proto, _cn, sa in res.get("a") or []:
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError("no time left to connect")
        sock = socket.socket(af, st, proto)
        sock.settimeout(left)
        try:
            sock.connect(sa)
            return sock
        except OSError as e:
            err = e
            sock.close()
    raise err or OSError("no address")


def _b4_tls_one(host, port, tmo):
    """ONE TLS handshake (no HTTP request): certificate dates and issuer, protocol version, ALPN (h2 offered?).
    ok True = browsers accept the certificate; False = they do not (error says why); None = no answer."""
    import socket, ssl
    rec = {"host": host, "port": port, "ok": None, "error": None, "version": None, "alpn": None,
           "not_after": None, "not_before": None, "issuer": None, "days_left": None}
    ctx = ssl.create_default_context()
    try:
        ctx.set_alpn_protocols(["h2", "http/1.1"])
    except NotImplementedError:
        pass
    end = time.monotonic() + tmo                             # ONE budget: DNS, connect and handshake together
    try:
        with _b4_connect(host, port, end) as sock:
            sock.settimeout(max(0.1, end - time.monotonic()))
            with ctx.wrap_socket(sock, server_hostname=host) as ss:
                c = ss.getpeercert() or {}
                rec.update(ok=True, version=ss.version(), alpn=ss.selected_alpn_protocol())
                if c.get("notAfter"):
                    t = ssl.cert_time_to_seconds(c["notAfter"])
                    rec["not_after"] = time.strftime("%Y-%m-%d", time.gmtime(t))
                    rec["days_left"] = int((t - time.time()) // 86400)
                if c.get("notBefore"):
                    rec["not_before"] = time.strftime("%Y-%m-%d", time.gmtime(ssl.cert_time_to_seconds(c["notBefore"])))
                iss = {k: v for x in (c.get("issuer") or ()) for k, v in x}
                rec["issuer"] = (iss.get("organizationName") or iss.get("commonName") or "")[:80] or None
    except ssl.SSLCertVerificationError as e:
        rec.update(ok=False, error=f"certificate: {e.verify_message or e}"[:200])
    except ssl.SSLError as e:
        rec.update(ok=False, error=f"tls: {e.reason or e}"[:200])
    except OSError as e:                                     # refused, timeout, no route: no answer
        rec.update(ok=None, error=f"connect: {type(e).__name__}: {e}"[:200])
    except Exception as e:
        rec.update(ok=None, error=f"error: {type(e).__name__}: {e}"[:200])
    return rec


def b4_tls_check(pages):
    """One handshake per https host of the crawl's HTML pages (most pages first, 4 hosts at most, 6 s each, 20 s in
    all, a hard wall clock), after the crawl record is complete. Each waits for its host's slot like any request;
    that wait is not counted against the 20 s. CHECK_TLS=0 turns it off."""
    if os.environ.get("CHECK_TLS", "1").strip() == "0":
        return None
    hosts = Counter()
    for p in pages:
        if p.get("status") != 200 or p.get("non_html"):
            continue
        u = urlparse(p.get("final_url") or p.get("url") or "")
        if u.scheme == "https" and u.hostname and same_site(p.get("final_url") or p["url"]):
            hosts[(u.hostname.lower(), u.port or 443)] += 1
    rec = {"hosts": [], "candidates": len(hosts), "budget_s": TLS_BUDGET_S, "stopped": None}
    B4_SITE["tls"] = rec
    if not hosts:
        rec["stopped"] = "not started: no https page was crawled"
        return rec
    deadline = time.monotonic() + TLS_BUDGET_S
    for (h, port), _n in hosts.most_common(TLS_MAX_HOSTS):
        wait = _tx.pacer(f"https://{h}" + (f":{port}" if port != 443 else "")).reserve()
        time.sleep(wait)
        deadline += wait
        left = deadline - time.monotonic()
        if left < 1.0:
            rec["stopped"] = f"the {TLS_BUDGET_S:g}-second limit"
            break
        rec["hosts"].append(_b4_tls_one(h, port, min(TLS_REQ_CAP_S, left)))
    print(f"[tls] {len(rec['hosts'])} handshake(s): " + ", ".join(
        f"{x['host']} {x['version'] or x['error']}" for x in rec["hosts"]), file=sys.stderr)
    return rec
_DONE = {}       # the finished crawl record while the optional image check runs (SIGTERM writes it whole)
_IMG_EXT = re.compile(r"\.(jpe?g|png|gif|webp|avif|svg|bmp|ico|tiff?)(?:[?#]|$)", re.I)

IMG_BUDGET_S = float(os.environ.get("CHECK_IMAGES_BUDGET_S") or 90)   # the whole image check (tests set it lower)
IMG_REQ_CAP_S = 10.0                                                  # one request at most

def _b3_head_curl(u, tmo):
    """One HEAD on the curl transport, no redirect followed, tmo seconds at most in all (curl -m and the subprocess
    both). -> (status, content type, content length, location)."""
    import subprocess, shlex
    cmd = ["curl", "-sI", "-m", f"{max(0.5, tmo - 0.5):.1f}", "-A", UA, "-o", "-", "-w", "\n===CURLMETA===%{http_code}", u]
    if A.proxy:
        cmd[1:1] = ["-x", A.proxy]
    _exit = next(_RR_EXITS) if _RR_EXITS else None
    if _exit and _exit != "local":
        cmd = ["ssh", "-o", f"ConnectTimeout={max(1, int(tmo / 2))}", "-o", "BatchMode=yes", _exit,
               " ".join(shlex.quote(c) for c in cmd)]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=tmo, stdin=subprocess.DEVNULL).stdout.decode("latin-1", "replace")
    except Exception:
        return None, "", None, ""
    raw, _, code = out.rpartition("\n===CURLMETA===")
    blocks = [b for b in re.split(r"\r?\n\r?\n", raw) if b.startswith("HTTP/")]
    blk = blocks[-1] if blocks else ""
    return (int(code) if code.isdigit() and code != "000" else None), _hdr(blk, "content-type"), _hdr(blk, "content-length"), _hdr(blk, "location")

async def head(s, u, deadline, curl=False, request_cap=15.0):
    """HEAD of u, redirects followed here: every address, the first one too, is checked against its host's robots.txt
    and waits for its host's slot. Nothing is sent after `deadline` (time.monotonic). -> dict(status, ct, ln, final,
    note). status None = no answer, or not asked (note says why): never a finding."""
    cur, ct, ln = u, "", None
    end = None                                       # one request_cap for the whole chain, waits left out
    for _ in range(MAX_REDIRECTS + 1):
        if not await may_fetch(cur):
            rb = _tx.robots(cur)     # a refused certificate or a dead host is said as such, not as a robots rule
            return {"status": None, "ct": "", "ln": None, "final": cur,
                    "note": "robots-disallowed" if rb.state != "unreachable" else (rb.error or "robots.txt unreachable")}
        await _tx.pacer(cur).await_slot()
        now = time.monotonic()
        end = now + request_cap if end is None else end
        tmo = min(end, deadline) - now
        if tmo <= 0.05:
            return {"status": None, "ct": "", "ln": None, "final": cur, "note": "time limit"}
        st, loc, note = None, "", ""
        if curl:
            try:
                st, ct, ln, loc = await asyncio.wait_for(
                    asyncio.get_event_loop().run_in_executor(None, _b3_head_curl, cur, tmo), timeout=tmo + 0.5)
            except asyncio.TimeoutError:
                pass
        else:
            try:
                async with s.head(_wire(cur), allow_redirects=False, ssl=ssl_for(cur),
                                  timeout=aiohttp.ClientTimeout(total=tmo)) as r:
                    st, ct, ln, loc = r.status, r.headers.get("content-type", ""), r.headers.get("content-length"), r.headers.get("location", "")
            except Exception as e:
                note = _tx.certificate_error(e)
        nxt = _tx.redirect_target(cur, loc) if st in _tx.REDIRECT_STATUSES and loc else None
        if nxt is None:
            break
        cur, end = nxt, end + _tx.pacer(nxt).interval
    return {"status": st, "ct": ct, "ln": ln, "final": cur, "note": note}

def _b3_crawl_refused(pages):
    """Why the image check must not start, or ''. The crawl was rate-limited (any 429 or 503) or blocked
    (401/403/challenge pages: more than 2 and 10% or more, run-full-audit.sh's guard). A partial crawl is written by
    the SIGTERM handler and never reaches the check."""
    rows = [p for p in pages if isinstance(p, dict)]
    rl = sum(1 for p in rows if p.get("status") in (429, 503))
    if rl:
        return f"the crawl itself was rate-limited ({rl} answer(s) of 429 or 503)"
    q = _tx.crawl_quality(rows)
    if q["blocked"] > 2 and q["blocked"] * 10 >= q["total"]:
        return f"the crawl itself was blocked ({q['blocked']} of {q['total']} answers refused)"
    return ""

async def b3_image_checks(s, pages, fetched):
    """Broken-image rule: HEAD up to --check-images same-site image addresses, most used first, one at a time, each
    waiting for its host's slot (0.5 s at least). Images the crawl already fetched as rows are skipped; those
    robots.txt forbids are never requested and are listed apart (robots_disallowed). Never starts when the crawl was
    rate-limited, blocked or partial; stops at the first 429 or 503; the 90 s budget is a hard wall clock that
    includes the pause and the request in flight (each request gets min(time left, 10 s))."""
    use = Counter()
    for p in pages:
        if p.get("status") != 200:
            continue
        for src in {t.get("src") for t in (p.get("img_tags") or []) if t.get("src")}:
            if same_site(src) and norm(src) not in fetched:
                use[src] += 1
    rec = {"cap": A.check_images, "candidates": len(use), "checked": [], "stopped": None,
           "budget_s": IMG_BUDGET_S, "request_cap_s": IMG_REQ_CAP_S, "robots_disallowed": []}
    B3_SITE["image_checks"] = rec
    why = _b3_crawl_refused(pages)
    if why:
        rec["stopped"] = f"not started: {why}"
    deadline = time.monotonic() + IMG_BUDGET_S
    for u, _n in ([] if why else use.most_common()):
        if len(rec["checked"]) >= A.check_images:
            break
        if not await may_fetch(u):
            rec["robots_disallowed"].append(u)
            continue
        gap = _tx.pacer(u).interval
        if deadline - time.monotonic() < max(gap, 0.5) + 1.0:
            rec["stopped"] = "the 90-second limit"
            break
        await asyncio.sleep(max(0.0, 0.5 - gap))
        h = await head(s, u, deadline, curl=A.curl, request_cap=IMG_REQ_CAP_S)
        if h["note"] == "robots-disallowed":             # it redirects to an address robots.txt forbids
            rec["robots_disallowed"].append(u)
            continue
        try:
            ln = int(h["ln"]) if h["ln"] not in (None, "") else None
        except ValueError:
            ln = None
        rec["checked"].append({"url": u, "status": h["status"], "content_type": (h["ct"] or "")[:60], "bytes": ln,
                               "final": h["final"][:300]})
        if h["status"] in (429, 503):
            rec["stopped"] = f"the site answered {h['status']} (rate limit): no more image requests"
            break
    print(f"[images] HEAD-checked {len(rec['checked'])} of {len(use)} image address(es)"
          + (f", {len(rec['robots_disallowed'])} left out by robots.txt" if rec["robots_disallowed"] else "")
          + (f" (stopped: {rec['stopped']})" if rec["stopped"] else ""), file=sys.stderr)

async def external_checks(s, ext):
    """HEAD every unique external address once -> {url: {status, note}}. Each host's robots.txt is obeyed, and a host
    that answers 429 or 503 is not asked again on this run."""
    out, stop, uniq = {}, set(), list(ext)
    for i in range(0, len(uniq), A.concurrency):
        chunk = uniq[i:i + A.concurrency]
        async def one(u):
            h = (urlparse(u).netloc or "").lower()
            if h in stop:
                return u, {"status": None, "note": "not asked: this host answered 429 or 503 before"}
            try:
                r = await head(s, u, time.monotonic() + 3600)
            except Exception as e:
                return u, {"status": None, "note": f"{type(e).__name__}"}
            if r["status"] in (429, 503):
                stop.add(h); stop.add((urlparse(r["final"]).netloc or "").lower())
            return u, {"status": r["status"], "note": r["note"]}
        out.update(await asyncio.gather(*[one(u) for u in chunk]))
        print(f"[ext] checked {min(i + A.concurrency, len(uniq))}/{len(uniq)}", file=sys.stderr)
    B3_SITE["external_checked"] = True
    return out

async def page(s, u):
    """One page row, or None when its redirects lead to an address robots.txt forbids (listed, not measured). Reuse
    (no parse) needs a previous row with extractor_version == XV AND a 304 or an equal content_hash. A 304 with no
    such row is fetched again unconditionally (failure-closed)."""
    k = norm(u); p = PREV.get(k) if PREV.get(k, {}).get("extractor_version") == XV else None
    r = await fetch(s, u, {h: v for h, v in (("If-None-Match", (p or {}).get("etag")),
                                             ("If-Modified-Since", (p or {}).get("last_modified"))) if v} or None)
    if r.get("status") == 304 and not p: r = await fetch(s, u)
    if r.get("robots_stop"):
        why = not_asked(r["robots_stop"])
        note_disallowed(u, "redirects to an address that was not requested: " + why, redirects_to=r["robots_stop"],
                        redirect_hops=r["redirect_hops"])
        return None
    h = p["content_hash"] if r["status"] == 304 else hashlib.sha256(json.dumps(
        [r["status"], r["final_url"], r["ct"], r.get("xrobots_headers"), r.get("redirect_hops"), r["body"]]).encode()).hexdigest()[:20]
    if p and h == p.get("content_hash"):
        STAGES["reuse." + ("304" if r["status"] == 304 else "hash")] += 1
        return _b4_scrub({**{x: y for x, y in p.items() if x != "inlinks"}, "url": u,
                "response_ms": r.get("response_ms", p.get("response_ms")),     # this run's time
                "etag": r.get("etag") or p.get("etag"), "last_modified": r.get("last_modified") or p.get("last_modified")})
    # credentials are masked in EVERY field of the row before it is stored (_b4_scrub)
    return _b4_scrub(dict(extract(u, r), url_norm=k, content_hash=h, etag=r.get("etag"), last_modified=r.get("last_modified"),
                          extract_oid=OID, extractor_version=XV), r.get("body") or "")

# Every check declares its scope. page = runs on the rows parsed this run (a reused row keeps its open
# finding); site = always recomputed over ALL rows. A previous open finding that no longer holds is
# emitted as state=retracted. Rows: {finding_key, state: open|retracted, crawl_oid}.
CHECKS = {"orphan": ("site", lambda ps, seed: [p["url_norm"] for p in ps if p.get("status") == 200
                                               and not p.get("inlinks") and p["url_norm"] != seed])}
def crawl_findings(pages, parsed):
    keys, kept = set(), {p["url_norm"] for p in pages} - {p["url_norm"] for p in parsed}
    for name, (scope, fn) in CHECKS.items():
        keys |= {f"{name}:{x}" for x in fn(pages if scope == "site" else parsed, norm(SEED))}
    keys |= {f["finding_key"] for f in PREV_FIND if f["state"] == "open" and f["finding_key"].split(":", 1)[1] in kept
             and CHECKS.get(f["finding_key"].split(":", 1)[0], ("site",))[0] == "page"}
    return ([{"finding_key": x, "state": "open", "crawl_oid": OID} for x in sorted(keys)]
            + [{"finding_key": f["finding_key"], "state": "retracted", "crawl_oid": OID}
               for f in PREV_FIND if f["state"] == "open" and f["finding_key"] not in keys])

def _record(pages, ext_status, page_cap_hit):
    """The finished crawl's top-level record (pages included), credentials masked."""
    ext = defaultdict(list)
    for p in pages:
        for l in p.get("external_links", []): ext[l["href"]].append(p["url"])
    external_inventory = [{"url": u, "status": (ext_status.get(u) or {}).get("status"), "linked_from": srcs, "count": len(srcs),
                           **({"note": ext_status[u]["note"]} if (ext_status.get(u) or {}).get("note") else {})}
                          for u, srcs in sorted(ext.items(), key=lambda x: -len(x[1]))]
    out = {
        "site": REG, "seed": SEED, "pages_crawled": len(pages),
        "summary": {
            "pages": len(pages),
            "indexable": sum(1 for p in pages if p.get("indexable")),
            "missing_title": sum(1 for p in pages if not p.get("title")),
            "missing_meta_desc": sum(1 for p in pages if not p.get("meta_description")),
            "missing_h1": sum(1 for p in pages if p.get("heading_counts",{}).get("h1",0)==0),
            "missing_og": sum(1 for p in pages if not p.get("open_graph")),
            "missing_twitter": sum(1 for p in pages if not p.get("twitter")),
            "total_images": sum(p.get("images_total",0) for p in pages),
            "images_missing_alt": sum(p.get("images_missing_alt",0) for p in pages),
            "unique_external_links": len(external_inventory),
            "avg_word_count": round(sum(p.get("word_count",0) for p in pages)/max(len(pages),1)),
            **_polite_summary(page_cap_hit),
        },
        "pages": pages, "external_links": external_inventory,
        "stage_counters": {"stage4.rows": len(pages), **STAGES}, "dropped_examples": dict(DROPPED),
        # the run = a set of extract oids + a diff list against the previous crawl
        "prev_oid": PREV_OID, "extract_oids": sorted({p["extract_oid"] for p in pages}),
        "diff": {"parsed": [p["url"] for p in pages if p["extract_oid"] == OID],
                 "gone": sorted(set(PREV) - {p["url_norm"] for p in pages})},
        "crawl_findings": crawl_findings(pages, [p for p in pages if p["extract_oid"] == OID]),
        **_b0_site_meta(),
    }
    return _masked(out, pages)

def _masked(out, pages):
    """The site-level values (robots.txt text, sitemap entries, dropped examples ...) are masked too; the rows were
    masked when they were made."""
    return dict(_b4_scrub({k: v for k, v in out.items() if k != "pages"}), pages=pages)

def _robots_unreachable_record():
    """robots.txt failed on every try: nothing was crawled, and the record says so in full, so a rule can report the
    robots.txt error itself."""
    note = "robots.txt did not answer (5xx, 429 or no response on every try): nothing was crawled"
    b4_tls_check([])
    out = _record([], {}, False)
    # nothing was looked at, so nothing changed: the earlier crawl's open findings and pages stand
    out.update(partial=True, crawl_findings=PREV_FIND, diff={"parsed": [], "gone": []})
    out["summary"].update(partial=True, note=note)
    print(f"[robots] FAIL SAFE: robots.txt for {urlparse(SEED).netloc} did not answer ("
          f"{', '.join(str(a['status'] or 'no response') for a in ROBOTS_ATTEMPTS)}); crawled NOTHING. Re-run when "
          f"the site's robots.txt answers.", file=sys.stderr)
    return out

async def main():
    # FETCH URLS AS WRITTEN; norm() is only the DEDUP KEY (fixed 2026-07-31, a roofing site).
    # The queue used to hold norm()'d (slash-stripped) URLs, so on a trailing-slash-canonical site
    # every fetch requested /page, the server 301'd it to /page/, and the crawl recorded a
    # "redirect" that exists nowhere in the site's own links or sitemap — 131 of 141 rows (93%)
    # were fake redirects, which poisoned checks 13/14/15 and hack-scan downstream.
    seen, pages = set(), []
    # PARTIAL WRITE ON TIMEOUT (a shop 2026-09-22). run-full-audit.sh wraps this crawl in
    # `timeout`; when the paced curl fallback hit its cap it was SIGTERM'd after 364 pages and
    # wrote NOTHING, so every later stage silently consumed the PREVIOUS pass's JSON (934 throttled
    # 429 rows) and the guard even printed "after curl fallback: 58 real-content pages" from it.
    # On SIGTERM dump what we have, flagged partial:true, so downstream sees the real sample. The rows
    # file is written again from memory: the signal can arrive in the middle of a row.
    import signal as _sig
    def _on_term(signum, frame):
        rc = 1
        if _DONE:        # the crawl is written; only the optional checks were running
            rc = 0
            if _REWRITING:   # the meta row is being replaced right now: the written (complete) crawl stands
                os._exit(0)
            try:
                out, inl = _DONE["out"], _DONE["inlinks"]
                rec = B3_SITE.get("image_checks")
                if A.check_images > 0:
                    rec = rec or {}
                    rec["stopped"] = "the crawl's own time limit (SIGTERM): image check cut short"
                out["image_checks"] = rec
                t = B4_SITE.get("tls")
                if t is not None and t.get("stopped") is None and len(t.get("hosts") or []) < min(TLS_MAX_HOSTS, t.get("candidates") or 0):
                    t["stopped"] = "the crawl's own time limit (SIGTERM): TLS check cut short"
                if t is not None:
                    out["tls"] = t
                rc = _rewrite_meta(out, inl)
                print(f"[images/tls] SIGTERM during the optional checks; the complete crawl was written -> {ROWS}", file=sys.stderr)
            finally:
                os._exit(0 if rc == 0 else 1)
        try:
            out = _masked({"site": REG, "seed": SEED, "pages_crawled": len(pages), "partial": True,
                           "summary": {"pages": len(pages), "partial": True,
                                       "note": "crawl was terminated (timeout) before finishing; inlinks/external status not computed"},
                           "external_links": [], **_b0_site_meta()}, pages)
            _write_rows(pages, {"crawl_meta": dict(out, pages=None)})
            rc = link(out, written=True)
            write_plain(out)
            print(f"[partial] SIGTERM after {len(pages)} pages -> {ROWS} (partial:true)", file=sys.stderr)
        finally:
            os._exit(124 if rc == 0 else 1)
    _sig.signal(_sig.SIGTERM, _on_term)
    loop = asyncio.get_event_loop()
    _base = f"{urlparse(SEED).scheme}://{urlparse(SEED).netloc}"
    # robots.txt FIRST: no other request goes to the site before its rules are known.
    if (await loop.run_in_executor(None, robots_first, _base)).state == "unreachable":
        out = _robots_unreachable_record()
        if link(out, []) == 0:
            write_plain(out)
        return 4
    queue = [SEED] + [p["url"] for p in PREV.values()]   # revisit every known page (conditional GET)
    # seed from sitemap too
    conn = aiohttp.TCPConnector(limit=A.concurrency)
    # NO COOKIES (2026-10-15): the default cookie jar kept a site's language cookie from the first
    # translated page, so every later English URL 307'd into that language: false redirects, false
    # 404s, a false error table. Every request is a first visit, the way Googlebot crawls. The curl
    # path never passes -b/-c (no cookie engine at all).
    async with aiohttp.ClientSession(headers={"User-Agent": UA}, connector=conn,
                                     cookie_jar=aiohttp.DummyCookieJar()) as s:
        # ONE shared parser (sitemap_reader): robots Sitemap: lines, index children (same site,
        # bounded), CDATA, XSL, gzip (.xml.gz), RSS, fetched on THIS crawl's transport
        # (crawl_transport.request: curl/proxy/ssh as set above, paced, robots.txt obeyed).
        try:
            import sitemap_reader as _smr
            # the SAME fetches, recorded for the rule catalog (per-file sitemap size, entry count with
            # duplicates kept, and each entry's lastmod). No extra request is made.
            def _smfetch(u):
                if not _tx.allowed(u):
                    note_disallowed(u)
                    st, body = None, b""             # not measured: the walk files it with the unanswered ones
                else:
                    st, body = _smr.crawl_fetch(u)
                try:
                    _b0_site_record(u, st, body, _base)
                except Exception as _e_rec:
                    SITE_FILES["errors"].append(f"{u}: {type(_e_rec).__name__}: {_e_rec}"[:300])
                return st, body
            _rt = SITE_FILES["robots_txt"] or {}
            _smw = await loop.run_in_executor(
                None, lambda: _smr.collect(_base, fetch=_smfetch, robots_text=_rt.get("text") or "", keep=same_site))
            SITE_FILES["walk"] = {"roots": list(getattr(_smw, "roots", []) or []), "truncated": _smw.truncated,
                                  "any_ok": _smw.any_ok, "n_urls": len(_smw.urls),
                                  "transient": {k: v for k, v in _smw.transient.items()},
                                  "robots_status": _rt.get("status")}
            for loc in _smw.urls:
                if same_site(loc):
                    if _b4_find(loc):            # an address holding a credential is never requested
                        drop("stage1", "credential", _b4_scrub(loc.strip())); continue
                    queue.append(loc.strip())
            print(f"[sitemap] {len(_smw.urls)} URL(s) from {len(_smw.files)} sitemap file(s)"
                  + (f"; {len(_smw.transient)} file(s) not fetched {sorted(set(map(str, _smw.transient.values())))}"
                     if _smw.transient else "") + (" (bounded: truncated)" if _smw.truncated else ""),
                  file=sys.stderr)
        except Exception as _e_sm:
            print(f"[sitemap] read failed: {_e_sm}", file=sys.stderr)
            SITE_FILES["errors"].append(f"sitemap read failed: {type(_e_sm).__name__}: {_e_sm}"[:300])
        # dedupe by norm key but KEEP the first as-written spelling
        _dd = {}
        for u in queue:
            if _B4_MASKED.search(u): drop("stage1", "credential", u)     # a masked (credential) address
            else: _dd.setdefault(norm(u), u)
        queue = list(_dd.values())
        queued = set(_dd)                       # norm keys currently in the queue
        while queue and len(seen) < A.max:
            batch = []
            while queue and len(batch) < A.concurrency and len(seen) + len(batch) < A.max:
                u = queue.pop(0)
                queued.discard(norm(u))
                if await may_fetch(u): batch.append(u)
                else: note_disallowed(u)
            for u in batch:
                seen.add(norm(u))
            for rec in await asyncio.gather(*[page(s, u) for u in batch]):
                if rec is None: continue
                pages.append(rec); row(rec)
                for l in rec.get("internal_links", []):
                    href = urldefrag(l["href"])[0]
                    if _B4_MASKED.search(href):      # an address holding a credential is never requested
                        drop("stage1", "credential", href); continue
                    k = norm(href)
                    if k in seen or k in queued or k in DISALLOWED: continue
                    if len(seen)+len(queue) >= A.max: drop("stage1", "budget", href); continue
                    why = stage1(href)
                    if why: drop("stage1", why, href); continue
                    queue.append(href); queued.add(k)
            if batch:
                print(f"[crawl] {len(pages)} pages, {len(queue)} queued", file=sys.stderr)
        # addresses still QUEUED when the page limit stopped the loop (sitemap seeds never record a
        # stage1.budget drop). Own counter, so stage1.budget keeps its meaning.
        for u in queue:
            drop("stage1", "budget_queued", u)

        # inlink counts
        inl = Counter()
        for p in pages:
            for l in p.get("internal_links", []): inl[norm(l["href"])] += 1
        for p in pages: p["inlinks"] = inl.get(norm(p["url"]), 0)

        # optional external link status check
        ext_status = {}
        if A.check_external:
            ext_status = await external_checks(s, list(dict.fromkeys(
                l["href"] for p in pages for l in p.get("external_links", []) if not _B4_MASKED.search(l["href"]))))

    out = _record(pages, ext_status, bool(STAGES["stage1.budget"] or STAGES["stage1.budget_queued"]))
    inl = [p["inlinks"] for p in pages]
    # The COMPLETE crawl is written and linked BEFORE the optional checks run; they then rewrite only its meta row
    # (_rewrite_meta, atomic). A SIGTERM during them leaves a complete crawl on disk.
    _tls_on = os.environ.get("CHECK_TLS", "1").strip() != "0"
    out["tls"] = ({"hosts": [], "candidates": None, "budget_s": TLS_BUDGET_S,
                   "stopped": "pending: the TLS check had not finished when this record was written"} if _tls_on else None)
    if A.check_images > 0:
        out["image_checks"] = {"cap": A.check_images, "candidates": None, "checked": [],
                               "stopped": "pending: the image check had not finished when this record was written"}
    rc = link(out, inl)
    if rc:
        return rc
    _DONE.update(out=out, inlinks=inl)
    write_plain(out)
    if _tls_on:     # one TLS handshake per https host (4 at most, 20 s in all), see b4_tls_check
        try:
            _gap = max([0.0] + [_tx.pacer(p.get("final_url") or p["url"]).interval for p in pages])
            out["tls"] = await asyncio.wait_for(loop.run_in_executor(None, b4_tls_check, pages),
                                                timeout=TLS_BUDGET_S + TLS_REQ_CAP_S + 2 + TLS_MAX_HOSTS * _gap)
        except Exception as _e_tls:
            out["tls"] = B4_SITE["tls"] or {"hosts": [], "candidates": None, "budget_s": TLS_BUDGET_S, "stopped": None}
            out["tls"]["stopped"] = f"TLS check failed: {type(_e_tls).__name__}"
    if A.check_images > 0:      # opt-in, capped, paced, after the crawl is complete (see b3_image_checks)
        async with aiohttp.ClientSession(headers={"User-Agent": UA}, cookie_jar=aiohttp.DummyCookieJar(),
                                         connector=aiohttp.TCPConnector(limit=1)) as s2:
            await b3_image_checks(s2, pages, {p["url_norm"] for p in pages if p.get("url_norm")})
        out["image_checks"] = B3_SITE["image_checks"]
    if _tls_on or A.check_images > 0:
        rc = _rewrite_meta(out, inl)
    print(json.dumps(out["summary"], indent=2))
    print("[stages] " + json.dumps(out["stage_counters"]), file=sys.stderr)
    print(f"[done] {len(pages)} pages -> {OUT}", file=sys.stderr)
    return rc

sys.exit(asyncio.run(main()))
