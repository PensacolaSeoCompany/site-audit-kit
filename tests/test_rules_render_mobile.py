#!/usr/bin/env python3
"""JavaScript Rendering and Mobile rules (rules/render.py, rules/mobile.py, rules/renderdata.py), the three
file-redirect rules (rules/redirects.py) that now read the browser render, the render record render-check.py writes
(--json <case>/render.json) and the extract schema 7 fields of full-extract.py.
Run: python3 -I tests/test_rules_render_mobile.py

Fixtures (hand-made, tests/fixtures/rules/render/, written by make-fixtures.py there):
  good-crawl.json + good-render.json    rendergood.example: every rule here passes (with legitimate variants inside)
  bad-crawl.json  + bad-render.json     renderbad.example: every rule here fails or warns, one page per case
Other cases (no, stale or foreign render, refusals, bot-check pages, a page that changed) are built from those. The
capture tests run full-extract.py and render-check.py (headless Chrome) against a local server only (127.0.0.1).
Output files are overwritten under tests/_out/rules/rules_render_mobile/ (nothing deleted).
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'render')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_render_mobile')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'CHECK_IMAGES', 'CHECK_EXTERNAL', 'CHECK_TLS', 'CRAWL_NO_AE',
                                                         'RUN_TMP', 'http_proxy', 'https_proxy', 'HTTP_PROXY',
                                                         'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none', CHECK_TLS='0')
CATS = ('JavaScript Rendering', 'Mobile')
RD = ('rd-resource-redirect-broken', 'rd-resource-redirect-loop', 'rd-resource-redirect-chain')

BAD = {
    'js-title-missing-rendered': 'fail', 'js-description-missing-rendered': 'fail', 'js-h1-missing-rendered': 'fail',
    'js-canonical-missing-rendered': 'warn', 'js-canonical-changed': 'fail', 'js-robots-changed': 'fail',
    'js-title-changed': 'fail', 'js-description-changed': 'warn', 'js-h1-changed': 'warn',
    'js-content-rendered': 'fail', 'js-server-rendering': 'fail', 'js-links-rendered': 'warn',
    'js-hashbang-links': 'fail', 'js-document-write': 'warn', 'js-console-errors': 'fail', 'js-failed-files': 'fail',
    'mb-viewport-fixed-width': 'fail', 'mb-viewport-several': 'fail', 'mb-viewport-settings': 'warn',
    'mb-image-map': 'warn', 'mb-mobile-alternate': 'fail', 'mb-horizontal-scroll': 'fail', 'mb-small-text': 'warn',
    'mb-screen-cover': 'warn', 'mb-parity-title': 'fail', 'mb-parity-canonical': 'fail', 'mb-parity-schema': 'fail',
    'mb-parity-content': 'fail', 'mb-parity-links': 'warn',
    'rd-resource-redirect-broken': 'fail', 'rd-resource-redirect-loop': 'fail', 'rd-resource-redirect-chain': 'fail',
    'js-own-files-refused': 'warn',      # /r-failed's own script answered 429 during the render
}
# lines no search engine publishes (font size, screen cover, console errors, parity lines, link ratio) and advice
# that is no fault on its own (document.write, viewport settings, image maps)
OPERATOR = {'js-links-rendered', 'js-document-write', 'js-console-errors', 'mb-small-text', 'mb-screen-cover',
            'mb-parity-content', 'mb-parity-links', 'mb-viewport-settings', 'mb-image-map',
            'js-own-files-refused'}      # a refusal of the audit's request is not a client finding
OVERLAPPING = {'js-title-missing-rendered', 'js-description-missing-rendered', 'js-h1-missing-rendered',
               'js-canonical-missing-rendered', 'js-title-changed', 'js-content-rendered', 'js-server-rendering'}
CRAWL_ONLY = {'js-hashbang-links', 'js-document-write', 'mb-viewport-fixed-width', 'mb-viewport-several',
              'mb-viewport-settings', 'mb-image-map', 'mb-mobile-alternate'}
RENDER = set(BAD) - CRAWL_ONLY
ONLY = ','.join(BAD)


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, name, 'rules.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    only = [] if '--only' in extra else ['--only', ONLY]
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *only,
                        *extra], capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(out) as f:
        d = json.load(f)
    return d, {x['id']: x for x in d['rules']}, out


def load(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def save(d, name):
    p = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def fx(kind, crawl=None, render=None, name=None):
    """Run these rules on the good or bad fixture, with an edited crawl and render when given."""
    c = save(crawl, f'{name}-crawl.json') if crawl is not None else os.path.join(FIX, f'{kind}-crawl.json')
    if render is False:
        return run_rules(name or kind, c, '--no-render')
    r = save(render, f'{name}-render.json') if render is not None else os.path.join(FIX, f'{kind}-render.json')
    return run_rules(name or kind, c, '--render', r)


def lv(row):
    return {re.sub(r'^https?://[^/]+', '', x['url']): x['level'] for x in row['affected_urls']}


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


# ===================================================================================================== catalog
# four rules on the later reads, tested in tests/test_render_late_scroll.py (their fixtures carry the new reads)
LATER = {'js-content-after-5s', 'js-scroll-only-content', 'js-schema-only-rendered', 'js-script-only-links'}


class Catalog(unittest.TestCase):
    def test_every_rule_has_a_case(self):
        mine = [r for r in CATALOG if r.category in CATS]
        self.assertEqual(({r.id for r in mine} - LATER) | set(RD), set(BAD))
        self.assertTrue(LATER <= {r.id for r in mine})
        self.assertEqual({c: sum(1 for r in mine if r.category == c) for c in CATS},
                         {'JavaScript Rendering': 21, 'Mobile': 13})
        for rid in RD:
            self.assertEqual(by_id(rid).category, 'Redirects')
            self.assertEqual(by_id(rid).needs, 'render')
    def test_operator_only_and_client_text(self):
        for rid in OPERATOR:
            self.assertEqual(by_id(rid).audience, 'operator', rid)
            self.assertFalse(by_id(rid).client_title, rid)
            self.assertIn('Operator only', by_id(rid).false_positives, rid)     # said per rule in the catalog
        client = {r.id for r in CATALOG if r.category in CATS and r.audience == 'client'} - LATER
        self.assertEqual(client, set(BAD) - OPERATOR - set(RD))
        self.assertEqual(len(client), 20)
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            orules = json.load(f)
        pats = [x['re'] for x in orules['page_forbidden'] + orules['finding_forbidden']]
        for rid in client | set(RD):
            r = by_id(rid)
            for t in [r.name, r.checks, r.why, r.fix] + list(r.client_title or ()):
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker|aggregateRating|star rating|\d+ characters', t, re.I),
                                  (r.id, t))
            if not r.overlaps:                                             # a client rule that can fail has a title
                self.assertTrue(r.client_title, rid)

    def test_overlaps_name_the_existing_findings(self):
        for rid in OVERLAPPING:
            self.assertTrue(by_id(rid).overlaps, rid)
        self.assertIn('JavaScript rewrites your page titles', by_id('js-title-changed').overlaps)
        self.assertIn('empty shells until JavaScript', by_id('js-content-rendered').overlaps)
        self.assertIn('content-attribution.py', by_id('js-content-rendered').overlaps)
        for rid in set(BAD) - OVERLAPPING - OPERATOR:
            self.assertFalse(by_id(rid).overlaps, rid)

    def test_rules_md_lists_them_and_the_pointer(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for rid in BAD:
            self.assertIn(f'### {rid}:', md)
        self.assertIn('## JavaScript Rendering (21 rules)', md)
        self.assertIn('## Mobile (13 rules)', md)
        self.assertIn('see `cr-robots-blocks-css-js`', md)


# ===================================================================================================== the rules
class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bad = fx('bad')[1]
        cls.good = fx('good')[1]

    def test_every_b5_rule_fails_or_warns_on_the_bad_site(self):
        got = {rid: self.bad[rid]['status'] for rid in BAD}
        self.assertEqual(got, BAD)

    def test_every_b5_rule_passes_on_the_good_site(self):
        bad = {rid: (r['status'], r.get('why_not_measured')) for rid, r in self.good.items() if r['status'] != 'pass'}
        self.assertEqual(bad, {})
        self.assertEqual(self.good['mb-mobile-alternate']['checked'], 0)          # nothing of that kind to check

    def test_items_and_notes(self):
        B = self.bad
        self.assertEqual(lv(B['js-title-changed']), {'/r-title': 'fail'})
        self.assertIn("after scripts 'Rewritten by a script'", B['js-title-changed']['examples'][0]['note'])
        self.assertEqual(lv(B['js-robots-changed']), {'/r-noindex': 'fail'})
        self.assertEqual(B['js-robots-changed']['examples'][0]['note'], 'noindex added by scripts')
        self.assertEqual(lv(B['js-canonical-changed']), {'/r-canon': 'fail'})
        self.assertEqual(lv(B['js-title-missing-rendered']), {'/r-empty': 'fail'})
        self.assertIn('the raw HTML has none either', B['js-title-missing-rendered']['examples'][0]['note'])
        self.assertEqual(lv(B['js-hashbang-links']), {'/hashbang': 'fail', '/fragment-meta': 'fail'})
        self.assertEqual(lv(B['js-failed-files']), {'/r-failed': 'fail'})
        self.assertIn('Script https://renderbad.example/js/app.js (404)', B['js-failed-files']['examples'][0]['note'])
        self.assertIn('2 file(s)', B['js-failed-files']['examples'][0]['note'])         # the 429 is not a failed file
        self.assertEqual(lv(B['js-own-files-refused']), {'/r-failed': 'warn'})
        self.assertIn('vendor.js', B['js-own-files-refused']['examples'][0]['note'])
        self.assertEqual(lv(B['rd-resource-redirect-broken']), {'/r-redirects': 'fail'})
        self.assertIn('gone.png redirects to 404', B['rd-resource-redirect-broken']['examples'][0]['note'])
        self.assertIn('loops', B['rd-resource-redirect-loop']['examples'][0]['note'])
        self.assertIn('a.css: 2 redirects', B['rd-resource-redirect-chain']['examples'][0]['note'])
        self.assertEqual(lv(B['mb-viewport-fixed-width']), {'/vp-fixed': 'fail', '/vp-several': 'fail'})  # last tag
        self.assertEqual(lv(B['mb-mobile-alternate']), {'/m-alt-404': 'fail', '/m-alt-nocanon': 'warn'})
        self.assertEqual(lv(B['mb-horizontal-scroll']), {'/r-phone': 'fail'})
        self.assertIn('widest: table.prices', B['mb-horizontal-scroll']['examples'][0]['note'])
        for rid in ('mb-parity-title', 'mb-parity-canonical', 'mb-parity-schema', 'mb-parity-content'):
            self.assertEqual(lv(B[rid]), {'/r-phone': 'fail'}, rid)
        self.assertIn('missing on phones: Product', B['mb-parity-schema']['examples'][0]['note'])

    def test_shares_are_of_the_rendered_sample(self):
        B = self.bad
        n = len(load('bad-render.json')['pages'])
        for rid in RENDER:
            self.assertEqual(B[rid]['checked'], n, rid)
            self.assertIn(f'{n} rendered pages judged; a sample, not the whole site', B[rid]['note'], rid)
        self.assertEqual(B['js-title-changed']['share'], round(1 / n, 4))
        self.assertEqual(B['js-title-changed']['severity'], 'low')
        self.assertEqual(B['js-hashbang-links']['population'], 23)          # crawl rules: the crawl's pages

    def test_a_crawl_without_a_render_leaves_the_render_rules_not_measured(self):
        _, R, _ = fx('bad', render=False, name='norender')
        for rid in RENDER:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn("browser render", R[rid]['why_not_measured'], rid)
        for rid in CRAWL_ONLY:
            self.assertEqual(R[rid]['status'], BAD[rid], rid)

    def test_render_beside_the_output_is_read_and_no_render_reads_none(self):
        out = os.path.join(OUT, 'disc', 'rules.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(os.path.join(FIX, 'bad-render.json')) as a, open(os.path.join(OUT, 'disc', 'render.json'), 'w') as b:
            b.write(a.read())
        r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), os.path.join(FIX, 'bad-crawl.json'),
                            '--out', out, '--only', 'js-title-changed'], capture_output=True, text=True, env=ENV,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out) as f:
            d = json.load(f)
        self.assertEqual(d['inputs']['render'], 'render.json')
        self.assertEqual(d['rules'][0]['status'], 'fail')

    def test_old_crawl_leaves_the_schema_7_rules_not_measured(self):
        c = load('bad-crawl.json')
        c['extract_schema'] = 6
        for p in c['pages']:
            for k in ('viewport_tags', 'image_maps', 'hashbang', 'meta_fragment', 'document_write', 'media_alternates'):
                p.pop(k, None)
        _, R, _ = fx('bad', crawl=c, name='schema6')
        for rid in ('js-hashbang-links', 'js-document-write', 'mb-viewport-several', 'mb-image-map',
                    'mb-mobile-alternate'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('extract schema 7', R[rid]['why_not_measured'])
        self.assertEqual(lv(R['mb-viewport-fixed-width']), {'/vp-fixed': 'fail'})     # first tag only before schema 7
        self.assertEqual(R['js-title-changed']['status'], 'fail')                     # the render needs no new field

    def test_render_of_another_site_another_day_or_through_the_wrong_transport(self):
        cases = {'other': dict(seed='https://elsewhere.example/'), 'stale': dict(generated='2026-11-20T12:00:00Z'),
                 'direct': dict(transport={'crawl_proxy': True, 'chrome_direct': True}),
                 'schema': dict(schema='render.v0'), 'empty': dict(pages=[])}
        want = {'other': 'elsewhere.example, not renderbad.example',
                'stale': 'from 2026-11-20, the crawl from 2026-12-06', 'direct': 'firewall page',
                'schema': 'not in a form', 'empty': 'holds no page'}
        for k, ch in cases.items():
            r = load('bad-render.json')
            r.update(ch)
            _, R, _ = fx('bad', render=r, name=f'tr-{k}')
            for rid in RENDER:
                self.assertEqual(R[rid]['status'], 'not_measured', (k, rid))
                self.assertIn(want[k], R[rid]['why_not_measured'], (k, rid))

    def test_refusals_errors_and_bot_check_pages_are_left_out(self):
        r = load('bad-render.json')
        for x in r['pages']:
            x['desktop']['doc_status'] = x['phone']['doc_status'] = 403
        r['pages'][0]['desktop']['doc_status'] = 429
        r['pages'][1].update(challenge=True)
        r['pages'][2].update(status='blocked', why='the browser got 3 words, the raw HTML 600')
        _, R, _ = fx('bad', render=r, name='refused')
        for rid in RENDER:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
        self.assertIn('unknown: a refusal of our browser', R['js-title-changed']['why_not_measured'])
        r = load('bad-render.json')
        title = next(x for x in r['pages'] if x['url'].endswith('/r-title'))
        title['desktop']['doc_status'] = 403                              # only that page refused: the rest judged
        _, R, _ = fx('bad', render=r, name='refused1')
        self.assertEqual(R['js-title-changed']['status'], 'pass')
        self.assertEqual(R['js-title-changed']['checked'], len(r['pages']) - 1)
        self.assertIn('1 left out', R['js-title-changed']['note'])

    def test_a_page_that_changed_between_crawl_and_render_is_not_compared(self):
        r = load('bad-render.json')
        x = next(x for x in r['pages'] if x['url'].endswith('/r-title'))
        x['raw']['title'] = 'Rewritten by a script'                       # the server now sends the new title
        _, R, _ = fx('bad', render=r, name='changed')
        self.assertEqual(R['js-title-changed']['status'], 'pass')
        self.assertIn("changed between the crawl and the render", R['js-title-changed']['note'])
        r['pages'] = [x]
        _, R, _ = fx('bad', render=r, name='changed1')
        self.assertEqual(R['js-title-changed']['status'], 'not_measured')  # nothing judged is never a pass

    def test_a_page_the_crawl_did_not_read_is_compared_with_render_checks_own_raw_fetch(self):
        c = load('bad-crawl.json')
        c['pages'] = [p for p in c['pages'] if not p['url'].endswith('/r-title')]
        _, R, _ = fx('bad', crawl=c, name='uncrawled')
        self.assertEqual(lv(R['js-title-changed']), {'/r-title': 'fail'})
        self.assertIn('the crawl did not read this page', R['js-title-changed']['examples'][0]['note'])

    def test_legitimate_variants_pass(self):
        G = self.good
        # third-party pixel chains, the CDN's own /cdn-cgi/ scripts, a 403 third-party file, a CSP-refused beacon,
        # one hop on the site's own stylesheet, a cookie box over the phone screen, identical duplicate viewport tags,
        # width=device-width without initial-scale
        for rid in RD + ('js-failed-files', 'mb-screen-cover', 'mb-viewport-several', 'mb-viewport-settings'):
            self.assertEqual(G[rid]['status'], 'pass', rid)

    def test_tracking_copies_count_once(self):
        c = load('bad-crawl.json')
        src = next(p for p in c['pages'] if p['url'].endswith('/hashbang'))
        cp = copy.deepcopy(src)
        cp['url'] = cp['final_url'] = src['url'] + '?utm_source=x'          # canonical names the clean page
        c['pages'].append(cp)
        c['pages'].append(copy.deepcopy(src))                                # the same address twice
        _, R, _ = fx('bad', crawl=c, name='utm')
        self.assertEqual(lv(R['js-hashbang-links']), {'/hashbang': 'fail', '/fragment-meta': 'fail'})
        self.assertEqual(R['js-hashbang-links']['population'], 23)

    def test_the_browsers_own_favicon_request_is_not_a_failed_file(self):
        r = load('bad-render.json')
        fav = {'url': 'https://renderbad.example/favicon.ico', 'type': 'Other', 'status': 404, 'error': None}
        for x in r['pages']:
            x['desktop']['requests']['failed'].append(dict(fav))
        _, R, _ = fx('bad', render=r, name='favicon')
        self.assertEqual(lv(R['js-failed-files']), {'/r-failed': 'fail'})     # the favicon alone is not listed
        self.assertEqual(R['js-failed-files']['client_title'], '1 page loads files that fail')
        c = load('bad-crawl.json')                                           # a page that names that icon: counted
        next(p for p in c['pages'] if p['url'].endswith('/r-title'))['icon_links'] = [{'rel': 'icon', 'href': '/favicon.ico'}]
        _, R, _ = fx('bad', crawl=c, render=r, name='favicon2')
        self.assertEqual(lv(R['js-failed-files']), {'/r-failed': 'fail', '/r-title': 'warn'})

    def test_no_internal_links_does_not_fail_a_page_whose_render_shows_links(self):
        c = load('bad-crawl.json')
        x = next(p for p in c['pages'] if p['url'].endswith('/r-links'))
        x['internal_links'], x['external_links'] = [], []
        x['html_tag_inventory'] = {'html': 1, 'body': 1, 'p': 5, 'script': 2}     # 500 words: not an app shell
        args = ['--only', 'lk-no-internal-links']
        _, R, _ = run_rules('nolinks-norender', save(c, 'nolinks-crawl.json'), '--no-render', *args)
        self.assertEqual(lv(R['lk-no-internal-links']), {'/r-links': 'fail'})
        _, R, _ = run_rules('nolinks-render', save(c, 'nolinks-crawl.json'), '--render',
                            os.path.join(FIX, 'bad-render.json'), *args)
        self.assertEqual(lv(R['lk-no-internal-links']), {'/r-links': 'warn'})        # the render shows 40 site links
        self.assertIn('built by JavaScript', R['lk-no-internal-links']['examples'][0]['note'])

    def test_a_separate_phone_site_is_not_judged_for_title_parity(self):
        r = load('bad-render.json')
        x = next(x for x in r['pages'] if x['url'].endswith('/r-phone'))
        x['phone']['final_url'] = 'https://m.renderbad.example/r-phone'
        r['pages'] = [x]
        _, R, _ = fx('bad', render=r, name='msite')
        self.assertEqual(R['mb-parity-title']['status'], 'not_measured')
        self.assertIn('separate phone site', R['mb-parity-title']['why_not_measured'])
        self.assertEqual(R['mb-parity-schema']['status'], 'fail')         # structured data must still be there

    def test_phone_rules_without_phone_renders(self):
        r = load('bad-render.json')
        for x in r['pages']:
            x.pop('phone', None)
            x['phone_status'] = 'the phone renders used their 240 s budget'
        r['phone']['stopped'] = 'the phone renders used their 240 s budget'
        _, R, _ = fx('bad', render=r, name='nophone')
        for rid in ('mb-horizontal-scroll', 'mb-parity-title', 'mb-small-text'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('240 s budget', R[rid]['why_not_measured'])
        self.assertEqual(R['js-title-changed']['status'], 'fail')         # the desktop render still counts


# ===================================================================================================== findings
def run_c2f(self, case, rules_json, crawl):
    adir = os.path.join(OUT, 'c2f', case, 'audit')
    rdir = os.path.join(OUT, 'c2f', case, 'reports')
    os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
    for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
        with open(os.path.join(adir, n), 'w') as f:
            f.write('')
    with open(os.path.join(rdir, f'{case}-full.json'), 'w') as f:
        json.dump(crawl, f)
    with open(rules_json) as a, open(os.path.join(adir, 'rules.json'), 'w') as b:
        b.write(a.read())
    r = subprocess.run(['python3', os.path.join(ROOT, 'checks-to-findings.py'), case, adir, rdir],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
    self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])
    with open(os.path.join(rdir, f'{case}-findings.json')) as f1, open(os.path.join(rdir, f'{case}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2)


class Findings(unittest.TestCase):
    def test_client_findings_from_b5_rules(self):
        _, R, path = fx('bad', name='c2f-rules')
        f, op = run_c2f(self, 'renderbad', path, load('bad-crawl.json'))
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        mine = {k: v for k, v in mine.items() if k in BAD}
        want = {rid for rid, r in R.items() if r['status'] == 'fail' and r['audience'] == 'client' and not r['overlaps']}
        self.assertEqual(set(mine), want)
        self.assertEqual(want, {'js-canonical-changed', 'js-robots-changed', 'js-hashbang-links', 'js-failed-files',
                                'mb-viewport-fixed-width', 'mb-viewport-several', 'mb-mobile-alternate',
                                'mb-horizontal-scroll', 'mb-parity-title', 'mb-parity-canonical', 'mb-parity-schema',
                                'rd-resource-redirect-broken', 'rd-resource-redirect-loop',
                                'rd-resource-redirect-chain'})
        for rid in OVERLAPPING:
            self.assertNotIn(rid, mine)                                    # the existing finding ships it
        self.assertEqual(mine['js-hashbang-links']['title'], '2 pages link with #! addresses Google no longer reads')
        self.assertEqual(len(mine['js-hashbang-links']['urls']), 2)       # the title counts what it lists
        self.assertEqual(mine['mb-mobile-alternate']['title'],
                         '2 pages name a phone version that fails or does not point back')
        self.assertEqual(mine['mb-horizontal-scroll']['title'], '1 page is wider than a phone screen')
        ops = {x['id'] for x in op['rules_operator']}
        self.assertTrue(OPERATOR <= ops, OPERATOR - ops)
        txt = json.dumps(f['findings'])
        for w in ('under 12 px', '25%', 'console error', 'document.write', 'image map'):
            self.assertNotIn(w, txt)                                       # invented limits and advice stay out


# ===================================================================================================== capture
SECRET = 'sk_live_' + 'B5t3stOnlyF4ke' * 2                                 # never a real key
JS_PAGE = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=1200">'
           '<meta name="viewport" content="width=device-width, initial-scale=1">'
           '<title>Raw title</title><meta name="description" content="Raw description">'
           '<link rel="canonical" href="/">'
           '<link rel="alternate" media="only screen and (max-width: 640px)" href="http://m.localhost.test/">'
           '<link rel="stylesheet" href="/css/a.css">'
           '<script type="application/ld+json">{"@type":"Organization","name":"X"}</script>'
           '</head><body><h1>Raw heading</h1><p>' + ' '.join(['word'] * 80) + '</p>'
           '<a href="/p2">P2</a><a href="#!">nothing</a><a href="/#!/shop">Shop</a>'
           '<map name="m"><area shape="rect" coords="0,0,10,10" href="/p2"></map><img src="/img/gone.png" usemap="#m" alt="">'
           '<img src="/img/loop.png" alt=""><div style="width:1500px">wide</div>'
           f'<script src="/js/missing.js?k={SECRET}"></script>'
           '<script>document.write("<i>x</i>");'
           'document.title = "JS title";'
           'document.querySelector("link[rel=canonical]").setAttribute("href", "/other");'
           'var m = document.createElement("meta"); m.name = "robots"; m.content = "noindex"; document.head.appendChild(m);'
           f'console.error("token {SECRET}");'
           'setTimeout(function(){ throw new Error("boom"); }, 10);</script>'
           '</body></html>')
P2 = ('<!DOCTYPE html><html lang="en"><head><meta name="viewport" content="width=device-width, initial-scale=1">'
      '<title>P2</title><link rel="canonical" href="/p2"></head><body><h1>P2</h1><p>' + ' '.join(['text'] * 60) +
      '</p><a href="/">Home</a></body></html>')


BUSY = {}
SLOW_S = 25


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
        p = self.path.split('?')[0]
        phone = 'Mobile' in (self.headers.get('User-Agent') or '')
        if p == '/busy':                     # the raw fetch gets the page; the browser then gets a near-empty 503
            n = BUSY.setdefault(self.server.server_address[1], 0)
            BUSY[self.server.server_address[1]] = n + 1
            if n >= 1:
                self.send(503, b'busy')
            else:
                self.send(200, P2.replace(' text', ' text text').encode())      # 120 words: RENDER BLOCKED applies
        elif p == '/slow':
            self.send(200, P2.replace('</body>', '<img src="/img/slow.png" alt=""></body>').encode())
        elif p == '/img/slow.png':
            import time as _t
            _t.sleep(SLOW_S)
            self.send(200, b'', 'image/png')
        elif p == '/':
            self.send(200, (JS_PAGE.replace('Raw title', 'Phone raw title') if phone else JS_PAGE).encode())
        elif p == '/p2':
            self.send(200, P2.encode())
        elif p == '/css/a.css':
            self.send(301, loc='/css/b.css')
        elif p == '/css/b.css':
            self.send(301, loc='/css/c.css')
        elif p == '/css/c.css':
            self.send(200, b'body{margin:0}', 'text/css')
        elif p == '/img/gone.png':
            self.send(301, loc='/img/missing.png')
        elif p == '/img/loop.png':
            self.send(302, loc='/img/loop2.png')
        elif p == '/img/loop2.png':
            self.send(302, loc='/img/loop.png')
        elif p == '/robots.txt':
            self.send(200, b'User-agent: *\nDisallow:\n', 'text/plain')
        else:
            self.send(404, b'not found')


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # One run of this file at a time holds the capture folder (the lock is released when the class ends).
        import fcntl
        os.makedirs(os.path.join(OUT, 'capture'), exist_ok=True)
        cls._lock = open(os.path.join(OUT, 'capture.lock'), 'w')
        fcntl.flock(cls._lock, fcntl.LOCK_EX)
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.port = cls.srv.server_address[1]
        cls.base = f'http://127.0.0.1:{cls.port}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        import crawl_io
        cls.dir = os.path.join(OUT, 'capture')
        os.makedirs(cls.dir, exist_ok=True)
        py = VPY if os.path.exists(VPY) else sys.executable
        cls.crawl_out = os.path.join(cls.dir, 'local-full.json')
        r = subprocess.run([py, os.path.join(ROOT, 'full-extract.py'), cls.base + '/', '--out', cls.crawl_out,
                            '--no-reuse'], capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
        assert r.returncode == 0, r.stderr[-3000:]
        cls.crawl = crawl_io.load_crawl(cls.crawl_out)
        cls.render_out = os.path.join(cls.dir, 'render.json')
        cls.rc = subprocess.run([py, os.path.join(ROOT, 'render-check.py'), '--evidence-dir',
                                 os.path.join(cls.dir, 'evidence'), '--json', cls.render_out, cls.base + '/',
                                 cls.base + '/p2'], capture_output=True, text=True, env=ENV, cwd=ROOT,
                                stdin=subprocess.DEVNULL, timeout=600)
        with open(cls.render_out) as f:
            cls.render = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        cls._lock.close()                                                  # releases the capture lock

    def home(self):
        return next(p for p in self.crawl['pages'] if p['url'].rstrip('/') == self.base)

    def test_schema_7_fields(self):
        self.assertGreaterEqual(self.crawl['extract_schema'], 7)
        h = self.home()
        self.assertEqual(h['viewport'], 'width=1200')                               # old field: the first tag
        self.assertEqual(h['viewport_tags'], ['width=1200', 'width=device-width, initial-scale=1'])
        self.assertEqual(h['hashbang'], {'n': 1, 'samples': ['/#!/shop']})        # a bare href="#!" is not counted
        self.assertFalse(h['meta_fragment'])
        self.assertEqual(h['document_write'], 1)
        self.assertEqual(h['image_maps'], {'n': 1, 'usemap': 1})
        self.assertEqual(h['media_alternates'], [{'href': 'http://m.localhost.test/',
                                                  'media': 'only screen and (max-width: 640px)'}])
        p2 = next(p for p in self.crawl['pages'] if p['url'].endswith('/p2'))
        self.assertEqual((p2['hashbang']['n'], p2['document_write'], p2['image_maps']['n']), (0, 0, 0))

    def render_check(self, name, *urls, env=None):
        py = VPY if os.path.exists(VPY) else sys.executable
        out = os.path.join(self.dir, name, 'render.json')
        r = subprocess.run([py, os.path.join(ROOT, 'render-check.py'), '--json', out, *[self.base + u for u in urls]],
                           capture_output=True, text=True, env=dict(ENV, **(env or {})), cwd=ROOT,
                           stdin=subprocess.DEVNULL, timeout=600)
        self.assertTrue(os.path.exists(out), f'render-check.py wrote no record (exit {r.returncode}): '
                                             f'{r.stdout[-1500:]} {r.stderr[-1500:]}')
        with open(out) as f:
            return r, json.load(f)

    def test_rules_on_the_local_crawl_and_render(self):
        _, R, _ = run_rules('local', self.crawl_out, '--render', self.render_out)
        self.assertEqual(R['js-title-changed']['status'], 'fail')
        self.assertEqual(R['js-canonical-changed']['status'], 'fail')
        self.assertEqual(R['js-robots-changed']['status'], 'fail')
        self.assertEqual(R['js-failed-files']['status'], 'fail')
        self.assertEqual(R['js-console-errors']['status'], 'fail')
        self.assertEqual(R['rd-resource-redirect-chain']['status'], 'fail')
        self.assertEqual(R['rd-resource-redirect-broken']['status'], 'fail')
        self.assertEqual(R['rd-resource-redirect-loop']['status'], 'fail')
        self.assertEqual(R['mb-horizontal-scroll']['status'], 'fail')
        self.assertEqual(R['mb-viewport-several']['status'], 'fail')
        self.assertEqual(R['mb-viewport-fixed-width']['status'], 'pass')      # browsers use the last tag
        self.assertEqual(R['js-hashbang-links']['status'], 'fail')
        self.assertEqual(R['mb-mobile-alternate']['status'], 'not_measured')   # the phone address was not crawled
        self.assertEqual(R['js-content-rendered']['status'], 'pass')
        self.assertEqual(lv(R['mb-horizontal-scroll']), {'/': 'fail'})
        self.assertIn('shrunk to fit 1500 px', R['mb-horizontal-scroll']['examples'][0]['note'])


class Pipeline(unittest.TestCase):
    def test_render_check_writes_the_record_and_the_catalog_reads_it_after(self):
        with open(os.path.join(ROOT, 'run-full-audit.sh')) as f:
            sh = f.read()
        i_rc = sh.index('render-check.py --evidence-dir "$OUT/evidence" --json "$OUT/render.json"')
        i_again = sh.index('step 5c "Rule catalog again')
        self.assertLess(i_rc, i_again)
        self.assertIn('rules/run.py', sh[sh.index('step 2a'):])
        self.assertIn('--no-render', sh[sh.index('step 2a'):i_rc])          # an older run's render is never read


if __name__ == '__main__':
    unittest.main(verbosity=1)
