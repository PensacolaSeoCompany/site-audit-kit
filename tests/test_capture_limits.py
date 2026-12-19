#!/usr/bin/env python3
"""What the crawl records about the limits of crawlers (full-extract.py, extract schema 9): redirect chains up to
25 hops, loops, page size past the 2,000,000-byte cut, addresses reachable only by a click, robots.txt answers,
masked credentials. Run: python3 -I tests/test_capture_limits.py

full-extract.py crawls a local http.server (127.0.0.1 only) on both transports. Output is overwritten under
tests/_out/capture-limits/ (nothing deleted)."""
import http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'capture-limits')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import crawl_io  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CRAWL_', 'CHECK_'))
       and k.lower() not in ('http_proxy', 'https_proxy')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', CRAWL_DELAY='0', CRAWL_ROBOTS_RETRY_S='0.3')


BIG_HEAD = (b'<!doctype html><html><head><title>Big</title></head><body><h1>Big</h1>'
            b'<a href="/early">Early</a><script>var d="')
BIG_TAIL = (b'";</script><footer><a href="/tail-only">Tail</a><a href="/early">Early again</a>'
            b'<script type="application/ld+json">{"@type":"Organization","name":"X"}</script>'
            b'<p>Words after the cut</p></footer></body></html>')
BIG = BIG_HEAD + b'x' * (2_100_000 - len(BIG_HEAD) - len(BIG_TAIL)) + BIG_TAIL
HOME = b'''<!doctype html><html><head><title>Home</title></head><body><h1>Home</h1>
<a href="/about">About</a> <a href="/c0">Chain</a> <a href="/long0">Long</a> <a href="/loop1">Loop</a>
<a href="/big">Big</a> <a href="/oc">Clicks</a> <a href="/key">Key</a>
</body></html>'''
OC = b'''<!doctype html><html><head><title>Clicks</title></head><body><h1>Clicks</h1>
<button onclick="location.href='/btn-only'">Go</button><span onclick="location.href='/span-only'">Go</span>
<div data-href="/data-only">Card</div><button value="/value-only">Pick</button>
<input type="text" value="/not-navigation"><a href="/real" onclick="location.href='/real'">Real</a>
<div data-url="/wp-content/uploads/2026/photo.jpg">img</div><form data-url="/wp-json/cf7/v1/feedback"></form>
</body></html>'''


FAKE_KEY = 'sk_live_' + 'T3st0nlyF4k3' * 2                  # never a real key
KEY = (f'<!doctype html><html><head><title>Key</title></head><body><h1>Key</h1><p>Token {FAKE_KEY}</p>'
       f'<script>var k = "{FAKE_KEY}";</script><a href="/api-docs?key={FAKE_KEY}">docs</a></body></html>').encode()


class H(http.server.BaseHTTPRequestHandler):
    robots_mode = 'ok'          # ok | 503-then-200
    robots_hits = 0

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', loc=None):
        self.send_response(code)
        if loc:
            self.send_header('Location', loc)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/robots.txt':
            H.robots_hits += 1
            if H.robots_mode == '503-then-200' and H.robots_hits == 1:
                return self.send(503, b'busy', 'text/plain')
            return self.send(200, b'User-agent: *\nAllow: /\n', 'text/plain')
        if p == '/sitemap.xml' or p == '/sitemap_index.xml':
            return self.send(404, b'no')
        m = re.fullmatch(r'/(c|long|loop)(\d+)', p)
        if m:
            kind, n = m.group(1), int(m.group(2))
            if kind == 'loop':
                return self.send(301, loc='/loop2' if n == 1 else '/loop1')
            last = 12 if kind == 'c' else 30
            if n < last:
                return self.send(301, loc=f'/{kind}{n + 1}')
            return self.send(200, f'<!doctype html><html><head><title>{kind} end</title></head><body><h1>End</h1>'
                                  f'</body></html>'.encode())
        if p == '/about':
            return self.send(301, loc='/about/')
        body = {'/': HOME, '/big': BIG, '/oc': OC, '/key': KEY}.get(p)
        if body is None:
            body = f'<!doctype html><html><head><title>{p}</title></head><body><h1>{p}</h1></body></html>'.encode()
        return self.send(200, body)


