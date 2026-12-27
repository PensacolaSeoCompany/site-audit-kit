#!/usr/bin/env python3
"""What the kit's browser may open and send (browser_guard.py, browser-guard.js), in every stage that opens a page:
render-check.py, content-attribution.py, pixel-consent-check.py, perf-audit.sh (Lighthouse), filter-url-scan.py,
click-test.js, onpage/render.js; and the spacing of requests across stages (crawl_transport.py, $KIT_WORK/pace.json).
Run: python3 -I tests/test_browser_guard.py

  forbidden   a page that leads to an address robots.txt forbids (meta refresh, script) is not followed and not judged;
              a forbidden frame of the same site stays empty
  writing     no beacon, form send, PUT or DELETE leaves Chrome, from the page or from a frame of another site; a POST the
              page's own script needs to show its text does, so the render is the visitor's; after a click nothing but
              GET and HEAD goes out
  closing     a page and its frame of another site that send without a pause: nothing they sent reaches the server when
              the tab or Chrome is closed while they send (a request Chrome holds for the guard must not be let go);
              the same on a busy machine; and a Chrome that was killed leaves nothing in the temp folder
  stopped     a stage that is stopped from outside while its page sends: by the time limit of the full audit (a
              signal to its process group), by a signal to the stage alone, and a Node tool that is killed outright.
              Its Chrome is gone, and where the stage can act nothing reached the server
  line        the pipe between a Node stage and browser_guard.py: questions that arrive after the stage stopped
              listening do not break the stage
  pace        the first request of a stage gets a slot a full interval after the last one of the stage before, and
              no request is let go before its slot

The pages are written here and served by a local server (127.0.0.1 and localhost only). Each browser test is skipped,
with the reason, when Chrome, puppeteer-core or Lighthouse is missing. Output under tests/_out/p3/guard/."""
import http.server, json, os, shutil, signal, socketserver, subprocess, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'p3', 'guard')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import browser_guard, kit_env                                                  # noqa: E402
import crawl_transport as tx                                                   # noqa: E402

CHROME = kit_env.chrome_bin()
NODE_OK = bool(CHROME) and subprocess.run(['node', '-e', kit_env.puppeteer_require_js()], cwd=ROOT,
                                          capture_output=True).returncode == 0
LH = os.access(os.path.join(ROOT, 'node_modules', '.bin', 'lighthouse'), os.X_OK) or shutil.which('lighthouse')
WORDS = ' '.join(['plain'] * 60)


def page(title, body='', head=''):
    return f'<!DOCTYPE html><html><head><title>{title}</title>{head}</head><body><h1>{title}</h1><p>{WORDS}</p>{body}</body></html>'


# Sixteen senders a page, each sending again as soon as its last requests were answered: always some on their way, and
# never more than the guard has answered for (a timer alone would pile them up on a slow machine until nothing loads).
STORM = ('<script>function go(){ navigator.sendBeacon("/storm-beacon", "x");'
         'Promise.allSettled([fetch("/storm-keep", {method: "PUT", body: "x", keepalive: true}),'
         ' fetch("/storm-put", {method: "PUT", body: "x"})]).then(function(){ setTimeout(go, 3); }); }'
         'for (var i = 0; i < 16; i++) go();</script>')
