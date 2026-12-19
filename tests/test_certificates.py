#!/usr/bin/env python3
"""Certificates are verified for every host except the audited site itself. Run: python3 -I tests/test_certificates.py

One local HTTPS server with a throw-away self-signed certificate answers under several names: 127.0.0.1 is the
audited site, localhost another host, and a local CONNECT proxy brings serpapi.com and audited.example to it. A host
that is refused must never have received a request (above all not one with a search key in its address); the control
runs trust the same certificate (SSL_CERT_FILE) and do receive it. No outside host is contacted. Output goes to
tests/_out/certificates/ (overwritten)."""
import http.server, json, os, select, socket, socketserver, ssl, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'certificates')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
KEY = 'test-search-key'
HITS, TUNNELS = [], []          # (Host header, path) of every request; every CONNECT target


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        HITS.append((self.headers.get('Host') or '', self.path))
        path, loc, ct = self.path.split('?')[0], None, 'text/html'
        if path == '/robots.txt':
            body, ct = 'User-agent: *\nDisallow:\n', 'text/plain'
        elif path == '/search.json':
            body, ct = json.dumps({'search_information': {'total_results': 7}, 'organic_results': []}), 'application/json'
        elif path == '/leave':
            body, loc = '', f'https://localhost:{PORT}/elsewhere'
        else:
            body = (f'<!doctype html><html><head><title>Page</title></head><body><h1>Page</h1><a href="/leave">leave</a>'
                    f'<a href="https://localhost:{PORT}/ext">other site</a></body></html>')
        self.send_response(302 if loc else 200)
        if loc:
            self.send_header('Location', loc)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body.encode())


class Proxy(http.server.BaseHTTPRequestHandler):
    """CONNECT only; every target is brought to the local HTTPS server."""
    def log_message(self, *a):
        pass

    def do_CONNECT(self):
        TUNNELS.append(self.path)
        up = socket.create_connection(('127.0.0.1', PORT))
        self.send_response(200, 'Connection established')
        self.end_headers()
        pair = [self.connection, up]
        while True:
            for s in select.select(pair, [], [], 20)[0]:
                try:
                    data = s.recv(65536)
                except ConnectionError:           # a refused certificate ends the tunnel
                    data = b''
                if not data:
                    up.close()
                    return
                pair[1 - pair.index(s)].sendall(data)


class TLSServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass                                     # refused handshakes are the point of this file


def setUpModule():
    global SRV, PRX, PORT, CERT, PROXY
    os.makedirs(OUT, exist_ok=True)
    CERT, key = os.path.join(OUT, 'cert.pem'), os.path.join(OUT, 'key.pem')
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-keyout', key, '-out', CERT,
                    '-subj', '/CN=localhost', '-addext',
                    'subjectAltName=DNS:localhost,DNS:serpapi.com,DNS:audited.example,IP:127.0.0.1'],
                   check=True, capture_output=True, timeout=60)
    SRV = TLSServer(('127.0.0.1', 0), Site)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT, key)
    SRV.socket = ctx.wrap_socket(SRV.socket, server_side=True, do_handshake_on_connect=False)
    PRX = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Proxy)
    PORT, PROXY = SRV.server_address[1], f'http://127.0.0.1:{PRX.server_address[1]}'
    for s in (SRV, PRX):
        threading.Thread(target=s.serve_forever, daemon=True).start()


def tearDownModule():
    for s in (SRV, PRX):
        s.shutdown()
        s.server_close()


def env(**kw):
    e = {k: v for k, v in os.environ.items() if not k.startswith(('CRAWL_', 'CHECK_', 'SERP', 'SSL_', 'KIT_'))
         and k.lower() not in ('http_proxy', 'https_proxy')}
    e.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', CRAWL_DELAY='0', CRAWL_ROBOTS_RETRY_S='0.1')
    e.update(kw)
    return e


