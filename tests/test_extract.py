#!/usr/bin/env python3
"""Tests for the crawl (full-extract.py) and the shared definitions in crawl_transport.py.
Run: python3 -I tests/test_extract.py

Each test names the false finding it guards against. A local http.server fixture (started in setUpModule,
stopped in tearDownModule) records the raw request line of every hit, so a test can see exactly what the
crawler sent. Nothing here touches a real site. Output files are overwritten in place under
tests/_out/extract/ (nothing is deleted)."""
import http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'extract')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import crawl_io  # noqa: E402

SEEN = []          # (method, raw request target) for every request the fixture server received
COOKIES = []       # the Cookie header of every request (None = not sent)
RICH = '''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Rich</title>
<link rel="canonical" href="/rich"><link rel="alternate" hreflang="fr" href="/fr"><meta property="og:title" content="R">
<script type="application/ld+json">{"@graph":[{"@type":"Dentist","address":{"streetAddress":"1 Main St"},"dateModified":"2026-01-02"}]}</script>
</head><body><header><a href="/">Home</a></header><main><h1>Rich</h1><a href=" /sp aced ">Spaced</a>
<a href="javascript:void(0)">js</a><a href="#nowhere">jump</a><a href="/img-link"><img src="/i.png" alt="Alt text"></a>
<p>Some words for the reader.</p><img src="/no-alt.png"><img src="/decor.png" alt=""></main>
<footer>Copyright 2020-2026</footer></body></html>'''
PORT = None
SRV = None

def H(path=''):
    return f'http://127.0.0.1:{PORT}{path}'

def _html(title='Page', robots=None, body='Hello world text.'):
    m = f'<meta name="robots" content="{robots}">' if robots is not None else ''
    t = f'<title>{title}</title>' if title is not None else ''
    return f'<!doctype html><html><head>{t}{m}</head><body><h1>x</h1><p>{body}</p></body></html>'

def _home():
    links = ['/terms-%26-conditions', '/a%7Eb', '/old', '/xr2', '/none-meta', '/upper', '/maxprev',
             '/doc.pdf', '/nt', '/scoped-news', '/lang', '/rich']
    a = ''.join(f'<a href="{l}">{l}</a>' for l in links)
    a += f'<a href="http://localhost:{PORT}/ext-%26-x">ext</a>'
    return f'<!doctype html><html><head><title>Home</title></head><body><h1>Home</h1>{a}</body></html>'

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a):
        pass
    def _send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=()):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)
    def do_HEAD(self):
        self.do_GET()
    def do_GET(self):
        p = self.path
        SEEN.append((self.command, p))
        COOKIES.append(self.headers.get('Cookie'))
        h = lambda s: s.encode()
        if p == '/':
            return self._send(200, h(_home()))
        if p == '/terms-%26-conditions':
            return self._send(200, h(_html('Terms')))
        if p in ('/a%7Eb', '/a~b'):                       # RFC 3986: %7E and ~ are the same URI
            return self._send(200, h(_html('Tilde')))
        if p == '/old':
            return self._send(301, b'', headers=[('Location', '/new')])
        if p == '/new':
            return self._send(200, h(_html('New')))
        if p == '/xr2':                                   # two X-Robots-Tag headers
            return self._send(200, h(_html('Two headers')),
                              headers=[('X-Robots-Tag', 'max-image-preview:large'), ('X-Robots-Tag', 'noindex')])
        if p == '/none-meta':
            return self._send(200, h(_html('None', robots='none')))
        if p == '/upper':
            return self._send(200, h(_html('Upper', robots='NOINDEX, nofollow')))
        if p == '/maxprev':
            return self._send(200, h(_html('Maxprev', robots='max-image-preview:none')))
        if p == '/scoped-news':
            return self._send(200, h(_html('Scoped', robots='index, follow')))
        if p == '/doc.pdf':
            return self._send(200, b'%PDF-1.4 fake', ctype='application/pdf', headers=[('X-Robots-Tag', 'noindex')])
        if p == '/nt':
            return self._send(200, h(_html(title=None)))
        if p == '/lang':                                  # sets a language cookie (see the cookie test)
            return self._send(200, h(_html('Lang')), headers=[('Set-Cookie', 'lang=fr; Path=/')])
        if p == '/rich':
            return self._send(200, h(RICH), headers=[('Link', '<http://127.0.0.1/canon>; rel="canonical"'),
                                                     ('Strict-Transport-Security', 'max-age=300')])
        if p.startswith('/ext-'):
            return self._send(200, h(_html('Ext')))
        return self._send(404, h(_html('Not found')))

class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

def setUpModule():
    global SRV, PORT
    os.makedirs(OUT, exist_ok=True)
    SRV = _TS(('127.0.0.1', 0), Handler)
    PORT = SRV.server_address[1]
    threading.Thread(target=SRV.serve_forever, daemon=True).start()

def tearDownModule():
    if SRV:
        SRV.shutdown()
        SRV.server_close()