PAGES = {
    '/meta': page('Meta', head='<meta http-equiv="refresh" content="0;url=/private/meta">'),
    '/js': page('Js', '<script>setTimeout(function(){ location.href = "/private/js"; }, 300)</script>'),
    '/frame': page('Frame', '<iframe src="/private/frame"></iframe>'),
    # everything a page can send by itself, and text it reads with a POST
    '/sends': page('Sends', '<div id="t"></div><iframe name="fr"></iframe><iframe src="http://localhost:PORT/inner"></iframe>'
                   '<form id="f" method="post" action="/form" target="fr"><input name="a" value="1"></form><script>'
                   'fetch("/api/text", {method: "POST", body: "{}"}).then(r => r.text()).then(x => { document.getElementById("t").textContent = x; });'
                   'navigator.sendBeacon("/beacon", "x"); fetch("/put", {method: "PUT", body: "x"}).catch(() => 0);'
                   'fetch("/delete", {method: "DELETE"}).catch(() => 0); document.getElementById("f").submit();'
                   'addEventListener("pagehide", () => navigator.sendBeacon("/beacon-bye", "x"));</script>'),
    '/inner': page('Inner', '<script>navigator.sendBeacon("/beacon-inner", "x"); fetch("/put-inner", {method: "PUT"}).catch(() => 0);</script>'),
    '/shop': page('Shop', '<span role="button" data-tag="like" onclick="fetch(\'/like\', {method: \'POST\'})">Like this</span>'
                  '<span role="button" data-category="red" onclick="location.href=\'/shop?category=red\'">Red</span>'
                  '<span role="button" data-category="blue" onclick="history.pushState({}, \'\', \'/shop?size=s\')">Small</span>'
                  '<span role="button" data-tag="x" onclick="location.href=\'/private/list?tag=x\'">Secret tag</span>'),
    # a page and a frame of another site that never stop sending (closing)
    '/storm': page('Storm', '<iframe src="http://localhost:PORT/storm-inner"></iframe>' + STORM),
    '/storm-inner': page('Storm inner', STORM),
}
API_TEXT = 'arrived ' * 40


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def go(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n:
            self.rfile.read(n)
        p = self.path.split('?')[0]
        self.server.seen.append((self.command, p, time.monotonic()))
        code, body, ct = 404, 'not found', 'text/html; charset=utf-8'
        if p == '/robots.txt':
            code, body, ct = 200, 'User-agent: *\nDisallow: /private/\n', 'text/plain'
        elif p == '/api/text':
            code, body, ct = 200, API_TEXT, 'text/plain'
        elif p in PAGES:
            code, body = 200, PAGES[p].replace('PORT', str(self.server.server_address[1]))
        elif p.startswith('/private'):
            code, body = 200, page('Private')
        b = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        if self.command != 'HEAD':
            try:
                self.wfile.write(b)
            except OSError:                      # the browser was closed meanwhile
                pass
    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = go


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), H)
        self.seen = []
        self.base = f'http://127.0.0.1:{self.server_address[1]}'
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def forbidden(self):
        return [x[:2] for x in self.seen if x[1].startswith('/private')]

    def writes(self):
        return sorted({x[:2] for x in self.seen if x[0] not in ('GET', 'HEAD', 'OPTIONS')})


def env(name, **kw):
    e = {k: v for k, v in os.environ.items() if k not in ('CRAWL_PROXY', 'CRAWL_UA', 'RUN_TMP', 'KIT_HOME', 'CRAWL_DIR',
                                                          'CASES_DIR', 'EMPTY_STDIN', 'GUARD_FDS', 'PY')}
    e.update(CRAWL_DELAY='0', KIT_WORK=os.path.join(OUT, name), RENDER_AXE='0', NO_PROXY='*', no_proxy='*', **kw)
    e['CHROME_BIN'] = CHROME or ''
    return e


