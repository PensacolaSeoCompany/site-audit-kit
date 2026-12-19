#!/usr/bin/env python3
"""Two false findings, kept from coming back. Run: python3 -I tests/test_sitemaps_and_recheck.py

1. "Your site has no sitemap at all" about a site whose robots.txt lists a working sitemap index: an XSL-styled
   <sitemapindex> from a WordPress SEO plugin with every <loc> wrapped in CDATA. Every stage that reads sitemaps
   must read it: full-extract.py (crawl seeds), audit-checks.py (checks 13 and 14), hack-scan.py,
   url-discovery.py, run-lane.sh. Also gzip (.xml.gz) sitemaps.
2. Missing products "re-verified OK -> 200": a shop platform that varies on Accept answers 302 -> / for a missing
   product when Accept carries text/html, and 404 for the crawler's Accept */*. A re-check that followed the 302 to
   the homepage read 200 and dropped 11 real broken links.

The fixture sites are made up here and served by in-process http.servers on 127.0.0.1. Outputs are written only
under tests/_out/sitemaps-recheck/ (overwritten in place, nothing deleted)."""
import gzip, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'sitemaps-recheck')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import crawl_io  # noqa: E402

SERVERS = {}      # name -> (server, port)
SEEN = {}         # name -> [(method, path, headers dict)]


def base(name):
    return f'http://127.0.0.1:{SERVERS[name][1]}'


def _read(p, mode='r'):
    with open(p, mode) as f:
        return f.read()


XSL = ('<?xml version="1.0" encoding="UTF-8"?>\n<?xml-stylesheet type="text/xsl" href="/default-sitemap.xsl"?>\n'
       '<!-- made by an SEO plugin -->\n')
NS = ('xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1" '
      'xmlns:video="http://www.google.com/schemas/sitemap-video/1.1"')
CHILDREN = ['post-sitemap.xml', 'page-sitemap.xml', 'guide-sitemap.xml', 'category-sitemap.xml']
VIDEO_CHILDREN = ['post-video-sitemap.xml', 'page-video-sitemap.xml']
PAGES = {'post-sitemap.xml': [f'/blog/post-{i}/' for i in range(1, 13)],
         'page-sitemap.xml': ['/', '/about/', '/contact/', '/services/', '/team/'],
         'guide-sitemap.xml': [f'/guides/guide-{i}/' for i in range(1, 5)],
         'category-sitemap.xml': [f'/category/c{i}/' for i in range(1, 7)],
         'post-video-sitemap.xml': ['/blog/post-1/', '/blog/with-video/'],
         'page-video-sitemap.xml': ['/about/', '/tour/']}
RSS_PAGES = ['/about/', '/blog/post-1/', '/news/latest/']


def im_file(name):
    """One file of the made-up WordPress site: CDATA around every address, image and video addresses beside them."""
    b = base('im')
    cd = lambda u: f'<![CDATA[{u}]]>'
    if name == 'robots.txt':
        return ('User-agent: *\nDisallow: /wp-admin/\n\n' + ''.join(
            f'Sitemap: {b}/{f}\n' for f in ('video-sitemap.xml', 'sitemap.xml', 'sitemap.rss')))
    if name in ('sitemap.xml', 'video-sitemap.xml'):
        kids = CHILDREN if name == 'sitemap.xml' else VIDEO_CHILDREN
        return XSL + f'<sitemapindex {NS}>' + ''.join(
            f'\n\t<sitemap>\n\t\t<loc>{cd(b + "/" + k)}</loc>\n\t\t<lastmod>{cd("2026-10-01T00:00:00+00:00")}</lastmod>\n\t</sitemap>'
            for k in kids) + '\n</sitemapindex>'
    if name == 'sitemap.rss':
        return (f'<?xml version="1.0"?><rss version="2.0"><channel><title>Site</title><link>{cd(b)}</link>' + ''.join(
            f'<item><title>T</title><link>{cd(b + u)}</link></item>' for u in RSS_PAGES) + '</channel></rss>')
    extra = (f'<video:video><video:content_loc>{cd(b + "/media/v.mp4")}</video:content_loc></video:video>' if 'video' in name
             else f'<image:image><image:loc>{cd("https://badge.example/seal.png")}</image:loc></image:image>')
    return XSL + f'<urlset {NS}>' + ''.join(f'\n\t<url>\n\t\t<loc>{cd(b + u)}</loc>\n\t\t{extra}\n\t</url>'
                                            for u in PAGES[name]) + '\n</urlset>'