class _TS(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


def crawl_local(out, port, *flags, env=None):
    r = subprocess.run([PY, os.path.join(ROOT, 'full-extract.py'), f'http://127.0.0.1:{port}/', '--out', out,
                        '--no-reuse', *flags], capture_output=True, text=True, env=dict(ENV, **(env or {})),
                       stdin=subprocess.DEVNULL, timeout=300)
    assert r.returncode == 0, r.stderr[-3000:]
    return crawl_io.load_crawl(out)


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.makedirs(OUT, exist_ok=True)
        H.robots_mode, H.robots_hits = 'ok', 0
        cls.aio = cls.crawl('aio')
        cls.curl = cls.crawl('curl', '--curl')

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    @classmethod
    def crawl(cls, name, *flags):
        d = crawl_local(os.path.join(OUT, f'{name}-full.json'), cls.port, *flags)
        return d, {p['url'].split(str(cls.port))[1]: p for p in d['pages']}

    def test_schema_and_limits(self):
        d, _ = self.aio
        self.assertEqual(d['extract_schema'], 9)
        self.assertEqual(d['transport']['max_redirects'], 25)

    def check_rows(self, rows, curl):
        # a 12-hop chain now reaches its page (aiohttp's default limit of 10 made it an error)
        c0 = rows['/c0']
        self.assertEqual((c0['status'], c0['redirected'], c0['redirect_hops_n']), (200, True, 12))
        self.assertIsNone(c0.get('fetch_error'))
        lg = rows['/long0']
        if curl:     # curl stops at --max-redirs with the last 3xx as the answer (old row shape kept)
            self.assertEqual((lg['status'], lg['redirected'], lg['redirect_hops_n']), (301, True, 25))
        else:
            self.assertIsNone(lg['status'])
            self.assertIn('too many redirects (25 hops)', lg['fetch_error'])
            self.assertEqual((lg['redirected'], lg['redirect_hops'], lg['redirect_hops_n']), (False, None, 25))
        self.assertEqual(rows['/']['redirect_hops_n'], 0)
        # header and body bytes, and what lies past the cut
        big = rows['/big']
        self.assertEqual(big['body_bytes_raw'], 2_100_000)
        self.assertTrue(150 < big['header_bytes'] < 400, big['header_bytes'])
        pc = big['past_cut']
        self.assertEqual(pc['cut_at'], 2_000_000 - big['header_bytes'])
        self.assertEqual(pc['links_n'], 2)
        self.assertEqual(pc['links_only_here_n'], 1)                 # /early is linked before the cut too
        self.assertTrue(pc['links'][0].endswith('/tail-only'))
        self.assertEqual(pc['jsonld_n'], 1)
        self.assertGreaterEqual(pc['words'], 4)                     # the inline data cut in half is not words
        self.assertLess(pc['words'], 20)
        self.assertFalse(pc['head_close'])
        self.assertEqual(pc['scripts_n'], 2)                         # the data script cut in half, the JSON-LD
        self.assertIsNone(rows['/']['past_cut'])
        self.assertTrue(rows['/']['header_bytes'] > 0)
        # element names and the data-href / value addresses
        oc = rows['/oc']
        self.assertEqual(oc['onclick_nav_n'], 2)
        self.assertEqual([(o['tag'], o['target']) for o in oc['onclick_nav']], [('button', '/btn-only'),
                                                                               ('span', '/span-only')])
        self.assertEqual([(o['tag'], o['attr'], o['target']) for o in oc['click_attr_urls']],
                         [('div', 'data-href', '/data-only'), ('button', 'value', '/value-only')])
        self.assertEqual(oc['click_attr_urls_n'], 2)                 # the text input's value is not navigation
        # addresses that are not pages are kept apart, never as click targets
        self.assertEqual([o['target'] for o in oc['click_attr_other']],
                         ['/wp-content/uploads/2026/photo.jpg', '/wp-json/cf7/v1/feedback'])
        self.assertEqual(oc['click_attr_other_n'], 2)

    def test_aiohttp_rows(self):
        self.check_rows(self.aio[1], curl=False)

    def test_curl_rows(self):
        self.assertTrue(self.curl[0]['transport']['curl'])
        self.check_rows(self.curl[1], curl=True)

    # ---- robots.txt answers (an error on every try: tests/test_robots.py) ---------------------------------
    def test_robots_one_answer_on_a_healthy_site(self):
        ra = self.aio[0]['robots_attempts']
        self.assertEqual([a['status'] for a in ra], [200])
        self.assertRegex(ra[0]['at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_robots_error_is_asked_again(self):
        H.robots_mode, H.robots_hits = '503-then-200', 0
        try:
            d, _ = self.crawl('robots503')
        finally:
            H.robots_mode = 'ok'
        self.assertEqual([a['status'] for a in d['robots_attempts']], [503, 200])
        self.assertEqual(d['robots_txt']['status'], 200)

    def test_loops_stop_when_an_address_repeats(self):
        """No cookies are kept, so an address that redirects a second time is a loop: 3 requests, not 25."""
        lp = self.aio[1]['/loop1']
        self.assertIsNone(lp['status'])
        self.assertEqual([h['url'].split(str(self.port))[1] for h in lp['loop_hops']], ['/loop1', '/loop2', '/loop1'])
        lc = self.curl[1]['/loop1']                  # curl's row shape: the last 3xx is the answer
        self.assertEqual((lc['status'], lc['redirect_hops_n']), (301, 2))
        self.assertTrue(lc['final_url'].endswith('/loop1'))

    def test_credentials_are_masked_everywhere(self):
        for d, rows in (self.aio, self.curl):
            blob = json.dumps(d)
            self.assertNotIn(FAKE_KEY, blob)
            self.assertIn('sk_live_\u2026 (length', json.dumps(d, ensure_ascii=False))
            self.assertEqual(rows['/key']['secrets'][0]['kind'], 'Stripe secret key')
            self.assertGreaterEqual(d['stage_counters'].get('stage1.credential', 0), 1)    # its address: never requested
        with open(os.path.join(OUT, 'aio-full.json'), encoding='utf-8') as f:
            self.assertNotIn(FAKE_KEY, f.read())
        import b4_scrub
        self.assertNotIn(FAKE_KEY, json.dumps(b4_scrub.scrub({'t': 'x ' + FAKE_KEY})))


if __name__ == '__main__':
    unittest.main(verbosity=2)
