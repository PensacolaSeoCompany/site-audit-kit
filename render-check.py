#!/usr/bin/env python3
"""render-check.py — TWO-LAYER rendering audit: content-SSR AND visual no-JS presence.
READ-ONLY: this tool only reads (GET/HEAD requests and page loads at most); it never clicks, types, submits a
form, logs in, or changes anything on a site.

WHY THIS CHECK EXISTS:
Google cannot be assumed to render JavaScript for every page on every crawl. Rendering is a
second, deferred, budgeted pass — it can be delayed, time out, or be skipped, and the initial
HTML-only pass is what discovery and first indexing work from. Other consumers (Bing's HTML
pass, most AI/LLM crawlers, scrapers, users with failed/blocked JS) never render at all.
So a page must be judged BOTH ways:

  LAYER 1 — CONTENT: is the text/links/schema present in the raw server HTML?
     (If not: the site is client-side rendered and EVERY raw-HTML crawl number under-reports.)
  LAYER 2 — VISUAL: is the content VISIBLE without JavaScript executing?
     Page builders (Elementor entrance animations, AOS, WOW, JS-gated sliders/forms, data-src
     lazy images) ship content IN the HTML but CSS-hide it until JS reveals it. Layer 1 passes,
     yet without rendering the visitor/crawler-snapshot sees a mostly blank page. This layer is
     measured DIRECTLY: the page is screenshotted with scripts stripped vs live with JS, and the
     painted-content coverage is compared pixel-wise — it does NOT depend on recognizing any
     particular framework's class names. Marker counts (Elementor/AOS/WOW/data-src) are reported
     afterwards only to EXPLAIN what causes the gating, never to detect it.

VERDICTS per page:
  content:  SSR (raw >=85% of rendered words+links, or 100% vocabulary = carousel-clone surplus)
            PARTIAL (raw 40-85% of words) | CSR (raw <40% AND the page has scripts AND JavaScript adds
            >= 50 words or builds an empty id=root/app/__next root) | FETCH DIFFERS (no scripts, yet the
            browser got a different body: unknown, never CSR)
  visual:   OK (no-JS paint covers >=70% of the JS paint) | GATED (<70% — content requires
            rendering to be visually present)

Exit codes: 0 = clean (or nothing could be measured: the last line says so) · 2 = any CSR page (crawl
untrustworthy) or a page the browser was refused · 3 = visually GATED page(s).

POLITE LAYER (crawl_transport.py): the browser says who it is. Desktop renders send the kit's user agent
(CRAWL_UA); the phone render sends a phone browser's tokens plus "(compatible; <that user agent>)", so a site that
picks phone or desktop HTML by user agent serves its phone page. Every load of a page waits its turn
(CRAWL_DELAY, or the host's robots.txt Crawl-delay) and is made only when robots.txt allows the address. Each page
navigation inside the browser is checked too, and the page cannot send anything but what it needs to load: see
browser_guard.py, the one policy of every browser stage. A page that leads to an address robots.txt forbids is recorded
as not_measured, never judged. The files a page loads (scripts, styles, images, data) are requested by the browser
itself: they carry the same user agent but are not paced or checked one by one.

SCREENSHOTS STAY IN MEMORY. Chrome is driven over --remote-debugging-pipe (CDP on fds 3/4: no port, no file):
Page.captureScreenshot returns the PNG as base64 straight into BytesIO -> PIL. The stripped no-JS page is loaded with
Page.setDocumentContent from memory (no temp HTML file). Only when a page's verdict is CSR or GATED is a small JPEG
pair (<= 60 KB each) written, as render-<slug>-nojs.jpg / -js.jpg, to --evidence-dir (default $KIT_WORK/render) —
LOOK at them before writing the finding. Nothing is written to the kit's root folder or the current directory.
(--blink-settings=scriptEnabled=false crashes some headless builds; the no-JS render is therefore done by stripping
<script> tags and injecting a <base href> so CSS/images still load — same effect.)
Temp profile: with RUN_TMP set, every Chrome gets --user-data-dir inside it.

RENDER RECORD (--json FILE): the same renders also feed the JavaScript Rendering and Mobile rules (rules/render.py,
rules/mobile.py, rules/renderdata.py). For every page checked, FILE (<case>/render.json, schema render.v1) keeps: the
verdicts printed below; the facts of the raw HTML this script fetched and of the rendered DOM (title, meta
description, H1s, canonical, robots tags, viewport tags, link count and word count with full-extract.py's own
formulas, JSON-LD types); the console errors and every file request of that render that failed or redirected (address,
type, status or error, hops); and, for the first 10 pages only, ONE phone-width render (412 px, phone user agent and
touch) in the same Chrome: the same facts plus horizontal scrolling, the share of text under 12 px and fixed elements
covering the screen. The phone renders share a hard budget (RENDER_PHONE_BUDGET seconds, default 240) and stop at the
first 429 or 503 answer. Every stored address and text is masked with full-extract.py's _b4_scrub (b4_scrub.py).

TIMED READ: the JS render is read the way Google's phone renderer reads a page. Virtual time is set as soon as the
navigation commits and runs (paused while fetches are pending) until the page's own clock (performance.now(), from
navigation) reads 4,700 ms; the window is then stretched to the page's height (at most STRETCH_CAP px; never scrolled,
scrollY stays 0), frames are painted (waited for in page time, at most 2 x 120 ms + 40 ms, so in-view loaders run),
virtual time runs on to 5,000 ms, and the DOM, file requests and console are read: this "verdict read" is what every
rule judges and what the CONTENT verdict (SSR / PARTIAL / CSR) is computed from. Per page: desktop.clock {verdict_ms,
start_ms, load_ms, stretch_ms, read_ms, budget_spent, late_read} (late_read: the read's page time is past 5,300 ms;
the rules leave such a page out), desktop.window {width, height, scroll_height, capped, cap, painted, scroll_y,
inner_height, scroll_height_at_read}. The desktop screenshot is taken at 4,700 ms in the 1300x3000 window, just before
the stretch. After the verdict read the render runs on to 15,000 ms (waiting at most LATE_WAIT real seconds) and keeps
desktop.late {at_ms, words, text_len, links, links_internal, jsonld_blocks, jsonld_types, added {...}}: what appears
after 5 s. The phone render is read the same way at 5 s (its title, links, words and structured data for the parity
rules), then its window is set back to the phone screen and its screen facts (sideways scroll, text size, covering
boxes) and axe are read at 8,000 ms of page time. Redirected requests keep hops_n, first_hop and last_hop (the hops
list stays cut at 10); requests.blocked lists the files the browser refused (reason 'csp' = the page's own security
policy); console.policy keeps what the page's security policy refused (blocked address or 'inline' or 'eval',
directive, report_only), console.policy_n counts them; they are not console errors.

ITEM-BY-ITEM READS: the desktop render is also read with SNAP_JS (text blocks as hashes, same-site link addresses,
overlays and widgets left out; see SNAP_JS) at the verdict read (desktop.snap), at the late read (desktop.late.snap,
with the text of the blocks the 5 s read lacked; desktop.late also keeps the late title, canonical and robots tags)
and at a THIRD read, the scroll read (desktop.scrolled): after the late read the window is set back to a visitor's
screen (1300 x SCROLL_VIEW_H), scrolled to the bottom in SCROLL_STEPS steps with SCROLL_STEP_MS of page time after
each, and read again (scrolled.snap keeps the text of the blocks neither earlier read had; scrolled.listeners = scroll
listeners on window and document; same_document False when the page went to another page). Only when the scroll read
holds something the 5 s and late reads lack, a NO-SCROLL CONTROL is made (CDP.control_read: a second load in a new tab
of a FRESH browser context (no cookies or storage), the same steps, never scrolled, read at 15 s, after each step and
at the same page time as the scroll read; scrolled.control, with self_change = whether the unscrolled page changed on
its own between any two of those reads): what both hold came from timers, not from scrolling. Blocks and links inside
an element fixed or sticky on the screen are marked (snap pinned_blocks, pinned_links) and left out of the scroll
comparison. Scrolling is a read-only action in our own browser: no click, no key, no form. It never touches the
verdict read, the screenshot or the late read (it runs after them). RENDER_SCROLL=0 turns it off. dom_facts() keeps
the internal link addresses of the raw HTML and of each render (link_targets, at most SNAP_LINKS; link_targets_n =
how many).

ACCESSIBILITY: inside the same phone-width render (so the same capped sample, the same RENDER_PHONE_BUDGET wall clock
and the same stop rules), axe-core runs once in the rendered page after the facts above are read, with virtual time
let run (axe waits on timers), at most AXE_MAX_S seconds and never past the budget. The copy used is the one Lighthouse
depends on, in the kit's node_modules (npm install); AXE_CORE_JS names another file. When there is none, phone.axe
holds only the reason and accessibility is not measured. Kept per page under phone.axe: per axe rule with a violation
its id, impact, WCAG level tags, count and up to 5 element selectors; the ids of the rules that passed, did not apply
or could not decide. phone.a11y keeps what axe has no rule for: landmark counts, a skip link among the first three
links, :focus rules in readable stylesheets that remove the outline, email and phone fields without their autocomplete
token. RENDER_AXE=0 turns both off. A failure of axe is stored as phone.axe.error, never a crash, and the phone
render's other facts stay.

Usage: .venv/bin/python render-check.py [--evidence-dir DIR] [--json FILE] <url> [<url> ...]
Chrome: CHROME_BIN, else the kit's recorded or local Chrome, else one on PATH (kit_env.py).
"""
import base64, io, json, os, re, select, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit_env
import crawl_transport as _tx   # polite layer: bot user agent, pacing, robots.txt
import browser_guard            # what a page may open and send in the browser (robots.txt, read-only)

CHROME = kit_env.chrome_bin(required=True)
# PROXY SUPPORT (2026-08-05). CRAWL_PROXY routed the curl crawl and the checks' urlopen calls, but
# render-check drives headless CHROME, which has its own network stack and ignores that env var —
# so on a host that rate-limits our crawl IP (Sucuri) Chrome fetched the WAF interstitial while the
# proxied crawl read the real site. The render then reported "raw = 0% / CSR" and the pipeline
# shipped three false findings. Chrome takes --proxy-server; curl takes -x.
_PROXY = os.environ.get("CRAWL_PROXY") or ""
CURL_PROXY_ARGS = ["-x", _PROXY] if _PROXY else []
# CHROME CANNOT USE AN AUTHENTICATED PROXY NON-INTERACTIVELY. --proxy-server takes host:port but
# IGNORES embedded user:pass credentials — Chrome expects to PROMPT for them, which headless cannot
# do (verified 2026-08-05). So we pass the proxy ONLY when it has no credentials; when it does, Chrome
# goes direct and the RENDER VERDICT IS DECLARED UNTRUSTWORTHY rather than silently poisoned.
_PROXY_HAS_AUTH = "@" in _PROXY
CHROME_PROXY_ARGS = [f"--proxy-server={_PROXY}"] if (_PROXY and not _PROXY_HAS_AUTH) else []
CHROME_PROXY_UNAVAILABLE = bool(_PROXY and _PROXY_HAS_AUTH)
UA = _tx.UA                     # the browser says who it is, like every other request of the kit
CHROME_ARGS = ["--headless", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", f"--user-agent={UA}",
               *CHROME_PROXY_ARGS]
SHOT_W, SHOT_H = 1300, 3000
# The render the rules judge (the "verdict" read) is taken the way Google's phone renderer reads a page: at 5,000 ms of
# PAGE time (the page's own clock, performance.now(), counted from navigation; virtual time pauses while fetches are
# pending), in a window stretched to the page's height and never scrolled. Google's phone renderer stops running page
# scripts after 5 s of page time (its desktop renderer after 3 s). A second, LATE read at 15,000 ms of page time only
# records what appears after the verdict read (desktop.late). The read at 10,000 ms of virtual time (fetch_rendered) is
# the render-blocked guard only.
VERDICT_MS = 5000
LATE_MS = 15000
STRETCH_CAP = 30000       # the stretched window is at most this tall (px); desktop.window.capped says when it was hit
LATE_WAIT = 10.0          # real seconds the late read waits for its virtual time (a page that never stops fetching)
STRETCH_SETTLE_MS = 40    # page time let run between the frames after the stretch (in-view callbacks)
STRETCH_AT_MS = 4700      # the window is stretched at this page time, so its frames are painted before the 5 s read
FRAME_MAX_MS = 120        # page time at most spent waiting for two frames (_frames); the read stays under 5,300 ms
VERDICT_SLACK_MS = 300    # a verdict read past VERDICT_MS + this (page time) is marked clock.late_read
# The scroll read (desktop, after the late read): a visitor's screen, scrolled to the bottom in steps
SCROLL_ON = os.environ.get("RENDER_SCROLL", "1") != "0"
SCROLL_VIEW_H = 900       # the visitor's window height for the scroll read (px); width SHOT_W
SCROLL_STEPS = 5          # steps to the bottom (the bottom is measured again at each step)
SCROLL_STEP_MS = 2000     # page time let run after each step
SCROLL_STEP_WAIT = 4.0    # real seconds each step waits for its page time, at most
PHONE_LAYOUT_MS = 8000    # the phone's screen facts (sideways scroll, text size, covering boxes) are read at this page time
# The phone-width render (one per page, first PHONE_MAX pages, PHONE_BUDGET seconds in all)
PHONE_W, PHONE_H, PHONE_DPR = 412, 915, 2.625
# a phone browser's tokens (sites pick phone or desktop HTML by them) plus the kit's own name
PHONE_UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 "
            f"Mobile Safari/537.36 (compatible; {UA})")