def expected_im_urls(files=CHILDREN + VIDEO_CHILDREN, rss=True):
    """The page addresses those files list (no trailing slash), from the lists above, not the code under test."""
    return {(base('im') + u).rstrip('/') for f in files for u in PAGES[f]} | (
        {(base('im') + u).rstrip('/') for u in RSS_PAGES} if rss else set())


def _page(title):
    return f'<!doctype html><html><head><title>{title}</title></head><body><h1>{title}</h1><p>Text.</p></body></html>'


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_handler(name, route):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'

        def log_message(self, *a):
            pass

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            SEEN[name].append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}))
            code, headers, body = route(self)
            if isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)
    return Handler


XML = ('Content-Type', 'text/xml; charset=UTF-8')
HTML = ('Content-Type', 'text/html; charset=utf-8')


def route_wordpress(h):
    p = h.path.split('?')[0]
    if p == '/':
        return 200, [HTML], _page('Home')                 # no links: pages come from sitemaps only
    if p == '/robots.txt':
        return 200, [('Content-Type', 'text/plain; charset=utf-8')], im_file('robots.txt')
    if p in ('/sitemap.xml', '/video-sitemap.xml', '/sitemap.rss') or p.lstrip('/') in CHILDREN + VIDEO_CHILDREN:
        return 200, [XML], im_file(p.lstrip('/'))
    if p == '/big-index.xml':                              # bounded-walk control: 500 children
        x = im_file('sitemap.xml')
        one = re.search(r'\s*<sitemap>.*?</sitemap>', x, re.S).group(0)
        many = ''.join(one.replace('post-sitemap.xml', f'post-sitemap.xml?n={i}') for i in range(500))
        return 200, [XML], re.sub(r'(<sitemapindex[^>]*>).*?(</sitemapindex>)', lambda m: m.group(1) + many + m.group(2), x, flags=re.S)
    if p.rstrip('/') in {u.replace(base('im'), '') for u in expected_im_urls()}:
        return 200, [HTML], _page(p)
    return 404, [HTML], _page('Not found')


def route_gz(h):
    """robots.txt names a gzip sitemap index; children are .xml.gz files served as static files
    (application/x-gzip, no Content-Encoding) — the shape nginx/Apache give a pre-gzipped file."""
    p = h.path.split('?')[0]
    b = base('gz')
    sub = lambda s: s.replace(base('im'), b)
    if p == '/':
        return 200, [HTML], _page('Home')
    if p == '/robots.txt':
        return 200, [('Content-Type', 'text/plain')], f'User-agent: *\nDisallow: /wp-admin/\n\nSitemap: {b}/sitemap_index.xml.gz\n'
    if p == '/sitemap_index.xml.gz':
        x = sub(im_file('sitemap.xml'))
        x = x.replace('post-sitemap.xml', 'post-sitemap.xml.gz')
        return 200, [('Content-Type', 'application/x-gzip')], gzip.compress(x.encode())
    if p == '/post-sitemap.xml.gz':
        return 200, [('Content-Type', 'application/x-gzip')], gzip.compress(sub(im_file('post-sitemap.xml')).encode())
    if p.lstrip('/') in CHILDREN:
        return 200, [XML], sub(im_file(p.lstrip('/')))
    if p.rstrip('/') in {u.replace(base('im'), '') for u in expected_im_urls(CHILDREN, rss=False)}:
        return 200, [HTML], _page(p)
    return 404, [HTML], _page('Not found')


DD_404 = '<!doctype html><html><head><title>404 Not Found</title></head><body><h1>Page not found</h1></body></html>'
DD_SLUGS = [f'monitor-{i}' for i in range(1, 12)]


