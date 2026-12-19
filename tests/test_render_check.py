#!/usr/bin/env python3
"""render-check.py's capture: the render record (render.json), masking, stop rules, the phone budget, axe-core and the
accessibility facts; its polite layer (user agent, robots.txt on every navigation, pacing); where it writes; and the
performance and title tools that share the same browser rules (lh-summary.py, perf-audit.sh, session-title-check.py).
Run: python3 -I tests/test_render_check.py

Every page is written here and served by a local server (127.0.0.1 only); no website is contacted. The rules that read
the record have their own tests (tests/test_rules_*.py, test_render_limits.py, test_render_late_scroll.py).
Needs Chrome. The axe tests need axe-core (npm install, or AXE_CORE_JS), the Lighthouse test lighthouse, the title test
websocket-client (requirements.txt): each is skipped, with the reason, when its tool is missing.
Output files are overwritten under tests/_out/p3/render-check/ (nothing deleted).
"""
import http.server, importlib.util, json, os, re, shutil, socketserver, subprocess, sys, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'p3', 'render-check')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import kit_env                                                                  # noqa: E402

CHROME = kit_env.chrome_bin()
WORK = os.path.join(OUT, 'work')
AXE = next((p for p in (os.environ.get('AXE_CORE_JS') or '',
                        str(kit_env.NODE_MODULES / 'axe-core' / 'axe.min.js'),
                        str(kit_env.NODE_MODULES / 'lighthouse' / 'node_modules' / 'axe-core' / 'axe.min.js'))
            if p and os.path.isfile(p)), None)
BOT = 'GrokBot-SiteAudit'
ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_PROXY', 'CRAWL_UA', 'CRAWL_DELAY', 'RUN_TMP', 'KIT_HOME',
                                                         'CRAWL_DIR', 'CASES_DIR', 'EMPTY_STDIN', 'RENDER_AXE',
                                                         'AXE_CORE_JS', 'RENDER_SCROLL', 'RENDER_PHONE_BUDGET',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(CRAWL_DELAY='0', KIT_WORK=WORK, NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
if CHROME:
    ENV['CHROME_BIN'] = CHROME
if AXE:
    ENV['AXE_CORE_JS'] = AXE
SECRET = 'sk_live_' + 'R3nderT3stFake' * 2                                      # never a real key

VP = '<meta name="viewport" content="width=device-width, initial-scale=1">'
JS_PAGE = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1200">' + VP +
           '<title>Raw title</title><meta name="description" content="Raw description"><link rel="canonical" href="/">'
           '<link rel="stylesheet" href="/css/a.css"></head><body><h1>Raw heading</h1><p>' + ' '.join(['word'] * 80) +
           '</p><a href="/p2">Two</a><div style="width:1500px;height:10px">wide</div>'
           '<img src="/img/gone.png" alt=""><img src="/img/loop.png" alt=""><script src="/js/missing.js"></script>'
           '<script>document.title = "JS title";'
           'document.querySelector("link[rel=canonical]").setAttribute("href", "/other");'
           'var m = document.createElement("meta"); m.name = "robots"; m.content = "noindex"; document.head.appendChild(m);'
           f'console.error("token {SECRET}");'
           'setTimeout(function(){ throw new Error("boom"); }, 10);</script></body></html>')
P2 = ('<!DOCTYPE html><html lang="en"><head>' + VP + '<title>P2</title><link rel="canonical" href="/p2"></head><body>'
      '<h1>P2</h1><p>' + ' '.join(['text'] * 60) + '</p><a href="/">Home</a></body></html>')
AX_BAD = ('<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, '
          'initial-scale=1, maximum-scale=1"><title>Axe page</title><style>a:focus{outline:none} '
          'button:focus:not(:focus-visible){outline:0}</style></head><body><div class="top"><a href="/ax-good">Menu</a></div>'
          '<button class="icon"></button>'
          f'<form><input type="text" name="q"><input type="email" id="{SECRET}"></form>'
          '<a href="/ax-good"><img src="/i.png"></a><ul><div>not an item</div></ul>'
          '<p style="color:#bbb;background:#fff">pale text that is hard to read on white</p>'
          '<p>' + ' '.join(['word'] * 60) + '</p></body></html>')
