#!/usr/bin/env python3
"""render-check.py reads the page the way Google's renderer does, and the rendering rules say so: the verdict read at
5 s of page time with the late read kept apart, the window stretched to the page height and never scrolled, the full
redirect hop count, the page's own security policy refusals kept, a 429 on the site's own files, the AI crawler wording.
Run: python3 -I tests/test_render_limits.py

Fixtures (hand-made, tests/fixtures/render-limits/, JSON written by make-fixtures.py there):
  crawl.json + render.json       limits.example (invented), the render record as render-check.py writes it
  render-old.json                the same without the timed-read fields (a render made before the 5-second read)
  timed.html tall.html csp.html redir.html limited.html js/own.js
                                 served by a local server (127.0.0.1 only) to render-check.py (headless Chrome)
Output files are overwritten under tests/_out/p3/render-limits/ (nothing deleted). No website is fetched.
"""
import http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'render-limits')
OUT = os.path.join(HERE, '_out', 'p3', 'render-limits')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import by_id      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'RUN_TMP', 'http_proxy', 'https_proxy', 'HTTP_PROXY',
                                                         'HTTPS_PROXY')}
ENV.update(CRAWL_DELAY='0', NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')

TIMED = ('js-content-rendered', 'js-server-rendering', 'js-links-rendered', 'js-failed-files', 'js-console-errors',
         'js-own-files-refused', 'mb-parity-title', 'mb-parity-canonical', 'mb-parity-schema', 'mb-parity-content', 'mb-parity-links')
CHANGED = TIMED
FORBIDDEN = re.compile(r"\bour tests?\b", re.I)      # internal wording never reaches a rule's text

# A blanket claim about AI crawlers and scripts, in either direction. A crawler group with a hedge before it
# (some, other, which, few, certain) is not a blanket claim.
_HEDGE = r"(?<!some )(?<!other )(?<!which )(?<!few )(?<!certain )"
_SUBJ = (_HEDGE + r"\b(?:AI|LLM|GenAI)(?:[/ -](?:AI|LLM))? (?:search |answer |chat )?"
         r"(?:crawlers?|bots?|spiders?|search tools|tools|assistants|search engines|engines|agents|search)\b")
_RUN = r"(?:run|execute|render|process|load)"
BLANKET = re.compile(
    # "AI crawlers do not / never / cannot / won't run ...", "AI search, which never runs scripts"
    _SUBJ + r"[^.;:]{0,60}?\b(?:do not|does not|don['’]t|doesn['’]t|(?<!almost )never(?! or almost never)|cannot|"
            r"can['’]t|will not|won['’]t|(?:are|is) unable to|(?:are|is) not able to|fail to|fails to) " + _RUN +
    # "No AI crawler runs scripts", "none of the AI crawlers run"
    r"|\bno " + _SUBJ + r"[^.;:]{0,20}? " + _RUN + r"s?\b"
    r"|\bnone of the " + _SUBJ + r"[^.;:]{0,20}? " + _RUN + r"s?\b"
    # "AI crawlers read only the raw HTML", "..., and AI crawlers, read only the raw one"
    r"|" + _SUBJ + r"[^.;:]{0,60}?\b(?:(?:read|see|fetch|get|use)s? only|only (?:read|see|fetch|get|use)s?) "
           r"(?:the |your |a )?(?:raw|HTML|source|server|unrendered|initial)"
    # "AI crawlers skip / ignore JavaScript"
    r"|" + _SUBJ + r"[^.;:]{0,30}?\b(?:skip|ignore)s? (?:all |the |your |page |a page['’]s )*(?:JavaScript|scripts?|JS)\b"
    # the products named in place of the crawlers
    r"|\b(?:ChatGPT|Claude|Perplexity|Gemini|Copilot)\b(?:,? (?:and |or )?(?:ChatGPT|Claude|Perplexity|Gemini|Copilot)\b)*"
    r" (?:do not|does not|don['’]t|doesn['’]t|never|cannot|can['’]t|will not|won['’]t) " + _RUN +
    # the opposite blanket claim: "AI crawlers run scripts", "all AI crawlers render", "AI crawlers do run"
    r"|" + _SUBJ + r" (?:all |each |now |do |does |can |will |always )*" + _RUN + r"s?\b"
    r"|\b(?:all|every|each|any)(?: of the)? " + _SUBJ + r"[^.;:]{0,30}? " + _RUN + r"s?\b"
    # plain forms
    r"|they do not run scripts|never run (?:JavaScript|scripts) at all|most AI search tools", re.I)
BLANKET_YES = (
    "AI crawlers do not run scripts anything", "AI crawlers don't run anything", "AI crawlers never run anything",
    "most AI crawlers never run JavaScript at all", "AI crawlers do not run the page's scripts",
    "Most AI crawlers do not run page scripts",
    "Google may index either title, depending on whether its rendering pass runs; other search engines and AI "
    "crawlers read only the raw one.",
    "Google may index either title, depending on whether its rendering pass runs; crawlers that do not run "
    "scripts, and AI crawlers, read only the raw one.",
    "AI search tools such as ChatGPT, Claude and Perplexity read only the HTML your server sends",
    "No AI crawler runs scripts", "AI crawlers read only the raw HTML", "AI bots won't execute JavaScript",
    "AI bots will not execute JavaScript", "LLM crawlers never render pages", "AI search, which never runs scripts",
    "ChatGPT and Claude do not run scripts", "ChatGPT, Claude and Perplexity don't run JavaScript",
    "Most AI crawlers skip JavaScript", "AI crawlers are unable to run scripts", "AI crawlers only see the raw HTML",
    "none of the AI crawlers run scripts", "AI crawlers cannot render a page",
    # the opposite blanket claim
    "AI crawlers run scripts", "all AI crawlers render", "All AI crawlers run scripts", "AI crawlers always render",
    "AI crawlers do run scripts", "every AI crawler runs JavaScript", "AI bots execute JavaScript",
    "AI search engines render pages")
BLANKET_NO = (
    "Some AI crawlers never or almost never run a page's scripts",
    "some AI crawlers never run scripts", "crawlers that do not run scripts, some AI crawlers among them, read only "
    "the raw one", "other search engines and some AI crawlers read only the raw one",
    "Some AI crawlers read only the HTML your server sends", "other AI crawlers do run it, but none "
    "is sure to", "Some AI crawlers ran no page scripts or almost none when measured", "others do run scripts, but "
    "no AI crawler is sure to", "not guaranteed to reach any AI crawler", "ClaudeBot ran no scripts and GPTBot "
    "almost none when measured", "Google and most AI crawlers do not read these words")


def run_rules(name, render):
    out = os.path.join(OUT, name, 'rules.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), os.path.join(FIX, 'crawl.json'),
                        '--out', out, '--render', render, '--only', ','.join(TIMED + ('js-title-changed',))],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(out) as f:
        return {x['id']: x for x in json.load(f)['rules']}


def lv(row):
    return {re.sub(r'^https://limits\.example', '', e['url']): e['level'] for e in row['affected_urls']}


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = run_rules('new', os.path.join(FIX, 'render.json'))
        cls.old = run_rules('old', os.path.join(FIX, 'render-old.json'))

    # ---- rules that judge the verdict read need a record read at 5 s in a stretched window
    def test_old_record_is_not_measured_never_pass_or_fail(self):
        for rid in TIMED:
            self.assertEqual(self.old[rid]['status'], 'not_measured', rid)
            self.assertIn('not at 5 seconds of page time', self.old[rid]['why_not_measured'], rid)
        self.assertEqual(self.old['js-title-changed']['status'], 'pass')          # an unchanged rule still reads it

    def test_new_record_is_judged(self):
        self.assertEqual(lv(self.new['js-content-rendered']), {'/csr': 'fail'})            # /late-read left out
        self.assertEqual(self.new['js-server-rendering']['status'], 'fail')
        self.assertEqual(lv(self.new['js-links-rendered']), {'/csr': 'warn', '/phone-less': 'warn'})
        self.assertEqual(lv(self.new['mb-parity-links']), {'/phone-less': 'warn'})
        for rid in ('mb-parity-title', 'mb-parity-canonical', 'mb-parity-schema', 'mb-parity-content'):
            self.assertEqual(self.new[rid]['status'], 'pass', rid)

    def test_a_page_whose_timing_failed_is_left_out(self):
        with open(os.path.join(FIX, 'render.json')) as f:
            d = json.load(f)
        csr = next(p for p in d['pages'] if p['url'].endswith('/csr'))
        csr['desktop'].pop('clock')                                       # render-check.py's untimed fallback read
        path = os.path.join(OUT, 'untimed', 'render.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            json.dump(d, f)
        R = run_rules('untimed', path)
        self.assertEqual(R['js-content-rendered']['status'], 'pass')      # the CSR page was read untimed: left out
        self.assertIn('1 read untimed, left out', R['js-content-rendered']['note'])
        self.assertEqual(R['js-content-rendered']['checked'], 6)          # 8 pages: /csr untimed, /late-read late

    # ---- a read past 5,300 ms of page time (a page still loading) is left out, with the reason
    def test_a_late_read_is_left_out_with_the_reason(self):
        R = self.new
        self.assertNotIn('/late-read', lv(R['js-content-rendered']))
        self.assertNotIn('/late-read', lv(R['js-links-rendered']))
        self.assertNotIn('/late-read', lv(R['mb-parity-links']))
        self.assertIn('1 read after 5,300 ms of page time (still loading), left out', R['js-content-rendered']['note'])
        self.assertIn('/late-read', R['js-content-rendered']['note'])
        self.assertEqual(R['js-content-rendered']['checked'], 7)
        with open(os.path.join(FIX, 'render.json')) as f:
            d = json.load(f)
        d['pages'] = [p for p in d['pages'] if p['url'].endswith('/late-read')]
        path = os.path.join(OUT, 'late-only', 'render.json')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            json.dump(d, f)
        L = run_rules('late-only', path)
        for rid in TIMED:
            self.assertEqual(L[rid]['status'], 'not_measured', rid)
            self.assertIn('at 7065 ms: the page was still loading', L[rid]['why_not_measured'], rid)

    # ---- a 429 on the site's own script is listed for the operator, never in the client rule
    def test_429_on_own_files_is_operator_only(self):
        self.assertNotIn('/rate-own', lv(self.new['js-failed-files']))   # a refusal of the audit: not a client item
        self.assertNotIn('/rate-other', lv(self.new['js-failed-files']))
        R = self.new['js-own-files-refused']
        self.assertEqual(lv(R), {'/rate-own': 'warn'})
        self.assertEqual(R['audience'], 'operator')                       # checks-to-findings.py: RULES_OPERATOR
        self.assertIn("the server refused the audit's request", R['affected_urls'][0]['note'])
        self.assertIn('does not retry a failed file inside a render', R['affected_urls'][0]['note'])
        self.assertEqual(by_id('js-console-errors').audience, 'operator')  # the inline CSP item: operator only too

    # ---- the page's own policy refusing its own code
    def test_csp_refusals_of_own_code_warn(self):
        self.assertEqual(lv(self.new['js-failed-files']).get('/csp-own'), 'warn')       # own script file refused
        self.assertNotIn('/csp-report-only', lv(self.new['js-failed-files']))          # another site's file: no item
        self.assertEqual(lv(self.new['js-console-errors']), {'/csp-own': 'warn'})      # own inline script refused
        note = self.new['js-console-errors']['affected_urls'][0]['note']
        self.assertIn('refused 1 inline script', note)
        self.assertIn('script-src https://cdn.allowed.example', note)

    # ---- wording
    def test_ai_crawler_wording(self):
        # some AI crawlers never or almost never run scripts, others do; no blanket claim either way
        openai = ("GPTBot and OAI-SearchBot are both OpenAI's: GPTBot gathers training data, OAI-SearchBot feeds "
                  "ChatGPT search.")
        for rid in ('js-content-rendered', 'js-server-rendering'):
            why = by_id(rid).why
            self.assertIn("Some AI crawlers never or almost never run a page's scripts (ClaudeBot and GPTBot when "
                          "measured)", why)
            self.assertIn('do run scripts', why)
            self.assertNotIn("AI crawlers do not run the page's scripts", why)
            self.assertNotIn('most AI crawlers', why)
        self.assertIn('is not guaranteed to reach any of them', by_id('js-content-rendered').why)
        self.assertIn(openai, by_id('js-content-rendered').why)                    # whose crawlers they are
        self.assertTrue(by_id('js-server-rendering').why.endswith(
            "others do run scripts, but no AI crawler is sure to. GPTBot gathers OpenAI's training data; ChatGPT "
            "search reads through OAI-SearchBot, which did run scripts when measured."))
        self.assertIn('other search engines and some AI crawlers read only the raw one', by_id('js-title-changed').why)
        for rid in ('js-h1-changed', 'js-script-only-links'):
            self.assertIn('some AI crawlers among them', by_id(rid).why, rid)
        self.assertIn('Crawlers that do not run scripts, some AI crawlers among them, fetch none of them.',
                      by_id('lk-onclick-navigation').why)
        links = by_id('js-script-only-links').why
        self.assertNotIn('most AI search tools', links)
        self.assertIn('some AI crawlers among them, do not see them (ClaudeBot ran no scripts and GPTBot almost none '
                      "when measured), and Google follows such links late and only some of the time. GPTBot gathers "
                      "OpenAI's training data; ChatGPT search reads through OAI-SearchBot, which did run scripts when "
                      "measured, though no AI crawler is sure to.", links)
        with open(os.path.join(ROOT, 'checks-to-findings.py'), encoding='utf-8') as f:
            shells = re.sub(r'"\s*\n\s*f?"', '', f.read())      # join string literals split over lines
        self.assertIn("other AI crawlers do run it, but none is sure to (GPTBot gathers OpenAI's training data; "
                      "ChatGPT search reads through OAI-SearchBot, which did run JavaScript when measured). This one "
                      "cause", shells)
        self.assertIn('including some of the crawlers behind the AI assistants people now ask for recommendations — '
                      'never or almost never run scripts.', shells)
        for rid in ('js-content-rendered', 'js-server-rendering', 'js-schema-only-rendered', 'js-script-only-links',
                    'js-links-rendered'):                                           # GPTBot never named alone
            self.assertIn('OAI-SearchBot', by_id(rid).why, rid)
        self.assertIn('Some AI crawlers are of that kind (ClaudeBot ran none and GPTBot almost none when measured); '
                      'others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts, but no AI crawler is '
                      'sure to.', by_id('js-links-rendered').why)
        sch = by_id('js-schema-only-rendered')
        self.assertIn('Some AI crawlers read only the HTML your server sends', sch.why)
        self.assertIn(openai, sch.why)
        self.assertIn('not guaranteed to reach any AI crawler', sch.why)
        self.assertNotIn('they do not run scripts', sch.why)
        self.assertNotIn('Most AI crawlers do not run page scripts', sch.false_positives)
        self.assertIn('Some AI crawlers ran no page scripts or almost none when measured (ClaudeBot, GPTBot) and '
                      'others did run them (OAI-SearchBot, Meta-ExternalAgent); how much AI tools use structured '
                      'data is not known, so the severity is at most medium.', sch.false_positives)

    def test_no_rule_says_ai_crawlers_run_no_scripts(self):
        # no blanket claim about AI crawlers and scripts, in either direction, in any rule's text, in RULES.md or in
        # the report's finding templates
        from rules.catalog import CATALOG as RULES
        self.assertGreater(len(RULES), 300)
        for r in RULES:
            for k in ('name', 'checks', 'why', 'fix', 'false_positives', 'client_title', 'overlaps'):
                v = getattr(r, k, None) or ''
                v = v if isinstance(v, str) else json.dumps(v)
                m = BLANKET.search(v)
                self.assertIsNone(m, (r.id, k, m.group(0) if m else ''))
        for name in ('RULES.md', 'checks-to-findings.py', os.path.join('rules', 'render.py')):
            with open(os.path.join(ROOT, name), encoding='utf-8') as f:
                text = re.sub(r'"\s*\n\s*f?"', '', f.read())      # join string literals split over lines
            m = BLANKET.search(text)
            self.assertIsNone(m, (name, m.group(0) if m else ''))

    def test_the_blanket_pattern_catches_both_directions(self):
        for phrase in BLANKET_YES:
            self.assertIsNotNone(BLANKET.search(phrase), phrase)
        for phrase in BLANKET_NO:
            m = BLANKET.search(phrase)
            self.assertIsNone(m, (phrase, m.group(0) if m else ''))

    def test_rule_text_has_no_internal_wording(self):
        for rid in CHANGED:
            r = by_id(rid)
            for k in ('name', 'checks', 'why', 'fix', 'false_positives', 'client_title'):
                v = getattr(r, k) or ''
                self.assertIsNone(FORBIDDEN.search(json.dumps(v)), (rid, k))


# ---------------------------------------------------------------------------------------------- capture (Chrome)
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ct='text/html; charset=utf-8', headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        m = re.fullmatch(r'/r/(\d+)/(\d+)(\.js)?', p)
        if m:                                       # a chain of N redirects, then the answer
            n, i, ext = int(m.group(1)), int(m.group(2)), m.group(3) or ''
            if i < n:
                return self.send(302, headers=[('Location', f'/r/{n}/{i + 1}{ext}')])
            return self.send(200, b'var hopsDone = 1;' if ext else b'arrived', 'text/javascript' if ext else 'text/plain')
        if p == '/js/limited.js':
            return self.send(429, b'slow down', 'text/plain', [('Retry-After', '30')])
        f = os.path.join(FIX, p.lstrip('/'))
        if p == '/slow.png':                        # answers after 7 s of real time
            import time as _t
            _t.sleep(7)
            return self.send(200, b'', 'image/png')
        if p.endswith(('.html', '.js')) and os.path.isfile(f):
            with open(f, 'rb') as fh:
                body = fh.read()
            hdr = [('Content-Security-Policy', 'script-src https://cdn.example.test')] if p == '/csp.html' else []
            return self.send(200, body, 'text/javascript' if p.endswith('.js') else 'text/html; charset=utf-8', hdr)
        self.send(404, b'not found')


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import fcntl
        os.makedirs(os.path.join(OUT, 'capture'), exist_ok=True)
        cls._lock = open(os.path.join(OUT, 'capture.lock'), 'w')       # one run of this class at a time
        fcntl.flock(cls._lock, fcntl.LOCK_EX)
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.base = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        py = VPY if os.path.exists(VPY) else sys.executable
        cls.out = os.path.join(OUT, 'capture', 'render.json')
        cls.rc = subprocess.run([py, os.path.join(ROOT, 'render-check.py'), '--json', cls.out,
                                 *[cls.base + x for x in ('/timed.html', '/tall.html', '/csp.html', '/redir.html',
                                                          '/limited.html', '/slow.html', '/popup.html')]],
                                capture_output=True, text=True, env=ENV, cwd=os.path.join(OUT, '..'),
                                stdin=subprocess.DEVNULL, timeout=600)
        with open(cls.out) as f:
            cls.d = json.load(f)
        cls.pages = {p['url'].replace(cls.base, ''): p for p in cls.d['pages']}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        cls._lock.close()

    def test_record_says_how_it_was_read(self):
        self.assertIn(self.rc.returncode, (0, 3), self.rc.stdout[-2000:] + self.rc.stderr[-2000:])
        self.assertEqual(self.d['verdict']['page_time_ms'], 5000)
        for u, p in self.pages.items():
            self.assertEqual(p['status'], 'ok', u)
            for side in ('desktop', 'phone'):
                c = p[side]['clock']
                self.assertEqual(c['verdict_ms'], 5000, (u, side))
                self.assertTrue(4990 <= c['read_ms'] <= 5300, (u, side, c))
                self.assertFalse(c['late_read'], (u, side))
                self.assertEqual(p[side]['window']['scroll_y'], 0, (u, side))
            self.assertTrue(re.match(r'page time 5[0-2]\d\d ms, window', p['content_read']), (u, p['content_read']))

    # ---- page time counts from navigation, a slow file included
    def test_slow_page_is_cut_at_five_seconds_of_page_time(self):
        s = self.pages['/slow.html']
        self.assertEqual(s['desktop']['links_internal'], 1)               # /t3000 only, never /t6000
        self.assertEqual(s['phone']['links_internal'], 1)
        self.assertEqual(s['desktop']['late']['added']['links'], 1)       # /t6000 appears in the late read

    # ---- the screenshot is taken at the 5 s read, so a popup at 10 s does not gate the page
    def test_screenshot_at_the_five_second_read(self):
        self.assertEqual(self.pages['/popup.html']['visual'], 'OK')

    # ---- text added at 3 s is in the verdict, text added at 7 s only in the late fields
    def test_five_second_cut(self):
        t = self.pages['/timed.html']
        d, late = t['desktop'], t['desktop']['late']
        self.assertEqual(d['links_internal'], 1)                          # /three only, never /seven
        self.assertEqual(d['jsonld_types'], [])                           # the 7 s JSON-LD is not in the verdict
        self.assertEqual(t['phone']['links_internal'], 1)                 # the phone read is cut at 5 s as well
        self.assertEqual(t['phone']['jsonld_types'], [])
        self.assertEqual(t['words_rendered'] - t['words_raw'], 9)          # the 3 s paragraph and link (9 words) only
        self.assertGreaterEqual(late['at_ms'], 15000)
        self.assertEqual(late['added']['links'], 2)                       # /seven and /seven-b
        self.assertEqual(late['added']['jsonld_blocks'], 1)
        self.assertEqual(late['added']['jsonld_types'], ['LocalBusiness'])
        self.assertGreater(late['added']['words'], 0)
        self.assertGreater(late['added']['text_len'], 0)
        nothing = self.pages['/csp.html']['desktop']['late']['added']     # a page that adds nothing late
        self.assertEqual((nothing['words'], nothing['links'], nothing['jsonld_blocks']), (0, 0, 0))

    # ---- the window is as tall as the page; in-view loaders run, scroll loaders do not
    def test_window_stretched_never_scrolled(self):
        w = self.pages['/tall.html']['desktop']['window']
        self.assertGreater(w['scroll_height'], 3000)
        self.assertEqual(w['height'], w['scroll_height'])
        self.assertFalse(w['capped'])
        self.assertGreaterEqual(w['inner_height'], w['scroll_height'])
        self.assertEqual(w['scroll_y'], 0)
        d = self.pages['/tall.html']['desktop']
        self.assertEqual(d['links_internal'], 1)                          # /in-view (the bottom came into view)
        self.assertEqual(d['late']['links_internal'], 1)                  # /scroll-only never: nothing scrolls
        self.assertEqual(self.pages['/tall.html']['phone']['links_internal'], 1)
        self.assertEqual(self.pages['/timed.html']['desktop']['window']['height'], 3000)   # never below 3,000 px

    # ---- the true hop count past 10
    def test_full_hop_count(self):
        red = {x['first_hop']['url'].replace(self.base, ''): x
               for x in self.pages['/redir.html']['desktop']['requests']['redirected']}
        s12 = red['/r/12/0.js']
        self.assertEqual(len(s12['hops']), 10)                            # the stored list stays cut at 10
        self.assertEqual(s12['hops_n'], 12)
        self.assertEqual(s12['last_hop']['url'].replace(self.base, ''), '/r/12/11.js')
        self.assertEqual(s12['status'], 200)
        self.assertEqual((red['/r/20/0']['hops_n'], red['/r/20/0']['status']), (20, 200))   # 20 redirects load
        for n in (21, 25):                                                # more than 20: Chrome gives up
            r = red[f'/r/{n}/0']
            self.assertIn('TOO_MANY_REDIRECTS', r['error'] or '', r)
            self.assertEqual(r['hops_n'], 20, r)
            self.assertTrue(r['loop'])

    # ---- what the page's own policy refused is kept (still not a console error)
    def test_csp_refusals_kept(self):
        d = self.pages['/csp.html']['desktop']
        c = d['console']
        self.assertEqual(c['errors'], 0)                                  # a refusal is not a console error
        self.assertEqual(c['policy_n'], 2)
        inl = next(x for x in c['policy'] if x['blocked'] == 'inline')
        self.assertEqual((inl['kind'], inl['directive'], inl['report_only']),
                         ('script', 'script-src https://cdn.example.test', False))
        own = next(x for x in c['policy'] if x['blocked'] != 'inline')
        self.assertTrue(own['blocked'].endswith('/js/own.js'))
        self.assertEqual(own['kind'], 'script')
        b = d['requests']['blocked']
        self.assertEqual([(x['url'].replace(self.base, ''), x['type'], x['reason']) for x in b],
                         [('/js/own.js', 'Script', 'csp')])

    # ---- the 429 of the site's own script is recorded with its status
    def test_rate_limited_file_recorded(self):
        f = self.pages['/limited.html']['desktop']['requests']['failed']
        self.assertIn(('/js/limited.js', 'Script', 429), [(x['url'].replace(self.base, ''), x['type'], x['status'])
                                                         for x in f])


if __name__ == '__main__':
    unittest.main(verbosity=1)