def route_shopify(h):
    """A shop platform (vary: Accept): a missing product answers 302 -> / when Accept carries text/html (urllib's
    default HDRS), 404 with Accept */* (what the crawler sends, curl and aiohttp alike)."""
    p = h.path.split('?')[0]
    acc = h.headers.get('Accept', '')
    if p == '/':
        return 200, [HTML], _page('Shop')
    if p.startswith('/products/'):
        slug = p.rsplit('/', 1)[1]
        if slug in DD_SLUGS:
            if 'text/html' in acc:
                return 302, [HTML, ('location', base('dd') + '/'), ('vary', 'Accept'), ('powered-by', 'Shopify')], b''
            return 404, [HTML, ('vary', 'Accept'), ('powered-by', 'Shopify')], DD_404
        if slug == 'rate-limited':
            return 429, [HTML, ('cf-mitigated', 'challenge')], '<html><title>Just a moment...</title></html>'
        if slug == 'cf-403':
            return 403, [HTML, ('cf-mitigated', 'challenge')], '<html><title>Just a moment...</title></html>'
        if slug == 'fixed-now':             # positive control: crawl said 404, the page is back now
            return 200, [HTML], _page('Back in stock')
    if p == '/moved':
        return 301, [HTML, ('location', base('dd') + '/')], b''
    return 404, [HTML], DD_404


def setUpModule():
    os.makedirs(OUT, exist_ok=True)
    for name, route in (('im', route_wordpress), ('gz', route_gz), ('dd', route_shopify)):
        SEEN[name] = []
        srv = _TS(('127.0.0.1', 0), make_handler(name, route))
        SERVERS[name] = (srv, srv.server_address[1])
        threading.Thread(target=srv.serve_forever, daemon=True).start()


def tearDownModule():
    for srv, _ in SERVERS.values():
        srv.shutdown()
        srv.server_close()


def clean_env(**extra):
    env = dict(os.environ)
    for k in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY', 'CRAWL_UA', 'CRAWL_MAXP',
              'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'SERPAPI_KEY', 'SERP_API_KEY'):
        env.pop(k, None)
    env['NO_PROXY'] = env['no_proxy'] = '127.0.0.1,localhost'
    env.update(CRAWL_DELAY='0', KIT_NO_THIRD_PARTY='1', CRAWL_ROBOTS_RETRY_S='0.2', CHECK_TLS='0')
    env.update(extra)
    return env


def run(args, timeout=300, **env):
    r = subprocess.run([PY, *args], capture_output=True, text=True, env=clean_env(**env),
                       stdin=subprocess.DEVNULL, timeout=timeout, cwd=OUT)
    return r


def home_crawl(name):
    """A crawl JSON that holds only the homepage."""
    p = os.path.join(OUT, f'{name}-crawl.json')
    b = base(name)
    with open(p, 'w') as f:
        json.dump({'site': f'127.0.0.1:{SERVERS[name][1]}', 'seed': b + '/',
                   'pages': [{'url': b + '/', 'final_url': b + '/', 'status': 200, 'redirected': False,
                              'redirect_hops': [], 'content_type': 'text/html; charset=utf-8', 'indexable': True,
                              'title': 'Home', 'meta_robots': '', 'canonical': '', 'word_count': 300,
                              'heading_counts': {'h1': 1}, 'headings': {'h1': ['Home']}, 'inlinks': 0,
                              'internal_links': [], 'external_links': []}]}, f)
    return p


def section(out, num):
    m = re.search(rf'\n{num}\. [^\n]*\n(.*?)(?=\n\d+\. [A-Z]|\Z)', out, re.S)
    return m.group(1) if m else ''