PHONE_MAX = 10
PHONE_BUDGET = float(os.environ.get("RENDER_PHONE_BUDGET") or 240)
HTML_CAP = 3_000_000
# axe-core in the phone render (see ACCESSIBILITY above): the copy Lighthouse depends on, in the kit's node_modules
# (npm puts it at the top; nested under lighthouse when two versions are needed)


def _axe_path():
    env = os.environ.get("AXE_CORE_JS")
    if env:
        return env
    paths = [str(kit_env.NODE_MODULES / "axe-core" / "axe.min.js"),
             str(kit_env.NODE_MODULES / "lighthouse" / "node_modules" / "axe-core" / "axe.min.js")]
    return next((p for p in paths if os.path.isfile(p)), paths[0])


AXE_JS = _axe_path()
AXE_ON = os.environ.get("RENDER_AXE", "1") != "0"
AXE_MAX_S = 30.0          # one axe run, at most
AXE_MIN_LEFT = 5.0        # less than this left of the phone budget: axe is not started
REPO = os.path.dirname(os.path.abspath(__file__))
# challenge / firewall pages (checks-to-findings.py _render_poisoned and run-full-audit.sh _MARKERS): a render of one
# of these is not the site
CHALLENGE_RE = re.compile(r"Robot Challenge Screen|sgcaptcha|sg-captcha|Just a moment|Checking your browser|"
                          r"Attention Required|challenge-platform|You are being redirected|cloudproxy|cf-chl|"
                          r"Vercel Security Checkpoint|x-vercel-mitigated|Access Denied|Too Many Requests|"
                          r"DDoS protection|Verifying you are human", re.I)

GATES = [("elementor-invisible", "Elementor entrance animation (visibility:hidden until JS)"),
         ("data-aos=", "AOS scroll animation"),
         ('class="wow', "WOW.js animation"),
         ("data-sal=", "Sal.js animation")]

def visible_stats(html):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "template"]): t.decompose()
    text = soup.get_text(" ", strip=True)
    return {"words": len(re.findall(r"\w+", text)),
            "links": len(soup.find_all("a", href=True)),
            "headings": sum(len(soup.find_all(h)) for h in ["h1","h2","h3","h4","h5","h6"]),
            "title": (soup.title.get_text(strip=True) if soup.title else ""),
            "jsonld": len(re.findall(r"application/ld\+json", html)),
            "vocab": set(re.findall(r"\w{4,}", text.lower()))}

