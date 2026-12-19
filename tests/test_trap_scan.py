#!/usr/bin/env python3
"""trap-scan.py checks C1-C7, offline, and its read-only and robots.txt behaviour on a local server.

Two fake sites served from a manifest (TRAPSCAN_FIXTURES), no network:
  trap   blank search lists every post with an
         offset pager (/search/P10), no noindex, self-canonical; junk segments answer 200; the
         label value is printed into the title; extra parameters are copied into pager links;
         filtered lists canonical to the bare listing, which shows other posts.
  clean  the same shapes done right: search results noindex and 404 on junk, filters self-canonical,
         junk and out-of-range answer 404, nothing echoed. Every trap verdict must stay silent.
Run: python3 -I tests/test_trap_scan.py   (output: tests/_out/trapscan/, overwritten)
"""
import http.server, importlib.util, json, os, re, subprocess, sys, threading, unittest, urllib.parse as up

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
OUT = os.path.join(HERE, "_out", "trapscan")
VPY = os.path.join(ROOT, ".venv", "bin", "python")
PY = VPY if os.path.exists(VPY) else sys.executable


def load_tool():
    """trap-scan.py as a module (it reads its arguments when run, not when loaded)."""
    spec = importlib.util.spec_from_file_location("trap_scan_t", os.path.join(ROOT, "trap-scan.py"))
    m = importlib.util.module_from_spec(spec)
    argv, sys.argv = sys.argv, ["trap-scan.py"]
    try:
        spec.loader.exec_module(m)
    finally:
        sys.argv = argv
    return m


def put_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def get_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def folder(name):
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    return d


POSTS = [f"/blog/post/post-{i}" for i in range(1, 58)]          # 57 posts, 10 a page -> 6 pages
MENU = ["/", "/blog", "/about", "/contact"]


def page(title, links, canonical, noindex=False, extra="", search_form=False):
    a = "".join(f'<a href="{h}">x</a>' for h in MENU) + "".join(f'<a href="{h}">p</a>' for h in links)
    form = ('<form method="get" action="/search" class="search"><input type="search" name="q" value=""></form>'
            if search_form else "")
    return (f"<html><head><title>{title}</title><link rel=\"canonical\" href=\"{canonical}\">"
            + ('<meta name="robots" content="noindex,follow">' if noindex else "")
            + f"</head><body>{form}{a}{extra}</body></html>")