AX_GOOD = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">' + VP + '<title>Good</title>'
           '<style>a:focus:not(:focus-visible){outline:none} a:focus-visible{outline:3px solid #000}</style></head>'
           '<body><a href="#main">Skip to content</a><header><nav aria-label="Main"><a href="/">Home</a></nav></header>'
           '<main id="main"><h1>Good</h1><p>' + ' '.join(['text'] * 60) + '</p>'
           '<form><label for="m">Email</label><input id="m" type="email" autocomplete="email"></form></main>'
           '<footer><p>Footer</p></footer></body></html>')
GATED = ('<!DOCTYPE html><html><head><title>Gated</title><style>.x{visibility:hidden}</style></head><body>' +
         ''.join(f'<p class="x" style="margin:0;line-height:60px">Row {i} of hidden words</p>' for i in range(40)) +
         '<script>document.querySelectorAll(".x").forEach(e => e.classList.remove("x"))</script></body></html>')
STATIC = '<!DOCTYPE html><html><head><title>Static</title></head><body><h1>Small</h1><p>A few words only.</p></body></html>'


def plain(title, extra='', head=''):
    return (f'<!DOCTYPE html><html><head><title>{title}</title>{head}</head><body><h1>{title}</h1><p>'
            + ' '.join(['plain'] * 50) + f'</p>{extra}</body></html>')


SLOW_S = 20
ROBOTS = b'User-agent: *\nDisallow: /private\n'


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ct='text/html; charset=utf-8', loc=None):
        self.send_response(code)
        if loc:
            self.send_header('Location', loc)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p, ua = self.path.split('?')[0], self.headers.get('User-Agent') or ''
        srv = self.server
        srv.seen.append((p, ua, time.monotonic()))
        if p == '/robots.txt':
            return self.send(503, b'down') if srv.robots is None else self.send(200, srv.robots, 'text/plain')
        pages = {'/': JS_PAGE, '/p2': P2, '/ax-bad': AX_BAD, '/ax-good': AX_GOOD, '/gated': GATED, '/static': STATIC,
                 '/ok': plain('Ok'),
                 '/slow': P2.replace('</body>', '<img src="/img/slow.png" alt=""></body>'),
                 '/js-go': plain('Js go', '<script>location.href = "/private/js";</script>'),
                 '/late-go': plain('Late go', '<script>setTimeout(function(){ location.href = "/private/late"; }, 3000);</script>'),
                 '/meta-go': plain('Meta go', head='<meta http-equiv="refresh" content="0;url=/private/meta">'),
                 '/frame': plain('Frame', '<iframe src="/private/frame"></iframe><iframe src="/ok"></iframe>'),
                 '/js-ok': plain('Js ok', '<script>location.replace("/ok");</script>'),
                 '/links': plain('Links', '<a href="/ok">Open page</a> <a href="/private/link">Secret page</a> '
                                          '<a href="/hop">Hop page</a>')}
        moved = {'/css/a.css': '/css/b.css', '/css/b.css': '/css/c.css', '/img/gone.png': '/img/missing.png',
                 '/img/loop.png': '/img/loop2.png', '/img/loop2.png': '/img/loop.png', '/hop': '/private/hop'}
        if p == '/busy':                     # the raw fetch gets the page; the browser then gets a near-empty 503
            srv.busy += 1
            return self.send(503, b'busy') if srv.busy > 1 else self.send(200, P2.replace(' text', ' text text').encode())
        if p in pages:
            return self.send(200, pages[p].encode())
        if p in moved:
            return self.send(302, loc=moved[p])
        if p == '/css/c.css':
            return self.send(200, b'body{margin:0}', 'text/css')
        if p == '/img/slow.png':
            time.sleep(SLOW_S)
        if p in ('/img/slow.png', '/i.png'):
            return self.send(200, b'', 'image/png')
        self.send(404, b'not found')


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, robots=ROBOTS):
        super().__init__(('127.0.0.1', 0), H)
        self.seen, self.busy, self.robots = [], 0, robots
        self.base = f'http://127.0.0.1:{self.server_address[1]}'
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def stop(self):
        self.shutdown()
        self.server_close()

    def paths(self):
        return [x[0] for x in self.seen]


