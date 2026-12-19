#!/usr/bin/env python3
"""Who is read with a broken certificate: the audited site, and nobody else. Run: python3 -I tests/test_audited_certificates.py

run-full-audit.sh and run-lane.sh name the audited site for every tool they start (CRAWL_AUDITED_URL), and every opener
of audit-checks.py verifies other hosts. Uses the local HTTPS server and CONNECT proxy of test_certificates.py (a
throw-away self-signed certificate): audited.example is the site, serpapi.com stands for any other host. No outside host
is contacted. Writes only under tests/_out/audited-cert/."""
import json, os, re, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, '_out', 'audited-cert')
sys.path.insert(0, HERE)
import test_certificates as T

SITE = 'https://audited.example'
HOME = f'<html><head><title>Home</title></head><body><h1>Home</h1><a href="https://serpapi.com/old">our old name</a></body></html>'


class Pages(T.Site):
    def do_GET(self):
        host, path = self.headers.get('Host') or '', self.path.split('?')[0]
        base = f'https://{host}'
        answer = {'/robots.txt': f'User-agent: *\nDisallow:\nSitemap: {base}/sitemap.xml\n',
                  '/sitemap.xml': '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(
                      f'<url><loc>{base}/{p}</loc></url>' for p in ('', 'one', 'two', 'three')) + '</urlset>'}.get(path, HOME)
        T.HITS.append((host, path))
        self.send_response(200)
        self.send_header('Content-Type', {'/robots.txt': 'text/plain', '/sitemap.xml': 'application/xml'}.get(path, 'text/html'))
        self.send_header('Content-Length', str(len(answer)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(answer.encode())


def setUpModule():
    T.Site = Pages
    os.makedirs(OUT, exist_ok=True)
    T.OUT = OUT                      # its own certificate: test_certificates.py may run at the same time
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


class AuditChecks(unittest.TestCase):
    def _run(self, **kw):
        crawl = os.path.join(OUT, 'acme-full.json')
        row = lambda p, **x: dict({'url': SITE + p, 'final_url': SITE + p, 'status': 200, 'redirected': False, 'content_type': 'text/html',
                                   'title': 'Page ' + p, 'canonical': SITE + p, 'word_count': 300, 'heading_counts': {'h1': 1},
                                   'internal_links': [], 'jsonld_types': []}, **x)
        with open(crawl, 'w') as f:
            json.dump({'site': 'audited.example', 'seed': SITE + '/', 'pages': [row('/', canonical=SITE + '/home'), row('/auth/signin')]}, f)
        T.HITS.clear(); T.TUNNELS.clear()
        # the proxy is set inside the process, not by CRAWL_PROXY: that also switches to curl, which verifies every host
        tool = os.path.join(ROOT, 'audit-checks.py')
        prog = (f'import sys, runpy; sys.path.insert(0, {ROOT!r}); import crawl_transport as tx; tx.PROXY = {T.PROXY!r}; tx.install()\n'
                f'sys.argv = [{tool!r}, {crawl!r}]; runpy.run_path({tool!r}, run_name="__main__")')
        r = subprocess.run([T.PY, '-c', prog], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=250, env=T.env(**kw))
        self.assertNotIn('Traceback', r.stderr, r.stderr[-2000:])
        return r.stdout, {h for h, _ in T.HITS}

    def test_the_site_is_read_and_another_host_is_refused(self):
        out, hosts = self._run()
        self.assertIn('audited.example', hosts)
        self.assertRegex(out, r'sitemap URLs: 4')
        self.assertIn('serpapi.com:443', T.TUNNELS, 'control: check 20 must have tried the other host')
        self.assertNotIn('serpapi.com', hosts, 'a host with an untrusted certificate received a request')

    def test_control_a_trusted_certificate_is_read(self):
        self.assertIn('serpapi.com', self._run(SSL_CERT_FILE=T.CERT)[1])

    def test_no_opener_turns_verification_off_by_itself(self):
        with open(os.path.join(ROOT, 'audit-checks.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertEqual(src.count('CERT_NONE'), 1)            # the one in _SiteHTTPS, behind is_audited()
        self.assertIn('if _tx.is_audited(req.full_url):', src)
        openers = re.findall(r'build_opener\(([^)]*)\)', src)
        self.assertEqual([o for o in openers if o and '_SiteHTTPS' not in o and o != '*_handlers'], [])


class Runners(unittest.TestCase):
    """The runners name the audited site, so every tool they start knows which host is exempt."""
    def _tool(self, name, text):
        p = os.path.join(OUT, name)
        with open(p, 'w') as f: f.write('#!/usr/bin/env bash\n' + text)
        os.chmod(p, 0o755)
        return p

    def _env(self, **kw):
        return T.env(KIT_WORK=os.path.join(OUT, 'work'), REPORTS_DIR=os.path.join(OUT, 'reports'), AUDIT_MIN_FREE_GB='0', **kw)

    def test_run_full_audit_names_the_site(self):
        rec = os.path.join(OUT, 'named.txt')
        open(rec, 'w').close()
        py = self._tool('fake-python.sh', 'case "$*" in *full-extract.py*) echo "$CRAWL_AUDITED_URL" >> "$RECORD" ;; esac\n')
        chrome = self._tool('fake-chrome.sh', 'true\n')
        subprocess.run(['bash', os.path.join(ROOT, 'run-full-audit.sh'), SITE + '/', 'named', 'Example'], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=120, env=self._env(PY=py, CHROME_BIN=chrome, RECORD=rec))
        with open(rec) as f:
            self.assertEqual(f.read().split(), [SITE + '/'])

    def test_run_lane_reads_the_sitemap_of_a_site_with_a_broken_certificate(self):
        fake = self._tool('fake-audit.sh', 'echo "PAGES: ${*:4}"\n')
        site = f'https://127.0.0.1:{T.PORT}'
        r = subprocess.run(['bash', os.path.join(ROOT, 'run-lane.sh'), '--one', f'lane|{site}/|Example|'], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=120, env=self._env(QUEUE_AUDIT_CMD=fake, QUEUE_DIR=os.path.join(OUT, 'q'),
                                                                                   AUDIT_CASE_ROOT=os.path.join(OUT, 'cases')))
        with open(re.search(r'log=(\S+)', r.stdout).group(1)) as f:
            self.assertIn(f'PAGES: {site}/two', f.read())


if __name__ == '__main__':
    unittest.main(verbosity=1)