class Stage(unittest.TestCase):
    def setUp(self):
        self.srv = Server()
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))

    def run_stage(self, *argv, timeout=200, **kw):
        os.makedirs(os.path.join(OUT, 'work'), exist_ok=True)
        r = subprocess.run(list(argv), capture_output=True, text=True, env=env('work', **kw), cwd=ROOT,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        self.assertNotIn('Traceback', r.stderr, r.stderr[-2000:])
        return r

    def u(self, p):
        return self.srv.base + p


@unittest.skipUnless(NODE_OK, 'no Chrome or no puppeteer-core')
class Forbidden(Stage):
    def test_content_attribution(self):
        r = self.run_stage(PY, 'content-attribution.py', self.u('/meta'), self.u('/js'), self.u('/frame'))
        self.assertEqual(self.srv.forbidden(), [], r.stdout)
        self.assertEqual(r.stdout.count('where this page leads; not measured'), 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count('words: rendered='), 1, r.stdout)           # the page with the frame

    def test_pixel_consent_check(self):
        r = self.run_stage(PY, 'pixel-consent-check.py', self.u('/meta'), self.u('/js'), self.u('/frame'))
        self.assertEqual(self.srv.forbidden(), [], r.stdout)
        self.assertEqual(r.stdout.count('where this page leads; not measured'), 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count('network requests captured'), 1, r.stdout)

    @unittest.skipUnless(LH, 'no Lighthouse')
    def test_lighthouse_never_scores_a_page_that_leads_to_a_forbidden_one(self):
        for p in ('/meta', '/js'):
            out = os.path.join(OUT, 'perf')
            r = self.run_stage('bash', os.path.join(ROOT, 'perf-audit.sh'), self.u(p), 'all', out, 'lead')
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            for t in ('mobile-3g', 'mobile-4g', 'desktop'):
                with open(os.path.join(out, f'lead-{t}.json')) as f:
                    d = json.load(f)
                self.assertEqual((d['runtimeError']['code'], d['categories']['performance']['score']),
                                 ('ROBOTS_DISALLOWED', None), (p, t))
                self.assertIn('/private/', d['runtimeError']['message'])
        self.assertEqual(self.srv.forbidden(), [])
        r = self.run_stage('bash', os.path.join(ROOT, 'perf-audit.sh'), self.u('/frame'), 'desktop', out, 'frame')
        self.assertIn('Performance score:', r.stdout, r.stderr)                      # the frame alone is left out
        self.assertEqual(self.srv.forbidden(), [])

    def test_onpage_render(self):
        for p in ('/js', '/meta'):
            out = os.path.join(OUT, 'onpage.json')
            r = self.run_stage('node', 'onpage/render.js', self.u(p), out)
            with open(out) as f:
                d = json.load(f)
            self.assertEqual((r.returncode, d['ok']), (5, False), d['error'])
            self.assertIn('robots.txt disallows', d['error'])
        self.assertEqual(self.srv.forbidden(), [])

    def test_filter_scan(self):
        r = self.run_stage(PY, 'filter-url-scan.py', self.u('/js'))
        self.assertIn('FILTER-SCAN: skipped', r.stdout, r.stderr)
        self.assertEqual(self.srv.forbidden(), [])


@unittest.skipUnless(NODE_OK, 'no Chrome or no puppeteer-core')
class Writing(Stage):
    ALLOWED = [('POST', '/api/text')]

    def test_render_check_keeps_the_text_a_post_brings(self):
        out = os.path.join(OUT, 'sends', 'render.json')
        r = self.run_stage(PY, 'render-check.py', '--json', out, self.u('/sends'))
        self.assertEqual(self.srv.writes(), self.ALLOWED, r.stdout)
        with open(out) as f:
            d = json.load(f)['pages'][0]
        self.assertEqual(d['status'], 'ok')
        self.assertGreaterEqual(d['desktop']['words'] - d['raw']['words'], 40)         # the text came
        self.assertFalse([x for x in d['desktop']['requests']['failed'] if 'favicon' not in x['url']])   # ours, not the page's

    def test_the_node_stages(self):
        self.run_stage(PY, 'content-attribution.py', self.u('/sends'))
        self.assertEqual(self.srv.writes(), self.ALLOWED)
        r = self.run_stage(PY, 'pixel-consent-check.py', self.u('/sends'))
        self.assertEqual(self.srv.writes(), self.ALLOWED)
        self.assertIn('network requests captured', r.stdout, r.stderr)
        self.run_stage('node', 'onpage/render.js', self.u('/sends'), os.path.join(OUT, 'onpage-sends.json'))
        self.assertEqual(self.srv.writes(), self.ALLOWED)

    @unittest.skipUnless(LH, 'no Lighthouse')
    def test_lighthouse(self):
        r = self.run_stage('bash', os.path.join(ROOT, 'perf-audit.sh'), self.u('/sends'), 'desktop', os.path.join(OUT, 'perf'), 'sends')
        self.assertIn('Performance score:', r.stdout, r.stderr)
        self.assertEqual(self.srv.writes(), self.ALLOWED)

    def test_clicks_send_nothing_and_still_count(self):
        out = os.path.join(OUT, 'click.json')
        self.run_stage('node', 'click-test.js', self.u('/shop'), out)
        with open(out) as f:
            by = {x['text']: x['verdict'] for x in json.load(f)['results']}
        self.assertEqual(by.get('Like this'), 'works', by)
        r = self.run_stage(PY, 'filter-url-scan.py', self.u('/shop'))
        self.assertEqual((self.srv.writes(), self.srv.forbidden()), ([], []))
        for key in ('category', 'size', 'tag'):                 # opened as a page, set by the script, forbidden: all found
            self.assertIn(key, r.stdout, r.stdout + r.stderr)


# One guarded page in render-check.py's Chrome, left sending, then ended. Prints how many writes were cancelled.
# It is ended once the guard has cancelled writes of the page AND of its frame of another site (so both were open and
# sending), not after a fixed time: a busy machine needs longer. LIMIT is only the upper bound of each wait.
LIMIT = 90
CLOSE_PY = """import importlib.util, sys, time
from urllib.parse import urlparse
spec = importlib.util.spec_from_file_location('rc_close', 'render-check.py')
rc = importlib.util.module_from_spec(spec); spec.loader.exec_module(rc)
url, tab = sys.argv[1], sys.argv[2] == 'tab'
c = rc.CDP()
print('chrome', c.proc.pid, flush=True)
hosts, last = set(), [time.time()]
try:
    tid = c.call('Target.createTarget', {'url': 'about:blank'})['targetId']
    sid = c.call('Target.attachToTarget', {'targetId': tid, 'flatten': True})['sessionId']
    c._watch(sid, tid, url)
    decide = c.guard.decide
    def noted(u, *a, **k):
        no = decide(u, *a, **k)
        last[0] = time.time()
        if no == 'write':
            hosts.add(urlparse(u).hostname)
        return no
    c.guard.decide = noted
    c.call('Page.navigate', {'url': url}, session=sid)
    end = time.time() + __LIMIT__
    while time.time() < end and not (hosts >= {'127.0.0.1', 'localhost'} and c.guard.writes > 40):
        c.wait_event('Never.sent', sid, 0.05)        # the guard answers Chrome meanwhile
    print('sending', flush=True)
    while sys.argv[2] == 'hold':                     # until the stage is stopped from outside
        c.wait_event('Never.sent', sid, 0.05)
    if tab:
        c.call('Target.closeTarget', {'targetId': tid})
        last[0] = time.time()
        while time.time() < end and time.time() - last[0] < 0.5:     # until Chrome asks about nothing more of that tab
            c.wait_event('Never.sent', sid, 0.05)
finally:
    c.close()
print('cancelled', c.guard.writes)
""".replace('__LIMIT__', str(LIMIT))
# The same in a Node stage.
CLOSE_JS = """const puppeteer = __PUPPETEER__;
const { guardPage } = require(__GUARD__);
(async () => {
  const b = await puppeteer.launch({ headless: 'new', executablePath: process.env.CHROME_BIN,
    args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'] });
  console.log('chrome', b.process().pid);
  const p = await b.newPage();
  const g = await guardPage(p, process.argv[2]);
  const hosts = new Set(), ask = g.line.ask;
  let last = Date.now();
  g.line.ask = (q) => ask(q).then((a) => {
    last = Date.now();
    if (q.op === 'decide' && a.no === 'write') hosts.add(new URL(q.url).hostname);
    return a;
  });
  const until = async (ok) => { for (const end = Date.now() + __LIMIT__ * 1000; Date.now() < end && !ok();) await new Promise((r) => setTimeout(r, 50)); };
  try {
    await g.load(() => p.goto(process.argv[2], { waitUntil: 'load', timeout: __LIMIT__ * 1000 }));
    await until(() => hosts.has('127.0.0.1') && hosts.has('localhost') && g.writes > 40);   // both are open and sending
    console.log('sending');
    if (process.argv[3] === 'hold') await new Promise(() => {});                            // until the tool is stopped from outside
    if (process.argv[3] === 'tab') { await p.close(); last = Date.now(); await until(() => Date.now() - last > 500); }
  } finally { await b.close(); await g.done(); }
  console.log('cancelled', g.writes);
})().catch((e) => { console.error(String(e && e.stack || e)); process.exit(1); });
"""


@unittest.skipUnless(NODE_OK, 'no Chrome or no puppeteer-core')
class Closing(Stage):
    """Chrome lets a request it holds for the guard go when the tab or the browser is closed in the ordinary way, and a
    beacon or a keepalive request outlives its page. Nothing may arrive, however the page is ended."""

    def ended(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        time.sleep(1.0)                                    # what a closing Chrome still sends arrives within this
        gets = [x[1] for x in self.srv.seen if x[0] == 'GET']
        self.assertTrue({'/storm', '/storm-inner'} <= set(gets), gets)                 # both were open and sending
        self.assertGreater(int(r.stdout.split('cancelled')[1].split()[0]), 20, r.stdout)
        self.assertEqual(self.srv.writes(), [], 'writes that reached the server')

    def py(self, how, **kw):
        return self.run_stage(PY, '-c', CLOSE_PY, self.u('/storm'), how, timeout=3 * LIMIT, **kw)

    def js(self):
        js = os.path.join(OUT, 'closing.cjs')
        os.makedirs(OUT, exist_ok=True)
        with open(js, 'w') as f:
            f.write(CLOSE_JS.replace('__PUPPETEER__', kit_env.puppeteer_require_js()).replace('__LIMIT__', str(LIMIT))
                    .replace('__GUARD__', json.dumps(os.path.join(ROOT, 'browser-guard.js'))))
        return js

    def node(self, how, **kw):
        os.makedirs(os.path.join(OUT, 'work'), exist_ok=True)
        r, _ = browser_guard.run_node(['node', self.js(), self.u('/storm'), how], self.u('/storm'), timeout=3 * LIMIT,
                                      env=env('work', **kw))
        return r

    def node_alone(self, how, **kw):
        """Not run by a Python stage: browser-guard.js starts browser_guard.py itself (click-test.js, onpage/render.js)."""
        return self.run_stage('node', self.js(), self.u('/storm'), how, timeout=3 * LIMIT, **kw)

    def test_render_check_chrome_closed_while_the_page_sends(self):
        self.ended(self.py('browser'))

    def test_render_check_tab_closed_while_the_page_sends(self):
        self.ended(self.py('tab'))

    def test_node_stage_chrome_closed_while_the_page_sends(self):
        self.ended(self.node('browser'))

    def test_node_stage_tab_closed_while_the_page_sends(self):
        self.ended(self.node('tab'))

    def test_node_stage_ends_cleanly_on_a_busy_machine(self):
        """On a busy machine the Node side is still reading what the killed Chrome sent when the stage is over, and it
        asked about those requests after it had stopped listening: the answer had no reader and the stage ended with
        BrokenPipeError. Busy loops make the machine busy here; they are stopped by their process ids."""
        busy = [subprocess.Popen([sys.executable, '-c', 'while True: pass'], stdin=subprocess.DEVNULL)
                for _ in range(min(max(os.cpu_count() or 4, 4), 8))]
        try:
            for _ in range(5):
                self.srv.seen.clear()
                self.ended(self.node('browser'))
        finally:
            for b in busy:
                b.kill()
            for b in busy:
                b.wait()

    def test_a_killed_chrome_leaves_nothing_in_the_temp_folder(self):
        """A Chrome that is killed removes nothing: its temp profile (render-check.py) and the folder of its lock
        socket (every Chrome) stayed in the temp folder. The stage removes them once Chrome is gone.
        A Node tool that no Python stage runs can only remove the folders it can name: an empty file that Chrome was
        making at the moment it was killed may stay, so folders are counted there."""
        for name, run, files in (('render-check.py', self.py, True), ('a Node stage', self.node, True),
                                 ('a Node tool run alone', self.node_alone, False)):
            tmp = tempfile.mkdtemp(prefix='kit-test-')         # in the system temp folder: Chrome needs a short path
            try:
                self.srv.seen.clear()
                self.ended(run('browser', TMPDIR=tmp))
                left = lambda: [x for x in os.listdir(tmp) if files or os.path.isdir(os.path.join(tmp, x))]
                end = time.monotonic() + 20
                while left() and time.monotonic() < end:
                    time.sleep(0.2)
                self.assertEqual(left(), [], f'{name}: left in the temp folder')
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


def gone(pid):
    """No such process runs any more (one that has ended and only waits to be collected counts as gone)."""
    try:
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rsplit(')', 1)[1].split()[0] in ('Z', 'X')
    except FileNotFoundError:
        if os.path.exists('/proc/self/stat'):
            return True
    except (OSError, IndexError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        pass
    return False


# session-title-check.py as it is, with one addition: it says which process its Chrome is.
TITLE_PY = """import importlib.util, subprocess, sys
real = subprocess.Popen
def popen(*a, **k):
    p = real(*a, **k)
    print('chrome', p.pid, flush=True)
    return p
subprocess.Popen = popen
spec = importlib.util.spec_from_file_location('title_stop', 'session-title-check.py')
st = importlib.util.module_from_spec(spec); spec.loader.exec_module(st)
sys.argv[1:] = sys.argv[1:3]
st.main()
"""


@unittest.skipUnless(NODE_OK, 'no Chrome or no puppeteer-core')
class Stopped(Stage):
    """A stage that is stopped from outside never reaches the end of its own code. Its Chrome is in a session of its
    own, so no signal to the stage's process group reaches it: left to itself it closes and sends what it was holding
    for the guard (render-check.py), or stays up with no guard (session-title-check.py, a Node tool)."""
    js = Closing.js

    def temp(self):
        """A temp folder for the stage and its Chrome; removed after the test, once nothing writes there any more."""
        tmp = tempfile.mkdtemp(prefix='kit-test-')

        def remove():
            for _ in range(30):
                shutil.rmtree(tmp, ignore_errors=True)
                if not os.path.exists(tmp):
                    break
                time.sleep(0.1)
        self.addCleanup(remove)
        return tmp

    def start(self, argv, sending, limit=False, **kw):
        """Start a stage, under `timeout` as run-full-audit.sh does when limit is set, and wait until sending() says
        its page sends. -> (the process to signal, its Chrome's process id). What is left is ended by process id."""
        os.makedirs(os.path.join(OUT, 'work'), exist_ok=True)
        out = os.path.join(OUT, f'stopped-{self.id().split(".")[-1]}.out')
        with open(out, 'w') as f:
            p = subprocess.Popen((['timeout', '--kill-after=30', '600'] if limit else []) + list(argv), stdout=f,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env('work', **kw), cwd=ROOT,
                                 start_new_session=True)

        def said():
            with open(out) as f:
                return f.read().split()
        chrome = lambda: int(said()[said().index('chrome') + 1]) if said().count('chrome') and said()[-1] != 'chrome' else 0

        def tidy():
            for pid in (chrome(), p.pid if p.poll() is None else 0):
                if pid and not gone(pid):
                    os.kill(pid, signal.SIGKILL)
            p.wait()
        self.addCleanup(tidy)
        end = time.monotonic() + LIMIT
        while time.monotonic() < end and p.poll() is None and not (chrome() and sending(said())):
            time.sleep(0.05)
        self.assertTrue(chrome() and sending(said()) and p.poll() is None, ' '.join(said())[-2000:])
        return p, chrome()

    def stopped(self, p, chrome, tmp=None, writes=True):
        p.wait(timeout=60)
        end = time.monotonic() + 15
        while time.monotonic() < end and not (gone(chrome) and not (tmp and os.listdir(tmp))):
            time.sleep(0.1)
        self.assertTrue(gone(chrome), 'the Chrome of the stopped stage is still running')
        time.sleep(1.0)                                    # what a Chrome left to itself sends arrives within this
        if writes:
            self.assertEqual(self.srv.writes(), [], 'writes that reached the server')
        if tmp:
            self.assertEqual(os.listdir(tmp), [], 'left in the temp folder')

    def render_check(self, limit, sig):
        tmp = self.temp()
        p, chrome = self.start([PY, '-c', CLOSE_PY, self.u('/storm'), 'hold'], lambda said: 'sending' in said, limit, TMPDIR=tmp)
        os.kill(p.pid, sig)                # to `timeout`, which passes it on to the stage and to its process group
        self.stopped(p, chrome, tmp)

    @unittest.skipUnless(shutil.which('timeout'), 'no timeout command')
    def test_render_check_stopped_by_the_time_limit_of_the_full_audit(self):
        """`timeout` signals the stage's process group, as it does when the time limit of run-full-audit.sh is over."""
        self.render_check(True, signal.SIGTERM)

    def test_render_check_told_to_stop(self):
        for sig in (signal.SIGTERM, signal.SIGHUP):
            self.srv.seen.clear()
            self.render_check(False, sig)

    @unittest.skipUnless(shutil.which('timeout'), 'no timeout command')
    def test_session_title_check_stopped_through_its_process_group(self):
        plan = os.path.join(OUT, 'title-plan.json')
        os.makedirs(OUT, exist_ok=True)
        with open(plan, 'w') as f:        # a page with no frame of another site (the tool does not watch those); busy for a while
            json.dump({'start': self.u('/storm-inner'), 'hops': [{'click_text': 'no such link'}] * 20}, f)
        tmp = self.temp()
        p, chrome = self.start([PY, '-c', TITLE_PY, plan, os.path.join(OUT, 'title.json')],
                               lambda said: any(x[1] == '/storm-inner' for x in self.srv.seen), True, TMPDIR=tmp)
        time.sleep(2.0)                    # the page sends, the guard cancels
        os.kill(p.pid, signal.SIGTERM)
        self.stopped(p, chrome, tmp)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'the watcher of a Node tool is for Linux')
    def test_a_node_tool_killed_outright_leaves_no_chrome(self):
        """Nothing in a killed process can act; the watcher guardPage started ends its Chrome. Chrome learns a moment
        before that its guard is gone, so a write can get out in that moment: only the Chrome is checked here."""
        p, chrome = self.start(['node', self.js(), self.u('/storm'), 'hold'], lambda said: 'sending' in said,
                               TMPDIR=self.temp())            # a killed tool tidies nothing: its Chrome's profile stays
        os.kill(p.pid, signal.SIGKILL)
        self.stopped(p, chrome, writes=False)


# A stand-in for a Node stage, without a browser: it asks its last question, stops listening, and then still asks
# about requests of a Chrome that is gone, as browser-guard.js did on a busy machine.
LATE_PY = """import json, os
r, w = (int(x) for x in os.environ['GUARD_FDS'].split(','))
rd = os.fdopen(r, 'rb')
ask = lambda d: os.write(w, (json.dumps(d) + chr(10)).encode())
assert 'watch' in json.loads(rd.readline())
ask({'id': 1, 'op': 'decide', 'url': 'http://site.example/a', 'method': 'PUT', 'kind': 'Fetch'})
assert json.loads(rd.readline())['no'] == 'write'
ask({'id': 2, 'op': 'mark'})
assert json.loads(rd.readline())['id'] == 2
rd.close()
for i in range(3, 400):
    ask({'id': i, 'op': 'decide', 'url': 'http://site.example/late', 'method': 'PUT', 'kind': 'Fetch'})
print('output complete')
"""


class Line(unittest.TestCase):
    def test_questions_after_the_stage_stopped_listening_do_not_break_it(self):
        os.makedirs(os.path.join(OUT, 'work'), exist_ok=True)
        tx.set_robots('http://site.example', tx.Robots('User-agent: *\nDisallow:\n'))
        r, g = browser_guard.run_node([sys.executable, '-c', LATE_PY], 'http://site.example/', timeout=60,
                                      env=dict(env('work'), CRAWL_DELAY='0'))
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, 'output complete', ''))
        self.assertIn(g.writes, (1, 2))                    # asked while the stage listened, and the first after; the rest dropped


