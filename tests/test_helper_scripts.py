#!/usr/bin/env python3
"""cms/wordpress.py, filter-url-scan.py (index lookup), trace-errors.py, content-attribution.py, and one rule for the
whole kit: it always says who it is. Run: python3 -I tests/test_helper_scripts.py
Synthetic data and servers on 127.0.0.1 only. Writes only under tests/_out/helpers/."""
import gzip, http.server, json, os, re, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, '_out', 'helpers')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_PROXY', 'CRAWL_UA', 'CRAWL_CURL', 'CRAWL_CURL_SSH', 'http_proxy',
       'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'SERPAPI_KEY', 'SERP_API_KEY', 'SERPAPI_BASE')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
KIT = 'GrokBot-SiteAudit'


class Site:
    """Loopback server. routes: path (without the query) -> (status, headers, body). Records every user agent."""
    def __init__(self, routes):
        self.agents, self.methods, outer = [], [], self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _go(self):
                outer.agents.append(self.headers.get('User-Agent') or ''); outer.methods.append(self.command)
                st, hd, body = routes.get(self.path.split('?')[0], (404, {}, b'<title>Not found</title>'))
                self.send_response(st)
                for k, v in hd.items(): self.send_header(k, v)
                self.send_header('Content-Length', str(len(body))); self.end_headers()
                if self.command != 'HEAD': self.wfile.write(body)
            do_GET = do_HEAD = do_POST = _go
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.srv.server_address[1]}'
    def __enter__(self): return self
    def __exit__(self, *a): self.srv.shutdown(); self.srv.server_close()


def run(args, **env):
    return subprocess.run(args, env=dict(ENV, **env), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=280, cwd=ROOT)


def crawl_file(name, pages, site='wp.test'):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, f'{name}-full.json')
    with open(p, 'w') as f: json.dump({'site': site, 'seed': f'https://{site}/', 'pages': pages}, f)
    return p


class WordPressUserList(unittest.TestCase):
    """Three outcomes: exposed, refused with proof, not measured. A refused probe once read as "ok"."""
    def _w3(self, name, answer):
        with Site({'/wp-json/wp/v2/users': answer}) as s:
            r = run([PY, 'cms/wordpress.py', crawl_file(name, [{'url': s.base + '/', 'status': 200}]), s.base])
        self.assertNotIn('Traceback', r.stderr, r.stderr[-1500:])
        self.assertNotIn('POST', s.methods)
        self.assertTrue(s.agents and all(KIT in a for a in s.agents), s.agents[:3])
        return r.stdout[r.stdout.find('W3.'):]

    def test_a_challenge_is_not_measured(self):
        out = self._w3('wp-challenge', (403, {'Content-Type': 'text/html', 'cf-mitigated': 'challenge'}, b'<title>Just a moment...</title>'))
        self.assertIn('UNKNOWN — REST user list NOT MEASURED', out)
        self.assertNotIn('ok — REST user list', out)

    def test_wordpress_own_refusal_is_ok(self):
        out = self._w3('wp-refused', (401, {'Content-Type': 'application/json'}, b'{"code":"rest_user_cannot_view","message":"no"}'))
        self.assertIn('ok — REST user list refused by WordPress itself', out)

    def test_a_public_list_is_flagged(self):
        users = json.dumps([{'id': i, 'slug': n} for i, n in enumerate(('anna', 'ben'))]).encode()
        self.assertIn('lists 2 user account(s) to anyone: anna, ben', self._w3('wp-open', (200, {'Content-Type': 'application/json'}, users)))