def py(code, *args, **kw):
    """Run code with crawl_transport as tx; -> its last printed line as JSON."""
    HITS.clear(); TUNNELS.clear()
    r = subprocess.run([PY, '-c', f'import sys, json; sys.path.insert(0, {ROOT!r}); import crawl_transport as tx\n' + code, *args],
                       capture_output=True, text=True, env=env(**kw), stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


REQ = ('r = tx.request(sys.argv[1], follow=True)\n'
       'print(json.dumps([r["status"], r["error"], r["final_url"]]))')


class Transport(unittest.TestCase):
    def test_only_the_audited_site_is_read_with_a_bad_certificate(self):
        a, b = f'https://127.0.0.1:{PORT}/', f'https://localhost:{PORT}/'
        self.assertEqual(py(f'tx.set_audited({a!r})\n' + REQ, a)[0], 200)
        self.assertEqual(py(REQ, a, CRAWL_AUDITED_URL=a)[0], 200)
        for setup, url, kw in ((f'tx.set_audited({a!r})\n', b, {}), ('', a, {}), ('', a, {'CRAWL_AUDITED_URL': b})):
            st, err, _ = py(setup + REQ, url, **kw)         # another host; nobody named the site; another site named
            self.assertIsNone(st)
            self.assertTrue(err.startswith('certificate: '), err)
            self.assertEqual(HITS, [])

    def test_a_redirect_away_from_the_audited_site_is_verified(self):
        a = f'https://127.0.0.1:{PORT}/'
        st, err, final = py(f'tx.set_audited({a!r})\n' + REQ, a + 'leave')
        self.assertIsNone(st)
        self.assertTrue(err.startswith('certificate: '), err)
        self.assertEqual(final, f'https://localhost:{PORT}/elsewhere')
        self.assertEqual({h for h, _ in HITS}, {f'127.0.0.1:{PORT}'})

    def test_which_hosts_count_as_the_audited_site(self):
        got = py('tx.set_audited("https://www.example.com/x")\nprint(json.dumps([tx.is_audited(u) for u in sys.argv[1:]]))',
                 'https://example.com/', 'https://www.example.com/', 'https://shop.example.com/',
                 'https://badexample.com/', 'https://example.com.other.example/', 'https://serpapi.com/', 'https://archive.org/')
        self.assertEqual(got, [True, True, True, False, False, False, False])
        self.assertEqual(py('tx.set_audited("https://serpapi.com/")\nprint(json.dumps([tx.is_audited("https://serpapi.com/")]))'), [False])

    def test_through_the_proxy_too(self):
        site, api = 'https://audited.example/', 'https://serpapi.com/search.json?api_key=' + KEY
        named = f'tx.set_audited({site!r})\ntx.PROXY = {PROXY!r}\ntx.install()\n'
        self.assertEqual(py(named + REQ, site)[0], 200)                                # control: the tunnel works
        self.assertIn('audited.example:443', TUNNELS)
        st, err, _ = py(named + REQ, api)
        self.assertEqual((st, err.startswith('certificate: '), TUNNELS, HITS), (None, True, ['serpapi.com:443'], []))
        bare = ('import urllib.request\ntry:\n    urllib.request.urlopen(sys.argv[1], timeout=20); out = "read"\n'
                'except Exception as e:\n    out = tx.certificate_error(e)\nprint(json.dumps(out))')
        self.assertTrue(py(named + bare, api).startswith('certificate: '))             # a plain urlopen as well
        self.assertEqual((TUNNELS, HITS), (['serpapi.com:443'], []))
        st, err, _ = py(REQ, api, CRAWL_PROXY=PROXY)                                   # curl
        self.assertEqual((st, err.startswith('certificate: '), HITS), (None, True, []))


class SearchKey(unittest.TestCase):
    """The three tools that send SERPAPI_KEY, each run for real against an untrusted and a trusted certificate."""

    def tool(self, name, **kw):
        site = f'https://127.0.0.1:{PORT}'
        crawl = os.path.join(OUT, 'acme-full.json')
        with open(crawl, 'w') as f:
            json.dump({'site': '127.0.0.1', 'seed': site + '/', 'pages': [
                {'url': f'{site}{p}', 'final_url': f'{site}{p}', 'status': 200, 'internal_links': []}
                for p in ('/blog/page/2', '/blog/page/3')]}, f)
        if name == 'hack-scan.py':
            cmd = [PY, os.path.join(ROOT, name), crawl, site + '/']
        elif name == 'trap-scan.py':
            cmd = [PY, os.path.join(ROOT, name), crawl, site, os.path.join(OUT, 'trapscan.json')]
        else:                                    # its main part needs a browser; the lookup is run by itself
            cmd = [PY, '-c', f'import sys, importlib.util as u; sys.path.insert(0, {ROOT!r})\n'
                   f's = u.spec_from_file_location("f", {os.path.join(ROOT, name)!r}); m = u.module_from_spec(s)\n'
                   f's.loader.exec_module(m); m.index_check([{site + "/"!r}], [])']
        HITS.clear(); TUNNELS.clear()
        r = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=200,
                           env=env(SERPAPI_KEY=KEY, **kw))
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        self.assertNotIn(KEY, r.stdout + r.stderr)
        return r.stdout, [p for _, p in HITS if KEY in p]

    def test_no_key_over_an_untrusted_connection(self):
        base = f'https://localhost:{PORT}'
        for name in ('hack-scan.py', 'trap-scan.py', 'filter-url-scan.py'):
            with self.subTest(name):
                out, keyed = self.tool(name, SERPAPI_BASE=base)
                self.assertEqual(keyed, [])
                self.assertRegex(out, 'NO ESTIMATE RETURNED|TRAP-INDEX: .*error|INDEXED-PARAMS: UNKNOWN')
                self.assertNotIn('0 distinct', out)              # a refused lookup is never "none indexed"
                out, keyed = self.tool(name, SERPAPI_BASE=base, SSL_CERT_FILE=CERT)
                self.assertTrue(keyed, out[-1500:])              # control: a trusted certificate does get the key

    def test_key_never_goes_to_a_plain_http_base_or_the_proxy(self):
        code = 'try:\n    out = tx.search_api({"q": "x"}, "k")\nexcept Exception as e:\n    out = type(e).__name__\nprint(json.dumps(out))'
        for bad in ('http://search.example', 'ftp://localhost', 'localhost:1', f'http://127.0.0.1.nip.example:{PORT}'):
            self.assertEqual(py(code, SERPAPI_BASE=bad), 'ValueError', bad)
        got = py(code, SERPAPI_BASE=f'https://localhost:{PORT}', SSL_CERT_FILE=CERT, CRAWL_PROXY=PROXY, NO_PROXY='', no_proxy='')
        self.assertEqual(got['search_information']['total_results'], 7)
        self.assertEqual(TUNNELS, [])