class Policy(unittest.TestCase):
    """The decisions, without a browser."""

    def setUp(self):
        self.base = 'http://www.site.example'
        for h in (self.base, 'http://site.example'):
            tx.set_robots(h, tx.Robots('User-agent: *\nDisallow: /private/\n'))
        self.g = browser_guard.Guard(self.base + '/', pace=False)

    def test_navigations_and_frames(self):
        d = self.g.decide
        self.assertEqual(d(self.base + '/', main=True), '')
        self.assertEqual(d('http://site.example/private/f'), 'robots')         # a frame, www. or not
        self.assertIsNone(self.g.refused)
        self.assertEqual(d('http://other.example/private/f'), '')              # another site's frame is part of the page
        self.assertEqual(d('about:blank'), '')
        self.assertEqual(d(self.base + '/private/x', main=True), 'robots')
        self.assertIn('disallows ' + self.base + '/private/x', self.g.why())

    def test_writing(self):
        d, u = self.g.decide, 'http://other.example/x'
        for m, k in (('POST', 'Ping'), ('POST', 'CSPViolationReport'), ('POST', 'Document'), ('PUT', 'Fetch'),
                     ('DELETE', 'XHR'), ('PATCH', 'Fetch')):
            self.assertEqual(d(u, m, k), 'write', (m, k))
        for m, k in (('POST', 'Fetch'), ('POST', 'XHR'), ('GET', 'Fetch'), ('HEAD', 'Fetch'), ('OPTIONS', 'Fetch')):
            self.assertEqual(d(u, m, k), '', (m, k))
        self.g.clicked = True
        self.assertEqual((d(u, 'POST', 'Fetch'), d(u, 'GET', 'Fetch')), ('write', ''))