def render(srv, name, *urls, env=None, args=()):
    out = os.path.join(OUT, name, 'render.json')
    r = subprocess.run([PY, os.path.join(ROOT, 'render-check.py'), *args, '--json', out, *[srv.base + u for u in urls]],
                       capture_output=True, text=True, env=dict(ENV, **(env or {})), cwd=ROOT, stdin=subprocess.DEVNULL,
                       timeout=280)
    assert os.path.exists(out), f'no record (exit {r.returncode}): {r.stdout[-1500:]} {r.stderr[-1500:]}'
    with open(out) as f:
        d = json.load(f)
    return r, d, {p['url'].replace(srv.base, ''): p for p in d['pages']}


@unittest.skipUnless(CHROME, 'no Chrome')
class Record(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Server()
        cls.before = set(os.listdir(ROOT))
        cls.rc, cls.d, cls.p = render(cls.srv, 'record', '/', '/p2', env={'RENDER_AXE': '0'})
        cls.after = set(os.listdir(ROOT))

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def test_render_record(self):
        self.assertEqual(self.rc.returncode, 0, self.rc.stdout[-2000:] + self.rc.stderr[-2000:])
        self.assertEqual((self.d['schema'], self.d['complete'], self.d['phone']['done']), ('render.v1', True, 2))
        h = self.p['/']
        self.assertEqual((h['status'], h['raw']['title'], h['desktop']['title']), ('ok', 'Raw title', 'JS title'))
        self.assertEqual(h['desktop']['canonical'], '/other')
        self.assertIn('noindex', h['desktop']['robots'])
        self.assertEqual(h['desktop']['doc_status'], 200)
        self.assertGreaterEqual(h['desktop']['console']['exceptions'], 1)
        req = h['desktop']['requests']
        self.assertEqual({x['url'].replace(self.srv.base, ''): x['status'] for x in req['failed']}.get('/js/missing.js'), 404)
        red = {x['hops'][0]['url'].replace(self.srv.base, ''): x for x in req['redirected']}
        self.assertEqual(len(red['/css/a.css']['hops']), 2)
        self.assertEqual(red['/img/gone.png']['status'], 404)
        self.assertTrue(red['/img/loop.png']['loop'])
        self.assertEqual(h['phone']['title'], 'JS title')                 # the phone render ran the scripts too
        self.assertGreater(h['phone']['inner_width'], 412)                # the 1500 px box: the phone zooms out to fit
        self.assertEqual(h['phone']['viewport_width'], 412)               # the last viewport tag wins
        self.assertEqual(h['phone']['wide'][0]['el'], 'div')
        p2 = self.p['/p2']
        self.assertEqual((p2['phone']['scroll_x'], p2['phone']['inner_width']), (0, 412))
        self.assertEqual(p2['desktop']['title'], p2['raw']['title'])
        self.assertNotIn('axe', p2['phone'])                                # RENDER_AXE=0

    def test_secrets_are_masked_and_nothing_lands_in_the_kit_folder(self):
        with open(os.path.join(OUT, 'record', 'render.json')) as f:
            raw = f.read()
        self.assertNotIn(SECRET, raw)
        self.assertIn('sk_live_… (length', raw)                            # full-extract.py's masked form
        self.assertFalse([x for x in self.after - self.before if x.startswith('render')])

    def test_every_request_says_who_it_is(self):
        self.assertTrue(self.srv.seen)
        self.assertEqual([x[:2] for x in self.srv.seen if BOT not in x[1]], [])
        homes = [ua for p, ua, _ in self.srv.seen if p == '/']
        self.assertEqual(len([u for u in homes if 'Mobile' in u]), 1)       # one phone render, with a phone's tokens


@unittest.skipUnless(CHROME, 'no Chrome')
class Stops(unittest.TestCase):
    def setUp(self):
        self.srv = Server()
        self.addCleanup(self.srv.stop)

    def test_refuses_the_kit_folder_and_the_current_directory(self):
        os.makedirs(OUT, exist_ok=True)
        for args in (['--json', os.path.join(ROOT, 'render.json')], ['--json', 'render.json'], ['--evidence-dir', '.']):
            r = subprocess.run([PY, os.path.join(ROOT, 'render-check.py'), *args, self.srv.base + '/p2'],
                               capture_output=True, text=True, env=ENV, cwd=OUT, timeout=120)
            self.assertEqual(r.returncode, 1, (args, r.stdout[-500:]))
            self.assertIn('REFUSED', r.stdout)
        self.assertFalse(os.path.exists(os.path.join(ROOT, 'render.json')))
        self.assertEqual(self.srv.seen, [])

    def test_a_near_empty_page_for_the_browser_stops_the_phone_renders(self):
        r, d, p = render(self.srv, 'stop', '/busy', '/p2')
        self.assertEqual(r.returncode, 2, r.stdout[-1500:])                  # RENDER BLOCKED
        self.assertEqual(p['/busy']['status'], 'blocked')
        self.assertIn('near-empty page', d['phone']['stopped'])
        self.assertEqual(d['phone']['done'], 0)
        self.assertTrue(all('phone' not in x for x in d['pages']))

    def test_the_phone_budget_is_a_hard_wall_clock(self):
        r, d, p = render(self.srv, 'budget', '/slow', '/p2', env={'RENDER_PHONE_BUDGET': '12'})
        self.assertEqual(r.returncode, 0, r.stdout[-1500:])
        self.assertIn('budget ran out', p['/slow'].get('phone_error', ''))
        self.assertLessEqual(d['phone']['used_s'], 14)                      # 12 s and the close of the tab
        self.assertNotIn('phone', p['/p2'])
        self.assertIn('12 s budget', d['phone']['stopped'])

    def test_a_mask_that_fails_stores_nothing(self):
        spec = importlib.util.spec_from_file_location('rc_mask', os.path.join(ROOT, 'render-check.py'))
        rc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rc)
        out = os.path.join(OUT, 'mask', 'render.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        rc._MASK.update(fn=lambda *a: 1 / 0, error=None)                    # the mask raises: no crash, nothing stored
        self.assertIsNone(rc._scrub({'a': SECRET}))
        rc._write_json(out, {'schema': 'render.v1', 'tool': 'render-check.py',
                             'pages': [{'url': f'https://x.example/?k={SECRET}'}]})
        with open(out) as f:
            txt = f.read()
        self.assertNotIn(SECRET, txt)
        self.assertEqual(json.loads(txt)['pages'], [])
        self.assertIn('ZeroDivisionError', json.loads(txt)['masking_error'])
        rc._MASK.update(fn=None, error=None)
        self.assertNotIn(SECRET, json.dumps(rc._scrub({'a': SECRET})))      # loads b4_scrub.py when it can

    def test_screenshots_of_a_gated_page_go_to_the_work_folder(self):
        r, d, p = render(self.srv, 'gated', '/gated', '/static')
        self.assertEqual((r.returncode, p['/gated']['visual']), (3, 'GATED'), r.stdout[-1500:])
        shots = re.search(r'screenshots: (\S+) · (\S+)', r.stdout)
        for f in shots.groups():
            self.assertEqual(os.path.dirname(f), os.path.join(WORK, 'render'))
            self.assertTrue(0 < os.path.getsize(f) <= 60_000, f)
        # a page without scripts is never client-rendered, however few words it has
        self.assertEqual((p['/static']['content'], p['/static']['visual']), ('SSR', 'OK'))
        self.assertIn('· scripts 0', r.stdout)


@unittest.skipUnless(CHROME, 'no Chrome')
class Polite(unittest.TestCase):
    def server(self, *a):
        srv = Server(*a)
        self.addCleanup(srv.stop)
        return srv

    def test_pages_robots_txt_forbids_are_never_opened(self):
        srv = self.server()
        urls = ('/private/x', '/hop', '/js-go', '/late-go', '/meta-go', '/ok')
        r, d, p = render(srv, 'robots', *urls, env={'RENDER_AXE': '0', 'RENDER_SCROLL': '0'})
        for u in urls[:-1]:
            self.assertEqual(p[u]['status'], 'not_measured', u)
            self.assertIn('robots.txt disallows', p[u]['why'], u)
            self.assertNotIn('desktop', p[u], u)                            # nothing a rule could judge
        self.assertEqual(p['/ok']['status'], 'ok')
        self.assertEqual([x for x in srv.paths() if x.startswith('/private')], [])
        self.assertEqual(r.returncode, 0, r.stdout[-2000:])

    def test_a_forbidden_frame_is_left_out_and_the_page_is_judged(self):
        srv = self.server()
        r, d, p = render(srv, 'frame', '/frame', '/js-ok', env={'RENDER_AXE': '0', 'RENDER_SCROLL': '0'})
        self.assertEqual(p['/frame']['status'], 'ok')
        failed = [x['url'] for x in p['/frame']['desktop']['requests']['failed'] if not x['url'].endswith('/favicon.ico')]
        self.assertEqual(failed, [])                                            # our refusal is not the page's fault
        self.assertEqual([x for x in srv.paths() if x.startswith('/private')], [])
        self.assertEqual((p['/js-ok']['status'], p['/js-ok']['desktop']['title']), ('ok', 'Ok'))   # an allowed one is followed

    def test_nothing_measured_is_not_called_clean(self):
        srv = self.server()
        r, d, p = render(srv, 'none', '/private/x')
        self.assertIn('not a clean result', r.stdout)
        self.assertNotIn('clean —', r.stdout)
        self.assertEqual(srv.paths(), ['/robots.txt'])

    def test_robots_txt_that_cannot_be_read_opens_nothing(self):
        srv = self.server(None)
        r, d, p = render(srv, 'noanswer', '/ok')
        self.assertEqual(p['/ok']['status'], 'not_measured')
        self.assertIn('could not be read', p['/ok']['why'])
        self.assertEqual(set(srv.paths()), {'/robots.txt'})

    def test_page_loads_wait_their_turn(self):
        srv = self.server()
        render(srv, 'pace', '/ok', env={'CRAWL_DELAY': '2', 'RENDER_AXE': '0'})
        t = [x[2] for x in srv.seen if x[0] == '/ok']
        self.assertGreaterEqual(len(t), 4)                  # raw, guard, desktop, phone
        # 2 s between page loads, less the time a fresh Chrome tab takes to send its request; unpaced: well under 1 s
        self.assertGreaterEqual(min(b - a for a, b in zip(t, t[1:])), 1.3, t)


@unittest.skipUnless(CHROME, 'no Chrome')
class Axe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Server()
        cls.addClassCleanup(cls.srv.stop)

    @unittest.skipUnless(AXE, 'axe-core not installed (npm install)')
    def test_axe_and_accessibility_facts(self):
        r, d, p = render(self.srv, 'axe', '/ax-bad', '/ax-good')
        self.assertEqual(r.returncode, 0, r.stdout[-2000:])
        ph = p['/ax-bad']['phone']
        ax = ph['axe']
        self.assertNotIn('error', ax)
        self.assertTrue(ax['engine'].startswith('axe-core 4.'))
        v = {x['id']: x for x in ax['violations']}
        for i in ('button-name', 'label', 'link-name', 'list', 'color-contrast', 'html-has-lang', 'image-alt'):
            self.assertIn(i, v, i)
        self.assertEqual((v['label']['n'], v['button-name']['impact']), (2, 'critical'))
        self.assertIn('wcag2a', v['button-name']['wcag'])
        self.assertLessEqual(max(len(x['sel']) for x in ax['violations']), 5)
        self.assertIn('target-size', ax['passed'] + list(v) + ax['inapplicable'] + [x['id'] for x in ax['incomplete']])
        self.assertNotIn('frame-tested', json.dumps(ax))
        self.assertNotIn('<button', json.dumps(ax))                         # no HTML kept
        self.assertNotIn(SECRET, json.dumps(d))                              # the email field's selector, masked
        self.assertEqual(ph['title'], 'Axe page')
        f = ph['a11y']
        self.assertEqual((f['focus']['removed'], f['focus']['sel']), (1, ['a:focus']))   # not :focus:not(:focus-visible)
        self.assertEqual(f['landmarks'], {'main': 0, 'banner': 0, 'nav': 0, 'nav_unlabelled': 0, 'contentinfo': 0})
        self.assertFalse(f['skip']['found'])
        self.assertEqual((f['autocomplete']['n'], f['autocomplete']['missing']), (1, 1))
        g = p['/ax-good']['phone']['a11y']
        self.assertEqual((g['focus']['removed'], g['focus']['replaced']), (0, 1))
        self.assertEqual(g['landmarks'], {'main': 1, 'banner': 1, 'nav': 1, 'nav_unlabelled': 0, 'contentinfo': 1})
        self.assertEqual(g['skip'], {'found': True, 'href': '#main', 'first': ['#main', '/']})
        self.assertEqual((g['autocomplete']['n'], g['autocomplete']['missing']), (1, 0))

    def test_axe_that_cannot_load_is_not_measured_and_the_phone_facts_stay(self):
        r, d, p = render(self.srv, 'noaxe', '/ax-good', env={'AXE_CORE_JS': os.path.join(OUT, 'no-such-axe.js')})
        ph = p['/ax-good']['phone']
        self.assertIn('axe-core not readable', ph['axe']['error'])
        self.assertIn('npm install', ph['axe']['error'])
        self.assertEqual(ph['title'], 'Good')
        self.assertIn('landmarks', ph['a11y'])
        bad = os.path.join(OUT, 'throwing-axe.js')
        with open(bad, 'w') as f:
            f.write('throw new Error("broken axe")')
        r, d, p = render(self.srv, 'throwaxe', '/ax-good', env={'AXE_CORE_JS': bad})
        self.assertIn('axe-core did not load', p['/ax-good']['phone']['axe']['error'])

    def test_axe_path_comes_from_the_kits_node_modules(self):
        spec = importlib.util.spec_from_file_location('rc_axe', os.path.join(ROOT, 'render-check.py'))
        rc = importlib.util.module_from_spec(spec)
        old = os.environ.pop('AXE_CORE_JS', None)
        try:
            spec.loader.exec_module(rc)
        finally:
            if old is not None:
                os.environ['AXE_CORE_JS'] = old
        self.assertTrue(rc.AXE_JS.startswith(str(kit_env.NODE_MODULES)), rc.AXE_JS)


class Lighthouse(unittest.TestCase):
    def summary(self, stdin, *args):
        out = os.path.join(OUT, 'lh', 'x-mobile-4g.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        r = subprocess.run([PY, os.path.join(ROOT, 'lh-summary.py'), out, *args], input=stdin, capture_output=True,
                           text=True, timeout=60)
        with open(out) as f:
            return r, f.read()

    def test_summary_keeps_the_accessibility_audits_masked(self):
        lh = {'lighthouseVersion': '12.8.2', 'requestedUrl': 'https://x.example/', 'finalDisplayedUrl': 'https://x.example/',
              'fetchTime': '2026-12-06T12:00:00.000Z',
              'categories': {'performance': {'score': 0.9},
                             'accessibility': {'auditRefs': [{'id': 'button-name'}, {'id': 'label'},
                                                             {'id': 'logical-tab-order'}, {'id': 'video-caption'}]}},
              'audits': {
                  'first-contentful-paint': {'displayValue': '1 s', 'numericValue': 1000, 'score': 1},
                  'button-name': {'score': 0, 'scoreDisplayMode': 'binary', 'details': {
                      'items': [{'node': {'selector': f'button[data-k="{SECRET}"]'}}],
                      'debugData': {'impact': 'critical', 'tags': ['cat.name-role-value', 'wcag2a', 'wcag412']}}},
                  'label': {'score': 1, 'scoreDisplayMode': 'binary', 'details': {'items': []}},
                  'logical-tab-order': {'score': None, 'scoreDisplayMode': 'manual'},
                  'video-caption': {'score': None, 'scoreDisplayMode': 'notApplicable'}}}
        r, raw = self.summary(json.dumps(lh))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(SECRET, raw)
        d = json.loads(raw)
        a = d['a11y_audits']
        self.assertEqual(set(a), {'button-name', 'label', 'video-caption'})   # manual audits measure nothing
        self.assertEqual((a['button-name']['score'], a['button-name']['impact'], a['button-name']['wcag'],
                          a['button-name']['n']), (0, 'critical', ['wcag2a'], 1))
        self.assertEqual(d['categories'], {'performance': {'score': 0.9}})
        self.assertEqual(d['audits']['first-contentful-paint']['numericValue'], 1000)
        lh['categories'].pop('accessibility')                                  # a performance-only run: no key
        self.assertNotIn('a11y_audits', json.loads(self.summary(json.dumps(lh))[1]))

    def test_no_output_and_not_run_are_never_a_score_of_0(self):
        r, raw = self.summary('')
        d = json.loads(raw)
        self.assertEqual((r.returncode, d['categories']['performance']['score'], d['runtimeError']['code']),
                         (1, None, 'LIGHTHOUSE_NO_OUTPUT'))
        r, raw = self.summary('', '--not-measured', 'ROBOTS_DISALLOWED', 'robots.txt disallows the page')
        d = json.loads(raw)
        self.assertEqual((r.returncode, d['categories']['performance']['score'], d['runtimeError']['code']),
                         (0, None, 'ROBOTS_DISALLOWED'))

    LH = os.access(os.path.join(ROOT, 'node_modules', '.bin', 'lighthouse'), os.X_OK) or shutil.which('lighthouse')

    @unittest.skipUnless(CHROME and LH, 'no Chrome or no Lighthouse')
    def test_perf_audit(self):
        srv = Server()
        self.addCleanup(srv.stop)
        out = os.path.join(OUT, 'perf')

        def run(path, tier, slug):
            return subprocess.run(['bash', os.path.join(ROOT, 'perf-audit.sh'), srv.base + path, tier, out, slug],
                                  capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=280)
        for path in ('/private/x', '/hop'):                                      # forbidden, at once or by a redirect
            r = run(path, 'all', 'forbidden')
            self.assertEqual(r.returncode, 3, r.stdout[-1500:] + r.stderr[-1500:])
            self.assertIn('NOT MEASURED: robots-disallowed', r.stdout)
            for t in ('mobile-3g', 'mobile-4g', 'desktop'):
                with open(os.path.join(out, f'forbidden-{t}.json')) as f:
                    self.assertEqual(json.load(f)['runtimeError']['code'], 'ROBOTS_DISALLOWED')
        self.assertEqual([x for x in srv.paths() if x.startswith('/private')], [])
        srv.seen.clear()
        for tier in ('mobile-4g', 'desktop'):
            r = run('/ax-bad', tier, 'run1')
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            self.assertIn('Performance score:', r.stdout)
            self.assertIn('<img> total:  1', r.stdout)
            p = os.path.join(out, f'run1-{tier}.json')
            self.assertLess(os.path.getsize(p), 60_000)
            with open(p) as f:
                d = json.load(f)
            self.assertIsNotNone(d['categories']['performance']['score'])
            self.assertEqual('a11y_audits' in d, tier == 'mobile-4g')            # the phone tier only
        self.assertEqual(d['requestedUrl'], srv.base + '/ax-bad')
        # every request names the bot, except Chrome's own favicon fetch if it makes one
        self.assertEqual([x[:2] for x in srv.seen if BOT not in x[1] and x[0] != '/favicon.ico'], [])
        uas = [ua for p, ua, _ in srv.seen if p == '/ax-bad']
        self.assertTrue(any('Mobile' in u for u in uas) and any('X11' in u for u in uas), uas)


HAS_WS = subprocess.run([PY, '-c', 'import websocket'], capture_output=True).returncode == 0


@unittest.skipUnless(CHROME and HAS_WS, 'no Chrome or no websocket-client')
class SessionTitle(unittest.TestCase):
    def probe(self, srv, name, plan):
        d = os.path.join(OUT, 'title')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + '-plan.json'), 'w') as f:
            json.dump(plan, f)
        out = os.path.join(d, name + '.json')
        r = subprocess.run([PY, os.path.join(ROOT, 'session-title-check.py'), os.path.join(d, name + '-plan.json'), out],
                           capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=200)
        with open(out) as f:
            return r, json.load(f)

    def test_links_are_clicked_politely(self):
        srv = Server()
        self.addCleanup(srv.stop)
        r, d = self.probe(srv, 'links', {'start': srv.base + '/links', 'hops': [
            {'click_text': 'secret page'}, {'click_text': 'hop page'}, {'click': 'h1'}, {'click_text': 'open page'},
            {'back': True}, {'click_href': '/ok'}]})
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        rows = d['rows']
        self.assertIn('robots.txt', rows[1]['click_result']['refused'])
        self.assertEqual(rows[1]['late']['title'], 'Links')
        self.assertEqual(rows[2]['late']['title'], 'Links')                     # a redirect to a forbidden page: cancelled
        self.assertEqual(d['meta']['robots_refused'], [srv.base + '/private/hop'])
        self.assertIn('not an <a href>', rows[3]['click_result']['refused'])
        self.assertEqual([x['late']['title'] for x in rows[4:]], ['Ok', 'Links', 'Ok'])
        self.assertEqual([x for x in srv.paths() if x.startswith('/private')], [])
        self.assertEqual([x[:2] for x in srv.seen if BOT not in x[1]], [])
        r, d = self.probe(srv, 'forbidden', {'start': srv.base + '/private/x', 'hops': []})
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(d['meta']['status'], 'not_measured')


