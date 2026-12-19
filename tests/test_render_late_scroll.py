#!/usr/bin/env python3
"""The four render rules built on render-check.py's item-by-item reads:
  js-content-after-5s      content, links or structured data that appear only after 5 s
  js-scroll-only-content   content or links that load only when a visitor scrolls
  js-schema-only-rendered  structured data that only a script writes (text = js-content-rendered, links = below)
  js-script-only-links     internal links that only a script writes
Run: python3 -I tests/test_render_late_scroll.py

Fixtures (hand-made, tests/fixtures/render-late-scroll/*.html), served by a local server (127.0.0.1 only) to render-check.py
(headless Chrome); the crawl record of the same pages is built here from their raw HTML. Per check one page that
fails, one that passes and an edge case:
  late-fail / late-pass / late-edge          text and a link at 6 s / at 1 s / chat and cookie boxes at 8 s, a clock,
                                             a counter and an ad slot
  scroll-fail / scroll-io / scroll-sticky    items on a scroll listener / on an in-view observer / a sticky header that
                                             shrinks on scroll
  gap-fail / gap-pass / gap-edge             text in the HTML, a link and LocalBusiness JSON-LD written by a script /
                                             all in the HTML (the script adds a slideshow) / a tag manager's second
                                             Organization; csr: everything written by a script (the CSR finding's)
  timer-18s / ticker-7s / scroll-cta         timers are not scroll-loaded (the no-scroll control
                                             read), a bar fixed on the screen shown on scroll is not page content
  late-2word / clock                         two-word late items count; a clock and a counter do not
  rand-links / rand-text / storage-restore   a page that changes on its own is left out of the scroll
                                             rule; the control is a clean load (no stored data), so a page that
                                             restores scroll-loaded items from localStorage still fails
  links-fail / links-pass / links-edge       a menu filled by a script / written in the HTML / a chat box linking a page
                                             the footer HTML already links
Output files are overwritten under tests/_out/p3/render-late-scroll/ (nothing deleted). No website is fetched.
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, time, unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'render-late-scroll')
OUT = os.path.join(HERE, '_out', 'p3', 'render-late-scroll')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import by_id      # noqa: E402
from rules.context import Ctx        # noqa: E402
from rules.core import evaluate      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'RUN_TMP', 'http_proxy', 'https_proxy', 'HTTP_PROXY',
                                                         'HTTPS_PROXY')}
ENV.update(CRAWL_DELAY='0', NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', RENDER_AXE='0')
PAGES = ('late-fail', 'late-pass', 'late-edge', 'scroll-fail', 'scroll-io', 'scroll-sticky', 'gap-fail', 'gap-pass',
         'gap-edge', 'links-fail', 'links-pass', 'links-edge',
         # harder cases: timers past 15 s, a ticker, a bar shown on scroll, a
         # client-rendered page, two-word late content, a clock and a counter
         'timer-18s', 'ticker-7s', 'scroll-cta', 'csr', 'late-2word', 'clock',
         # random rotators (a link, a text) and a page that stores what scrolling loaded
         'rand-links', 'rand-text', 'storage-restore')
NEW = ('js-content-after-5s', 'js-scroll-only-content', 'js-schema-only-rendered', 'js-script-only-links')
SNAPPED = ('js-content-after-5s', 'js-scroll-only-content', 'js-script-only-links')
FORBIDDEN = re.compile(r"\bour tests?\b", re.I)     # internal wording never reaches a rule's text


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=FIX, **k)

    def log_message(self, *a):
        pass


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def raw_links(base, html):
    """The <a href> addresses of the raw HTML (script text left out), resolved like the crawl does."""
    from urllib.parse import urljoin
    body = re.sub(r'<script[\s\S]*?</script>', '', html, flags=re.I)
    return [urljoin(base, h).split('#')[0] for h in re.findall(r'<a\s[^>]*href="([^"]+)"', body, re.I)
            if not h.startswith('#')]


def raw_types(html):
    out = []
    for b in re.findall(r'<script type="application/ld\+json">([\s\S]*?)</script>', html, re.I):
        try:
            out.append(json.loads(b)['@type'])
        except Exception:
            pass
    return sorted(set(out))


def crawl_of(base, extra_rows=(), capped=False, sitemap=()):
    rows = []
    for name in PAGES:
        u = f'{base}/{name}.html'
        with open(os.path.join(FIX, name + '.html')) as f:
            html = f.read()
        rows.append({'url': u, 'final_url': u, 'status': 200, 'redirected': False,
                     'content_type': 'text/html; charset=utf-8', 'noindex': False, 'indexable': True,
                     'meta_robots': '', 'meta_robots_tag': '', 'robots_meta_raw': [], 'canonical': '',
                     'title': re.search(r'<title>(.*?)</title>', html).group(1), 'meta_description': '',
                     'headings': {'h1': []}, 'word_count': 20, 'jsonld_types': raw_types(html),
                     'internal_links': [{'href': x, 'anchor': '', 'rel': '', 'pos': 'body'} for x in raw_links(u, html)],
                     'external_links': []})
    rows.extend(extra_rows)
    c = {'site': '127.0.0.1', 'seed': base + '/', 'pages_crawled': len(rows), 'extract_schema': 9,
         'max_pages': 1000, 'crawled_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
         'stage_counters': {'stage1.budget': 5 if capped else 0}, 'pages': rows}
    if sitemap:
        label = base + '/sitemap.xml'
        c['sitemaps'] = {'files': [{'url': label, 'status': 200, 'kind': 'urlset', 'n_entries': len(sitemap)}],
                         'entries': {label: [[base + x, ''] for x in sitemap]}, 'entries_truncated': False,
                         'errors': [], 'walk': {'roots': [label], 'truncated': False, 'any_ok': True,
                                                'n_urls': len(sitemap), 'transient': {}, 'robots_status': None}}
    return c


def run(crawl, render, ids=NEW):
    crawl = copy.deepcopy(crawl)
    crawl['_render'] = copy.deepcopy(render)
    ctx = Ctx(crawl)
    return {i: evaluate(by_id(i), ctx) for i in ids}


class B(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import fcntl
        os.makedirs(os.path.join(OUT, 'capture'), exist_ok=True)
        cls._lock = open(os.path.join(OUT, 'capture.lock'), 'w')
        fcntl.flock(cls._lock, fcntl.LOCK_EX)
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.base = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        py = VPY if os.path.exists(VPY) else sys.executable
        cls.out = os.path.join(OUT, 'capture', 'render.json')
        t = time.time()
        cls.rc = subprocess.run([py, os.path.join(ROOT, 'render-check.py'), '--json', cls.out,
                                 *[f'{cls.base}/{x}.html' for x in PAGES]],
                                capture_output=True, text=True, env=ENV, cwd=os.path.join(OUT, '..'),
                                stdin=subprocess.DEVNULL, timeout=600)
        cls.wall = time.time() - t
        with open(os.path.join(OUT, 'capture', 'render-check.log'), 'w') as f:
            f.write(cls.rc.stdout + cls.rc.stderr)
        with open(cls.out) as f:
            cls.d = json.load(f)
        cls.pages = {re.sub(r'^/|\.html$', '', p['url'].replace(cls.base, '')): p for p in cls.d['pages']}
        cls.crawl = crawl_of(cls.base)
        cls.R = run(cls.crawl, cls.d)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        cls._lock.close()

    def lv(self, row, rand=False):
        """{page: level}; the random rotators are left out unless rand (whether a rotator shows another item after
        5 s, or a script-added link, depends on the draw: true facts, not this test's subject)."""
        out = {re.sub(r'^/|\.html$', '', e['url'].replace(self.base, '')): e['level'] for e in row['affected_urls']}
        return out if rand else {k: v for k, v in out.items() if not k.startswith('rand-')}

    def note(self, row, page):
        return next(e['note'] for e in row['affected_urls'] if e['url'].endswith(f'/{page}.html'))

    # ------------------------------------------------------------------------------------------- capture
    def test_capture_records_the_three_reads(self):
        self.assertIn(self.rc.returncode, (0, 2, 3), self.rc.stdout[-2000:] + self.rc.stderr[-2000:])
        self.assertEqual(set(self.pages), set(PAGES))
        for n, p in self.pages.items():
            d = p['desktop']
            self.assertEqual(p['status'], 'ok', n)
            self.assertFalse(d['clock']['late_read'], n)
            self.assertIn('blocks', d['snap'], n)
            self.assertIn('blocks', d['late']['snap'], n)
            self.assertIn('blocks', d['scrolled']['snap'], n)
            self.assertTrue(d['scrolled']['same_document'], n)
            self.assertIsInstance(p['raw']['link_targets'], list, n)
            self.assertEqual(d['window']['scroll_y'], 0, n)          # the verdict read is still never scrolled
        print(f'\n    render-check.py: {len(PAGES)} pages in {self.wall:.1f} s ({self.wall / len(PAGES):.1f} s a page, '
              f'scroll read included)', file=sys.stderr)

    def test_raw_and_rendered_link_addresses(self):
        lf = self.pages['links-fail']
        self.assertEqual(lf['raw']['link_targets'], [])                               # empty <nav> in the HTML
        self.assertEqual(lf['desktop']['snap']['links'], [self.base + '/services'])   # filled by the script
        le = self.pages['links-edge']['desktop']['snap']
        self.assertEqual(le['links'], [self.base + '/privacy'])                       # the footer's link only
        self.assertGreaterEqual(le['overlay_links'], 0)

    def test_scroll_read(self):
        s = self.pages['scroll-fail']['desktop']['scrolled']
        self.assertTrue(s['scrolled'])
        self.assertEqual(s['listeners']['window'], 1)                 # explains the finding
        self.assertEqual(len(s['snap']['links']), 20)                 # 10 more after scrolling
        self.assertEqual(len(self.pages['scroll-fail']['desktop']['snap']['links']), 10)
        self.assertEqual(len(self.pages['scroll-io']['desktop']['snap']['links']), 20)   # in view in the tall window
        self.assertTrue(any('Item 11' in v for v in s['snap']['samples'].values()))
        self.assertLess(s['wall_s'], 30)
        # the no-scroll control read, made only when the scroll read added something
        self.assertIn('blocks', s['control'])
        self.assertEqual(len(s['control']['links']), 10)                      # never scrolled: the first 10 only
        self.assertGreaterEqual(s['control']['at_ms'], s['at_ms'] - 300)
        self.assertNotIn('control', self.pages['scroll-io']['desktop']['scrolled'])
        t = self.pages['timer-18s']['desktop']['scrolled']
        self.assertIn(self.base + '/spring-offer/', t['control']['links'])     # the 18 s timer, no scrolling
        self.assertIn('pinned_blocks', self.pages['scroll-cta']['desktop']['scrolled']['snap'])
        self.assertFalse(s['control']['self_change']['changed'])               # scroll-fail: still when unscrolled
        self.assertTrue(t['control']['self_change']['changed'])                # the 18 s timer fires unscrolled
        st = self.pages['storage-restore']['desktop']['scrolled']
        self.assertTrue(st['control']['fresh_context'])
        self.assertNotIn(self.base + '/stored/p15/', st['control']['links'])  # no localStorage in the clean load
        self.assertIn(self.base + '/stored/p15/', st['snap']['links'])
        print(f"\n    control load: {s['control']['wall_s']} s (scroll-fail), {st['control']['wall_s']} s "
              f"(storage-restore)", file=sys.stderr)

    # ------------------------------------------------------------------------------------- js-content-after-5s
    def test_content_after_5s(self):
        r = self.R['js-content-after-5s']
        # late-pass (1 s), late-edge (overlays, clock, counter, ad slot) and clock pass; ticker-7s adds items at 7 and
        # 14 s; late-2word adds two-word list items at 7 s (no word floor beyond 'not only numbers')
        self.assertEqual(self.lv(r), {'late-fail': 'fail', 'ticker-7s': 'fail', 'late-2word': 'fail'})
        self.assertIn('5 text block(s)', self.note(r, 'late-2word'))      # 'Our Services' and four list items
        n = self.note(r, 'late-fail')
        self.assertIn('/services/', n)
        self.assertIn('latecontentword', n)
        self.assertEqual(r['audience'], 'client')

    def test_late_edge_overlays_clock_counter_ad(self):
        d = self.pages['late-edge']['desktop']
        self.assertGreaterEqual(d['late']['snap']['overlay_links'], 2)    # /privacy and /cookie-policy left out
        self.assertNotIn('late-edge', self.lv(self.R['js-content-after-5s']))

    def test_head_and_jsonld_after_5s(self):
        rec = copy.deepcopy(self.d)
        p = next(x for x in rec['pages'] if x['url'].endswith('/late-pass.html'))
        p['desktop']['late']['jsonld_types'] = ['LocalBusiness']
        p['desktop']['late']['robots'] = ['noindex']
        r = run(self.crawl, rec, ('js-content-after-5s',))['js-content-after-5s']
        n = self.note(r, 'late-pass')
        self.assertIn('structured data LocalBusiness', n)
        self.assertIn("meta robots changes to 'noindex'", n)

    # ----------------------------------------------------------------------------------- js-scroll-only-content
    def test_scroll_only(self):
        r = self.R['js-scroll-only-content']
        # scroll-io (in view), scroll-sticky pass; scroll-cta (a bar fixed on the screen) passes; timer-18s,
        # ticker-7s, rand-links and rand-text change on their own unscrolled: left out, never listed;
        # storage-restore fails: its clean control load has no stored items
        self.assertEqual(self.lv(r, rand=True), {'scroll-fail': 'fail', 'storage-restore': 'fail'})
        self.assertIn('changes on its own without scrolling', r['note'])
        self.assertIn('/stored/p11/', self.note(r, 'storage-restore'))
        n = self.note(r, 'scroll-fail')
        self.assertIn('10 internal link(s)', n)
        self.assertIn('/item-11', n)
        self.assertIn('scroll listeners: 1', n)

    def test_scroll_items_reached_by_plain_links_warn(self):
        page2 = {'url': self.base + '/list-page-2', 'final_url': self.base + '/list-page-2', 'status': 200,
                 'redirected': False, 'content_type': 'text/html', 'noindex': False,
                 'internal_links': [{'href': f'{self.base}/item-{i}'} for i in range(11, 21)]}
        r = run(crawl_of(self.base, [page2]), self.d, ('js-scroll-only-content',))['js-scroll-only-content']
        self.assertEqual(self.lv(r), {'scroll-fail': 'warn', 'storage-restore': 'fail'})

    def test_scroll_text_only(self):
        """Items that differ only by their numbers keep their shape (not new text); reviews loaded on scroll are new
        text: a problem without numbered pages, a warning with them."""
        rec = copy.deepcopy(self.d)
        p = next(x for x in rec['pages'] if x['url'].endswith('/scroll-fail.html'))
        d = p['desktop']
        d['late']['snap']['links'] = list(d['scrolled']['snap']['links'])    # the links are not new
        r = run(self.crawl, rec, ('js-scroll-only-content',))['js-scroll-only-content']
        self.assertNotIn('scroll-fail', self.lv(r))                          # 'Item 11 ...' has the shape of 'Item 1 ...'
        d['scrolled']['snap']['blocks'].append(['abcd0001', 'abcd0002', 9])
        d['scrolled']['snap']['samples']['abcd0001'] = 'A review loaded only after the visitor scrolled down'
        r = run(self.crawl, rec, ('js-scroll-only-content',))['js-scroll-only-content']
        self.assertEqual(self.lv(r)['scroll-fail'], 'warn')                  # text alone warns
        self.assertIn("'A review loaded only", self.note(r, 'scroll-fail'))
        self.assertIn('text only, no new links', self.note(r, 'scroll-fail'))
        crawl = copy.deepcopy(self.crawl)
        row = next(x for x in crawl['pages'] if x['url'].endswith('/scroll-fail.html'))
        row['internal_links'].append({'href': self.base + '/scroll-fail.html?page=2'})
        r = run(crawl, rec, ('js-scroll-only-content',))['js-scroll-only-content']
        self.assertEqual(self.lv(r)['scroll-fail'], 'warn')
        self.assertIn('numbered-page links', self.note(r, 'scroll-fail'))

    # ---------------------------------------------------------------------------------- js-schema-only-rendered
    def test_schema_only_rendered(self):
        r = self.R['js-schema-only-rendered']
        self.assertEqual(self.lv(r), {'gap-fail': 'fail'})          # gap-pass (in the HTML), gap-edge (second copy)
        self.assertIn('LocalBusiness', self.note(r, 'gap-fail'))
        self.assertIn('1 client-rendered page(s) left out', r['note'])  # csr is the CSR finding's
        self.assertEqual(self.pages['gap-edge']['desktop']['jsonld_blocks'], 2)
        self.assertEqual(self.pages['gap-edge']['raw']['jsonld_blocks'], 1)

    def test_raw_gap_text_part_is_the_existing_rule(self):
        r = run(self.crawl, self.d, ('js-content-rendered',))['js-content-rendered']
        fails = {k for k, v in self.lv(r).items() if v == 'fail'}  # the tiny pages warn (PARTIAL); text part: one rule
        self.assertEqual(fails, {'csr'})
        self.assertEqual(by_id('js-links-rendered').audience, 'operator')

    # ------------------------------------------------------------------------------------- js-script-only-links
    def test_script_only_links(self):
        r = self.R['js-script-only-links']
        # links-pass (menu in the HTML) and links-edge (a chat box linking /privacy, which the footer HTML links) pass;
        # late-pass (a link a script adds at 1 s) and scroll-io (items an in-view loader adds) are script-only links too
        # storage-restore's first ten items are written by its script too
        self.assertEqual(self.lv(r), {'links-fail': 'fail', 'gap-fail': 'fail', 'late-pass': 'fail', 'scroll-io': 'fail',
                                      'storage-restore': 'fail'})
        self.assertIn('/services (not reached by the crawl)', self.note(r, 'links-fail'))
        self.assertIn('/pricing/', self.note(r, 'gap-fail'))
        self.assertIn('a sample', r['note'])
        self.assertIn('1 client-rendered page(s) left out', r['note'])

    def test_script_only_link_in_sitemap_warns(self):
        r = run(crawl_of(self.base, sitemap=('/services',)), self.d, ('js-script-only-links',))['js-script-only-links']
        self.assertEqual(self.lv(r), {'links-fail': 'warn', 'gap-fail': 'fail', 'late-pass': 'fail', 'scroll-io': 'fail',
                                      'storage-restore': 'fail'})
        self.assertIn('(in the sitemap)', self.note(r, 'links-fail'))

    def test_capped_crawl_only_warns(self):
        r = run(crawl_of(self.base, capped=True), self.d, ('js-script-only-links',))['js-script-only-links']
        self.assertEqual(set(self.lv(r).values()), {'warn'})
        self.assertIn('the crawl was not complete', self.note(r, 'links-fail'))

    def test_one_fault_one_rule(self):
        """A link added at 6 s is late content, not a script-only link; scroll-loaded links are not either; a
        client-rendered page is the CSR finding's only."""
        so = self.lv(self.R['js-script-only-links'])
        for page in ('late-fail', 'scroll-fail', 'csr', 'ticker-7s', 'timer-18s'):
            self.assertNotIn(page, so)
        self.assertNotIn('csr', self.lv(self.R['js-schema-only-rendered']))
        self.assertNotIn('gap-fail', self.lv(self.R['js-content-after-5s']))

    # ------------------------------------------------------------------------------------- older records
    def test_older_record_is_not_measured(self):
        rec = copy.deepcopy(self.d)
        for p in rec['pages']:
            p['desktop'].pop('snap', None)
            p['desktop'].pop('scrolled', None)
            p['desktop'].get('late', {}).pop('snap', None)
            p['raw'].pop('link_targets', None)
        R = run(self.crawl, rec)
        for rid in SNAPPED:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('made before it was read item by item', R[rid]['why_not_measured'], rid)
        self.assertEqual(R['js-schema-only-rendered']['status'], 'fail')     # reads fields every timed record has
        for p in rec['pages']:
            p['desktop'].pop('clock', None)                                  # a record made before the timed read
        R = run(self.crawl, rec)
        for rid in NEW:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)

    # ------------------------------------------------------------------------------------- catalog text
    def test_catalog_entries(self):
        for rid in NEW:
            r = by_id(rid)
            self.assertEqual((r.audience, r.needs, r.overlaps), ('client', 'render', None), rid)
            self.assertTrue(r.client_title, rid)
            for k in ('name', 'checks', 'why', 'fix', 'false_positives', 'client_title'):
                self.assertIsNone(FORBIDDEN.search(json.dumps(getattr(r, k) or '')), (rid, k))
        self.assertEqual(by_id('js-content-after-5s').max_severity, 'high')
        self.assertEqual(by_id('js-scroll-only-content').max_severity, 'high')
        self.assertEqual(by_id('js-script-only-links').max_severity, 'medium')


if __name__ == '__main__':
    unittest.main(verbosity=1)