# ------------------------------------------------------------------ 1: sitemaps
class SitemapParser(unittest.TestCase):
    """One shared parser (sitemap_reader.py) read on the files above."""

    def test_index_with_cdata_and_xsl_is_an_index(self):
        import sitemap_reader as sr
        kind, locs = sr.parse(im_file('sitemap.xml'))
        self.assertEqual(kind, 'index')
        self.assertEqual([l.replace(base('im'), '') for l in locs], ['/' + c for c in CHILDREN])

    def test_urlset_reads_page_locs_not_image_or_video_locs(self):
        import sitemap_reader as sr
        kind, locs = sr.parse(im_file('page-sitemap.xml'))
        self.assertEqual(kind, 'urlset')
        self.assertEqual({l.rstrip('/') for l in locs}, expected_im_urls(['page-sitemap.xml'], rss=False))
        self.assertFalse([l for l in locs if 'badge.example' in l], 'image:loc read as a page')
        kind, locs = sr.parse(im_file('post-video-sitemap.xml'))
        self.assertFalse([l for l in locs if l.endswith('.mp4')], locs)

    def test_rss_sitemap_items(self):
        import sitemap_reader as sr
        kind, locs = sr.parse(im_file('sitemap.rss'))
        self.assertEqual(kind, 'rss')
        self.assertIn(base('im') + '/about/', locs)
        self.assertNotIn(base('im'), locs)                 # the channel <link> is not an item

    def test_gzip_bytes(self):
        import sitemap_reader as sr
        kind, locs = sr.parse(gzip.compress(im_file('category-sitemap.xml').encode()))
        self.assertEqual(kind, 'urlset')
        self.assertEqual(len(locs), 6)

    def test_robots_sitemap_lines(self):
        import sitemap_reader as sr
        self.assertEqual(sr.robots_sitemaps(im_file('robots.txt')),
                         [base('im') + '/video-sitemap.xml', base('im') + '/sitemap.xml', base('im') + '/sitemap.rss'])

    def test_walk_is_bounded(self):
        import sitemap_reader as sr, crawl_transport as tx
        r = sr.walk(lambda u: tx.fetch(u, timeout=10), [base('im') + '/big-index.xml'], max_files=20)
        self.assertLessEqual(len(r.files), 20)
        self.assertTrue(r.truncated)


class SitemapStages(unittest.TestCase):
    """Every stage that reads sitemaps, run for real against the fixture site."""

    def test_audit_checks_check13_reads_the_index(self):
        r = run([os.path.join(ROOT, 'audit-checks.py'), home_crawl('im')], timeout=600)
        out = r.stdout
        with open(os.path.join(OUT, 'im-checks.log'), 'w') as f:
            f.write(out + '\n--- stderr ---\n' + r.stderr)
        s13 = section(out, 13)
        self.assertTrue(s13, out[-3000:] + r.stderr[-2000:])
        self.assertNotIn('no sitemap URLs found', s13)
        m = re.search(r'sitemap URLs: (\d+)', s13)
        self.assertTrue(m, s13)
        self.assertEqual(int(m.group(1)), len(expected_im_urls()))
        # the reported symptom: checks-to-findings must not mint "no sitemap at all" from it
        adir = os.path.join(OUT, 'c2f-im', 'audit'); rdir = os.path.join(OUT, 'c2f-im', 'reports')
        os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
        for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
            with open(os.path.join(adir, n), 'w') as f:
                f.write(out if n == 'checks.log' else '')
        with open(os.path.join(rdir, 'im-full.json'), 'w') as f:
            f.write(_read(home_crawl('im')))
        c = subprocess.run([PY, os.path.join(ROOT, 'checks-to-findings.py'), 'im', adir, rdir],
                           capture_output=True, text=True, env=clean_env(), stdin=subprocess.DEVNULL, timeout=300)
        self.assertEqual(c.returncode, 0, c.stderr[-2000:])
        titles = [x['title'] for x in json.loads(_read(os.path.join(rdir, 'im-findings.json')))['findings']]
        self.assertNotIn('Your site has no sitemap at all', titles)

    def test_hack_scan_reads_the_index(self):
        r = run([os.path.join(ROOT, 'hack-scan.py'), home_crawl('im'), base('im') + '/'])
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        m = re.search(r'sitemap URLs:\s+(\d+)', r.stdout)
        self.assertTrue(m, r.stdout[-2000:])
        self.assertEqual(int(m.group(1)), len(expected_im_urls()))

    def test_full_extract_seeds_from_robots_and_index(self):
        out = os.path.join(OUT, 'im-full.json')
        r = run([os.path.join(ROOT, 'full-extract.py'), base('im') + '/', '--out', out, '--max', '200'])
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])
        got = {p['url'].rstrip('/') for p in crawl_io.load_crawl(out)['pages'] if p.get('status') == 200}
        missing = expected_im_urls() - got
        self.assertFalse(missing, f'{len(missing)} sitemap pages not crawled, e.g. {sorted(missing)[:3]}')
        self.assertFalse([p for p in got if p.endswith('.xml')], 'a sitemap file was crawled as a page')

    def test_gzip_sitemaps_audit_checks_and_hack_scan(self):
        want = len(expected_im_urls(CHILDREN, rss=False))
        r = run([os.path.join(ROOT, 'hack-scan.py'), home_crawl('gz'), base('gz') + '/'])
        m = re.search(r'sitemap URLs:\s+(\d+)', r.stdout)
        self.assertTrue(m, r.stdout[-2000:] + r.stderr[-2000:])
        self.assertEqual(int(m.group(1)), want)
        r = run([os.path.join(ROOT, 'audit-checks.py'), home_crawl('gz')], timeout=600)
        s13 = section(r.stdout, 13)
        m = re.search(r'sitemap URLs: (\d+)', s13)
        self.assertTrue(m, s13 + r.stderr[-2000:])
        self.assertEqual(int(m.group(1)), want)

    def test_gzip_sitemaps_full_extract(self):
        out = os.path.join(OUT, 'gz-full.json')
        r = run([os.path.join(ROOT, 'full-extract.py'), base('gz') + '/', '--out', out, '--max', '200'])
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])
        got = {p['url'].rstrip('/') for p in crawl_io.load_crawl(out)['pages'] if p.get('status') == 200}
        missing = {u.replace(base('im'), base('gz')) for u in expected_im_urls(CHILDREN, rss=False)} - got
        self.assertFalse(missing, f'{len(missing)} missing, e.g. {sorted(missing)[:3]}')
        self.assertFalse([p for p in got if '.xml' in p], 'a sitemap file was crawled as a page')

    def test_url_discovery_reads_the_index(self):
        r = run([os.path.join(ROOT, 'url-discovery.py'), base('im') + '/', home_crawl('im')])
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        m = re.search(r'(\d+) URL\(s\) across (\d+) sitemap file', r.stdout)
        self.assertTrue(m, r.stdout[-2000:])
        self.assertEqual(int(m.group(1)), len(expected_im_urls()))
        self.assertIn('/blog/post-3', r.stdout)                # listed as not reached by the crawl

    def test_one_shared_parser(self):
        """The stages above call the shared module, and none keeps its own <loc> regex."""
        for f in ('full-extract.py', 'audit-checks.py', 'hack-scan.py', 'url-discovery.py'):
            src = _read(os.path.join(ROOT, f))
            self.assertTrue('sitemap_reader' in src, f)
            self.assertIsNone(re.search(r'findall\(r?[\'"]<loc>', src), f)