class PhoneRetry(unittest.TestCase):
    def test_a_chrome_that_dies_in_the_phone_render_is_replaced_once(self):
        """A very tall page can kill Chrome on a busy machine; the phone render is tried once more in a fresh Chrome."""
        prog = r"""
import importlib.util, sys, threading, http.server
sys.path.insert(0, ROOT); sys.argv = ['x']
sp = importlib.util.spec_from_file_location('rc', ROOT + '/render-check.py'); rc = importlib.util.module_from_spec(sp); sp.loader.exec_module(rc)
PAGE = b'<!doctype html><title>t</title><h1>Hi</h1>' + b'<p>some words here</p>' * 80
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        b = b'User-agent: *\nDisallow:\n' if s.path == '/robots.txt' else PAGE
        s.send_response(200); s.send_header('Content-Type', 'text/plain' if s.path == '/robots.txt' else 'text/html')
        s.send_header('Content-Length', str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
real, n = rc.CDP.shot, [0]
def shot(self, *a, **k):
    if k.get('phone'):
        n[0] += 1
        if n[0] <= FAILS: raise ConnectionError('chrome closed the pipe')
    return real(self, *a, **k)
rc.CDP.shot = shot; f = {}
rc.shoot_pair(f'http://127.0.0.1:{srv.server_address[1]}/', PAGE.decode(), facts=f, phone_left=120.0)
print('RESULT', n[0], 'phone' in f, bool(f.get('phone_error')))
"""
        py = os.path.join(ROOT, '.venv', 'bin', 'python')
        py = py if os.path.exists(py) else sys.executable
        for fails, want in ((1, 'RESULT 2 True False'), (9, 'RESULT 2 False True')):      # recorded; or an error, never a pass
            with self.subTest(fails=fails):
                r = subprocess.run([py, '-c', f'ROOT = {ROOT!r}; FAILS = {fails}\n' + prog], capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL, timeout=200)
                self.assertIn(want, r.stdout, r.stderr[-1500:])


if __name__ == '__main__':
    unittest.main(verbosity=1)