class IndexLookup(unittest.TestCase):
    KEY = 'made-up'
    def _lookup(self, answer):
        prog = ("import runpy,sys; sys.argv=['x']; g=runpy.run_path('filter-url-scan.py', run_name='fs'); "
                "g['index_check'](['https://shop.test/'], [])")
        with Site({'/search.json': answer}) as s:
            r = run([PY, '-c', prog], SERPAPI_BASE=s.base, SERPAPI_KEY=self.KEY)
        self.assertNotIn(self.KEY, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_a_refused_lookup_is_unknown_never_zero(self):
        out = self._lookup((429, {}, b'{"error":"limit"}'))
        self.assertIn('INDEXED-PARAMS: UNKNOWN', out)
        self.assertIn('not Google', out)
        self.assertNotRegex(out, r'INDEXED-PARAMS: 0')

    def test_an_answered_lookup_counts(self):
        body = {'search_information': {'total_results': 3}, 'organic_results': [{'link': 'https://shop.test/list?sort=price'}]}
        self.assertIn('INDEXED-PARAMS: 1 distinct', self._lookup((200, {}, json.dumps(body).encode())))


class Trace(unittest.TestCase):
    def test_cloudflare_email_link_is_left_out_and_a_real_404_stays(self):
        cf, gone = 'https://wp.test/cdn-cgi/l/email-protection', 'https://wp.test/gone'
        home = {'url': 'https://wp.test/', 'status': 200, 'content_type': 'text/html', 'internal_links': [{'href': cf}, {'href': gone}]}
        out = run([PY, 'trace-errors.py', crawl_file('trace', [home, {'url': cf, 'status': 404}, {'url': gone, 'status': 404}])]).stdout
        self.assertNotIn('email-protection', out)
        self.assertIn(f'[404] {gone}', out)


class Attribution(unittest.TestCase):
    def test_a_compressed_page_is_read_as_text(self):  # some servers compress whatever was asked: bytes once read as words
        page = gzip.compress(b'<html><body><h1>Planting guide</h1><p>Seeds and soil for small gardens.</p></body></html>')
        prog = ("import runpy,sys; u=sys.argv[1]; sys.argv=['ca']; g=runpy.run_path('content-attribution.py', run_name='ca'); "
                "ws,n,h=g['rawwords'](u); print(n, 'planting' in {w.lower() for w in ws or ()})")
        with Site({'/': (200, {'Content-Type': 'text/html', 'Content-Encoding': 'gzip'}, page)}) as s:
            r = run([PY, '-c', prog, s.base + '/'])
        self.assertTrue(r.stdout.strip().endswith('True'), r.stdout + r.stderr[-1500:])


class NotAudited(unittest.TestCase):
    def _why(self, pages, **kw):
        sys.path.insert(0, os.path.join(ROOT, 'audit-lib'))
        import not_audited
        return not_audited.reason(dict({'pages': pages}, **kw))

    def test_refusals_and_bot_checks_are_not_pages(self):
        self.assertRegex(self._why([{'status': 403}, {'status': 403}]), r'2 address\(es\) asked, answers: 403 \(2x\)')
        self.assertIn('a bot check (1x)', self._why([{'status': 200, 'title': 'Just a moment...'}]))
        self.assertIn('no answer', self._why([{'status': None}]))

    def test_a_thin_page_that_answered_is_a_page(self):  # a client-rendered shell: --csr is for this
        self.assertEqual(self._why([{'status': 200, 'title': '', 'word_count': 0, 'content_type': 'text/html'}, {'status': 403}]), '')


class DocsAndDefaults(unittest.TestCase):
    def test_every_check_and_stage_is_described(self):
        self.assertEqual(run(['bash', 'verify-skill-docs.sh']).returncode, 0)
        with open(os.path.join(ROOT, 'docs', '01-PIPELINE-ANATOMY.md'), encoding='utf-8') as f: doc = f.read()
        os.makedirs(OUT, exist_ok=True)
        cut = os.path.join(OUT, 'stages.md')
        with open(cut, 'w', encoding='utf-8') as f: f.write(doc.replace('| 6f | Crawl traps', '| x | Crawl traps'))
        r = run(['bash', 'verify-skill-docs.sh'], STAGE_DOC=cut)      # control: a stage left out is noticed
        self.assertEqual(r.returncode, 1); self.assertRegex(r.stdout, r'stage 6f +✗')

    def test_audit_sh_sends_the_agent_the_readme_promises(self):
        with open(os.path.join(ROOT, 'README.md'), encoding='utf-8') as f: ua = re.search(r'GrokBot-SiteAudit \(\+https://[^)]+\)', f.read()).group(0)
        for tool in ('audit.sh', 'kit-paths.sh'):
            with open(os.path.join(ROOT, tool), encoding='utf-8') as f: self.assertIn('${CRAWL_UA:-' + ua + '}', f.read(), tool)

    def test_the_readme_does_not_promise_what_a_page_itself_sends(self):
        with open(os.path.join(ROOT, 'README.md'), encoding='utf-8') as f: text = f.read()
        para = next(l for l in text.splitlines() if l.startswith('**Read-only.**'))
        self.assertIn("the page's own scripts", para)
        self.assertNotIn('only sends GET', text)


class SaysWhoItIs(unittest.TestCase):
    """Every mode sends the kit's own user agent. Browser words may stand beside it, never instead of it."""
    # onpage.sh reads a page as a normal browser only after its site refused the bot's name: the one documented exception
    EXCEPTION = {'onpage/render.js'}

    def test_no_source_file_names_another_client(self):
        bad = []
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', 'work', 'reports', 'tests', 'docs', '_out')]
            for f in files:
                rel = os.path.relpath(os.path.join(folder, f), ROOT)
                if not f.endswith(('.py', '.js', '.sh', '.env')) or rel in self.EXCEPTION: continue
                with open(os.path.join(folder, f), encoding='utf-8') as fh: lines = fh.read().splitlines()
                for i, l in enumerate(lines):
                    here = ' '.join(lines[i:i + 3])
                    if re.search(r'Mozilla/\d|compatible; *(Googlebot|bingbot)', l) and not re.search(r'compatible; *[{$]', here):
                        bad.append(f'{rel}:{i + 1}: {l.strip()[:100]}')
        self.assertEqual(bad, [])

    def test_the_shell_tools(self):
        page = (200, {'Content-Type': 'text/html'}, b'<html><title>T</title></html>')
        for tool, args in (('redirect-chain.sh', ['{}/']), ('http-forensics.sh', ['{}/'])):
            with Site({'/': page}) as s:
                run(['bash', tool, *[a.format(s.base) for a in args]], KIT_WORK=os.path.join(OUT, 'work'))
            self.assertTrue(s.agents, tool)
            self.assertEqual([a for a in s.agents if not a.startswith(KIT)], [], tool)

    def test_the_proxy_lane_and_a_users_own_override(self):
        fake = os.path.join(OUT, 'fake-audit.sh'); os.makedirs(OUT, exist_ok=True)
        with open(fake, 'w') as f: f.write('#!/usr/bin/env bash\necho "UA=$CRAWL_UA DELAY=$CRAWL_DELAY"\n')
        os.chmod(fake, 0o755)
        for flags, own in (('', None), ('PROXY', None), ('PROXY', 'my-own-agent/1.0')):
            env = {'KIT_WORK': os.path.join(OUT, 'work'), 'REPORTS_DIR': os.path.join(OUT, 'reports'), 'QUEUE_DIR': os.path.join(OUT, 'q'),
                   'AUDIT_CASE_ROOT': os.path.join(OUT, 'cases'), 'QUEUE_AUDIT_CMD': fake, 'CRAWL_PROXY': 'http://127.0.0.1:9'}
            if own: env['CRAWL_UA'] = own
            r = run(['bash', 'run-lane.sh', '--one', f'lane|file:///nowhere/|Example|{flags}'], **env)
            log = re.search(r'log=(\S+)', r.stdout).group(1)
            with open(log) as f: out = f.read()
            self.assertIn('UA=' + (own or KIT), out, flags)
            if flags: self.assertIn('DELAY=3', out)


if __name__ == '__main__':
    unittest.main(verbosity=1)
