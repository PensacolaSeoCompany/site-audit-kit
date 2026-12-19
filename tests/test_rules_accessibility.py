#!/usr/bin/env python3
"""Accessibility rules (rules/a11y.py), the axe-core run and accessibility facts render-check.py adds to its
phone-width render (render.json page.phone.axe / page.phone.a11y), Lighthouse's accessibility audits in the phone tier
(lh-summary.py a11y_audits, perf-audit.sh), the grouped "Accessibility" client finding (checks-to-findings.py) and the
Accessibility table of the checklist (build-crawl-report.js).
Run: python3 -I tests/test_rules_accessibility.py

Fixtures (hand-made, tests/fixtures/rules/a11y/, written by make-fixtures.py there):
  good-crawl.json + good-render.json          a11ygood.example: every rule here passes (legitimate variants inside)
  bad-crawl.json  + bad-render.json           a11ybad.example: every rule here fails or warns, one page per case
  bad-lh-mobile-4g.json                       the Lighthouse phone test of a11ybad.example/ (stands in for its home page)
The capture tests run full-extract.py and render-check.py (headless Chrome, axe-core) against a local server only
(127.0.0.1). Output files are overwritten under tests/_out/rules/rules_accessibility/ (nothing deleted).
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'a11y')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_accessibility')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id, title      # noqa: E402
from rules import a11y as A                                    # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'CHECK_IMAGES', 'CHECK_EXTERNAL', 'CHECK_TLS', 'CRAWL_NO_AE',
                                                         'RUN_TMP', 'RENDER_AXE',
                                                         'RENDER_PHONE_BUDGET', 'http_proxy', 'https_proxy',
                                                         'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none', CHECK_TLS='0')
CAT = 'Accessibility'
MINE = [r for r in CATALOG if r.category == CAT]
IDS = [r.id for r in MINE]
ONLY = ','.join(IDS)

OPERATOR = {'ax-landmark-structure', 'ax-table-markup', 'ax-accesskeys', 'ax-empty-headings', 'ax-multiple-labels',
            'ax-identical-links', 'ax-label-in-name', 'ax-xml-lang-mismatch', 'ax-presentation-conflict',
            'ax-redundant-alt', 'ax-fake-table-caption', 'ax-positive-tabindex', 'ax-focus-outline-removed',
            'ax-landmarks-missing', 'ax-skip-link'}
CRAWL_ONLY = {'ax-zoom-disabled', 'ax-page-language'}
DOM_ONLY = {'ax-focus-outline-removed', 'ax-landmarks-missing', 'ax-skip-link'}
BAD = {rid: ('warn' if rid in OPERATOR else 'fail') for rid in IDS}


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, name, 'rules.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    only = [] if '--only' in extra else ['--only', ONLY]
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *only, *extra],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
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


def fx(kind, crawl=None, render=None, lh=None, name=None):
    """These rules on the good or bad fixture (edited crawl / render / Lighthouse summary when given; render=False:
    none; lh=False: none; the bad fixture reads its Lighthouse phone test by default)."""
    c = save(crawl, f'{name}-crawl.json') if crawl is not None else os.path.join(FIX, f'{kind}-crawl.json')
    args = []
    if render is False:
        args.append('--no-render')
    else:
        args += ['--render', save(render, f'{name}-render.json') if render is not None
                 else os.path.join(FIX, f'{kind}-render.json')]
    if lh is False or (lh is None and kind == 'good'):
        args.append('--no-lighthouse')
    else:
        args += ['--lighthouse', save(lh, f'{name}-lh/{kind}-lh-mobile-4g.json') if lh is not None
                 else os.path.join(FIX, f'{kind}-lh-mobile-4g.json')]
    return run_rules(name or kind, c, *args)


def lv(row):
    return {re.sub(r'^https?://[^/]+', '', x['url']): x['level'] for x in row['affected_urls']}


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


# ===================================================================================================== catalog
class Catalog(unittest.TestCase):
    def test_45_rules(self):
        self.assertEqual(len(MINE), 45)
    def test_axe_ids_are_mapped_once_and_exist(self):
        seen = {}
        for rid, ids in A.MAP.items():
            self.assertIn(rid, IDS)
            for i in ids:
                self.assertNotIn(i, seen, (i, rid, seen.get(i)))
                seen[i] = rid
        self.assertFalse(set(seen) & set(A.LEFT_OUT))
        with open(os.path.join(FIX, 'axe-meta.json')) as f:
            meta = json.load(f)['rules']
        self.assertEqual(set(seen) - set(meta), set())                         # every id is a real axe rule
        for i, rid in A.LEFT_OUT.items():                                      # left to a rule that exists
            self.assertTrue(rid == '-' or rid in {r.id for r in CATALOG}, (i, rid))

    def test_operator_only_and_client_text(self):
        for rid in OPERATOR:
            self.assertEqual(by_id(rid).audience, 'operator', rid)
            self.assertFalse(by_id(rid).client_title, rid)
            self.assertIn('Operator only', by_id(rid).false_positives, rid)    # said per rule in the catalog
        client = {r.id for r in MINE if r.audience == 'client'}
        self.assertEqual(client, set(IDS) - OPERATOR)
        self.assertEqual(len(client), 30)
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            orules = json.load(f)
        pats = [x['re'] for x in orules['page_forbidden'] + orules['finding_forbidden']]
        for rid in client:
            r = by_id(rid)
            self.assertTrue(r.client_title, rid)
            for t in [r.name, r.checks, r.why, r.fix] + list(r.client_title):
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker|aggregateRating|star rating|\d+ characters', t, re.I),
                                  (r.id, t))
            if rid not in CRAWL_ONLY:                                          # sampled: the title says so
                self.assertIn('{m} sampled pages', r.client_title[1], rid)
                self.assertEqual(title(r, 3, 9).split(' on ')[-1], '3 of 9 sampled pages')
                self.assertEqual(title(r, 1, 9).split(' on ')[-1], '1 of 9 sampled pages')
            self.assertFalse(r.overlaps, rid)                                  # no existing finding covers them

    def test_rules_md_lists_them_and_the_pointer(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        self.assertIn(f'## {CAT} (45 rules)', md)
        for rid in IDS:
            self.assertIn(f'### {rid}:', md)
        self.assertIn('see `ct-heading-skip`', md)
        from rules.doc import markdown
        self.assertEqual(md, markdown())                                       # RULES.md is not stale


# ===================================================================================================== rules
class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bad = fx('bad')[1]
        cls.good = fx('good')[1]

    def test_every_b6_rule_fails_or_warns_on_the_bad_site(self):
        self.assertEqual({k: v['status'] for k, v in self.bad.items()}, BAD)

    def test_every_b6_rule_passes_on_the_good_site(self):
        self.assertEqual({k: v['status'] for k, v in self.good.items()}, {k: 'pass' for k in IDS})

    def test_items_levels_and_notes(self):
        R = self.bad
        self.assertEqual(lv(R['ax-main-landmark']), {'/': 'fail', '/v-ax-main-landmark': 'fail',
                                                     '/v-ax-main-landmark-two': 'warn'})
        self.assertEqual(lv(R['ax-video-captions']), {'/v-ax-video-captions': 'fail',
                                                      '/v-ax-video-captions-review': 'warn'})
        self.assertEqual(lv(R['ax-media-motion']), {'/v-ax-media-motion': 'fail', '/v-ax-media-motion-audio': 'warn'})
        self.assertEqual(lv(R['ax-autocomplete']), {'/v-ax-autocomplete': 'fail', '/d-autocomplete': 'warn'})
        self.assertEqual(lv(R['ax-zoom-disabled']), {'/c-zoom-no': 'fail', '/c-zoom-max': 'fail'})
        self.assertEqual(lv(R['ax-page-language']), {'/c-lang-none': 'fail', '/c-lang-underscore': 'fail',
                                                     '/c-lang-template': 'fail'})
        self.assertEqual(lv(R['ax-skip-link']), {'/d-skip': 'warn', '/d-skip-target': 'warn'})
        self.assertEqual(lv(R['ax-landmarks-missing']), {'/d-landmarks': 'warn'})
        self.assertIn('2 of 3 <nav> unnamed', R['ax-landmarks-missing']['examples'][0]['note'])
        self.assertEqual(lv(R['ax-focus-outline-removed']), {'/d-focus': 'warn'})
        self.assertEqual(lv(R['ax-axe-other']), {'/v-ax-axe-other': 'fail', '/v-ax-axe-other-bp': 'warn'})
        other = {x['url'].rsplit('/', 1)[-1]: x['note'] for x in R['ax-axe-other']['affected_urls']}
        self.assertEqual(other['v-ax-axe-other'], 'link-in-text-block: 1 element (serious), e.g. div.link-in-text-block-a')
        self.assertIn('label-title-only', other['v-ax-axe-other-bp'])     # a problem's note names only problems
        n = R['ax-color-contrast']['examples'][0]['note']
        self.assertEqual(n, 'color-contrast: 2 elements (serious), e.g. div.color-contrast-a, div.color-contrast-b')
        for rid in IDS:                                                       # operator rules never fail
            if rid in OPERATOR:
                self.assertEqual({x['level'] for x in R[rid]['affected_urls']}, {'warn'}, rid)

    def test_titles_count_of_the_sampled_pages(self):
        R = self.bad
        self.assertEqual(R['ax-button-names']['client_title'], 'Buttons without a name on 2 of 50 sampled pages')
        self.assertEqual(R['ax-color-contrast']['client_title'],
                         'Text with too little colour contrast on 1 of 50 sampled pages')
        self.assertEqual(R['ax-zoom-disabled']['client_title'], '2 pages stop visitors from zooming')
        for rid in IDS:
            if rid not in CRAWL_ONLY:
                r = R[rid]
                self.assertEqual(r['population'], r['checked'], rid)            # the share is of the judged sample
                self.assertIn('a sample, not the whole site', r['note'], rid)

    def test_lighthouse_stands_in_for_the_home_page_only(self):
        R = self.bad
        home = [x for x in R['ax-button-names']['affected_urls'] if x['url'] == 'https://a11ybad.example/'][0]
        self.assertIn('(Lighthouse phone test)', home['note'])
        self.assertIn('Lighthouse phone test', R['ax-button-names']['note'])
        self.assertNotIn('left out', R['ax-button-names']['note'])              # the home page is judged by Lighthouse
        _, R2, _ = fx('bad', lh=False, name='nolh')
        self.assertEqual(lv(R2['ax-button-names']), {'/v-ax-button-names': 'fail'})
        self.assertIn('1 left out (https://a11ybad.example/: axe-core did not run', R2['ax-button-names']['note'])
        # the browser's own axe result wins over Lighthouse for the same page
        r = load('bad-render.json')
        r['pages'][0]['phone']['axe'] = copy.deepcopy(r['pages'][1]['phone']['axe'])
        r['pages'][0]['phone']['axe']['violations'] = []
        _, R3, _ = fx('bad', render=r, name='browserwins')
        self.assertNotIn('/', lv(R3['ax-button-names']))

    def test_lighthouse_of_another_site_or_day_or_without_audits_is_not_used(self):
        lh = load('bad-lh-mobile-4g.json')
        for name, edit, why in (
                ('lh-site', {'finalDisplayedUrl': 'https://other.example/', 'requestedUrl': 'https://other.example/'},
                 'measured other.example'),
                ('lh-day', {'fetchTime': '2026-11-01T10:00:00.000Z'}, 'the Lighthouse test is from 2026-11-01'),
                ('lh-old', {'a11y_audits': None}, 'saved by an older version'),
                ('lh-failed', {'runtimeError': {'code': 'ERRORED_DOCUMENT_REQUEST'},
                               'categories': {'performance': {'score': None}}}, 'could not load the page')):
            x = dict(lh, **edit)
            _, R, _ = fx('bad', render=False, lh=x, name=name)
            self.assertEqual(R['ax-button-names']['status'], 'not_measured', name)
            self.assertIn(why, R['ax-button-names']['why_not_measured'], name)
        _, R, _ = fx('bad', render=False, name='lh-only')                    # Lighthouse alone: 1 sampled page
        self.assertEqual(R['ax-button-names']['client_title'], 'Buttons without a name on 1 of 1 sampled pages')
        self.assertEqual(R['ax-focus-outline-removed']['status'], 'not_measured')   # no DOM facts from Lighthouse
        self.assertEqual(R['ax-table-headers']['status'], 'not_measured')     # not in Lighthouse's set here

    def test_no_render_and_no_lighthouse_leave_the_sampled_rules_not_measured(self):
        _, R, _ = fx('bad', render=False, lh=False, name='none')
        for rid in IDS:
            if rid in CRAWL_ONLY:
                self.assertEqual(R[rid]['status'], 'fail', rid)              # the crawl still answers these two
            else:
                self.assertEqual(R[rid]['status'], 'not_measured', rid)
                self.assertIn("was not given this run's browser render", R[rid]['why_not_measured'], rid)

    def test_a_render_made_before_b6_or_with_a_failed_axe_is_not_measured(self):
        r = load('good-render.json')
        for x in r['pages']:
            x['phone'].pop('axe'); x['phone'].pop('a11y')
        _, R, _ = fx('good', render=r, name='pre-axe')
        self.assertEqual(R['ax-button-names']['status'], 'not_measured')
        self.assertIn('axe-core did not run in this render', R['ax-button-names']['why_not_measured'])
        self.assertEqual(R['ax-skip-link']['status'], 'not_measured')
        r = load('good-render.json')
        for x in r['pages']:
            x['phone']['axe'] = {'error': 'TimeoutError: chrome did not answer', 's': 30.0}
        _, R, _ = fx('good', render=r, name='axe-error')
        self.assertEqual(R['ax-color-contrast']['status'], 'not_measured')
        self.assertIn('axe-core did not finish (TimeoutError', R['ax-color-contrast']['why_not_measured'])
        r = load('good-render.json')                                         # one page's axe failed: left out
        r['pages'][1]['phone']['axe'] = {'error': 'RuntimeError: x', 's': 1.0}
        _, R, _ = fx('good', render=r, name='axe-one-error')
        self.assertEqual(R['ax-color-contrast']['population'], 3)
        self.assertIn('1 left out', R['ax-color-contrast']['note'])

    def test_refusals_and_bot_check_pages_are_left_out(self):
        r = load('bad-render.json')
        keep = [x for x in r['pages'] if x['url'].endswith(('/v-ax-button-names', '/v-ax-form-labels'))]
        keep[0]['phone']['doc_status'] = 403
        keep[1]['challenge'] = True
        r['pages'] = keep
        _, R, _ = fx('bad', render=r, lh=False, name='refused')
        self.assertEqual(R['ax-button-names']['status'], 'not_measured')
        self.assertIn('403', R['ax-button-names']['why_not_measured'])
        self.assertIn('bot-check', R['ax-button-names']['why_not_measured'])

    def test_rules_another_check_covers_are_not_repeated(self):
        # image-alt, document-title, heading-order, page-has-heading-one, meta-viewport, html-has-lang on the good
        # site's home page: ax-axe-other passes
        self.assertEqual(self.good['ax-axe-other']['status'], 'pass')
        for i in ('image-alt', 'document-title', 'heading-order', 'page-has-heading-one', 'meta-refresh',
                  'meta-viewport', 'html-has-lang', 'html-lang-valid'):
            self.assertIn(i, A.LEFT_OUT)

    def test_legitimate_variants_pass(self):
        G = self.good
        # needs-review contrast, :focus-visible replacing a removed outline, unreadable cross-site stylesheets,
        # phone fields with their token, two named navs, lang en-US / pt-BR / zh-Hans-CN, maximum-scale=5 and
        # user-scalable=yes with maximum-scale=2, no tables (inapplicable: judged, passing)
        for rid in ('ax-color-contrast', 'ax-focus-outline-removed', 'ax-autocomplete', 'ax-landmarks-missing',
                    'ax-page-language', 'ax-zoom-disabled', 'ax-fake-table-caption', 'ax-table-headers'):
            self.assertEqual(G[rid]['status'], 'pass', rid)
        self.assertNotIn('no element of this kind', G['ax-table-headers']['note'])   # 3 pages have tables
        self.assertEqual(G['ax-focus-outline-removed']['checked'], 3)               # all-unreadable page left out

    def test_tracking_copies_count_once(self):
        self.assertEqual(self.good['ax-page-language']['checked'], 5)          # the ?utm copy is not a page
        c = load('good-crawl.json')
        c['pages'].append(dict(c['pages'][1]))                              # the same address twice
        _, R, _ = fx('good', crawl=c, name='twice')
        self.assertEqual(R['ax-page-language']['checked'], 5)

    def test_a_crawl_without_lang_or_viewport_is_not_measured(self):
        c = load('bad-crawl.json')
        for p in c['pages']:
            p.pop('lang'); p.pop('viewport'); p.pop('viewport_tags')
        _, R, _ = fx('bad', crawl=c, name='nolang')
        self.assertEqual(R['ax-page-language']['status'], 'not_measured')
        self.assertEqual(R['ax-zoom-disabled']['status'], 'not_measured')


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
    with open(os.path.join(rdir, f'{case}-findings.json')) as f1, \
            open(os.path.join(rdir, f'{case}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2), rdir


class Findings(unittest.TestCase):
    def test_one_accessibility_finding_with_a_group_per_failing_client_rule(self):
        _, R, path = fx('bad', name='c2f-rules')
        f, op, _ = run_c2f(self, 'a11ybad', path, load('bad-crawl.json'))
        self.assertFalse([x for x in f['findings'] if str(x.get('rule_id', '')).startswith('ax-')])
        acc = [x for x in f['findings'] if x.get('source') == 'rules.json:accessibility']
        self.assertEqual(len(acc), 1)
        a = acc[0]
        want = [rid for rid in IDS if R[rid]['status'] == 'fail' and R[rid]['audience'] == 'client']
        self.assertEqual(a['rule_ids'], want)
        self.assertEqual(len(want), 30)
        self.assertEqual(a['title'], 'Accessibility: 30 problems for visitors who use screen readers, keyboards or zoom')
        self.assertEqual(len(a['groups']), 30)
        g = {x['label'].split('.')[0]: x for x in a['groups']}
        # only the problems reach the client; each group title counts exactly what it lists
        self.assertIn('No main content area on 2 of 50 sampled pages', g)
        self.assertEqual(len(g['No main content area on 2 of 50 sampled pages']['urls']), 2)
        self.assertIn('Videos without captions on 1 of 50 sampled pages', g)
        self.assertIn('Form fields with a wrong autocomplete value on 1 of 49 sampled pages', g)
        self.assertIn('Blinking or scrolling text on 1 of 49 sampled pages', g)   # not in Lighthouse's set
        self.assertIn('2 pages stop visitors from zooming', g)
        self.assertIn('3 pages do not say which language they are in', g)
        txt = json.dumps(a)
        for w in ('v-ax-main-landmark-two', 'd-autocomplete', 'v-ax-video-captions-review', 'label-title-only',
                  'no-autoplay-audio', 'media-motion-audio', 'axe-other-bp'):
            self.assertNotIn(w, txt)                                          # warnings stay in the checklist
        with open(os.path.join(ROOT, 'report-rules.json')) as fo:
            orules = json.load(fo)
        for p in [x['re'] for x in orules['page_forbidden'] + orules['finding_forbidden']]:
            self.assertIsNone(re.search(p, a['title'] + ' ' + a['detail'] + ' ' +
                                        ' '.join(x['label'] for x in a['groups']), re.I), p)
        ops = {x['id'] for x in op['rules_operator']}
        self.assertTrue(OPERATOR <= ops, OPERATOR - ops)

    def test_no_accessibility_finding_on_the_good_site(self):
        _, _, path = fx('good', name='c2f-good')
        f, _, _ = run_c2f(self, 'a11ygood', path, load('good-crawl.json'))
        self.assertFalse([x for x in f['findings'] if x.get('source') == 'rules.json:accessibility'])

    def test_the_checklist_has_its_own_accessibility_table_and_the_finding_renders(self):
        _, _, path = fx('bad', name='c2f-builder')
        c = load('bad-crawl.json')
        for p in c['pages']:
            p.setdefault('open_graph', {}); p.setdefault('twitter', {}); p.setdefault('heading_counts', {'h1': 1})
            p.setdefault('images_total', 0); p.setdefault('images_missing_alt', 0)
        f, _, rdir = run_c2f(self, 'a11ybuild', path, c)
        crawl = os.path.join(rdir, 'a11ybuild-full.json')
        rj = json.load(open(path)); rj['crawl'] = crawl
        case = os.path.join(OUT, 'c2f', 'a11ybuild', 'case')
        os.makedirs(case, exist_ok=True)
        json.dump(rj, open(os.path.join(case, 'rules.json'), 'w'))
        html = os.path.join(case, 'site-audit.html')
        r = subprocess.run(['node', os.path.join(ROOT, 'build-crawl-report.js'), crawl, html, 'MINE Bad'],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        page = open(html).read()
        i = page.index('<h3>Accessibility <span class=muted>(30 checks')
        self.assertNotIn('Technical checklist', page)                         # rules.json holds only these rules here
        for rid in IDS:
            nm = by_id(rid).name.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            if rid in OPERATOR:
                self.assertNotIn(nm, page, rid)
            else:
                self.assertIn(nm, page[i:], rid)                              # in the Accessibility table
        self.assertIn('Accessibility: 30 problems for visitors', page)
        self.assertIn('No main content area on 2 of 50 sampled pages', page)


# ===================================================================================================== capture
SECRET = 'sk_live_' + 'MINEt3stOnlyF4ke' * 2                                 # never a real key
BAD_PAGE = ('<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">'
            '<title>MINE capture</title><style>a:focus{outline:none} button:focus:not(:focus-visible){outline:0}</style>'
            '</head><body><div class="top"><a href="/p2">Menu</a></div>'
            '<button class="icon"></button>'
            f'<form><input type="text" name="q"><input type="email" id="{SECRET}"></form>'
            '<a href="/p2"><img src="/i.png"></a>'
            '<ul><div>not an item</div></ul>'
            '<p style="color:#bbb;background:#fff">pale text that is hard to read on white</p>'
            '<p>' + ' '.join(['word'] * 60) + '</p></body></html>')
GOOD_PAGE = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
             '<meta name="viewport" content="width=device-width, initial-scale=1"><title>P2</title>'
             '<style>a:focus:not(:focus-visible){outline:none} a:focus-visible{outline:3px solid #000}</style></head>'
             '<body><a href="#main">Skip to content</a><header><nav aria-label="Main"><a href="/">Home</a></nav></header>'
             '<main id="main"><h1>P2</h1><p>' + ' '.join(['text'] * 60) + '</p>'
             '<form><label for="m">Email</label><input id="m" type="email" autocomplete="email"></form></main>'
             '<footer><p>Footer</p></footer></body></html>')
SLOW_S = 9


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ct='text/html; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/':
            self.send(200, BAD_PAGE.encode())
        elif p == '/p2':
            self.send(200, GOOD_PAGE.encode())
        elif p == '/slow':
            self.send(200, GOOD_PAGE.replace('</main>', '<img src="/img/slow.png" alt=""></main>').encode())
        elif p == '/img/slow.png':
            import time as _t
            _t.sleep(SLOW_S)
            self.send(200, b'', 'image/png')
        elif p == '/robots.txt':
            self.send(200, b'User-agent: *\nDisallow:\n', 'text/plain')
        elif p == '/i.png':
            self.send(200, b'', 'image/png')
        else:
            self.send(404, b'not found')


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.base = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.py = VPY if os.path.exists(VPY) else sys.executable
        cls.dir = os.path.join(OUT, 'capture')
        os.makedirs(cls.dir, exist_ok=True)
        cls.crawl_out = os.path.join(cls.dir, 'local-full.json')
        r = subprocess.run([cls.py, os.path.join(ROOT, 'full-extract.py'), cls.base + '/', '--out', cls.crawl_out,
                            '--no-reuse'], capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL,
                           timeout=300)
        assert r.returncode == 0, r.stderr[-3000:]
        cls.rc, cls.render = cls.render_check('main', '/', '/p2')

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    @classmethod
    def render_check(cls, name, *urls, env=None):
        out = os.path.join(cls.dir, name, 'render.json')
        r = subprocess.run([cls.py, os.path.join(ROOT, 'render-check.py'), '--json', out,
                            *[cls.base + u for u in urls]], capture_output=True, text=True,
                           env=dict(ENV, **(env or {})), cwd=ROOT, stdin=subprocess.DEVNULL, timeout=600)
        with open(out) as f:
            return r, json.load(f)

    def page(self, d, path):
        return next(p for p in d['pages'] if p['url'] == self.base + path)

    def test_rules_on_the_local_crawl_and_render(self):
        if 'not readable' in str(((self.page(self.render, '/').get('phone') or {}).get('axe') or {}).get('error')):
            self.skipTest('axe-core is not installed (npm install in the kit)')
        _, R, _ = run_rules('local', self.crawl_out, '--render', os.path.join(self.dir, 'main', 'render.json'),
                            '--no-lighthouse')
        for rid in ('ax-button-names', 'ax-form-labels', 'ax-link-names', 'ax-list-structure', 'ax-color-contrast',
                    'ax-zoom-disabled', 'ax-page-language', 'ax-main-landmark'):
            self.assertEqual(R[rid]['status'], 'fail', rid)
            self.assertEqual(lv(R[rid]), {'/': 'fail'}, rid)
        self.assertEqual(lv(R['ax-focus-outline-removed']), {'/': 'warn'})
        self.assertEqual(lv(R['ax-skip-link']), {'/': 'warn'})
        self.assertEqual(R['ax-button-names']['client_title'], 'Buttons without a name on 1 of 2 sampled pages')

    def test_a_render_whose_axe_failed_is_not_measured(self):
        bad_js = os.path.join(self.dir, 'throwing-axe.js')
        with open(bad_js, 'w') as f:
            f.write('throw new Error("broken axe")')
        self.render_check('throwaxe', '/p2', env={'AXE_CORE_JS': bad_js})
        _, R, _ = run_rules('noaxe', self.crawl_out, '--render', os.path.join(self.dir, 'throwaxe', 'render.json'),
                            '--no-lighthouse')
        self.assertEqual(R['ax-button-names']['status'], 'not_measured')
        self.assertIn('axe-core did not finish', R['ax-button-names']['why_not_measured'])


class Pipeline(unittest.TestCase):
    def test_the_catalog_runs_after_the_render_and_lighthouse(self):
        with open(os.path.join(ROOT, 'run-full-audit.sh')) as f:
            sh = f.read()
        i_rc = sh.index('render-check.py --evidence-dir "$OUT/evidence" --json "$OUT/render.json"')
        i_lh = sh.index('perf-audit.sh" "$URL" all')
        i_again = sh.index('step 5c "Rule catalog again')
        self.assertLess(i_rc, i_again)
        self.assertLess(i_lh, i_again)


if __name__ == '__main__':
    unittest.main(verbosity=1)