# Run before a stage's own code: every request's slot (the moment the pacer gave it, read back from pace.json) and the
# moment the pacer let it go are written out when the stage ends.
TIMED = """import atexit, json, time
_reserve, _wait, _rows = tx.Pacer.reserve, tx.Pacer.wait, []
def reserve(self):
    ahead = _reserve(self)
    try:
        with open(tx._pace_file()) as f:
            _rows.append([json.load(f)[self.host] - self.interval])
    except (OSError, ValueError, KeyError):
        _rows.append([None])
    return ahead
def wait(self):
    _wait(self)
    _rows[-1].append(time.time())
tx.Pacer.reserve, tx.Pacer.wait = reserve, wait
atexit.register(lambda: print(json.dumps(_rows)))
"""


class Pace(Stage):
    """What is checked is what the pacer decides: the slot each request got, and that no request was let go before
    its slot. When a request ARRIVES is not checked: that also depends on how long it takes to leave this machine
    after it was let go, which the pacer does not wait for (the first request of a process took 0.02 to 0.09 s on a
    busy machine, once 2 s on a very busy one, the next request 0.001 to 0.007 s), so arrival times made these tests
    fail now and then."""

    def stage(self, name, code, delay='1'):
        """-> [slot, let go at] of each request the stage made, in wall-clock seconds."""
        r = subprocess.run([PY, '-c', f'import sys; sys.path.insert(0, {ROOT!r}); import crawl_transport as tx\n{TIMED}{code}'],
                           capture_output=True, text=True, env=dict(env(name), CRAWL_DELAY=delay), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = json.loads(r.stdout.strip().splitlines()[-1])
        for slot, let_go in rows:
            self.assertGreaterEqual(let_go, slot - 0.02, rows)         # never before its slot
        return rows

    def gaps(self, rows):
        return [b[0] - a[0] for a, b in zip(rows, rows[1:])]

    def test_the_next_stage_waits_a_full_interval(self):
        rows = []
        for _ in range(3):                                             # each: robots.txt, then the page
            rows += self.stage('pace', f'tx.fetch({self.u("/frame")!r})')
        self.assertEqual((len(self.srv.seen), len(rows)), (6, 6))
        self.assertGreaterEqual(min(self.gaps(rows)), 0.999, self.gaps(rows))     # inside a stage and from one to the next

    def test_a_browser_that_closed_counts_as_the_last_request(self):
        before = self.stage('mark', f'tx.fetch({self.u("/frame")!r}); time.sleep(1.5); t = time.time();'
                                    f' tx.mark({self.srv.base!r}); _rows.append([t, t])')[-1][0]     # just before the mark
        rows = self.stage('mark', f'tx.fetch({self.u("/frame")!r})')
        self.assertGreaterEqual(rows[0][0] - before, 0.999, rows)

    def test_a_slow_site_keeps_its_crawl_delay_across_stages_and_a_bad_file_does_not_stop_one(self):
        rows = self.stage('slow', f'tx.set_robots({self.srv.base!r}, tx.Robots("User-agent: *\\nCrawl-delay: 3\\n"));'
                                  f'tx.fetch({self.u("/frame")!r})')
        rows += self.stage('slow', f'tx.fetch({self.u("/frame")!r})')
        self.assertEqual(len(rows), 3)
        self.assertGreaterEqual(self.gaps(rows)[0], 2.999, self.gaps(rows))       # the next stage's first request
        with open(os.path.join(OUT, 'slow', 'pace.json'), 'w') as f:
            f.write('not json')
        n = len(self.srv.seen)
        self.stage('slow', f'tx.fetch({self.u("/frame")!r})')
        self.assertEqual(len(self.srv.seen) - n, 2)


if __name__ == '__main__':
    unittest.main(verbosity=1)