def dom_facts(html, base, seed=None):
    """The facts the rendering rules compare, with full-extract.py's OWN formulas (BeautifulSoup + lxml,
    first <title>, first meta description, first rel=canonical, every robots/googlebot tag, word count
    \\b\\w+\\b over get_text, <a href> minus mailto:/tel:/javascript:/#), so a raw page and its render are measured
    the same way as the crawl record. seed = the site's address (internal vs external links, like the crawl)."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlparse
    soup = BeautifulSoup(html or "", "lxml")
    md = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    canon = soup.find("link", attrs={"rel": re.compile("canonical", re.I)})
    reg = (urlparse(seed or base).hostname or "").lower()
    reg = reg[4:] if reg.startswith("www.") else reg
    internal = external = 0
    targets, tseen = [], set()           # the internal link ADDRESSES (resolved, fragment dropped, each once)
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        try:
            absu = urljoin(base, href).replace(" ", "%20")
        except ValueError:
            continue
        if not absu.startswith("http"):
            continue
        h = (urlparse(absu).hostname or "").lower().lstrip(".")
        h = h[4:] if h.startswith("www.") else h
        if h == reg or h.endswith("." + reg):
            internal += 1
            t = absu.split("#")[0]
            if t not in tseen:
                tseen.add(t)
                targets.append(t)
        else:
            external += 1
    types, blocks = [], 0
    for sc in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        blocks += 1
        try:
            data = json.loads(sc.string or "{}")
        except Exception:
            continue
        nodes = data if isinstance(data, list) else [data]
        for d in nodes:
            for x in (d.get("@graph") if isinstance(d, dict) and isinstance(d.get("@graph"), list) else [d]):
                t = x.get("@type") if isinstance(x, dict) else None
                for y in ([t] if isinstance(t, str) else t if isinstance(t, list) else []):
                    if isinstance(y, str) and y not in types:
                        types.append(y)
    text = soup.get_text(" ", strip=True)
    return {
        "title": (soup.title.get_text(strip=True) if soup.title else "")[:300],
        "description": (md.get("content", "") if md else "")[:500],
        "has_description": md is not None,
        "h1": [t.get_text(" ", strip=True)[:200] for t in soup.find_all("h1")][:10],
        "h1_n": len(soup.find_all("h1")),
        "canonical": (canon.get("href", "") if canon else "")[:500],
        "has_canonical": canon is not None,
        "robots": [m.get("content", "")[:300] for m in soup.find_all(
            "meta", attrs={"name": re.compile(r"^(robots|googlebot)$", re.I)})][:5],
        "viewport": [(m.get("content") or "").strip()[:300] for m in soup.find_all(
            "meta", attrs={"name": re.compile(r"^viewport$", re.I)})][:5],
        "links": internal + external, "links_internal": internal,
        "words": len(re.findall(r"\b\w+\b", text)), "text_len": len(text),
        "jsonld_blocks": blocks, "jsonld_types": types[:30],
        "link_targets": targets[:SNAP_LINKS], "link_targets_n": len(targets),
    }


def _same_site(u, seed):
    """dom_facts' internal-link test for one absolute address (www. and subdomains of the seed's host count)."""
    from urllib.parse import urlparse
    reg = (urlparse(seed or "").hostname or "").lower()
    reg = reg[4:] if reg.startswith("www.") else reg
    h = (urlparse(u or "").hostname or "").lower().lstrip(".")
    h = h[4:] if h.startswith("www.") else h
    return bool(h) and (h == reg or h.endswith("." + reg))


def _snap_record(s, seed, keep_samples=None):
    """One SNAP_JS result -> what render.json keeps: blocks [[hash, shape, words]], the same-site links, counts, and
    the samples of the blocks keep_samples allows (None = none kept)."""
    if not isinstance(s, dict) or s.get("error"):
        return {"error": (s or {}).get("error") if isinstance(s, dict) else "no snapshot"}
    links = [u for u in s.get("links") or [] if _same_site(u, seed)]
    blocks = [b for b in s.get("blocks") or [] if isinstance(b, list) and len(b) == 3]
    out = {"blocks": blocks, "links": links, "n_blocks": s.get("n_blocks"), "n_links": s.get("n_links"),
           "capped": (s.get("n_blocks") or 0) > len(blocks) or (s.get("n_links") or 0) > len(s.get("links") or []),
           "overlay_blocks": s.get("overlay_blocks"), "overlay_links": s.get("overlay_links"), "t0": s.get("t0"),
           "pinned_blocks": [h for h in s.get("pinned_blocks") or [] if isinstance(h, str)],
           "pinned_links": [u for u in s.get("pinned_links") or [] if _same_site(u, seed)]}
    if keep_samples is not None:
        out["samples"] = {h: v for h, v in (s.get("samples") or {}).items() if keep_samples(h)}
    return out

def _curl_page(url, hops=10):
    """One page with curl --compressed, each redirect followed by hand: every address is checked against robots.txt and
    waits its turn (before_request raises RobotsDisallowed), which curl -L would not do."""
    for _ in range(hops + 1):
        _tx.before_request(url)
        r = subprocess.run(["curl", "-s", "--compressed", "-m", "25", *CURL_PROXY_ARGS, "-A", UA,
                            "-w", "\n%{redirect_url}", "--", url],
                           capture_output=True, timeout=35, stdin=subprocess.DEVNULL)
        raw, _sep, nxt = r.stdout.rpartition(b"\n")
        nxt = nxt.decode("utf-8", "replace").strip()
        if not nxt.startswith(("http://", "https://")):
            return raw
        url = nxt
    return b""

def fetch_raw(url):
    """The shared transport first (crawl_transport.fetch_page: DECODES gzip/deflate/br); on a non-200,
    an undecodable body or no answer, fall back to curl --compressed (some hosts — Shopify/Cloudflare —
    TLS-fingerprint Python clients and 429 them while serving curl/browsers normally).
    Why the decode matters (2026-10-15): this once read `urlopen(...).read().decode()`, so an origin that
    compresses unconditionally gave compressed bytes as "the raw page", and reports said "81% blank",
    "JS rewrites titles" and "pricing only after JS" about server-rendered pages. The decode lives in
    crawl_transport only, never at a call site. An address robots.txt forbids (a redirect's target included)
    raises RobotsDisallowed."""
    st, txt = _tx.fetch_page(url, timeout=25)
    if st == 200 and txt:
        return txt
    raw = _curl_page(url)
    if not raw:
        raise RuntimeError(f"raw fetch failed: HTTP {st or 'no answer'}; curl returned nothing")
    return raw.decode("utf-8", "replace")

def _profile_args(tag=None):
    """--user-data-dir = $RUN_TMP/chrome when RUN_TMP is set: ONE profile reused by every Chrome of the run (stages
    run one after another), because Chrome never removes an explicit --user-data-dir and nothing here deletes (a
    profile per launch kept ~5 MB each). Cache is off (--disk-cache-size=1) so no stage reads another stage's cached
    copy of the page. Without RUN_TMP Chrome picks its own temp profile, inside the temp folder this Chrome alone was
    given (browser_guard.chrome_tmp); CDP.close removes that folder after Chrome has been killed, which removes nothing
    itself."""
    rt = os.environ.get("RUN_TMP")
    if not rt:
        return []
    os.makedirs(os.path.join(rt, "chrome"), exist_ok=True)
    return [f"--user-data-dir={os.path.join(rt, 'chrome')}", "--disk-cache-size=1",
            "--disable-extensions", "--disable-component-update"]

def fetch_rendered(url):
    """The render-BLOCKED guard (is the page near-empty for a browser even late?): the DOM at 10,000 ms of virtual
    time, read in its own Chrome. No verdict is read from it while the browser render (CDP.shot, read at 5 s) works.
    Read over CDP, not with --dump-dom, so that the robots.txt check of every navigation applies to it too."""
    c = CDP()
    try:
        _tx.before_request(url)        # after Chrome has started, so the wait is between the requests themselves
        return c.dump(url)
    finally:
        c.close()

class CDP:
    """Headless Chrome over --remote-debugging-pipe: CDP messages are NUL-terminated JSON on fds 3 (in)
    and 4 (out). No debugging port, no DevToolsActivePort file, no screenshot file."""
    def __init__(self):
        import fcntl
        a, self._w = os.pipe()         # we write -> Chrome reads fd 3
        self._r, b = os.pipe()         # Chrome writes fd 4 -> we read
        # move Chrome's ends above fd 9 so the dup2 onto 3/4 in the child can never clobber each other
        r_in, w_out = (fcntl.fcntl(x, fcntl.F_DUPFD_CLOEXEC, 10) for x in (a, b))
        os.close(a); os.close(b)
        def _child_fds():
            os.dup2(r_in, 3, inheritable=True); os.dup2(w_out, 4, inheritable=True)
            browser_guard.die_with_parent()        # Linux: killed with this stage, however the stage ends
        # close_fds=False: Python's own fds are non-inheritable (PEP 446), so only 0-4 reach Chrome
        self._tmp, env = browser_guard.chrome_tmp()
        try:
            self.proc = subprocess.Popen(
                [CHROME, *CHROME_ARGS, "--remote-debugging-pipe", *_profile_args(), "about:blank"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
                preexec_fn=_child_fds, close_fds=False, start_new_session=True)    # a group of its own: end_chrome
        except BaseException:
            os.rmdir(self._tmp)        # Chrome did not start: the folder is still empty
            raise
        # Chrome is in a session of its own, so a signal to this stage's process group (the audit's time limit) does
        # not reach it: told to stop, the stage kills its Chrome itself, before it goes
        browser_guard.own_chrome(self.proc, self._tmp)
        os.close(r_in); os.close(w_out)
        self._buf, self._id, self.events = b"", 0, []
        self._nav = {}                 # per session: (main frame id, browser_guard.Guard) (see _watch)
        self.guard = None              # the Guard of the page opened last
        self._root = False             # the browser's own session pauses requests too (browser_guard.ROOT_WATCH)

    def _read(self, deadline):
        while b"\0" not in self._buf:
            left = deadline - time.time()
            if left <= 0 or not select.select([self._r], [], [], left)[0]:
                raise TimeoutError("chrome did not answer")
            chunk = os.read(self._r, 1 << 20)
            if not chunk:
                raise ConnectionError("chrome closed the pipe")
            self._buf += chunk
        msg, self._buf = self._buf.split(b"\0", 1)
        m = json.loads(msg)
        if m.get("method") == "Fetch.requestPaused":
            self._decide(m)
        elif m.get("method") == "Target.attachedToTarget" and m.get("sessionId") in self._nav:
            # a frame of another site, which Chrome runs in a process of its own: it waits until it is guarded too
            child = (m.get("params") or {}).get("sessionId")
            self._nav[child] = (None, self._nav[m["sessionId"]][1])
            for method, params in browser_guard.WATCH:
                self._post(method, params, child)
            self._post("Runtime.runIfWaitingForDebugger", {}, child)
        return m

    def _post(self, method, params, sid):
        """Send without waiting for the answer (used while another answer is awaited)."""
        self._id += 1
        m = {"id": self._id, "method": method, "params": params}
        if sid:                        # none: the browser's own session
            m["sessionId"] = sid
        os.write(self._w, json.dumps(m).encode() + b"\0")

    def _watch(self, sid, tid, url, timeout=60):
        """Guard the page about to be opened in session sid (browser_guard.py: robots.txt, read-only)."""
        self.guard = browser_guard.Guard(url)
        self._nav[sid] = (tid, self.guard)
        if not self._root:             # a request Chrome lets go when a tab or a frame is closed is held here again
            for method, params in browser_guard.ROOT_WATCH:
                self.call(method, params, timeout=timeout)
            self._root = True
        for method, params in browser_guard.WATCH:
            self.call(method, params, session=sid, timeout=timeout)

    def _decide(self, ev):
        sid, p = ev.get("sessionId"), ev.get("params") or {}
        main, guard = self._nav.get(sid) or (None, self.guard)     # no page session: the browser's own (ROOT_WATCH)
        q = p.get("request") or {}
        no = guard.decide(q.get("url") or "", q.get("method"), p.get("resourceType"), p.get("frameId") == main)
        self._post("Fetch.failRequest" if no else "Fetch.continueRequest",
                   {"requestId": p.get("requestId"), **({"errorReason": "Aborted"} if no else {})}, sid)

    def check_refused(self):
        if self.guard and self.guard.refused:
            raise _tx.RobotsDisallowed(self.guard.why())

    def dump(self, url, budget_ms=10000, wait=60):
        """The page's HTML after budget_ms of virtual time (fetch_rendered, which waited for the page's turn)."""
        tid = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        sid = self.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        self.call("Page.enable", session=sid)
        self._watch(sid, tid, url)
        self.call("Page.navigate", {"url": url}, session=sid, timeout=90)
        self.check_refused()
        self._run_for(sid, budget_ms, lambda x: x, wait)
        self.check_refused()
        return self._eval(sid, "document.documentElement ? document.documentElement.outerHTML : ''", 60) or ""

    def call(self, method, params=None, session=None, timeout=60):
        self._id += 1
        mid = self._id                 # _post sends messages of its own (other ids) while this answer is awaited
        m = {"id": mid, "method": method, "params": params or {}}
        if session:
            m["sessionId"] = session
        os.write(self._w, json.dumps(m).encode() + b"\0")
        deadline = time.time() + timeout
        while True:
            r = self._read(deadline)
            if r.get("id") == mid:
                if "error" in r:
                    raise RuntimeError(f"{method}: {r['error'].get('message')}")
                return r.get("result", {})
            self.events.append(r)

    def wait_event(self, method, session, timeout):
        deadline = time.time() + timeout
        while True:
            for i, e in enumerate(self.events):
                if e.get("method") == method and e.get("sessionId") == session:
                    del self.events[i]
                    return True
            try:
                self.events.append(self._read(deadline))
            except TimeoutError:
                return False

    def shot(self, url=None, html=None, budget_ms=8000, collect=None, phone=False, shoot=True, wait=60, deadline=None,
             a11y=False, base=None):
        """PNG bytes of a 1300x3000 viewport after budget_ms of virtual time (like --virtual-time-budget).
        A render with collect (the JS render of a URL, desktop or phone) is timed by the page's own clock instead
        (_timed_render: the verdict read at VERDICT_MS in a stretched window); budget_ms then applies only to the
        no-JS picture. Its screenshot is taken at 4,700 ms of page time in the 1300x3000 window, before the stretch.
        collect (a dict) is filled with the rendered DOM and this render's console and file requests (collect_facts);
        phone=True renders at phone width with a phone user agent and touch;
        shoot=False skips the picture; wait caps each of the two waits (load, virtual time) in seconds.
        deadline (time.time() value, the phone renders' hard budget): every step, the page read included, is capped
        by the time left; past it the render stops with TimeoutError.
        base: the page a no-JS picture (html) came from.
        a11y=True (the phone render): axe-core and the accessibility facts are read after collect_facts,
        capped by the same deadline; their failure is stored in collect, never raised.
        RobotsDisallowed when the page leads the browser to an address robots.txt forbids (never opened)."""
        def lim(x):
            if deadline is None:
                return x
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError("the phone renders' time budget ran out")
            return min(x, left)
        tid = self.call("Target.createTarget", {"url": "about:blank"}, timeout=lim(60))["targetId"]
        sid = self.call("Target.attachToTarget", {"targetId": tid, "flatten": True}, timeout=lim(60))["sessionId"]
        try:
            self.call("Page.enable", session=sid, timeout=lim(60))
            if collect is not None:
                for m in ("Network.enable", "Runtime.enable", "Log.enable"):
                    self.call(m, session=sid, timeout=lim(60))
            if phone:
                self.call("Emulation.setDeviceMetricsOverride", {"width": PHONE_W, "height": PHONE_H,
                          "deviceScaleFactor": PHONE_DPR, "mobile": True}, session=sid, timeout=lim(60))
                self.call("Emulation.setUserAgentOverride", {"userAgent": PHONE_UA, "platform": "Android"}, session=sid, timeout=lim(60))
                self.call("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5}, session=sid, timeout=lim(60))
            else:
                self.call("Emulation.setDeviceMetricsOverride", {"width": SHOT_W, "height": SHOT_H,
                          "deviceScaleFactor": 1, "mobile": False}, session=sid, timeout=lim(60))
            self._watch(sid, tid, url or base, timeout=lim(60))
            self.events.clear()
            if html is not None:
                self.guard.first = False             # nothing is navigated to: a meta refresh is a second load
                fid = self.call("Page.getFrameTree", session=sid, timeout=lim(60))["frameTree"]["frame"]["id"]
                self.call("Page.setDocumentContent", {"frameId": fid, "html": html}, session=sid, timeout=lim(60))
            else:
                self.call("Page.navigate", {"url": url}, session=sid, timeout=lim(60))
                self.check_refused()
                # virtual time is set AFTER Page.navigate returns (the new document is committed): set before a
                # cross-site navigation it expired at once and the capture hit "Not attached to an active page"
                # (measured 2026-10-15). The timed render sets it at once, so page time counts from navigation;
                # the untimed path still waits for the load event first.
                if collect is None:
                    self.wait_event("Page.loadEventFired", sid, lim(wait))
            png = None
            if collect is not None and html is None:
                # the verdict read at 5 s of page time in a stretched window, then the late read (desktop)
                # or the screen facts (phone); see VERDICT_MS
                try:
                    png = self._timed_render(sid, collect, phone, wait, lim, shoot)
                except Exception as e:           # never lose the render over the timing: read what is there, untimed
                    if isinstance(e, TimeoutError) and deadline is not None:
                        raise                    # the phone renders' hard budget
                    collect["timed_error"] = f"{type(e).__name__}: {str(e)[:160]}"
                    if "html" not in collect and "collect_error" not in collect:
                        collect.pop("clock", None)   # an untimed read: the rules that need the 5 s read leave it out
                        d = collect_facts(self, sid, phone, timeout=lim(60))
                        d.pop("win", None)
                        collect.update(d)
                self.check_refused()
                if phone and a11y and AXE_ON:
                    collect.update(a11y_facts(self, sid, deadline))
            else:
                # the no-JS picture: budget_ms of virtual time (timers, entrance animations) while fetches may finish;
                # a page that never stops fetching never spends its budget: shoot what is there after 60 s
                self.call("Emulation.setVirtualTimePolicy", {"policy": "pauseIfNetworkFetchesPending",
                          "budget": budget_ms}, session=sid, timeout=lim(60))
                self.wait_event("Emulation.virtualTimeBudgetExpired", sid, lim(wait))
                if collect is not None:
                    collect.update(collect_facts(self, sid, phone, timeout=lim(60)))
                    if a11y and AXE_ON:
                        collect.update(a11y_facts(self, sid, deadline))
            self.check_refused()
            if not shoot:
                return b""
            if png is not None:                  # taken right after the 5 s read (see _timed_render)
                return png
            if collect is not None and html is None:
                return b""                       # the 4.7 s capture failed (collect['shot_error']): shoot_pair retries
            data = self.call("Page.captureScreenshot", {"format": "png"}, session=sid, timeout=60)["data"]
            return base64.b64decode(data)
        finally:
            try:
                self.call("Target.closeTarget", {"targetId": tid}, timeout=10 if deadline is None
                          else max(1.0, min(10.0, deadline - time.time())))
            except Exception:
                pass

    # ---- the timed render ------------------------------------------------------------------
    def _eval(self, sid, expr, timeout):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True}, session=sid, timeout=timeout)
        return (r.get("result") or {}).get("value")

    def _page_ms(self, sid, timeout):
        """The page's own clock (performance.now(): ms since navigation; it follows virtual time)."""
        v = self._eval(sid, "performance.now()", timeout)
        return float(v) if isinstance(v, (int, float)) else None

    def _metrics(self, sid, phone, height, timeout):
        if phone:
            self.call("Emulation.setDeviceMetricsOverride", {"width": PHONE_W, "height": int(height),
                      "deviceScaleFactor": PHONE_DPR, "mobile": True}, session=sid, timeout=timeout)
        else:
            self.call("Emulation.setDeviceMetricsOverride", {"width": SHOT_W, "height": int(height),
                      "deviceScaleFactor": 1, "mobile": False}, session=sid, timeout=timeout)

    def _frames(self, sid, lim, max_ms=FRAME_MAX_MS, step_ms=10):
        """Two animation frames, waited for in page time: virtual time runs in steps of step_ms (paused while fetches
        are pending) until both frames have run, at most max_ms of page time. Waiting for them with virtual time
        paused hung now and then (5 s per frame, 60 s for a screenshot, on a page whose image arrived at the cut);
        switching to real time made the page clock jump by hours (both measured 2026-12-17). -> True when painted."""
        self.call("Runtime.evaluate", {"expression": "window.__kitFrames = 0; requestAnimationFrame(() => "
                                                     "requestAnimationFrame(() => { window.__kitFrames = 1; }))"},
                  session=sid, timeout=lim(10))
        for _ in range(int(max_ms // step_ms)):
            if self._eval(sid, "window.__kitFrames", lim(10)) == 1:
                return True
            self._run_for(sid, step_ms, lim, 5)
        return self._eval(sid, "window.__kitFrames", lim(10)) == 1

    def _run_for(self, sid, ms, lim, cap):
        """Let ms of virtual time run (paused while fetches are pending) -> True when the budget was spent within cap
        real seconds."""
        if ms < 1:
            return True
        self.call("Emulation.setVirtualTimePolicy", {"policy": "pauseIfNetworkFetchesPending", "budget": ms},
                  session=sid, timeout=lim(60))
        return self.wait_event("Emulation.virtualTimeBudgetExpired", sid, lim(cap))

    def _run_to(self, sid, page_ms, lim, cap):
        """Let virtual time run until the page's clock reads page_ms -> (budget spent, page ms before the run)."""
        now = self._page_ms(sid, lim(10))
        return self._run_for(sid, page_ms - (now or 0.0), lim, cap), now

    def _timed_render(self, sid, collect, phone, wait, lim, shoot=False):
        """Called right after Page.navigate returns (the document is committed): virtual time runs
        (paused while fetches are pending) until the page's own clock reads STRETCH_AT_MS, so page time counts from
        navigation, a slow file included (measured 2026-12-17: an image answering after 7 s of real time no longer lets
        a 6 s timer in). Then the window is stretched to the page's height (at most STRETCH_CAP px, never scrolled:
        scrollY stays 0), frames are painted (IntersectionObserver and lazy loading run at a frame), virtual time runs
        on to VERDICT_MS and the DOM, file requests and console are read: the verdict read every rule judges. A read whose page time is past
        VERDICT_MS + VERDICT_SLACK_MS is marked clock.late_read (the rules leave the page out).
        Desktop: the screenshot is taken at STRETCH_AT_MS in the 1300x3000 window, before the stretch (-> PNG bytes
        when shoot); after the verdict read virtual time runs on to LATE_MS and the DOM is read again
        (collect['late']).
        Phone: the window is set back to the phone's screen and the screen facts (sideways scroll, text size,
        covering boxes) are read at PHONE_LAYOUT_MS."""
        start_ms = self._page_ms(sid, lim(10))
        spent = self._run_for(sid, STRETCH_AT_MS - (start_ms or 0.0), lim, wait)
        at_cut = self._page_ms(sid, lim(10))
        png = None
        if shoot and not phone:
            # the screenshot: in the 1300x3000 window, before the stretch (a capture after the window size changed
            # with virtual time paused hung, measured 2026-12-17)
            try:
                png = base64.b64decode(self.call("Page.captureScreenshot", {"format": "png"}, session=sid,
                                                 timeout=60)["data"])
                collect["shot_ms"] = round(self._page_ms(sid, lim(10)) or 0)
            except Exception as e:
                collect["shot_error"] = f"{type(e).__name__}: {str(e)[:160]}"
        win = self._stretch(sid, phone, lim)
        # in-view loaders: a frame computes the intersections, and their callbacks run as page tasks, which wait for
        # virtual time: STRETCH_SETTLE_MS more of it, then another frame (the in-view loader of the tall test page had
        # not run at a read straight after the frames, measured 2026-12-17)
        painted = self._frames(sid, lim)
        self._run_for(sid, STRETCH_SETTLE_MS, lim, min(wait, 10))
        painted = self._frames(sid, lim) and painted
        win["painted"] = painted
        spent = self._run_to(sid, VERDICT_MS, lim, wait)[0] and spent
        at = self._page_ms(sid, lim(10))
        load = self._eval(sid, "(() => { const n = performance.getEntriesByType('navigation')[0]; "
                               "return n && n.loadEventStart ? n.loadEventStart : null; })()", lim(10))
        d = collect_facts(self, sid, False, timeout=lim(60))
        at_read = d.pop("win", None)
        if isinstance(at_read, dict):
            win.update({"scroll_y": at_read.get("scroll_y"), "inner_height": at_read.get("inner_height"),
                        "scroll_height_at_read": at_read.get("scroll_height")})
        collect.update(d)
        if not phone and "collect_error" not in collect:
            collect["snap"] = _snap(self, sid, lim(30))      # the 5 s read, item by item
        collect["window"] = win
        read = None if at is None else round(at)
        collect["clock"] = {"verdict_ms": VERDICT_MS, "start_ms": None if start_ms is None else round(start_ms),
                            "load_ms": round(load) if isinstance(load, (int, float)) else None,
                            "stretch_ms": None if at_cut is None else round(at_cut), "read_ms": read,
                            "budget_spent": bool(spent),
                            "late_read": read is None or read > VERDICT_MS + VERDICT_SLACK_MS}
        if "collect_error" in collect:
            return png
        if phone:
            self._metrics(sid, True, PHONE_H, lim(60))
            now = self._page_ms(sid, lim(10)) or 0.0
            self._run_for(sid, max(500.0, PHONE_LAYOUT_MS - now), lim, wait)
            lay = collect_facts(self, sid, True, timeout=lim(60), html_cap=0, net=False)
            for k, v in lay.items():
                if k not in ("href", "html", "win"):
                    collect[k] = v
            return None
        try:                                     # the late read, in the same stretched window
            spent, _ = self._run_to(sid, LATE_MS, lim, min(wait, LATE_WAIT))
            at = self._page_ms(sid, lim(10))
            v = self._eval(sid, FACTS_JS % (HTML_CAP, "false"), lim(60))
            collect["late"] = {"html": (json.loads(v or "{}").get("html") or ""),
                               "at_ms": None if at is None else round(at), "budget_spent": bool(spent),
                               "snap": _snap(self, sid, lim(30))}
        except Exception as e:
            collect["late_error"] = f"{type(e).__name__}: {str(e)[:160]}"
        if "late" in collect and SCROLL_ON:      # the scroll read, after the late read (never before it)
            try:
                collect["scrolled"] = self._scroll_read(sid, lim, wait)
            except Exception as e:
                collect["scroll_error"] = f"{type(e).__name__}: {str(e)[:160]}"
        return png

    def control_read(self, url, page_ms, wait=60):
        """The NO-SCROLL CONTROL. A new load of url in a new tab, taken through the same steps as the desktop render
        (stretched at STRETCH_AT_MS, run on to LATE_MS, the window set back to the visitor's screen, then SCROLL_STEPS
        steps of frames and SCROLL_STEP_MS of page time) but never scrolled, and read with SNAP_JS at the scroll read's
        page time (page_ms) or later. What the scroll read has and this read lacks loaded on scroll; what both have
        came from timers. -> the SNAP_JS dict with at_ms and wall_s.
        (1) The control is also read at LATE_MS and after each step; self_change says whether the page, never scrolled,
        changed on its own between any two of these reads (a random rotator, a ticker, a timer): then scrolling cannot
        be told from it and the rule leaves the page out. (2) The load runs in a fresh browser context
        (Target.createBrowserContext, disposed after): no cookies, localStorage or cache of the render or of the run's
        profile, so a page that stores what scrolling loaded cannot show it in the control.
        One more load of the page: it waits its turn (before_request), like every other."""
        _tx.before_request(url)
        t0 = time.time()
        lim = lambda x: x
        ctx_id = self.call("Target.createBrowserContext", {"disposeOnDetach": True}, timeout=60)["browserContextId"]
        try:
            tid = self.call("Target.createTarget", {"url": "about:blank", "browserContextId": ctx_id},
                            timeout=60)["targetId"]
        except Exception:
            self._dispose(ctx_id)
            raise
        try:                                     # a failed attach must not leave the context open
            sid = self.call("Target.attachToTarget", {"targetId": tid, "flatten": True}, timeout=60)["sessionId"]
        except Exception:
            self._dispose(ctx_id)
            raise
        try:
            self.call("Page.enable", session=sid, timeout=60)
            self._metrics(sid, False, SHOT_H, 60)
            self._watch(sid, tid, url)
            self.call("Page.navigate", {"url": url}, session=sid, timeout=60)
            start = self._page_ms(sid, 10)
            self._run_for(sid, STRETCH_AT_MS - (start or 0.0), lim, wait)
            self._stretch(sid, False, lim)
            self._frames(sid, lim)
            self._run_for(sid, STRETCH_SETTLE_MS, lim, min(wait, 10))
            self._frames(sid, lim)
            self._run_to(sid, LATE_MS, lim, min(wait, LATE_WAIT))
            reads = [_snap(self, sid, 30)]               # the control at LATE_MS ...
            self._metrics(sid, False, SCROLL_VIEW_H, 60)
            for _ in range(SCROLL_STEPS):
                self._frames(sid, lim)
                self._run_for(sid, SCROLL_STEP_MS, lim, min(wait, SCROLL_STEP_WAIT))
                reads.append(_snap(self, sid, 30))       # ... and after each step: a rotator that shows the same item
                                                         # at two moments by chance changes at another
            now = self._page_ms(sid, 10)
            if isinstance(page_ms, (int, float)) and now is not None and now < page_ms:
                self._run_for(sid, page_ms - now, lim, min(wait, SCROLL_STEP_WAIT))
            self.check_refused()
            at = self._page_ms(sid, 10)
            out = _snap(self, sid, 30)
            reads.append(out)
            chg = [_self_change(x, y) for x, y in zip(reads, reads[1:])]
            err = next((c for c in chg if "error" in c), None)
            out.update(at_ms=None if at is None else round(at), wall_s=round(time.time() - t0, 2), fresh_context=True,
                       self_change=err or {"changed": any(c["changed"] for c in chg), "reads": len(reads),
                                           "links": sum(c["links"] for c in chg), "blocks": sum(c["blocks"] for c in chg)})
            return out
        finally:
            try:
                self.call("Target.closeTarget", {"targetId": tid}, timeout=10)
            except Exception:
                pass
            self._dispose(ctx_id)

    def _dispose(self, ctx_id):
        try:
            self.call("Target.disposeBrowserContext", {"browserContextId": ctx_id}, timeout=10)
        except Exception:
            pass

    def _scroll_listeners(self, sid, lim):
        """Scroll listeners on window and document (DOMDebugger.getEventListeners) -> {window, document}
        (None for a side that could not be read). Explains a scroll-only finding; never decides one."""
        out = {}
        for name in ("window", "document"):
            try:
                oid = (self.call("Runtime.evaluate", {"expression": name}, session=sid, timeout=lim(10))
                       .get("result") or {}).get("objectId")
                ls = self.call("DOMDebugger.getEventListeners", {"objectId": oid}, session=sid,
                               timeout=lim(10)).get("listeners") or []
                out[name] = sum(1 for x in ls if x.get("type") == "scroll")
            except Exception:
                out[name] = None
        return out

    def _scroll_read(self, sid, lim, wait):
        """After the late read: the window is set back to a visitor's screen
        (SHOT_W x SCROLL_VIEW_H; while it is as tall as the page nothing can scroll), the page is scrolled down to the
        bottom in SCROLL_STEPS steps (window.scrollTo: the browser fires its scroll events, as a visitor's scrolling
        does; no click, no key, no form), SCROLL_STEP_MS of page time after each step (paused while fetches are
        pending, at most SCROLL_STEP_WAIT real seconds), the bottom measured again at each step (a list that grows),
        and the page is read again (SNAP_JS). -> the scroll record (render.json desktop.scrolled)."""
        t0 = time.time()
        listeners = self._scroll_listeners(sid, lim)
        self._metrics(sid, False, SCROLL_VIEW_H, lim(60))
        steps, spent = [], True
        for i in range(1, SCROLL_STEPS + 1):
            y = self._eval(sid, "(() => { const de = document.documentElement; const max = Math.max(0, de.scrollHeight - "
                                "window.innerHeight); window.scrollTo(0, Math.round(max * %d / %d)); "
                                "return [Math.round(window.scrollY), de.scrollHeight]; })()" % (i, SCROLL_STEPS), lim(10))
            self._frames(sid, lim)           # the browser fires scroll events at a frame
            spent = self._run_for(sid, SCROLL_STEP_MS, lim, min(wait, SCROLL_STEP_WAIT)) and spent
            steps.append(y if isinstance(y, list) else None)
        at = self._page_ms(sid, lim(10))
        snap = _snap(self, sid, lim(30))
        return {"snap": snap, "listeners": listeners, "view": [SHOT_W, SCROLL_VIEW_H], "steps": steps,
                "scrolled": any(isinstance(s, list) and s and s[0] > 0 for s in steps),
                "at_ms": None if at is None else round(at), "budget_spent": bool(spent),
                "wall_s": round(time.time() - t0, 2)}

    def _stretch(self, sid, phone, lim):
        """Set the window as tall as the page (at least the screen, at most STRETCH_CAP px) -> the window facts."""
        hs = self._eval(sid, "JSON.stringify([document.documentElement ? document.documentElement.scrollHeight : 0, "
                             "document.body ? document.body.scrollHeight : 0])", lim(10))
        try:
            sh = max(int(x or 0) for x in json.loads(hs or "[0]"))
        except (TypeError, ValueError):
            sh = 0
        hh = int(min(max(sh, PHONE_H if phone else SHOT_H), STRETCH_CAP))
        self._metrics(sid, phone, hh, lim(60))
        return {"width": PHONE_W if phone else SHOT_W, "height": hh, "scroll_height": sh,
                "capped": sh > STRETCH_CAP, "cap": STRETCH_CAP}

    def close(self):
        try:
            self._close()
        finally:
            if self.guard:
                _tx.mark(self.guard.url)     # the files the page loaded: the next request waits a full turn from here

    def _close(self):
        # killed, not asked to close: a closing Chrome sends the writes it was holding for the guard (browser_guard.py)
        # its temp folder goes once it is gone: a killed Chrome leaves its profile there
        browser_guard.end_chrome(self.proc, tmp=self._tmp)
        for fd in (self._w, self._r):
            try:
                os.close(fd)
            except OSError:
                pass

# Read in the rendered page after the virtual-time budget. Phone extras: horizontal scrolling (the page
# really scrolls sideways: scrollX after scrollTo far right), the widest elements past the screen edge, the share of
# visible text characters under 12 px, and fixed or sticky elements covering 25% or more of the screen (with their
# words, so consent, age and login boxes can be told apart).
FACTS_JS = r"""(() => {
  const de = document.documentElement, out = {href: location.href, html: de ? de.outerHTML.slice(0, %d) : ''};
  out.win = {scroll_y: Math.round(window.scrollY), inner_height: window.innerHeight, scroll_height: de ? de.scrollHeight : 0};
  if (!%s || !document.body) return JSON.stringify(out);
  const vw = de.clientWidth, vh = window.innerHeight;
  const sel = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  out.viewport_width = vw; out.scroll_width = de.scrollWidth; out.inner_width = window.innerWidth;
  const sx = window.scrollX, sy = window.scrollY;
  window.scrollTo(100000, sy); out.scroll_x = Math.round(window.scrollX); window.scrollTo(sx, sy);
  const wide = []; let n = 0;
  for (const el of document.body.querySelectorAll('*')) {
    if (++n > 20000) break;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0 && r.right > vw + 1) wide.push([Math.round(r.right), sel(el)]);
  }
  wide.sort((a, b) => b[0] - a[0]); out.wide = wide.slice(0, 5).map(x => ({right: x[0], el: x[1]}));
  let tot = 0, small = 0;
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let t;
  while ((t = tw.nextNode())) {
    const txt = (t.nodeValue || '').trim(); const p = t.parentElement;
    if (!txt || !p || p.closest('script,style,noscript,template') || !p.getClientRects().length) continue;
    const cs = getComputedStyle(p); if (cs.visibility === 'hidden' || cs.opacity === '0') continue;
    tot += txt.length; if (parseFloat(cs.fontSize) < 12) small += txt.length;
  }
  out.text_chars = tot; out.small_chars = small;
  const ov = []; n = 0;
  for (const el of document.body.querySelectorAll('*')) {
    if (++n > 20000) break;
    const cs = getComputedStyle(el);
    if (cs.position !== 'fixed' && cs.position !== 'sticky') continue;
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
    const r = el.getBoundingClientRect();
    const w = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0)), h = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
    const cover = (w * h) / (vw * vh);
    if (cover >= 0.25) ov.push({el: sel(el), cover: Math.round(cover * 100) / 100,
      label: ((el.getAttribute('aria-label') || '') + ' ' + (el.innerText || '').replace(/\s+/g, ' ')).trim().slice(0, 120)});
    if (ov.length >= 5) break;
  }
  out.overlays = ov;
  return JSON.stringify(out);
})()"""


# One SNAPSHOT of the page's content, taken at the verdict read (5 s), the late read (15 s) and the scroll
# read, so the reads can be compared item by item (render.json desktop.snap, desktop.late.snap, desktop.scrolled).
#   blocks: [hash, shape, words] of each heading, paragraph and list item (h1-h6, p, li), at most SNAP_BLOCKS. hash = of
#           the text with spaces collapsed, in lower case; shape = the same with every digit run written as '#' (a clock
#           or a counter that ticks keeps its shape); words = words with at least two letters (a block of numbers has
#           none).
#   links:  the addresses of a[href] and area[href] (resolved, fragment dropped, http(s) only, each once), at most
#           SNAP_LINKS; render-check.py keeps the same-site ones.
#   Left out of both: overlays and widgets (an element, or one of its parents, that is a dialog, a <dialog>, aria-modal,
#   fixed on the screen and not a header or menu, or whose id or class names a cookie, consent, chat, pop-up, newsletter
#   or share box), and script, style, noscript and template contents. The text is read from the DOM (textContent), so
#   content hidden in tabs or accordions counts like any other.
#   samples: the first 80 characters of each block, keyed by hash (render-check.py keeps only those a later read adds).
#   pinned_blocks, pinned_links: the hashes and addresses of the kept blocks and links inside an element fixed or sticky
#           on the screen (headers and menus included): a bar that appears on scroll is not page content, so the scroll
#           comparison leaves them out.
SNAP_BLOCKS, SNAP_LINKS = 400, 500
SNAP_JS = r"""(() => {
  const WIDGET = /cookie|consent|gdpr|onetrust|cookiebot|cmplz|usercentrics|didomi|truste|chat|intercom|drift|tawk|crisp|zendesk|livechat|hubspot-messages|tidio|olark|freshchat|zsiq|popup|pop-up|modal|newsletter|toast|share-|sharethis|addthis|social-share/i;
  const memo = new Map();
  const over = el => {
    const seen = [];
    let r = false;
    for (let e = el; e && e.nodeType === 1 && e !== document.body && e !== document.documentElement; e = e.parentElement) {
      if (memo.has(e)) { r = memo.get(e); break; }
      seen.push(e);
      const role = (e.getAttribute('role') || '').toLowerCase(), tag = e.tagName;
      const idc = (e.id || '') + ' ' + (typeof e.className === 'string' ? e.className : (e.getAttribute('class') || ''));
      if (tag === 'DIALOG' || role === 'dialog' || role === 'alertdialog' || e.getAttribute('aria-modal') === 'true' ||
          WIDGET.test(idc)) { r = true; break; }
      if (getComputedStyle(e).position === 'fixed' && !(tag === 'HEADER' || tag === 'NAV' || role === 'banner' ||
          role === 'navigation' || e.querySelector('nav,[role=navigation]'))) { r = true; break; }
    }
    for (const e of seen) memo.set(e, r);
    return r;
  };
  const hash = s => { let h = 0x811c9dc5; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; } return ('0000000' + h.toString(16)).slice(-8); };
  const skip = el => el.closest('script,style,noscript,template');
  const pmemo = new Map();
  const pinned = el => {
    const seen = [];
    let r = false;
    for (let e = el; e && e.nodeType === 1 && e !== document.documentElement; e = e.parentElement) {
      if (pmemo.has(e)) { r = pmemo.get(e); break; }
      seen.push(e);
      const p = getComputedStyle(e).position;
      if (p === 'fixed' || p === 'sticky') { r = true; break; }
    }
    for (const e of seen) pmemo.set(e, r);
    return r;
  };
  const out = {href: location.href, t0: performance.timeOrigin, blocks: [], samples: {}, links: [], n_blocks: 0, n_links: 0,
               overlay_blocks: 0, overlay_links: 0, pinned_blocks: [], pinned_links: []};
  const bseen = new Set();
  for (const el of document.querySelectorAll('h1,h2,h3,h4,h5,h6,p,li')) {
    if (skip(el)) continue;
    const t = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (!t) continue;
    if (over(el)) { out.overlay_blocks++; continue; }
    const low = t.toLowerCase(), h = hash(low);
    if (bseen.has(h)) continue;
    bseen.add(h); out.n_blocks++;
    if (out.blocks.length < %d) {
      out.blocks.push([h, hash(low.replace(/\d+/g, '#')), (t.match(/[^\W\d_]{2,}/gu) || []).length]);
      if (pinned(el)) out.pinned_blocks.push(h);
      out.samples[h] = t.slice(0, 80);
    }
  }
  const lseen = new Set();
  for (const a of document.querySelectorAll('a[href],area[href]')) {
    const raw = (a.getAttribute('href') || '').trim();
    if (!raw || /^(mailto:|tel:|javascript:|#)/i.test(raw)) continue;
    let u;
    try { u = new URL(raw, document.baseURI); } catch (e) { continue; }
    if (u.protocol !== 'http:' && u.protocol !== 'https:') continue;
    u.hash = '';
    const s = u.href;
    if (lseen.has(s)) continue;
    if (over(a)) { out.overlay_links++; continue; }
    lseen.add(s); out.n_links++;
    if (out.links.length < %d) { out.links.push(s); if (pinned(a)) out.pinned_links.push(s); }
  }
  return JSON.stringify(out);
})()""" % (SNAP_BLOCKS, SNAP_LINKS)


def _snap(cdp, sid, timeout):
    """SNAP_JS in the open page -> dict, or {'error': ...} (never raises)."""
    try:
        r = cdp.call("Runtime.evaluate", {"expression": SNAP_JS, "returnByValue": True}, session=sid, timeout=timeout)
        if r.get("exceptionDetails"):
            raise RuntimeError(str((r["exceptionDetails"].get("exception") or {}).get("description")
                                   or r["exceptionDetails"].get("text"))[:160])
        return json.loads(((r.get("result") or {}).get("value")) or "{}")
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}


def _net_facts(events, sid):
    """File requests of one render from its Network events: the main document's status, every request that failed
    (an HTTP error, or a network error that is not a cancel or a client-side block) and every request that
    redirected (hops with statuses; a loop = net::ERR_TOO_MANY_REDIRECTS or an address passed twice)."""
    reqs, order = {}, []
    for e in events:
        if e.get("sessionId") != sid:
            continue
        m, p = e.get("method"), e.get("params") or {}
        rid = p.get("requestId")
        if m == "Network.requestWillBeSent" and rid:
            u = (p.get("request") or {}).get("url") or ""
            r = reqs.get(rid)
            if r is None:
                r = reqs[rid] = {"url": u, "type": p.get("type") or "", "hops": [], "status": None, "error": None}
                order.append(rid)
            elif p.get("redirectResponse"):
                r["hops"].append({"url": r["url"], "status": (p.get("redirectResponse") or {}).get("status")})
                r["url"] = u
        elif m == "Network.responseReceived" and rid in reqs:
            reqs[rid]["status"] = (p.get("response") or {}).get("status")
            reqs[rid]["type"] = reqs[rid]["type"] or p.get("type") or ""
        elif m == "Network.loadingFailed" and rid in reqs:
            reqs[rid]["error"] = p.get("errorText") or "failed"
            reqs[rid]["canceled"] = bool(p.get("canceled"))
            reqs[rid]["blocked"] = p.get("blockedReason") or ""
    doc = next((reqs[r] for r in order if reqs[r]["type"] == "Document"), None)
    failed, redirected, blocked, blocked_rows = [], [], 0, []
    for rid in order:
        r = reqs[rid]
        if r is doc or r["url"].startswith(("data:", "blob:")):
            continue
        row = {"url": r["url"][:300], "type": r["type"], "status": r["status"], "error": r["error"]}
        err = r["error"] or ""
        loop = "TOO_MANY_REDIRECTS" in err or len({h["url"] for h in r["hops"]} | {r["url"]}) < len(r["hops"]) + 1
        if r["hops"]:
            # the stored list stays cut at 10 hops; hops_n, first_hop and last_hop keep the true count
            # and both ends (Chrome, and Google's renderer, give up after 20 redirects, an iframe after 19)
            hop = lambda h: {"url": h["url"][:300], "status": h["status"]}
            redirected.append(dict(row, hops=[hop(h) for h in r["hops"][:10]], loop=loop, hops_n=len(r["hops"]),
                                   first_hop=hop(r["hops"][0]), last_hop=hop(r["hops"][-1])))
        if r.get("blocked") or "ERR_BLOCKED_BY" in err:
            blocked += 1                 # the browser refused it (the site's own CSP, mixed content, ORB): not a failure
            if len(blocked_rows) < 40:   # which file and why ('csp' = the page's security policy)
                blocked_rows.append(dict(row, reason=r.get("blocked") or err))
            continue
        hard = err and not r.get("canceled") and "ERR_ABORTED" not in err
        if (isinstance(r["status"], int) and r["status"] >= 400) or hard:
            failed.append(row)
    return {"doc_status": doc["status"] if doc else None, "doc_error": doc["error"] if doc else None,
            "doc_hops": len(doc["hops"]) if doc else 0,
            "requests": {"n": len(order), "blocked_n": blocked, "blocked": blocked_rows, "failed_n": len(failed),
                         "failed": failed[:40], "redirected_n": len(redirected), "redirected": redirected[:40]}}


_CSP_URL = re.compile(r"(?:Loading|Refused to load|Refused to connect to|Connecting to|Framing|Refused to frame) "
                      r"(?:the )?(?:([\w -]+?) )?'([^']+)'", re.I)
_CSP_DIRECTIVE = re.compile(r"directive:?\s+(['\"])(.+?)\1(?=[.\s]|$)", re.I)


def _policy_entry(entry):
    """One Log entry of source security or violation -> {kind, blocked, directive, report_only, text}.
    blocked = the refused address, 'inline' (an inline script, event handler or style) or 'eval'."""
    t = str(entry.get("text") or "")
    low = t.lower()
    d = _CSP_DIRECTIVE.search(t)
    out = {"source": entry.get("source"), "csp": "content security policy" in low,
           "report_only": "report-only" in low or "report only" in low,
           "directive": d.group(2)[:200] if d else None, "page": str(entry.get("url") or "")[:300], "text": t[:200]}
    if re.search(r"inline (script|event handler)|execute inline|inline execution", low):
        out.update(kind="handler" if "event handler" in low else "script", blocked="inline")
    elif "inline style" in low or "apply inline style" in low:
        out.update(kind="style", blocked="inline")
    elif "evaluat" in low and ("string as javascript" in low or "eval" in low):
        out.update(kind="eval", blocked="eval")
    else:
        m = _CSP_URL.search(t)
        out.update(kind=(m.group(1) or "file").strip().lower() if m else "other", blocked=m.group(2)[:300] if m else None)
    return out


def _console_facts(events, sid):
    """Uncaught exceptions and console errors of one render (Log entries from the network are left out: they repeat
    the failed requests). Log entries of source security or violation (what the page's own security
    policy refused) are not errors, as before, but are kept in policy (at most 20) and counted in policy_n."""
    exc, errs, samples, policy, policy_n = 0, 0, [], [], 0
    for e in events:
        if e.get("sessionId") != sid:
            continue
        m, p = e.get("method"), e.get("params") or {}
        msg = None
        ent = p.get("entry") or {}
        if m == "Log.entryAdded" and ent.get("source") in ("security", "violation"):
            policy_n += 1
            if len(policy) < 20:
                policy.append(_policy_entry(ent))
        if m == "Runtime.exceptionThrown":
            exc += 1
            d = p.get("exceptionDetails") or {}
            msg = "uncaught: " + str((d.get("exception") or {}).get("description") or d.get("text") or "")
        elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
            errs += 1
            a = (p.get("args") or [{}])[0]
            msg = "console.error: " + str(a.get("value") if a.get("value") is not None else a.get("description") or "")
        elif m == "Log.entryAdded" and (p.get("entry") or {}).get("level") == "error" \
                and (p.get("entry") or {}).get("source") not in ("network", "security", "violation"):
            # network: repeats a failed request; security / violation: the site's own policy refused a file (a CSP
            # block of an injected beacon), which the browser did on purpose (counted in requests.blocked_n)
            errs += 1
            msg = "log: " + str((p.get("entry") or {}).get("text") or "")
        if msg and len(samples) < 5:
            samples.append(msg.replace("\n", " ")[:200])
    return {"exceptions": exc, "errors": errs, "samples": samples, "policy_n": policy_n, "policy": policy}


def collect_facts(cdp, sid, phone, timeout=60, html_cap=HTML_CAP, net=True):
    """Never raises: a failed read leaves collect_error, and the screenshots go on.
    net=False: the DOM facts only (the phone's screen facts, read after the verdict read)."""
    try:
        r = cdp.call("Runtime.evaluate", {"expression": FACTS_JS % (html_cap, "true" if phone else "false"),
                                          "returnByValue": True}, session=sid, timeout=timeout)
        d = json.loads(((r.get("result") or {}).get("value")) or "{}")
        if not net:
            return d
        evs = list(cdp.events)
        return dict(d, **_net_facts(evs, sid), console=_console_facts(evs, sid))
    except Exception as e:
        return {"collect_error": f"{type(e).__name__}: {str(e)[:160]}"}


# What axe has no rule for, read in the phone render before axe runs. Landmarks shown on screen (a <header> or
# <footer> inside article/aside/main/nav/section is not a page landmark, as in HTML-AAM); a skip link = one of the first
# three links on the page is an in-page link (#id) whose target exists; :focus rules that set the outline to none or 0
# and give nothing else to see (box-shadow, border, background, colour, underline), not counting the
# :focus:not(:focus-visible) pattern, and :focus-visible rules that draw a focus style (cross-site stylesheets cannot be
# read: counted as unreadable); email and phone fields without the matching autocomplete token.
A11Y_JS = r"""(() => {
  const q = s => Array.from(document.querySelectorAll(s));
  const shown = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const sel = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  const inSect = el => !!(el.parentElement && el.parentElement.closest('article,aside,main,nav,section'));
  const lm = {main: 0, banner: 0, nav: 0, nav_unlabelled: 0, contentinfo: 0};
  for (const el of q('main,[role=main]')) if (shown(el)) lm.main++;
  for (const el of q('header,[role=banner]')) if (shown(el) && (el.getAttribute('role') === 'banner' ||
      (el.tagName === 'HEADER' && !el.getAttribute('role') && !inSect(el)))) lm.banner++;
  for (const el of q('footer,[role=contentinfo]')) if (shown(el) && (el.getAttribute('role') === 'contentinfo' ||
      (el.tagName === 'FOOTER' && !el.getAttribute('role') && !inSect(el)))) lm.contentinfo++;
  for (const el of q('nav,[role=navigation]')) if (shown(el)) {
    lm.nav++;
    if (!(el.getAttribute('aria-label') || '').trim() && !(el.getAttribute('aria-labelledby') || '').trim() &&
        !(el.getAttribute('title') || '').trim()) lm.nav_unlabelled++;
  }
  const first = q('a[href]').slice(0, 3);
  const target = h => { try { const id = decodeURIComponent(h.slice(1)); return !!id && !!(document.getElementById(id) ||
    document.getElementsByName(id)[0]); } catch (e) { return false; } };
  const sk = first.find(a => { const h = a.getAttribute('href') || ''; return h.length > 1 && h[0] === '#' && h[1] !== '!' && target(h); });
  const skip = {found: !!sk, href: sk ? sk.getAttribute('href').slice(0, 80) : null,
                first: first.map(a => (a.getAttribute('href') || '').slice(0, 80))};
  const fo = {sheets: 0, unreadable: 0, removed: 0, replaced: 0, sel: []};
  const walk = (rules, depth) => {
    for (const r of Array.from(rules || [])) {
      if (!(r instanceof CSSStyleRule)) { if (r.cssRules && depth < 6) walk(r.cssRules, depth + 1); continue; }
      const s = r.selectorText || '', st = r.style;
      if (!/:focus/.test(s)) continue;
      const off = st.outlineStyle === 'none' || /^0(px)?$/.test(st.outlineWidth || '') || /^(none|0(px)?)$/.test((st.outline || '').trim());
      const other = (st.boxShadow && st.boxShadow !== 'none') || st.borderColor || st.borderBottomColor || st.borderStyle ||
        st.backgroundColor || st.backgroundImage || (st.textDecorationLine && st.textDecorationLine !== 'none') || st.color;
      if (/:not\(\s*:focus-visible\s*\)/.test(s)) continue;
      if (/:focus-visible/.test(s)) { if ((!off && (st.outlineStyle || st.outlineWidth || st.outlineColor)) || other) fo.replaced++; }
      else if (/:focus(?![-\w])/.test(s) && off && !other) { fo.removed++; if (fo.sel.length < 5) fo.sel.push(s.slice(0, 120)); }
    }
  };
  for (const sh of Array.from(document.styleSheets)) {
    fo.sheets++;
    let rs = null;
    try { rs = sh.cssRules; } catch (e) { fo.unreadable++; continue; }
    walk(rs, 0);
  }
  const ac = {n: 0, missing: 0, sel: []};
  for (const el of q('input[type=email i],input[type=tel i]')) {
    if (!shown(el)) continue;
    ac.n++;
    const want = (el.getAttribute('type') || '').toLowerCase() === 'email' ? 'email' : 'tel';
    const toks = (el.getAttribute('autocomplete') || '').toLowerCase().split(/\s+/);
    if (!toks.some(t => t === want || t.startsWith(want + '-'))) { ac.missing++; if (ac.sel.length < 5) ac.sel.push(sel(el)); }
  }
  return JSON.stringify({landmarks: lm, skip: skip, focus: fo, autocomplete: ac});
})()"""

# axe-core run: its default rules, plus the off-by-default ones the accessibility rules read (target-size: WCAG 2.2 AA;
# identical-links-same-purpose: AAA; three experimental ones), frames not entered (frame-tested off), no HTML kept
# (noHtml); details only for violations (resultTypes), the rule ids of every other result.
AXE_RUN_JS = r"""(async () => {
  axe.configure({noHtml: true});
  const r = await axe.run(document, {iframes: false, resultTypes: ['violations'], elementRef: false, xpath: false,
    ancestry: false, performanceTimer: false, rules: {'target-size': {enabled: true},
    'identical-links-same-purpose': {enabled: true}, 'label-content-name-mismatch': {enabled: true},
    'table-fake-caption': {enabled: true}, 'td-has-header': {enabled: true}, 'frame-tested': {enabled: false}}});
  window.scrollTo(0, 0);
  const lv = t => t.filter(x => /^wcag\d*a{1,3}$/.test(x));
  const sel = n => (n.target || []).map(x => Array.isArray(x) ? x.join(' >>> ') : String(x)).join(' ').slice(0, 160);
  return JSON.stringify({engine: 'axe-core ' + axe.version,
    violations: r.violations.map(v => ({id: v.id, impact: v.impact || null, wcag: lv(v.tags),
      bp: v.tags.includes('best-practice'), exp: v.tags.includes('experimental'), n: v.nodes.length,
      sel: v.nodes.slice(0, 5).map(sel)})),
    incomplete: r.incomplete.map(v => ({id: v.id, impact: v.impact || null, sel: v.nodes.slice(0, 1).map(sel)})),
    passed: r.passes.map(v => v.id), inapplicable: r.inapplicable.map(v => v.id)});
})()"""

_AXE_SRC = {"src": None, "error": None}


def _axe_source():
    if _AXE_SRC["src"] is None and _AXE_SRC["error"] is None:
        try:
            with open(AXE_JS, encoding="utf-8") as f:
                _AXE_SRC["src"] = f.read()
        except Exception as e:
            _AXE_SRC["error"] = (f"axe-core not readable ({type(e).__name__}: {os.path.basename(AXE_JS)}): accessibility "
                                 f"not measured; run npm install in the kit's folder")
    return _AXE_SRC["src"]


def a11y_facts(cdp, sid, deadline):
    """axe-core and the accessibility facts of the page open in session sid. Never raises: every failure is
    stored (axe.error / a11y_error); the phone render's other facts are already read. Each step is capped by the time
    left (deadline = the phone renders' hard wall clock) and axe by AXE_MAX_S."""
    t0 = time.time()

    def left(cap):
        x = cap if deadline is None else min(cap, deadline - time.time())
        if x < 1:
            raise TimeoutError("the phone renders' time budget ran out")
        return x
    out = {}
    if deadline is not None and deadline - time.time() < AXE_MIN_LEFT:
        return {"axe": {"error": "not run: the phone renders' time budget was nearly used"}}
    try:                                  # axe waits on timers: virtual time was paused at the end of the render
        cdp.call("Emulation.setVirtualTimePolicy", {"policy": "advance"}, session=sid, timeout=left(10))
        r = cdp.call("Runtime.evaluate", {"expression": A11Y_JS, "returnByValue": True}, session=sid, timeout=left(10))
        if r.get("exceptionDetails"):
            raise RuntimeError(str((r["exceptionDetails"].get("exception") or {}).get("description")
                                   or r["exceptionDetails"].get("text"))[:160])
        out["a11y"] = json.loads(((r.get("result") or {}).get("value")) or "{}")
    except Exception as e:
        out["a11y_error"] = f"{type(e).__name__}: {str(e)[:160]}"
    try:
        src = _axe_source()
        if src is None:
            raise RuntimeError(_AXE_SRC["error"])
        r = cdp.call("Runtime.evaluate", {"expression": src + "\n;typeof window.axe", "returnByValue": True},
                     session=sid, timeout=left(15))
        if (r.get("result") or {}).get("value") != "object":
            raise RuntimeError("axe-core did not load in the page: " + str((r.get("exceptionDetails") or {}).get("text")
                                                                         or (r.get("result") or {}).get("value"))[:120])
        r = cdp.call("Runtime.evaluate", {"expression": AXE_RUN_JS, "awaitPromise": True, "returnByValue": True},
                     session=sid, timeout=left(AXE_MAX_S))
        if r.get("exceptionDetails"):
            raise RuntimeError(str((r["exceptionDetails"].get("exception") or {}).get("description")
                                   or r["exceptionDetails"].get("text"))[:160])
        out["axe"] = dict(json.loads(((r.get("result") or {}).get("value")) or "{}"), s=round(time.time() - t0, 1))
    except Exception as e:
        out["axe"] = {"error": f"{type(e).__name__}: {str(e)[:160]}", "s": round(time.time() - t0, 1)}
    return out


def _self_change(a, b):
    """What changed between two reads of the same never-scrolled page (SNAP_JS dicts):
    link addresses added or gone, and text blocks added or gone whose shape changed too (a clock or a counter that ticks
    keeps its shape). Fixed or sticky elements are left out. -> {changed, links, blocks} or {error} when a read failed."""
    if not isinstance(a, dict) or not isinstance(b, dict) or a.get("error") or b.get("error"):
        return {"error": "a control read failed"}
    def parts(d):
        pb, pl = set(d.get("pinned_blocks") or []), set(d.get("pinned_links") or [])
        return ({x[1] for x in d.get("blocks") or [] if x[0] not in pb},
                {u for u in d.get("links") or [] if u not in pl})
    (sa, la), (sb, lb) = parts(a), parts(b)
    nl, nb = len(la ^ lb), len(sa ^ sb)
    return {"changed": bool(nl or nb), "links": nl, "blocks": nb}


def _scroll_adds(got):
    """True when the scroll read (raw SNAP_JS dicts) holds a text block or a link that neither the
    5 s read nor the late read had (a new text with a new shape, or a new address), elements fixed or sticky on the
    screen left out. Decides whether the no-scroll control read is made."""
    def sn(d):
        return d if isinstance(d, dict) and not d.get("error") else {}
    a, l, sc = sn(got.get("snap")), sn((got.get("late") or {}).get("snap")), sn((got.get("scrolled") or {}).get("snap"))
    if not sc:
        return False
    hs = {b[0] for x in (a, l) for b in x.get("blocks") or []}
    shapes = {b[1] for x in (a, l) for b in x.get("blocks") or []}
    links = {u for x in (a, l) for u in x.get("links") or []}
    pb, pl = set(sc.get("pinned_blocks") or []), set(sc.get("pinned_links") or [])
    return (any(b[0] not in hs and b[1] not in shapes and b[0] not in pb for b in sc.get("blocks") or [])
            or any(u not in links and u not in pl for u in sc.get("links") or []))


def shoot_pair(url, raw_html, _tries=2, facts=None, phone_left=None):
    """No-JS vs JS screenshots as PNG bytes (in memory). No-JS = scripts stripped + <base href>
    injected, loaded from memory. Retry once on a hang: a single transient Chrome hang used to abort
    the ENTIRE render stage (a chiropractic site, 2026-07-31). Never let one hang cascade.
    Every load of the page waits its turn (before_request). RobotsDisallowed goes to the caller: not retried."""
    stripped = re.sub(r"<script[\s\S]*?</script>", "", raw_html, flags=re.I)
    stripped = re.sub(r"(<head[^>]*>)", rf'\1<base href="{url}">', stripped, count=1, flags=re.I)
    if "<base href" not in stripped:
        stripped = f'<base href="{url}">' + stripped
    for _a in range(_tries):
        c = None
        try:
            c = CDP()
            nojs = c.shot(html=stripped, base=url)
            _tx.before_request(url)
            got = {}                             # always read; main() takes the content verdict from it
            js = c.shot(url=url, collect=got)
            if isinstance(got.get("scrolled"), dict) and got.get("doc_status") == 200 and _scroll_adds(got):
                # the scroll read added something; a second load of the page, never scrolled,
                # read at the same page time tells scrolling from timers (only then: it costs one more load)
                try:
                    got["scrolled"]["control"] = c.control_read(url, got["scrolled"].get("at_ms"))
                except Exception as _ce:
                    got["scrolled"]["control"] = {"error": f"{type(_ce).__name__}: {str(_ce)[:160]}"}
            if len(nojs) > 1000 and len(js) > 1000:
                if facts is not None:            # the JS screenshot's render, and one phone render
                    facts["desktop"] = got
                    if got.get("doc_status") in (429, 503):
                        facts["stop"] = f"the page answered {got['doc_status']} to the browser"
                    elif phone_left:
                        _tx.before_request(url)          # before the clock starts: the budget is for rendering
                        t0 = time.time()
                        try:
                            ph = {}
                            try:
                                c.shot(url=url, collect=ph, phone=True, shoot=False, wait=min(60.0, phone_left),
                                       deadline=t0 + phone_left, a11y=True)
                            except ConnectionError:      # Chrome died (a very tall page on a busy machine): once more
                                c.close()                # in a fresh Chrome, inside the same time budget
                                c = CDP()
                                _tx.before_request(url)
                                ph = {}
                                c.shot(url=url, collect=ph, phone=True, shoot=False, wait=min(60.0, phone_left),
                                       deadline=t0 + phone_left, a11y=True)
                            facts["phone"] = ph
                            if ph.get("doc_status") in (429, 503):
                                facts["stop"] = f"the page answered {ph['doc_status']} to the phone render"
                        except Exception as _pe:
                            facts["phone_error"] = f"{type(_pe).__name__}: {str(_pe)[:120]}"
                        facts["phone_s"] = round(time.time() - t0, 1)
                return nojs, js
        except _tx.RobotsDisallowed:
            raise
        except Exception as _e:
            print(f"    (screenshot error: {str(_e)[:70]}{' — retrying' if _a + 1 < _tries else '; giving up on this pair'})")
        finally:
            if c:
                c.close()
    return None, None

def keep_evidence(png, path, max_bytes=60_000):
    """Downscaled JPEG (<= max_bytes) of a PNG held in memory; one write."""
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    im.thumbnail((433, 1000))
    for q in (60, 45, 30, 20):
        b = io.BytesIO(); im.save(b, "JPEG", quality=q, optimize=True, progressive=True)
        if b.tell() <= max_bytes:
            break
    else:
        im.thumbnail((260, 600)); b = io.BytesIO(); im.save(b, "JPEG", quality=30, optimize=True)
    with open(path, "wb") as f:
        f.write(b.getvalue())
    return path

def paint_coverage(nojs_png, js_png):
    """Fraction of the JS render's painted rows that also paint without JS (PNG bytes in memory).
    Direct measurement — framework-agnostic; a row 'paints' if it has pixel variation."""
    try:
        from PIL import Image
    except ImportError:
        return None
    def content_rows(png):
        im = Image.open(io.BytesIO(png)).convert("L").resize((160, 600))
        px = im.load()
        return {y for y in range(600)
                if max(px[x, y] for x in range(160)) - min(px[x, y] for x in range(160)) > 16}
    try:
        a, b = content_rows(nojs_png), content_rows(js_png)
    except Exception:
        return None
    return (len(a & b) / len(b)) if b else 1.0

def _refuse_dir(path, what):
    """Every file this script writes goes to the case folder: never the kit's root folder or the current directory."""
    d = os.path.realpath(path if what == "--evidence-dir" else (os.path.dirname(os.path.abspath(path)) or "."))
    if d in (os.path.realpath(REPO), os.path.realpath(os.getcwd())):
        print(f"REFUSED: {what} {path} is the kit's root folder or the current directory; give the case folder")
        sys.exit(1)


def _facts_record(url, seed, raw_html, facts):
    """One page's facts (DOMs reduced by dom_facts, never stored whole) -> (record, the page texts it came
    from). keep() masks the record with those texts at the point of storing."""
    texts = [raw_html or ""]
    rec = {"raw": dom_facts(raw_html, url, seed)}
    for side in ("desktop", "phone"):
        f = facts.get(side)
        if not isinstance(f, dict):
            continue
        html = f.pop("html", "") or ""
        texts.append(html)
        base = f.get("href") or url
        late = f.pop("late", None)
        snap5, scr = f.pop("snap", None), f.pop("scrolled", None)
        rec[side] = dict(dom_facts(html, base, seed), final_url=base, **{k: v for k, v in f.items() if k != "href"})
        if snap5 is not None:
            # the 5 s read item by item (blocks and same-site link addresses; no text kept of it)
            rec[side]["snap"] = _snap_record(snap5, seed)
        have = {b[0] for b in (rec[side].get("snap") or {}).get("blocks") or []}
        if isinstance(late, dict):
            # the late read (LATE_MS) reduced to counts, and what it adds to the verdict read (5 s); the
            # check that reports content appearing after 5 s is rules/render.py js-content-after-5s
            lh = late.pop("html", "") or ""
            texts.append(lh)
            v, lf = rec[side], dom_facts(lh, base, seed)
            ls = late.pop("snap", None)
            rec[side]["late"] = {
                "at_ms": late.get("at_ms"), "budget_spent": late.get("budget_spent"),
                **{k: lf[k] for k in ("words", "text_len", "links", "links_internal", "jsonld_blocks", "jsonld_types")},
                # the head tags of the late read, and its items (with the text of the blocks it adds)
                **{k: lf[k] for k in ("title", "canonical", "has_canonical", "robots")},
                **({"snap": _snap_record(ls, seed, lambda h: h not in have)} if ls is not None else {}),
                "added": {"words": lf["words"] - (v.get("words") or 0),
                          "text_len": lf["text_len"] - (v.get("text_len") or 0),
                          "links": lf["links"] - (v.get("links") or 0),
                          "links_internal": lf["links_internal"] - (v.get("links_internal") or 0),
                          "jsonld_blocks": lf["jsonld_blocks"] - (v.get("jsonld_blocks") or 0),
                          "jsonld_types": [t for t in lf["jsonld_types"] if t not in (v.get("jsonld_types") or [])]}}
        if isinstance(scr, dict):
            # the scroll read; the samples kept are of the blocks neither the 5 s nor the late read had
            seen = have | {b[0] for b in ((rec[side].get("late") or {}).get("snap") or {}).get("blocks") or []}
            ss = scr.get("snap")
            ctl = scr.get("control")
            if isinstance(ctl, dict):
                scr["control"] = dict(_snap_record(ctl, seed), at_ms=ctl.get("at_ms"), wall_s=ctl.get("wall_s"),
                                      self_change=ctl.get("self_change"), fresh_context=ctl.get("fresh_context"))
            rec[side]["scrolled"] = dict({k: v for k, v in scr.items() if k != "snap"},
                                         snap=_snap_record(ss, seed, lambda h: h not in seen),
                                         same_document=(isinstance(ss, dict) and isinstance(snap5, dict)
                                                        and ss.get("t0") is not None and ss.get("t0") == snap5.get("t0")))
        if side == "phone":                  # its requests and console belong to the desktop rules; keep counts only
            rec[side]["requests"] = {k: v for k, v in (f.get("requests") or {}).items() if k.endswith("_n") or k == "n"}
    d = rec.get("desktop") or {}
    title = d.get("title") or ""
    rec["challenge"] = bool(CHALLENGE_RE.search(title)) or (
        (d.get("words") or 0) < 300 and bool(CHALLENGE_RE.search(re.sub(r"<[^>]+>", " ", texts[-1][:20000]))))
    for k in ("phone_error", "phone_s", "stop"):
        if k in facts:
            rec[k] = facts[k]
    return rec, texts


_MASK = {"fn": None, "error": None}


def _scrub(obj, *texts):
    """full-extract.py's _b4_scrub (b4_scrub.py): every credential found in obj or the texts is masked everywhere.
    -> None when the mask cannot be loaded or fails (any error): the caller then stores nothing of the page; this
    script never crashes over it and never writes unmasked text."""
    if _MASK["error"] is None and _MASK["fn"] is None:
        try:
            from b4_scrub import scrub
            _MASK["fn"] = scrub
        except Exception as e:
            _MASK["error"] = f"{type(e).__name__}: {str(e)[:160]}"
    if _MASK["error"] is not None:
        return None
    try:
        return _MASK["fn"](obj, *texts)
    except Exception as e:
        _MASK["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        return None


def _write_json(path, doc):
    out = _scrub(doc)
    if out is None:                          # nothing unmasked is written: the record says why it holds no page
        out = {"schema": doc.get("schema"), "tool": doc.get("tool"), "generated": doc.get("generated"),
               "complete": doc.get("complete"), "masking_error": _MASK["error"], "pages": []}
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def main(urls, evidence_dir=None, json_path=None):
    urls = [u for u in urls if not u.startswith("--")]
    worst = 0
    measured = 0
    if evidence_dir:
        _refuse_dir(evidence_dir, "--evidence-dir")
    else:
        evidence_dir = str(kit_env.KIT_WORK / "render")
    seed = urls[0] if urls else ""
    doc, ph = None, {"max": PHONE_MAX, "budget_s": PHONE_BUDGET, "used_s": 0.0, "done": 0, "stopped": None}
    if json_path:
        _refuse_dir(json_path, "--json")
        os.makedirs(os.path.dirname(os.path.abspath(json_path)), exist_ok=True)
        doc = {"schema": "render.v1", "tool": "render-check.py", "seed": seed,
               "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "complete": False,
               "transport": {"crawl_proxy": bool(_PROXY), "chrome_direct": CHROME_PROXY_UNAVAILABLE},
               # how the judged render is read (per page: desktop/phone clock and window)
               "verdict": {"page_time_ms": VERDICT_MS, "late_page_time_ms": LATE_MS,
                           "window": f"stretched to the page height (at most {STRETCH_CAP} px), never scrolled",
                           "screenshot": f"at {STRETCH_AT_MS} ms of page time in the {SHOT_W}x{SHOT_H} window, before the stretch",
                           "phone_screen_facts_ms": PHONE_LAYOUT_MS},
               "phone": ph, "pages": []}
        _write_json(json_path, doc)

    def keep(got, **extra):
        """Store one page: the record and its extra keys, masked at the point of storing."""
        if doc is not None:
            rec, texts = got
            rec.update(extra)
            m = _scrub(rec, *texts)
            if m is not None:
                doc["pages"].append(m)
            _write_json(json_path, doc)
    print("=== render check — layer 1: content in raw HTML · layer 2: visible without JS ===")
    if CHROME_PROXY_UNAVAILABLE:
        print("  ⚠️ RENDER TRANSPORT MISMATCH — CRAWL_PROXY is set WITH credentials, but Chrome "
              "cannot authenticate to a proxy headlessly. The RAW side used the proxy; the RENDERED "
              "side came from this host's own IP. On a host that blocks/throttles this IP the "
              "rendered capture is a WAF page, so treat the CONTENT/VISUAL verdicts below as "
              "UNTRUSTWORTHY.")

    def _skip(url, e):
        """robots.txt forbids the page, or an address the page leads to: nothing is judged."""
        why = str(getattr(e, "reason", None) or e)
        print(f"\n{url}\n  SKIPPED — {why}; not loaded (not measured)")
        keep(_facts_record(url, seed, "", {}), url=url, status="not_measured", why=why)
    for url in urls:
        try:
            if not _tx.allowed(url):
                raise _tx.RobotsDisallowed(browser_guard.robots_why(url))
            raw_html = fetch_raw(url)
            raw, dom = visible_stats(raw_html), visible_stats(fetch_rendered(url))
        except _tx.RobotsDisallowed as e:
            _skip(url, e); continue
        except Exception as e:
            # per-PAGE failure must never abort the remaining pages or the stage
            print(f"\n{url}\n  ERROR (this page only, continuing): {str(e)[:120]}")
            keep(_facts_record(url, seed, "", {}), url=url, status="error", why=str(e)[:200]); continue
        # RENDER-BLOCKED GUARD (2026-07-31): if the RENDERED side came back near-empty while raw has
        # real content, headless Chrome was BLOCKED (WAF/rate-limit), not "server-rendered". Live
        # failure on a client site: printed "SSR ... clean" on a blank `local_rate_limited` page with
        # raw = 225500% of rendered and 0% vocabulary overlap. Impossible ratios = blocked, not clean.
        def _blocked(words):
            print(f"\n{url}")
            print(f"  ⚠️ RENDER BLOCKED — headless Chrome returned {words} words vs {raw['words']}")
            print(f"     in raw HTML (likely a WAF/rate-limit interstitial, not the real page).")
            print(f"     CANNOT judge rendering for this URL. Re-run from a Chrome on a residential connection, or treat")
            print(f"     as UNKNOWN — do NOT report it as clean/SSR.")
            keep(_facts_record(url, seed, raw_html, {}), url=url, status="blocked",
                 why=f"the browser got {words} words, the raw HTML {raw['words']}")
            if ph["stopped"] is None:        # a near-empty page for the browser = a refusal or rate limit (429/503)
                ph["stopped"] = (f"the browser got a near-empty page on {url} (a refusal or rate limit, such as "
                                 f"429 or 503); no further phone renders")
                if doc is not None:
                    _write_json(json_path, doc)
        if dom["words"] < 25 and raw["words"] > 100:
            _blocked(dom["words"])
            worst = max(worst, 2)
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", url.split("://",1)[-1].lower()).strip("-")[:60]
        facts, pw = {}, None                 # always filled (the content verdict is read from it)
        if doc is not None and ph["stopped"] is None:
            left = PHONE_BUDGET - ph["used_s"]
            if ph["done"] >= PHONE_MAX:
                ph["stopped"] = f"the first {PHONE_MAX} pages were rendered at phone width"
            elif left < 10:
                ph["stopped"] = f"the phone renders used their {PHONE_BUDGET:.0f} s budget"
            else:
                pw = left                    # a hard wall clock: every step of the phone render is capped by it
        try:
            nojs, js = shoot_pair(url, raw_html, facts=facts, phone_left=pw)
        except _tx.RobotsDisallowed as e:
            _skip(url, e); continue
        # the content verdict is read from the browser render at 5 s of page time in the stretched
        # window (desktop html), not from the guard's read (10 s). Only when that render failed does that read stand
        # in, and the record says so (content_read).
        d5 = facts.get("desktop") or {}
        if d5.get("html"):
            dom = visible_stats(d5["html"])
            ck = d5.get("clock") or {}
            if not ck:
                content_read = "the browser render, read untimed (its timing failed: " + str(d5.get("timed_error"))[:80] + ")"
            elif ck.get("late_read"):
                content_read = (f"page time {ck.get('read_ms')} ms (LATE: past {VERDICT_MS + VERDICT_SLACK_MS} ms; the "
                                f"rules leave this page out), window stretched to the page height")
            else:
                content_read = f"page time {ck.get('read_ms')} ms, window stretched to the page height"
            if dom["words"] < 25 and raw["words"] > 100:
                late_html = (d5.get("late") or {}).get("html") or ""
                late_words = visible_stats(late_html)["words"] if late_html else 0
                if late_words < 25:          # near-empty at 5 s and still late: a refusal, as the guard above
                    _blocked(dom["words"])
                    worst = max(worst, 2)
                    continue
        else:
            content_read = "the DOM dump at 10,000 ms of virtual time (the browser render failed; not the 5 s read)"
        wr = raw["words"] / dom["words"] if dom["words"] else 1.0
        lr = raw["links"] / dom["links"] if dom["links"] else 1.0
        vc = (len(raw["vocab"] & dom["vocab"]) / len(dom["vocab"])) if dom["vocab"] else 1.0
        # CSR NEEDS EVIDENCE THAT JAVASCRIPT ADDS CONTENT (2026-10-14: a static one-page site with ~30 words and no
        # JavaScript shipped "empty shell until JavaScript runs"). A page with no <script> cannot be client-rendered;
        # if its two fetches still differ, the SERVER sent the browser a different body: that is UNKNOWN, not CSR. With
        # scripts, CSR also needs the rendered page to add >= 50 words, or a script-built root
        # (id=root/app/__next/__nuxt) with an almost empty raw body.
        n_scripts = len(re.findall(r"<script\b", raw_html, re.I))
        script_root = bool(re.search(r"""<div[^>]+id=["'](root|app|__next|__nuxt)["'][^>]*>\s*</div>""", raw_html, re.I))
        added = dom["words"] - raw["words"]
        dup = ""
        if n_scripts == 0:
            content = "SSR" if wr >= .85 else "FETCH DIFFERS"
            if content != "SSR":
                dup = " (no scripts on the page: the browser was sent a different body; UNKNOWN, not CSR)"
        elif wr < .85 and vc >= .97:
            content = "SSR"; dup = " (rendered surplus = carousel/slider CLONES, not new text)"
        else:
            js_adds = added >= 50 or (script_root and raw["words"] < 50)
            content = "SSR" if (wr >= .85 and lr >= .80) else ("CSR" if (wr < .40 and js_adds) else "PARTIAL")
        cov = paint_coverage(nojs, js) if (nojs and js) else None
        visual = "?" if cov is None else ("OK" if cov >= .70 else "GATED")
        if n_scripts == 0 and visual == "GATED":
            visual = "OK"          # nothing to run: a paint difference is a fetch difference, not gating
        measured += 1
        print(f"\n{url}")
        print(f"  CONTENT: {content}   (raw = {wr:.0%} of rendered words, {lr:.0%} links, {vc:.0%} vocabulary){dup}")
        print(f"  rendered side read at: {content_read}")
        print(f"  VISUAL:  {visual}" + (f"    (no-JS paint covers {cov:.0%} of the JS paint)" if cov is not None
              else "    (Pillow missing — could not measure; LOOK at the screenshots)"))
        print(f"  words raw/rendered {raw['words']}/{dom['words']} · links {raw['links']}/{dom['links']}"
              f" · headings {raw['headings']}/{dom['headings']} · jsonld {raw['jsonld']}/{dom['jsonld']}"
              f" · scripts {n_scripts}" + (" · script root" if script_root else ""))
        if raw["title"] != dom["title"]:
            print(f"  TITLE DIFFERS  raw {raw['title'][:60]!r}  rendered {dom['title'][:60]!r}")
        hits = [(m, l, raw_html.count(m)) for m, l in GATES if raw_html.count(m)]
        lazy = len(re.findall(r"<img[^>]+data-src", raw_html))
        if hits or lazy:
            print("  cause of gating (explanatory only — detection is the pixel measurement above):")
            for m, l, n in hits: print(f"    {n:>3} × {l}  [{m}]")
            if lazy: print(f"    {lazy:>3} × lazy image (data-src — never swaps in without JS)")
        if content == "CSR" or visual in ("GATED", "?"):
            if not (nojs and js):
                print("  screenshots: none (Chrome did not produce them) — re-run this page")
            else:
                os.makedirs(evidence_dir, exist_ok=True)
                try:
                    pair = [keep_evidence(b, os.path.join(evidence_dir, f"render-{slug}-{k}.jpg"))
                            for k, b in (("nojs", nojs), ("js", js))]
                except ImportError:   # no Pillow: keep the PNGs as they are
                    pair = []
                    for k, b in (("nojs", nojs), ("js", js)):
                        p = os.path.join(evidence_dir, f"render-{slug}-{k}.png")
                        with open(p, "wb") as fh:
                            fh.write(b)
                        pair.append(p)
                print(f"  screenshots: {pair[0]} · {pair[1]}  <- LOOK at these")
        else:
            print("  screenshots: not kept (clean verdict; measured in memory)")
        if content == "CSR": worst = max(worst, 2)
        elif visual == "GATED": worst = max(worst, 3)
        if doc is not None:
            if "phone_s" in facts:
                ph["used_s"] = round(ph["used_s"] + facts["phone_s"], 1)
                ph["done"] += 1
            if facts.get("stop") and ph["stopped"] is None:
                ph["stopped"] = facts["stop"] + f" ({url}); no further phone renders"
            got = _facts_record(url, seed, raw_html, facts)
            rec = got[0]
            rec.update(url=url, status="ok" if "desktop" in rec else "error",
                       why=None if "desktop" in rec else "the browser produced no render (screenshot pair failed)",
                       content=content, words_ratio=round(wr, 3), links_ratio=round(lr, 3), vocab=round(vc, 3),
                       visual=visual, paint_coverage=None if cov is None else round(cov, 3),
                       words_raw=raw["words"], words_rendered=dom["words"],
                       content_read=content_read,
                       phone_status=("rendered" if "phone" in rec else rec.get("phone_error") and "error: " + rec["phone_error"]
                                     or (ph["stopped"] or "not rendered")))
            keep(got)
    if doc is not None:
        doc["complete"] = True
        _write_json(json_path, doc)
        print(f"\nrender record: {json_path} ({len(doc['pages'])} page(s), {ph['done']} phone render(s)"
              + (f"; {ph['stopped']}" if ph["stopped"] else "") + ")")
    if not measured and worst == 0:
        print("\nnot measured — no page could be rendered; this is not a clean result")
        sys.exit(0)
    print("\n" + {0: "clean — content server-rendered AND visible without JS",
                  2: "CSR page(s) — the raw-HTML crawl UNDER-REPORTS this site; audit the rendered DOM",
                  3: "VISUALLY GATED page(s) — content requires rendering to be visually present; "
                     "report it as a finding (Google's render pass is not guaranteed)"}[worst])
    sys.exit(worst)

if __name__ == "__main__":
    if len(sys.argv) < 2: print(__doc__); sys.exit(1)
    # strip #fragments: an anchor URL makes headless Chrome SCROLL to the anchor, so the JS
    # screenshot's top is blank and the visual diff measures SCROLL OFFSET as "hidden content"
    # (a client site 2026-08-02: 58% "gated" on a fully-SSR one-pager given #shop/#visit URLs)
    _args, _ev, _js = sys.argv[1:], None, None
    if "--evidence-dir" in _args:
        _i = _args.index("--evidence-dir"); _ev = _args[_i + 1]; del _args[_i:_i + 2]
    if "--json" in _args:                     # the render record (<case>/render.json)
        _i = _args.index("--json"); _js = _args[_i + 1]; del _args[_i:_i + 2]
    main([u.split('#')[0] for u in _args], evidence_dir=_ev, json_path=_js)