def build(kind, d, crawl_lists=True):
    H = "https://site.example"
    M = {}

    def put(url, html, status=200):
        fn = f"p{len(M)}.html"
        put_text(os.path.join(d, fn), html)
        M[url] = {"status": status, "file": fn}

    trap = kind == "trap"
    put(H + "/", page("Home", [], H + "/", search_form=True))
    # SEARCH. trap: blank lists every post, 10 a page, offset pager /search/P10, self-canonical, no
    # noindex. clean: blank asks for a word (no posts), noindex.
    for off in range(0, 60, 10):
        u = H + "/search" + (f"/P{off}" if off else "")
        chunk = POSTS[off:off + 10]
        pager = [f"/search/P{o}" for o in (off + 10, off + 20) if o < 57]
        if trap:
            put(u, page("Search", chunk + pager, u))
        elif not off:
            put(u, page("Search", [], H + "/search", noindex=True, extra="Please enter a search word"))
    put(H + "/search?q=", get_text(os.path.join(d, M[H + "/search"]["file"])))
    # FILTER LISTS /library/browse?cat=N&label=Name, pager P8 and P16 (3 pages each)
    lists = {}
    for c in range(1, 26):
        name = f"Topic {c} Books"
        q = up.urlencode([("cat", str(c)), ("label", name)])
        lists[c] = q
        own = POSTS[(c % 7) * 8:(c % 7) * 8 + 8]
        for off in (0, 8, 16):
            u = H + "/library/browse" + (f"/P{off}" if off else "") + "?" + q
            pg = [f"/library/browse/P{o}?{q}" for o in (8, 16) if o > off]
            canon = (H + "/library/browse" + (f"/P{off}" if off else "")) if trap else u
            put(u, page(f"{name} blog", own + pg, canon))
    put(H + "/library/browse", page("Blog", POSTS[50:57], H + "/library/browse"))
    put(H + "/blog", page("Blog", POSTS[:10] + [f"/library/browse?{lists[c]}" for c in lists], H + "/blog"))
    for p in POSTS:
        put(H + p, page(p, [f"/library/browse?{lists[c]}" for c in list(lists)[:5]], H + p))
    E = re.escape(H)
    nf = "<html><head><title>Not found</title></head><body>Page not found</body></html>"
    empty = page("Blog", [], H + "/library/browse", extra="There are no results for the filters you chose")
    if trap:
        rules = [
            {"match": E + r"/search\?q=(\w+)$", "status": 200, "html": page("Search results for {w}", POSTS[:3], H + "/search", extra='<input name="q" value="{w}">')},
            {"match": E + r"/search/zzseg\w+$", "status": 200, "html": page("Search", POSTS[:10], H + "/search")},
            {"match": E + r"/library/browse/zzseg\w+\?", "status": 200, "html": page("Blog", POSTS[50:57], H + "/library/browse")},
            {"match": r"cat=zzq999", "status": 200, "html": empty},
            {"match": r"label=(zzq\w+)", "status": 200, "html": page("{w} blog", POSTS[:8], H + "/library/browse")},
            {"match": r"(cat=\d+&label=[^&]+)&zzparam=1", "status": 200,
             "html": page("Blog", POSTS[:8] + ["/library/browse/P8?{w}&zzparam=1"], H + "/library/browse")},
            {"match": E + r"/library/browse/P\d+\?", "status": 200, "html": empty},
        ]
    else:
        rules = [
            {"match": E + r"/search\?q=(\w+)$", "status": 200, "html": page("Search", [], H + "/search", noindex=True, extra='<input name="q" value="{w}">')},
            {"match": E + r"/search/zzseg\w+$", "status": 404, "html": nf},
            {"match": E + r"/library/browse/zzseg\w+\?", "status": 404, "html": nf},
            {"match": r"cat=zzq999", "status": 404, "html": nf},
            {"match": r"cat=(\d+)&label=zzq\w+", "status": 200, "html": page("Topic {w} Books", POSTS[:8], H + "/library/browse")},
            {"match": r"(cat=\d+&label=[^&]+)&zzparam=1", "status": 200,
             "html": page("Blog", POSTS[:8] + ["/library/browse/P8?{w}"], H + "/library/browse")},
            {"match": E + r"/library/browse/P\d+\?", "status": 404, "html": nf},
        ]
    M["__rules__"] = rules
    put_text(os.path.join(d, "manifest.json"), json.dumps(M))
    # the crawl: home, blog, every post, page 1 of every list (no pager pages, no search: like a real crawl)
    pages = []
    for u, m in M.items():
        if u == "__rules__" or re.search(r"/P\d+", u) or "/search" in u:
            continue
        if not crawl_lists and "/library/browse?" in u:      # a small crawl that read no list page
            continue
        html = get_text(os.path.join(d, m["file"]))
        hrefs = re.findall(r'href="([^"]+)"', html)
        can = re.search(r'rel="canonical" href="([^"]+)"', html).group(1)
        pages.append({"url": u, "status": m["status"], "canonical": can,
                      "internal_links": [{"href": up.urljoin(u, h), "pos": "body"} for h in hrefs]})
    put_text(os.path.join(d, "crawl.json"), json.dumps({"site": H, "pages": pages}))
    return H