def crawl(name, curl=False, extra=()):
    out = os.path.join(OUT, f'{name}-full.json')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CRAWL_', 'CHECK_'))
           and k.lower() not in ('http_proxy', 'https_proxy')}
    env.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', CRAWL_DELAY='0')
    if curl:
        env['CRAWL_CURL'] = '1'
    SEEN.clear(); COOKIES.clear()
    r = subprocess.run([PY, os.path.join(ROOT, 'full-extract.py'), H('/'), '--out', out, *extra],
                       capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=240)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    d = crawl_io.load_crawl(out)
    rows = {}
    for p in d['pages']:
        rows[p['url'].replace(H(), '') or '/'] = p
    return d, rows, list(SEEN)


# ------------------------------------------------------------------ full-extract (aiohttp + curl)
class ExtractAiohttp(unittest.TestCase):
    CURL = False
    @classmethod
    def setUpClass(cls):
        cls.d, cls.rows, cls.seen = crawl('fx-curl' if cls.CURL else 'fx-aiohttp', curl=cls.CURL,
                                          extra=('--check-external', '--no-reuse'))
        cls.cookies = list(COOKIES)

    def test_client_percent26_path_sent_encoded(self):
        """A client site 2026-10-14: /terms-%26-conditions was requested as /terms-&-conditions (false 404)."""
        self.assertIn(('GET', '/terms-%26-conditions'), self.seen)
        self.assertNotIn(('GET', '/terms-&-conditions'), self.seen)
        self.assertEqual(self.rows['/terms-%26-conditions']['status'], 200)

    def test_encoding_only_difference_is_not_a_redirect(self):
        """A client site, 60 rows: a 200 page whose URL differs only in percent-encoding was marked redirected."""
        for path in ('/a%7Eb', '/terms-%26-conditions'):
            row = self.rows[path]
            self.assertEqual(row['status'], 200, path)
            self.assertIs(row['redirected'], False, path)
            self.assertEqual(row.get('redirect_hops'), [], path)   # recorded: zero hops

    def test_real_redirect_keeps_hop_list(self):
        row = self.rows['/old']
        self.assertIs(row['redirected'], True)
        self.assertTrue(row['final_url'].endswith('/new'))
        hops = row.get('redirect_hops')
        self.assertIsInstance(hops, list)
        self.assertEqual([h['status'] for h in hops], [301])
        self.assertTrue(hops[0]['url'].endswith('/old'))

    def test_every_xrobots_header_kept(self):
        row = self.rows['/xr2']
        self.assertEqual(row.get('xrobots_headers'), ['max-image-preview:large', 'noindex'])
        self.assertIs(row['indexable'], False)
        self.assertIs(row.get('noindex'), True)

    def test_none_and_upper_case_mean_noindex(self):
        """A client site: 7 rows with robots=none were stored indexable:true."""
        self.assertIs(self.rows['/none-meta']['indexable'], False)
        self.assertIs(self.rows['/upper']['indexable'], False)
        self.assertIs(self.rows['/maxprev']['indexable'], True)       # max-image-preview:none is not noindex
        self.assertIs(self.rows['/scoped-news']['indexable'], True)

    def test_pdf_xrobots_header_recorded(self):
        row = self.rows['/doc.pdf']
        self.assertEqual(row.get('xrobots_headers'), ['noindex'])
        self.assertIs(row.get('noindex'), True)

    def test_external_head_sent_encoded(self):
        self.assertIn(('HEAD', '/ext-%26-x'), self.seen)
        self.assertEqual([x['status'] for x in self.d['external_links']], [200])

    def test_no_cookie_is_ever_sent_back(self):
        """A language cookie kept from one page made every later address redirect into that language."""
        self.assertIn(('GET', '/lang'), self.seen)
        self.assertEqual([c for c in self.cookies if c], [])

    def test_the_field_groups_are_filled(self):
        r = self.rows['/rich']
        self.assertEqual(self.d['extract_schema'], 9)
        self.assertEqual(r['canonical_all'], ['/rich'])
        self.assertEqual(r['hreflang'], [{'lang': 'fr', 'href': '/fr'}])
        self.assertEqual(r['link_header_canonical'], ['http://127.0.0.1/canon'])
        self.assertEqual(r['resp_headers']['strict-transport-security'], 'max-age=300')
        self.assertEqual((r['jsonld_types'], r['jsonld_street_address'], r['jsonld_date_modified']),
                         (['Dentist'], True, ['2026-01-02']))
        self.assertEqual((r['images_total'], r['images_missing_alt']), (3, 1))      # alt="" is not missing
        self.assertEqual(r['copyright_years'], [2026])
        self.assertEqual(r['href_odd_n'], {'whitespace': 1, 'javascript': 1})
        self.assertEqual(r['fragment_links'], {'n': 1, 'missing': ['nowhere']})
        self.assertEqual(r['social_meta'], [{'attr': 'property', 'key': 'og:title', 'content': 'R'}])
        links = {l['href'].replace(H(), ''): l for l in r['internal_links']}
        self.assertEqual(links['/']['pos'], 'header')
        self.assertEqual(links['/sp%20aced']['pos'], 'body')
        self.assertEqual(links['/img-link']['img_alt'], 'Alt text')
        self.assertNotIn('b7_error', r)
        self.assertNotIn('limits_error', r)