# ------------------------------------------------------------------ 2: status re-check
class StatusCheck(unittest.TestCase):
    def test_shopify_missing_product_is_404_not_redirect_to_home(self):
        import crawl_transport as tx
        u = base('dd') + '/products/monitor-1'
        r = tx.status_check(u)
        self.assertEqual(r['status'], 404, r)
        self.assertEqual(r['verdict'], 'not_found')

    def test_redirect_is_not_followed(self):
        import crawl_transport as tx
        SEEN['dd'].clear()
        r = tx.status_check(base('dd') + '/moved')
        self.assertEqual(r['status'], 301)
        self.assertEqual(r['verdict'], 'redirect')
        self.assertTrue(r['location'].endswith('/'), r)
        self.assertEqual([s[1] for s in SEEN['dd']], ['/moved'])     # the target was never fetched

    def test_429_403_challenge_are_unknown(self):
        import crawl_transport as tx
        for slug in ('rate-limited', 'cf-403'):
            r = tx.status_check(base('dd') + '/products/' + slug)
            self.assertEqual(r['verdict'], 'unknown', (slug, r))

    def test_curl_transport_when_the_crawl_used_curl(self):
        code = ('import json,sys; sys.path.insert(0, %r); import crawl_transport as t; '
                'print(json.dumps(t.status_check(sys.argv[1])))' % ROOT)
        r = subprocess.run([PY, '-c', code, base('dd') + '/products/monitor-1'],
                           capture_output=True, text=True, env=clean_env(CRAWL_CURL='1'),
                           stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(d['transport'], 'curl')
        self.assertEqual(d['status'], 404)


class TraceRecheck(unittest.TestCase):
    """checks-to-findings' re-check of the trace-errors list."""

    @classmethod
    def setUpClass(cls):
        b = base('dd')
        trace, rows = '', []
        for s in DD_SLUGS + ['rate-limited', 'fixed-now']:
            u = f'{b}/products/{s}'
            trace += f'[404] {u}   — BROKEN LINK (fix/remove on source)\n      linked from: {b}/pages/x\n\n'
            rows.append({'url': u, 'final_url': u, 'status': 404, 'redirected': False, 'redirect_hops': [],
                         'content_type': 'text/html; charset=utf-8', 'indexable': False, 'title': '404 Not Found',
                         'meta_robots': '', 'word_count': 3, 'heading_counts': {'h1': 1}, 'internal_links': []})
        src = {'url': b + '/pages/x', 'final_url': b + '/pages/x', 'status': 200, 'redirected': False,
               'content_type': 'text/html; charset=utf-8', 'indexable': True, 'title': 'X', 'meta_robots': '',
               'word_count': 300, 'heading_counts': {'h1': 1},
               'internal_links': [{'href': r['url']} for r in rows]}
        adir = os.path.join(OUT, 'c2f-dd', 'audit'); rdir = os.path.join(OUT, 'c2f-dd', 'reports')
        os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
        for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
            with open(os.path.join(adir, n), 'w') as f:
                f.write(trace if n == 'trace.log' else '')
        with open(os.path.join(rdir, 'dd-full.json'), 'w') as f:
            json.dump({'site': f'127.0.0.1:{SERVERS["dd"][1]}', 'seed': b + '/', 'pages': [src] + rows}, f)
        c = subprocess.run([PY, os.path.join(ROOT, 'checks-to-findings.py'), 'dd', adir, rdir],
                           capture_output=True, text=True, env=clean_env(), stdin=subprocess.DEVNULL, timeout=300)
        assert c.returncode == 0, c.stdout[-2000:] + c.stderr[-3000:]
        cls.out = c.stdout
        cls.f = json.loads(_read(os.path.join(rdir, 'dd-findings.json')))
        with open(os.path.join(OUT, 'c2f-dd-stdout.txt'), 'w') as f:
            f.write(c.stdout)

    def broken(self):
        t = [x for x in self.f['findings'] if "isn't there" in x['title'] or "aren't there" in x['title']]
        self.assertEqual(len(t), 1, [x['title'] for x in self.f['findings']])
        return json.dumps(t[0])

    def test_shop_404s_are_not_reverified_ok(self):
        self.assertNotRegex(self.out, r're-verified OK, dropped: \[404\] -> 200\s+\S+/products/monitor-1\b')
        blob = self.broken()
        for slug in DD_SLUGS:
            self.assertIn('/products/' + slug, blob, slug)

    def test_429_challenge_on_recheck_never_reads_as_ok(self):
        self.assertNotRegex(self.out, r're-verified OK[^\n]*rate-limited')
        # the crawl's measured 404 stands (the finding's URL list is display-capped at 40 lines,
        # so count it: 11 rows + rate-limited; fixed-now is dropped)
        self.assertRegex(self.out, r're-check of \[404\] \S+/products/rate-limited: unknown 429; kept as 404')
        self.assertRegex(json.loads(self.broken())['title'], rf'^{len(DD_SLUGS) + 1} of ')

    def test_page_that_really_came_back_is_dropped(self):
        """Positive control: the re-check still drops a 404 that loads now."""
        self.assertRegex(self.out, r're-verified OK, dropped: \[404\] -> 200\s+\S+/products/fixed-now')
        self.assertNotIn('/products/fixed-now', self.broken())


# ------------------------------------------------------------------ run scripts
class RunScripts(unittest.TestCase):
    """run-lane.sh pick() was a 6th sitemap reader (grep '<loc>[^<]*'): on CDATA addresses it picked nothing."""

    def test_pick_reads_the_cdata_index(self):
        env = clean_env(AUDIT_CASE_ROOT=os.path.join(OUT, 'cases'), QUEUE_DIR=os.path.join(OUT, 'queue'))
        r = subprocess.run(['bash', '-c', '. ./run-lane.sh; pick "$1"', 'x', base('im') + '/'],
                           capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, cwd=ROOT, timeout=120)
        got = r.stdout.split()
        self.assertEqual(len(got), 2, r.stdout + r.stderr)
        for u in got:
            self.assertIn(u.rstrip('/'), expected_im_urls(), u)


if __name__ == '__main__':
    unittest.main(verbosity=2)