class Crawl(unittest.TestCase):
    def test_site_is_read_and_other_hosts_are_verified(self):
        sys.path.insert(0, ROOT)
        import crawl_io
        out = os.path.join(OUT, 'site-full.json')
        for trusted in (False, True):
            with self.subTest(trusted=trusted):
                HITS.clear()
                r = subprocess.run([PY, os.path.join(ROOT, 'full-extract.py'), f'https://127.0.0.1:{PORT}/', '--out', out,
                                    '--no-reuse', '--check-external'], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                   timeout=120, env=env(**({'SSL_CERT_FILE': CERT} if trusted else {})))
                self.assertEqual(r.returncode, 0, r.stderr[-2000:])
                d = crawl_io.load_crawl(out)
                rows = {p['url'].split(str(PORT))[1]: p for p in d['pages']}
                ext = d['external_links'][0]
                other = [p for h, p in HITS if h.startswith('localhost')]
                self.assertEqual(rows['/']['status'], 200)
                self.assertIs(d['tls']['hosts'][0]['ok'], trusted)               # the TLS check says what was wrong
                if trusted:
                    self.assertEqual(ext['status'], 200)
                    self.assertEqual(rows['/leave']['status'], 200)
                    continue
                self.assertTrue(d['tls']['hosts'][0]['error'].startswith('certificate: '))
                self.assertEqual(other, [])
                self.assertIsNone(ext['status'])                                 # recorded as such, not a broken link
                self.assertTrue(ext['note'].startswith('certificate: '), ext)
                self.assertNotIn('/leave', rows)
                self.assertIn('certificate: ', d['robots_disallowed'][0]['reason'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