class ExtractCurl(ExtractAiohttp):
    """Same controls on the curl fallback path (CRAWL_CURL=1): it hard-coded xrobots ""."""
    CURL = True


# ------------------------------------------------------------------ shared definitions
class NoindexDefinition(unittest.TestCase):
    CASES = [('noindex', True), ('NOINDEX, nofollow', True), ('none', True), ('None', True),
             ('index, follow', False), ('max-image-preview:none', False), ('max-image-preview: none, index', False),
             ('googlebot: noindex', True), ('nofollow', False), ('', False), ('noindex,nofollow', True),
             ('noimageindex', False), ('unavailable_after: 2026-01-01', False)]

    def test_one_definition_crawl_transport(self):
        import crawl_transport as tx
        for v, want in self.CASES:
            self.assertIs(tx.robots_noindex(v), want, v)
        self.assertIs(tx.robots_noindex(['max-image-preview:large', 'noindex']), True)



class UrlKey(unittest.TestCase):
    def test_url_equivalence(self):
        import crawl_transport as tx
        self.assertTrue(tx.same_url('https://EXAMPLE.com:443/a%7Eb', 'https://example.com/a~b'))
        self.assertTrue(tx.same_url('http://x.com/a%2f', 'http://x.com/a%2F'))
        self.assertFalse(tx.same_url('http://x.com/a-%26-b', 'http://x.com/a-&-b'))
        self.assertFalse(tx.same_url('http://x.com/a/b', 'http://x.com/a%2Fb'))
        self.assertFalse(tx.same_url('http://x.com/a', 'http://x.com/a/'))


class PageSource(unittest.TestCase):
    def test_link_sources_are_real_pages(self):
        """WordPress like-button requests were counted as "linked from" pages."""
        import crawl_transport as tx
        for u in ['https://x.com/wp-admin/admin-ajax.php?action=process_simple_like&post_id=1',
                  'https://x.com/wp-login.php', 'https://x.com/wp-admin/edit.php', 'https://x.com/wp-json/wp/v2/posts',
                  'https://x.com/xmlrpc.php', 'https://x.com/cdn-cgi/l/email-protection', 'https://x.com/?action=like',
                  'https://x.com/a/?p=1&action=x', 'https://x.com/logo.png', 'https://x.com/s.css?v=2', 'https://x.com/f.pdf']:
            self.assertFalse(tx.is_page_source(u), u)
            self.assertFalse(tx.is_real_page(u), u)
        for u in ['https://x.com/', 'https://x.com/blog/post/', 'https://x.com/?page=2', 'https://x.com/transaction-fees/',
                  'https://x.com/actions/']:
            self.assertTrue(tx.is_page_source(u), u)

    def test_crawl_quality_tells_a_failing_site_from_a_block(self):
        import crawl_transport as tx
        ok = {'url': 'https://x.com/', 'status': 200, 'title': 'T', 'word_count': 300}
        rows = [ok, dict(ok, status=403), dict(ok, status=503, title='Just a moment...'), dict(ok, status=503, title='Error')]
        self.assertEqual(tx.crawl_quality(rows), {'real': 1, 'blocked': 2, 'server_error': 1, 'total': 4})


class SiteIdentity(unittest.TestCase):
    def test_type_host_and_hidden_pages(self):
        import site_identity as si
        home = {'url': 'https://example.com/', 'final_url': 'https://www.example.com/', 'status': 200,
                'canonical': 'https://www.example.com/', 'title': 'Pest control in Phoenix, AZ', 'jsonld_types': []}
        crawl = lambda **kw: {'seed': 'https://example.com/', 'pages': [dict(home, **kw)]}
        self.assertEqual(si.site_type(crawl())[0], 'local')
        self.assertEqual(si.site_type(crawl(jsonld_types=['Dentist'], title=''))[0], 'local')
        self.assertEqual(si.site_type(crawl(jsonld_types=['SoftwareApplication'], title=''))[0], 'not_local')
        self.assertEqual(si.site_type(crawl(jsonld_types=['Dentist', 'SoftwareApplication']))[0], 'unknown')
        self.assertEqual(si.site_type(crawl(jsonld_types=['Organization'], title='', jsonld_street_address=False))[0], 'unknown')
        self.assertEqual(si.canonical_host(crawl())[0], 'www.example.com')
        for u in ('https://example.com/login', 'https://example.com/cart/', 'https://example.com/?s=x'):
            self.assertTrue(si.is_hidden_on_purpose(u), u)
        self.assertFalse(si.is_hidden_on_purpose('https://example.com/store/'))
        self.assertTrue(si.is_fiction_phone('(212) 555-0123'))
        self.assertFalse(si.is_fiction_phone('(212) 555-0200'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