def run(kind, crawl_lists=True):
    d = folder(f"{kind}-{'full' if crawl_lists else 'small'}")
    H = build(kind, d, crawl_lists)
    env = dict(os.environ, TRAPSCAN_FIXTURES=d)
    out = os.path.join(d, "out.json")
    put_text(out, "")
    r = subprocess.run([PY, os.path.join(ROOT, "trap-scan.py"), os.path.join(d, "crawl.json"), H, out, "--no-index"],
                       capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0 and os.path.getsize(out), r.stdout + r.stderr
    with open(out) as f:
        return json.load(f), r.stdout


class TestTemplate(unittest.TestCase):
    def test_pager_segments_group(self):
        t = load_tool().template
        self.assertEqual(t("https://a/search/P470"), t("https://a/search/P10"))
        self.assertEqual(t("https://a/search/P470"), "/search/{PAGE}")
        self.assertEqual(t("https://a/blog/page/3"), "/blog/page/{PAGE}")
        self.assertEqual(t("https://a/blog/page-3"), "/blog/{PAGE}")
        self.assertEqual(t("https://a/item/123"), "/item/{N}")          # unchanged
        self.assertEqual(t("https://a/x?category:pet=67"), "/x?category:pet={V}")


class TestTrapSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R, cls.log = run("trap")

    def test_c2_blank_search_counted(self):
        s = self.R["search"]
        self.assertIn("BLANK-LISTS-ALL", s["verdicts"])
        self.assertIn("SELF-CANONICAL-NO-NOINDEX", s["verdicts"])
        self.assertEqual(s["blank_pages"]["pages"], 6)
        self.assertEqual(s["blank_pages"]["posts_total"], 57)

    def test_c2_junk_and_echo(self):
        self.assertIn("JUNK-SEGMENT-200", self.R["search"]["verdicts"])
        self.assertIn("ECHOES-IN-TITLE", self.R["search"]["verdicts"])

    def test_c1_pagers(self):
        paths = {g["path"]: g for g in self.R["pager_paths"]}
        self.assertIn("/library/browse/{PAGE}", paths)
        self.assertEqual(paths["/library/browse/{PAGE}"]["listings"], 25)

    def test_c3_canonical_mismatch(self):
        self.assertTrue(any(x["verdict"] == "CANONICAL-MISMATCH" for x in self.R["canonical_check"]))

    def test_c4_filters(self):
        f = self.R["filters"]
        self.assertEqual(f["lists"], 25)
        self.assertEqual(f["parameters"]["cat"], 25)

    def test_c5_c6(self):
        v = set(self.R["verdicts"])
        for x in ("SOFT-404-JUNK-SEGMENT", "SOFT-404-FILTER-VALUE", "PARAM-REFLECTED", "TITLE-ECHO-PARAM"):
            self.assertIn(x, v)


class TestTrapSiteSmallCrawl(unittest.TestCase):
    """The crawl visited no filtered list: C3, C5, C6 must still fire from the links."""
    @classmethod
    def setUpClass(cls):
        cls.R, cls.log = run("trap", crawl_lists=False)

    def test_checks_fire_from_links(self):
        v = set(self.R["verdicts"])
        for x in ("CANONICAL-MISMATCH", "SOFT-404-JUNK-SEGMENT", "SOFT-404-FILTER-VALUE", "PARAM-REFLECTED", "TITLE-ECHO-PARAM"):
            self.assertIn(x, v, self.log)


class TestCleanSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R, cls.log = run("clean")

    def test_silent(self):
        bad = {"BLANK-LISTS-ALL", "SELF-CANONICAL-NO-NOINDEX", "ECHOES-IN-TITLE", "JUNK-SEGMENT-200",
               "CANONICAL-MISMATCH", "SOFT-404-JUNK-SEGMENT", "SOFT-404-FILTER-VALUE", "SOFT-404-PAST-LAST",
               "PARAM-REFLECTED", "TITLE-ECHO-PARAM"}
        self.assertEqual(set(self.R["verdicts"]) & bad, set(), self.log)


def page_server(home, robots, hits):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            hits.append(("POST", self.path, self.headers.get("User-Agent") or ""))
            self.send_response(405)
            self.end_headers()

        def do_GET(self):
            hits.append(("GET", self.path, self.headers.get("User-Agent") or ""))
            path = self.path.split("?")[0]
            body = robots if path == "/robots.txt" else home if path == "/" else page("Search", POSTS[:10], "/search")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain" if path == "/robots.txt" else "text/html")
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class TestLiveManners(unittest.TestCase):
    """On a live server: robots.txt obeyed, the bot's own name sent, and no form ever submitted."""

    def scan(self, name, home, robots):
        hits = []
        srv = page_server(home, robots, hits)
        try:
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            d = folder(name)
            put_text(os.path.join(d, "crawl.json"), json.dumps({"site": base, "pages": [
                {"url": base + "/", "status": 200, "canonical": base + "/", "internal_links": []}]}))
            env = {k: v for k, v in os.environ.items() if not k.startswith(("CRAWL_", "TRAPSCAN", "SERP"))}
            env.update(NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", CRAWL_DELAY="0")
            r = subprocess.run([PY, os.path.join(ROOT, "trap-scan.py"), os.path.join(d, "crawl.json"), base,
                                os.path.join(d, "out.json")], capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return json.loads(get_text(os.path.join(d, "out.json"))), hits, r.stdout
        finally:
            srv.shutdown()
            srv.server_close()

    def test_forbidden_search_is_not_tested(self):
        R, hits, log = self.scan("robots", page("Home", [], "/", search_form=True), "User-agent: *\nDisallow: /search\n")
        self.assertEqual([p for _, p, _ in hits if p.startswith("/search")], [])
        self.assertTrue(all(ua.startswith("GrokBot-SiteAudit") for _, _, ua in hits), hits)
        self.assertEqual(len(R["robots_disallowed"]), 1)
        self.assertNotIn("verdicts", R["search"])
        self.assertEqual(R["verdicts"], [])
        self.assertIn("not tested", log)
        self.assertEqual(R["index"]["status"], "unknown")                  # no key: unknown, never clean

    def test_allowed_search_is_tested(self):           # control: the same site without the rule
        R, hits, _ = self.scan("robots-control", page("Home", [], "/", search_form=True), "User-agent: *\nDisallow:\n")
        self.assertTrue([p for _, p, _ in hits if p.startswith("/search")])
        self.assertIn("BLANK-LISTS-ALL", R["search"]["verdicts"])

    def test_a_form_that_posts_is_never_submitted(self):
        home = page("Home", [], "/", extra='<form method="post" action="/search" class="search"><input type="search" name="q"></form>')
        R, hits, _ = self.scan("post-form", home, "User-agent: *\nDisallow:\n")
        self.assertEqual([h for h in hits if h[0] == "POST"], [])
        self.assertEqual([p for _, p, _ in hits if p.startswith("/search")], [])
        self.assertIn("never submits", R["search"]["why"])


def sidecar(kind):
    """checks-to-findings.py on the fixture scan -> finding titles (empty audit folder, no network)."""
    R, _ = run(kind)
    d = folder(f"sidecar-{kind}")
    for sub in ("rdir", "adir"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    put_text(os.path.join(d, "rdir", f"fx{kind}-trapscan.json"), json.dumps(R))
    r = subprocess.run([PY, os.path.join(ROOT, "checks-to-findings.py"), f"fx{kind}",
                        os.path.join(d, "adir"), os.path.join(d, "rdir")], capture_output=True, text=True, timeout=300,
                       env=dict(os.environ, KIT_NO_THIRD_PARTY="1"))
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    return [x["title"] for x in json.loads(get_text(os.path.join(d, "rdir", f"fx{kind}-findings.json")))["findings"]]


class TestFindings(unittest.TestCase):
    def test_trap_findings(self):
        t = " | ".join(sidecar("trap"))
        for frag in ("57 posts into 6 pages", "filter lists", "name a main version", "list page titles",
                     "page-number links", "load as normal pages", "search page titles"):
            self.assertIn(frag, t)

    def test_clean_has_none(self):
        t = " | ".join(sidecar("clean"))
        for frag in ("blank site search", "faceted navigation", "main version", "own words", "Made-up", "copy any"):
            self.assertNotIn(frag, t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
