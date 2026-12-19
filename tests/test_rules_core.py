#!/usr/bin/env python3
"""Core, Redirects and Technical SEO rules (rules/core_rules.py, rules/redirects.py, rules/technical.py)
and the extract schema 3 capture in full-extract.py.
Run: python3 -I tests/test_rules_core.py

Fixtures (hand-made, tests/fixtures/rules/core/):
  bad-crawl.json + robots-bad.txt + sitemap-bad.xml + sitemap-bad-2.xml   every rule here fails or warns
  good-crawl.json + robots-good.txt + sitemap-good.xml                     every rule here passes
Other cases (robots.txt 404 / 403, no sitemap, proxy timing, old crawls, false-positive guards) are built in
the test from those two. full-extract.py capture runs against a local http.server (127.0.0.1 only), on both
transports. Output files are overwritten under tests/_out/rules/rules_core/ (nothing deleted).
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'core')
OLD = os.path.join(HERE, 'fixtures', 'rules', 'crawl', 'old-crawl.json')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_core')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, by_id, title      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none')
CATS = ('Core', 'Redirects', 'Technical SEO')
RENDER = {'rd-resource-redirect-broken', 'rd-resource-redirect-loop', 'rd-resource-redirect-chain'}

# what each rule must say on the bad site
BAD = {
    'co-title-missing': 'fail', 'co-meta-description-missing': 'fail', 'co-canonical-missing': 'fail',
    'co-canonical-not-absolute': 'fail', 'co-viewport-missing': 'fail', 'co-favicon-missing': 'fail',
    'co-h1-missing': 'fail', 'co-h1-count': 'warn', 'co-canonical-link-header': 'warn', 'co-nosnippet': 'fail',
    'co-robots-nofollow': 'fail', 'co-title-duplicate': 'fail', 'co-canonical-header-conflict': 'fail',
    'co-canonical-to-home': 'fail', 'co-canonical-scheme-mismatch': 'fail',
    'co-noindex-with-canonical-elsewhere': 'warn', 'co-canonical-in-body': 'fail',
    'co-canonical-extra-attributes': 'warn', 'co-canonical-several': 'fail', 'co-robots-meta-header-disagree': 'fail',
    'co-canonical-other-site': 'fail', 'co-unavailable-after': 'fail', 'co-robots-obsolete-words': 'warn',
    'co-canonical-has-fragment': 'warn',
    'rd-meta-refresh': 'fail', 'rd-js-redirect': 'warn', 'rd-refresh-header': 'fail', 'rd-redirect-loop': 'fail',
    'rd-temporary-redirect': 'warn', 'rd-redirect-to-error': 'fail', 'rd-http-resource-on-https': 'fail',
    'rd-case-variant-served': 'warn',
    'rd-resource-redirect-broken': 'not_measured', 'rd-resource-redirect-loop': 'not_measured',
    'rd-resource-redirect-chain': 'not_measured',
    'tc-robots-txt-missing': 'pass', 'tc-robots-txt-syntax': 'fail', 'tc-sitemap-missing': 'pass',
    'tc-sitemap-format': 'fail', 'tc-url-format': 'warn', 'tc-slash-mixed-links': 'warn', 'tc-host-twin-live': 'fail',
    'tc-404-page-bare': 'warn', 'tc-amp-pairing': 'fail', 'tc-soft-404-title': 'fail', 'tc-server-error': 'fail',
    'tc-4xx-other': 'fail', 'tc-slow-response': 'fail', 'tc-content-type': 'fail', 'tc-empty-200': 'fail',
    'tc-get-form-results-indexable': 'fail',
    # two 503 answers from robots.txt before a 200 (robots_attempts in the fixture)
    'tc-robots-txt-error-answer': 'fail',
    # /err429 and /redir-403 refused; operator only, every item a warning
    'tc-refused-requests': 'warn',
}
# the two that pass on the bad site fail on their own fixtures (Fails.test_robots_404 / test_no_sitemap)

# rules that need an extract schema 3 field: a crawl made before it leaves them not measured, never pass
NEEDS3 = {'co-favicon-missing', 'co-canonical-link-header', 'co-canonical-header-conflict', 'co-canonical-in-body',
          'co-canonical-extra-attributes', 'rd-meta-refresh', 'rd-js-redirect', 'rd-refresh-header',
          'rd-http-resource-on-https', 'tc-amp-pairing', 'tc-slow-response', 'tc-get-form-results-indexable'}


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, f'{name}-rules.json')
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *extra],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(out) as f:
        d = json.load(f)
    return d, {x['id']: x for x in d['rules']}, out


def bad(name='bad', crawl=None, robots_status='200'):
    return run_rules(name, crawl or os.path.join(FIX, 'bad-crawl.json'), '--robots', os.path.join(FIX, 'robots-bad.txt'),
                     '--robots-status', robots_status,
                     '--sitemap', os.path.join(FIX, 'sitemap-bad.xml'), '--sitemap', os.path.join(FIX, 'sitemap-bad-2.xml'))


def good(name='good', crawl=None, *extra):
    return run_rules(name, crawl or os.path.join(FIX, 'good-crawl.json'), '--robots', os.path.join(FIX, 'robots-good.txt'),
                     '--sitemap', os.path.join(FIX, 'sitemap-good.xml'), *extra)


def load(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def save(d, name):
    p = os.path.join(OUT, name)
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def urls(row):
    return {re.sub(r'^https://(www\.)?core(bad|good)\.example', '', x['url']) for x in row['affected_urls']}


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


class Catalog(unittest.TestCase):
    def test_every_rule_has_a_case(self):
        mine = [r for r in CATALOG if r.category in CATS]
        self.assertEqual(set(BAD), {r.id for r in mine})
        self.assertEqual({c: sum(1 for r in mine if r.category == c) for c in CATS},
                         {'Core': 24, 'Redirects': 11, 'Technical SEO': 18})
    def test_policy(self):
        ids = {r.id for r in CATALOG}
        self.assertFalse([i for i in ids if 'length' in i])               # no title / description length rule
        self.assertEqual(by_id('co-h1-count').audience, 'operator')     # report-rules.json
        self.assertEqual(by_id('co-robots-obsolete-words').audience, 'operator')
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            rules = json.load(f)
        pats = [x['re'] for x in rules['page_forbidden'] + rules['finding_forbidden']]
        for r in CATALOG:
            if r.category not in CATS:
                continue
            for t in [r.name, r.checks, r.why, r.fix] + list(r.client_title or ()):
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker|aggregateRating|apple.touch', t, re.I), (r.id, t))

    def test_titles_count_what_they_list(self):
        self.assertEqual(title(by_id('co-viewport-missing'), 1), '1 page is not set up for phone screens')
        # a non-repeating chain the crawl stops following is named too
        self.assertEqual(title(by_id('rd-redirect-loop'), 4),
                         '4 addresses are caught in a redirect loop or a chain too long to follow')

    def test_rules_md_lists_them_and_the_pointer(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for c in CATS:
            self.assertIn(f'## {c} (', md)
        self.assertIn('see `cr-canonical-loop`', md)


class BadSite(unittest.TestCase):
    """Every rule here fires on corebad.example with the status its policy gives."""
    @classmethod
    def setUpClass(cls):
        cls.d, cls.R, cls.path = bad()

    def test_each_rule_status(self):
        for rid, want in BAD.items():
            r = self.R[rid]
            self.assertEqual(r['status'], want, (rid, r.get('why_not_measured'), r['examples']))

    def test_the_right_urls(self):
        R = self.R
        self.assertEqual(urls(R['co-title-missing']), {'/no-title', '/svg-title', '/empty'})
        self.assertEqual(urls(R['co-canonical-missing']), {'/no-canon', '/no-canon?ref=mail'})
        self.assertEqual(urls(R['co-canonical-not-absolute']), {'/empty-canon', '/rel-canon'})
        self.assertEqual(urls(R['co-title-duplicate']), {'/dup-title-b'})
        self.assertEqual(urls(R['co-robots-nofollow']), {'/nofollow', '/hdr-disagree'})
        self.assertEqual(urls(R['co-robots-meta-header-disagree']), {'/hdr-disagree', '/hdr-noindex'})
        self.assertEqual(urls(R['rd-redirect-loop']), {'/loop'})
        self.assertEqual(urls(R['rd-redirect-to-error']), {'/redir-404'})        # the 403 is a refusal: not counted
        self.assertEqual(urls(R['tc-4xx-other']), {'/err400', '/err410'})          # 429 not counted
        self.assertEqual(urls(R['tc-slow-response']), {'/slow', '/slowish'})
        self.assertEqual(urls(R['tc-content-type']), {'/plain', '/no-charset'})
        self.assertEqual(urls(R['tc-get-form-results-indexable']), {'/search?q=shoes'})
        self.assertEqual({x['url'].rsplit('/', 1)[1] for x in R['tc-sitemap-format']['affected_urls']},
                         {'sitemap-bad.xml', 'sitemap-bad-2.xml'})
        lines = {x['url'].rsplit(' ', 1)[1]: x['level'] for x in R['tc-robots-txt-syntax']['affected_urls']}
        self.assertEqual(lines, {'1': 'fail', '3': 'warn', '4': 'fail', '5': 'fail', '6': 'warn', '7': 'warn', '8': 'warn'})

    def test_levels_inside_a_rule(self):
        lv = lambda rid: {re.sub(r'^https://corebad\.example', '', x['url']): x['level'] for x in self.R[rid]['affected_urls']}
        self.assertEqual(lv('co-canonical-missing'), {'/no-canon': 'warn', '/no-canon?ref=mail': 'fail'})
        self.assertEqual(lv('co-canonical-not-absolute'), {'/empty-canon': 'fail', '/rel-canon': 'warn'})
        self.assertEqual(lv('rd-http-resource-on-https'), {'/mixed-res': 'fail', '/http-img': 'warn'})
        self.assertEqual(lv('tc-slow-response'), {'/slow': 'fail', '/slowish': 'warn'})
        self.assertEqual(lv('tc-4xx-other'), {'/err400': 'fail', '/err410': 'warn'})

    def test_canonical_to_another_site_is_critical_and_left_to_check_1(self):
        r = self.R['co-canonical-other-site']
        self.assertEqual(r['severity'], 'critical')
        self.assertTrue(r['overlaps'])

    def test_noindex_conflict_is_left_to_check_17(self):
        x = [x for x in self.R['co-robots-meta-header-disagree']['affected_urls'] if x['url'].endswith('/hdr-noindex')][0]
        self.assertEqual(x.get('covered_by'), '17')

    def test_severity_by_share_never_critical_for_one_page(self):
        for rid, r in self.R.items():
            if rid in BAD and r['status'] == 'fail' and rid != 'co-canonical-other-site':
                self.assertNotEqual(r['severity'], 'critical', rid)


class GoodSite(unittest.TestCase):
    def test_every_b1_rule_passes(self):
        d, R, _ = good()
        for rid in BAD:
            want = 'not_measured' if rid in RENDER else 'pass'
            self.assertEqual(R[rid]['status'], want, (rid, R[rid].get('why_not_measured'), R[rid]['examples']))


class Fails(unittest.TestCase):
    """Fixtures for the rules that pass on the bad site: each fails on its own case."""
    def test_robots_404_is_no_file(self):
        _, R, _ = bad('robots404', robots_status='404')
        self.assertEqual(R['tc-robots-txt-missing']['status'], 'fail')
        self.assertEqual(R['tc-robots-txt-syntax']['status'], 'pass')            # nothing to read

    def test_robots_403_429_are_unknown(self):
        for st in ('401', '403', '429', '503'):
            _, R, _ = bad(f'robots{st}', robots_status=st)
            for rid in ('tc-robots-txt-missing', 'tc-robots-txt-syntax'):
                self.assertEqual(R[rid]['status'], 'not_measured', (st, rid))

    def test_no_sitemap(self):
        d = load('good-crawl.json')
        d['sitemaps'] = {'files': [{'url': 'https://coregood.example/sitemap.xml', 'status': 404, 'kind': None,
                                    'n_entries': 0, 'bytes': None}], 'entries': {}, 'entries_truncated': False,
                         'errors': [], 'walk': {'roots': [], 'truncated': False, 'any_ok': False, 'n_urls': 0,
                                                'transient': {}, 'robots_status': 200}}
        _, R, _ = run_rules('nosm', save(d, 'nosm-crawl.json'))
        self.assertEqual(R['tc-sitemap-missing']['status'], 'fail')
        d['sitemaps']['walk']['transient'] = {'https://coregood.example/sitemap.xml': 503}
        _, R, _ = run_rules('smtransient', save(d, 'smtransient-crawl.json'))
        self.assertEqual(R['tc-sitemap-missing']['status'], 'not_measured')

    def test_robots_served_as_a_web_page(self):
        p = os.path.join(OUT, 'robots-html.txt')
        with open(p, 'w') as f:
            f.write('<!doctype html><html><head><title>Home</title></head><body>hi</body></html>')
        _, R, _ = run_rules('robotshtml', os.path.join(FIX, 'good-crawl.json'), '--robots', p)
        self.assertEqual(R['tc-robots-txt-syntax']['status'], 'fail')

    def test_a_guessed_sitemap_address_that_is_a_web_page_is_skipped(self):
        d = load('good-crawl.json')
        d['sitemaps'] = {'files': [{'url': 'https://coregood.example/sitemap.xml', 'status': 200, 'kind': None,
                                    'n_entries': 0, 'bytes': 900, 'xml_error': 'ParseError'}], 'entries': {},
                         'entries_truncated': False, 'errors': [],
                         'walk': {'roots': [], 'truncated': False, 'any_ok': True, 'n_urls': 0, 'transient': {},
                                  'robots_status': 200}}
        p = os.path.join(OUT, 'robots-nosm.txt')
        with open(p, 'w') as f:
            f.write('User-agent: *\nDisallow:\n')
        _, R, _ = run_rules('smguess', save(d, 'smguess-crawl.json'), '--robots', p)
        self.assertEqual(R['tc-sitemap-format']['status'], 'pass')


class NotMeasured_(unittest.TestCase):
    def test_old_crawl_is_not_measured_never_pass(self):
        _, R, _ = run_rules('old', OLD)
        for rid in NEEDS3 | RENDER:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertTrue(R[rid]['why_not_measured'], rid)

    def test_render_rules_say_why(self):
        _, R, _ = good('good-nm')
        for rid in RENDER:
            # they read the browser render's file requests (render.json); without one they say so
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('browser render', R[rid]['why_not_measured'])
            self.assertEqual(by_id(rid).needs, 'render')

    def test_times_through_a_proxy_are_not_the_sites(self):
        d = load('bad-crawl.json')
        d['transport']['proxy'] = True
        _, R, _ = bad('proxy', save(d, 'proxy-crawl.json'))
        self.assertEqual(R['tc-slow-response']['status'], 'not_measured')

    def test_no_twin_requested_and_failed_loads_without_a_reason(self):
        d = load('good-crawl.json')
        d['pages'] = [p for p in d['pages'] if 'www.' not in p['url']]
        d['pages'].append(dict(d['pages'][1], url='https://coregood.example/timeout', status=None, non_html=True))
        for p in d['pages']:
            p.pop('fetch_error', None)                     # an older crawl: no reason recorded
        _, R, _ = good('notwin', save(d, 'notwin-crawl.json'))
        self.assertEqual(R['tc-host-twin-live']['status'], 'not_measured')
        self.assertEqual(R['rd-redirect-loop']['status'], 'not_measured')

    def test_amp_versions_never_fetched(self):
        d = load('good-crawl.json')
        d['pages'] = [p for p in d['pages'] if not p['url'].endswith('/amp/')]
        _, R, _ = good('ampnf', save(d, 'ampnf-crawl.json'))
        self.assertEqual(R['tc-amp-pairing']['status'], 'not_measured')


class NoFalsePositives(unittest.TestCase):
    """Legitimate variants pass."""
    def rows(self, *pages, name):
        d = load('good-crawl.json')
        base = d['pages'][1]
        for kw in pages:
            u = 'https://coregood.example' + kw.pop('path')
            p = copy.deepcopy(base)
            p.update(url=u, final_url=u, canonical=u, canonical_all=[u],
                     canonical_tags=[{'href': u, 'in_head': True, 'extra': []}], title='T ' + u, title_outside_svg='T ' + u)
            p.update(kw)
            d['pages'].append(p)
        return good(name, save(d, f'{name}-crawl.json'))[1]

    def test_robots_variants(self):
        R = self.rows({'path': '/bing/', 'xrobots_headers': ['bingbot: nofollow, nosnippet']},
                      {'path': '/later2/', 'xrobots_headers': ['unavailable_after: Wed, 25 Jun 2031 15:00:00 GMT']},
                      {'path': '/later3/', 'robots_meta_raw': [{'name': 'googlebot',
                                                                'content': 'unavailable_after: Wednesday, 25-Jun-31 15:00:00 GMT'}]},
                      {'path': '/maxsnip/', 'robots_meta_raw': [{'name': 'robots', 'content': 'max-snippet:-1, max-image-preview:large'}]},
                      {'path': '/archive/', 'robots_meta_raw': [{'name': 'robots', 'content': 'noarchive'}]},
                      name='fp-robots')
        for rid in ('co-robots-nofollow', 'co-nosnippet', 'co-unavailable-after', 'co-robots-meta-header-disagree'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_canonical_variants(self):
        R = self.rows({'path': '/yoast/', 'canonical_tags': [{'href': 'https://coregood.example/yoast/', 'in_head': True,
                                                               'extra': ['class']}]},
                      {'path': '/twice-same/', 'canonical_all': ['https://coregood.example/twice-same/', '/twice-same']},
                      {'path': '/products?color=red', 'canonical': 'https://coregood.example/products',
                       'canonical_all': ['https://coregood.example/products'], 'canonical_tags': [
                           {'href': 'https://coregood.example/products', 'in_head': True, 'extra': []}]},
                      name='fp-canon')
        self.assertEqual(R['co-canonical-extra-attributes']['status'], 'pass')
        self.assertEqual(R['co-canonical-several']['status'], 'pass')
        self.assertEqual(R['co-canonical-to-home']['status'], 'pass')
        self.assertEqual(R['co-canonical-missing']['status'], 'pass')

    def test_soft404_and_refresh_variants(self):
        R = self.rows({'path': '/blog/fix-404-errors/', 'title': 'How to fix 404 errors on your site',
                       'title_outside_svg': 'How to fix 404 errors on your site', 'word_count': 1400},
                      {'path': '/not-found-yet/', 'title': 'Not found? Call us', 'title_outside_svg': 'Not found? Call us',
                       'word_count': 900},
                      {'path': '/?s=zzz', 'title': 'Nothing found for zzz', 'title_outside_svg': 'Nothing found for zzz',
                       'word_count': 20, 'noindex': True},
                      name='fp-soft')
        self.assertEqual(R['tc-soft-404-title']['status'], 'pass', R['tc-soft-404-title']['examples'])

    def test_same_page_fetched_twice_is_not_a_duplicate_title(self):
        R = self.rows({'path': '', 'title': 'Title of /', 'title_outside_svg': 'Title of /'}, name='fp-root')
        self.assertEqual(R['co-title-duplicate']['status'], 'pass', R['co-title-duplicate']['examples'])

    def test_bare_host_seed_that_redirects_to_www(self):
        """The seed example.com redirects to www.example.com; www answering 200 is the main host, not a twin."""
        d = load('good-crawl.json')
        for p in d['pages']:
            for k in ('url', 'final_url'):
                p[k] = p[k].replace('https://coregood.example', 'https://www.coregood.example').replace('https://www.www.', 'https://www.')
        d['pages'] = [p for p in d['pages'] if p['url'] != 'https://www.coregood.example/' or not p.get('redirected')]
        d['pages'].append({'url': 'https://coregood.example/', 'final_url': 'https://www.coregood.example/', 'status': 200,
                           'redirected': True, 'redirect_hops': [{'url': 'https://coregood.example/', 'status': 301}]})
        _, R, _ = good('fp-www', save(d, 'fp-www-crawl.json'))
        self.assertEqual(R['tc-host-twin-live']['status'], 'pass', R['tc-host-twin-live'].get('why_not_measured'))


def run_c2f(self, case, rules_json, checks_log=''):
    adir, rdir = os.path.join(OUT, 'c2f', case, 'audit'), os.path.join(OUT, 'c2f', case, 'reports')
    os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
    for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
        with open(os.path.join(adir, n), 'w') as f:
            f.write(checks_log if n == 'checks.log' else '')
    with open(os.path.join(rdir, f'{case}-full.json'), 'w') as f:
        json.dump(load('bad-crawl.json'), f)
    with open(rules_json) as a, open(os.path.join(adir, 'rules.json'), 'w') as b:
        b.write(a.read())
    r = subprocess.run(['python3', os.path.join(ROOT, 'checks-to-findings.py'), case, adir, rdir],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
    self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])
    with open(os.path.join(rdir, f'{case}-findings.json')) as f1, open(os.path.join(rdir, f'{case}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2), r.stdout


CHECK17 = "17. NOINDEX INVENTORY\n  2 page(s) carry noindex:\n    https://corebad.example/noidx-canon\n    https://corebad.example/hdr-noindex\n"


class Guards(unittest.TestCase):
    """One test per false positive the rules once gave."""
    def test_1_sitemap_401_403_is_unknown_not_missing(self):
        for st in (401, 403, 429, None):
            d = load('good-crawl.json')
            d['sitemaps'] = {'files': [{'url': 'https://coregood.example/sitemap.xml', 'status': st, 'kind': None,
                                        'n_entries': 0, 'bytes': None},
                                       {'url': 'https://coregood.example/sitemap_index.xml', 'status': 404, 'kind': None,
                                        'n_entries': 0, 'bytes': None}],
                             'entries': {}, 'entries_truncated': False, 'errors': [],
                             'walk': {'roots': [], 'truncated': False, 'any_ok': False, 'n_urls': 0, 'transient': {},
                                      'robots_status': 200}}
            _, R, _ = run_rules(f'rev1-{st}', save(d, f'rev1-{st}-crawl.json'))
            self.assertEqual(R['tc-sitemap-missing']['status'], 'not_measured', st)
            self.assertIn('refused our checker', R['tc-sitemap-missing']['why_not_measured'])

    def test_2_loop_rows_keep_old_field_meanings_and_still_fail(self):
        d = load('bad-crawl.json')
        loop = [p for p in d['pages'] if p['url'].endswith('/loop')][0]
        self.assertEqual((loop['redirected'], loop['redirect_hops']), (False, None))
        _, R, _ = bad('rev2')
        self.assertEqual(urls(R['rd-redirect-loop']), {'/loop'})
        self.assertNotIn('/loop', urls(R['rd-temporary-redirect']) | urls(R['rd-redirect-to-error']))

    def test_3_same_address_with_and_without_slash_counts_once(self):
        """https://example.com and https://example.com/ can be two rows; they are one page, counted once."""
        d = load('good-crawl.json')
        home = [p for p in d['pages'] if p['url'] == 'https://coregood.example/'][0]
        home.update(meta_description='', heading_counts={'h1': 0}, headings={'h1': []}, viewport='')
        twin = copy.deepcopy(home)
        twin['url'] = twin['final_url'] = 'https://coregood.example'
        d['pages'].insert(1, twin)
        _, R, _ = good('rev3', save(d, 'rev3-crawl.json'))
        for rid in ('co-meta-description-missing', 'co-h1-missing', 'co-viewport-missing'):
            self.assertEqual(R[rid]['affected'], 1, (rid, R[rid]['affected_urls']))
        self.assertEqual(R['co-viewport-missing']['population'], len(load('good-crawl.json')['pages']) - 3)

    def test_4_slow_response_is_operator_only(self):
        r = by_id('tc-slow-response')
        self.assertEqual(r.audience, 'operator')
        self.assertFalse(r.client_title)
        _, R, path = bad('rev4')
        f, op, _ = run_c2f(self, 'formats', path)
        self.assertNotIn('tc-slow-response', {x.get('rule_id') for x in f['findings']})
        self.assertIn('tc-slow-response', {x['id'] for x in op['rules_operator']})


class Findings(unittest.TestCase):
    def test_client_findings_from_b1_rules(self):
        _, R, path = bad('c2f')
        f, op, _ = run_c2f(self, 'corebad', path)
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        want = {rid for rid, r in R.items() if r['category'] in CATS and r['status'] == 'fail'
                and r['audience'] == 'client' and not r['overlaps']}
        self.assertEqual({k for k in mine if k in BAD}, want)
        for rid in want:
            self.assertEqual(len(mine[rid]['urls']), R[rid]['affected'], rid)
        self.assertEqual(mine['co-robots-meta-header-disagree']['title'],
                         "2 pages have robots rules in a hidden server header that contradict the page's own code")
        ops = {x['id'] for x in op['rules_operator']}
        self.assertTrue({'co-h1-count', 'co-robots-obsolete-words'} <= ops)
        txt = json.dumps(f['findings'])
        self.assertNotIn('H1 elements', txt)                        # operator rules never reach the client
        with open(os.path.join(ROOT, 'report-rules.json')) as fh:
            orules = json.load(fh)
        for x in mine.values():
            for p in [y['re'] for y in orules['page_forbidden'] + orules['finding_forbidden']]:
                self.assertIsNone(re.search(p, x['title'] + ' ' + x['detail'], re.I), (x['rule_id'], p))

    def test_noindex_conflict_left_to_check_17_when_it_measured(self):
        _, R, path = bad('c2f17')
        f, _, _ = run_c2f(self, 'corebad17', path, CHECK17)
        x = [x for x in f['findings'] if x.get('rule_id') == 'co-robots-meta-header-disagree'][0]
        self.assertEqual(len(x['urls']), 1)
        self.assertIn('/hdr-disagree', x['urls'][0])
        self.assertTrue(x['title'].startswith('1 page has'))


# ------------------------------------------------------------------- full-extract.py capture (local server only)
PORT = None
HOME = ('<!doctype html><html><head><title>Home</title>'
        '<link rel="canonical" href="/" class="yoast-seo-meta-tag"><link rel="icon" href="/fav.png">'
        '<link rel="amphtml" href="/amp/"><meta http-equiv="refresh" content="300">'
        '<meta http-equiv="Content-Type" content="text/html; charset=utf-8">'
        '<link rel="stylesheet" href="http://cdn.example.org/s.css"></head>'
        '<body><svg><title>icon</title></svg><h1>x</h1>'
        '<form action="/search"><input name="q"><input type="hidden" name="t" value="1"></form>'
        '<form method="POST" action="/contact"><textarea name="msg"></textarea></form>'
        '<script>if (window.x) { window.location.href = "/moved"; }</script>'
        '<img src="http://cdn.example.org/a.jpg" alt="">'
        '<link rel="canonical" href="/body-canon">'
        '<a href="/svgonly">s</a><a href="/refresh">r</a><a href="/loop1">l</a></body></html>')
SVGONLY = '<!doctype html><html><head></head><body><svg><title>Only svg</title></svg><p>words here</p></body></html>'
BROKEN_SM = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
             '<url><loc>{h}/</loc></url><url><loc>{h}/svgonly</loc></urlset>')


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def do_GET(self):
        h = f'http://127.0.0.1:{PORT}'
        hdr, st = {}, 200
        if self.path == '/':
            body, ct = HOME, 'text/html; charset=utf-8'
            hdr['Link'] = f'<{h}/>; rel="canonical", <{h}/style.css>; rel=preload'
        elif self.path == '/svgonly':
            body, ct = SVGONLY, 'text/html'
        elif self.path == '/refresh':
            body, ct = '<!doctype html><html><head><title>R</title></head><body>r</body></html>', 'text/html'
            hdr['Refresh'] = '0; url=/'
        elif self.path in ('/loop1', '/loop2'):
            body, ct, st = '', 'text/html', 301
            hdr['Location'] = '/loop2' if self.path == '/loop1' else '/loop1'
        elif self.path == '/robots.txt':
            body, ct = 'User-agent: *\nDisallow: /search\n', 'text/plain'
        elif self.path == '/sitemap.xml':
            body, ct = BROKEN_SM.format(h=h), 'application/xml'
        else:
            body, ct, st = 'nf', 'text/html', 404
        b = body.encode()
        self.send_response(st)
        self.send_header('Content-Type', ct)
        for k, v in hdr.items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(b))); self.end_headers()
        self.wfile.write(b)


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global PORT
        cls.srv = _TS(('127.0.0.1', 0), H)
        PORT = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def crawl(self, name, *flags):
        import crawl_io
        out = os.path.join(OUT, 'capture', f'{name}-full.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        py = VPY if os.path.exists(VPY) else sys.executable
        r = subprocess.run([py, os.path.join(ROOT, 'full-extract.py'), f'http://127.0.0.1:{PORT}/', '--out', out,
                            '--no-reuse', *flags], capture_output=True, text=True, env=ENV,
                           stdin=subprocess.DEVNULL, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        d = crawl_io.load_crawl(out)
        return d, {p['url'].split(str(PORT))[1]: p for p in d['pages']}, out

    def check_home(self, h):
        self.assertEqual([t['href'] for t in h['canonical_tags']], ['/', '/body-canon'])
        self.assertEqual([t['in_head'] for t in h['canonical_tags']], [True, False])
        self.assertEqual(h['canonical_tags'][0]['extra'], ['class'])
        self.assertEqual(h['canonical'], '/')                                     # unchanged meaning
        self.assertEqual(h['link_header_canonical'], [f'http://127.0.0.1:{PORT}/'])
        self.assertEqual([m['name'] for m in h['http_equiv']], ['refresh', 'content-type'])
        self.assertEqual(h['js_redirects'], ['window.location.href = "/moved"'])
        self.assertEqual(h['http_resources'], {'css': ['http://cdn.example.org/s.css'], 'js': [],
                                               'img': ['http://cdn.example.org/a.jpg']})
        self.assertEqual(h['icon_links'], [{'rel': 'icon', 'href': '/fav.png'}])
        self.assertEqual(h['amphtml'], ['/amp/'])
        self.assertEqual(h['forms'], [{'method': '', 'action': '/search', 'text_inputs': ['q']},
                                      {'method': 'post', 'action': '/contact', 'text_inputs': ['msg']}])
        self.assertEqual((h['title'], h['title_outside_svg']), ('Home', 'Home'))
        self.assertGreater(h['body_bytes'], 500)
        self.assertIsInstance(h['response_ms'], int)
        self.assertIsNone(h['fetch_error'])

    def test_aiohttp_transport(self):
        d, rows, out = self.crawl('cap')
        self.assertGreaterEqual(d['extract_schema'], 3)
        self.assertEqual(d['transport']['proxy'], False)
        self.check_home(rows['/'])
        self.assertEqual((rows['/svgonly']['title'], rows['/svgonly']['title_outside_svg']), ('Only svg', ''))
        self.assertEqual(rows['/refresh']['refresh_header'], '0; url=/')
        loop = rows['/loop1']
        self.assertIsNone(loop['status'])
        self.assertIn('redirect', loop['fetch_error'])
        # a failed fetch keeps the old meaning of redirected / redirect_hops (False / None, so
        # audit-checks does not count it among redirect rows); the loop goes to the new field loop_hops
        self.assertIs(loop['redirected'], False)
        self.assertIsNone(loop['redirect_hops'])
        self.assertGreater(len(loop['loop_hops']), 2)
        sm = [x for x in d['sitemaps']['files'] if x['url'].endswith('/sitemap.xml')][0]
        self.assertTrue(sm['xml_error'])
        _, R, _ = run_rules('capture', out)
        for rid in ('co-title-missing', 'rd-refresh-header', 'rd-redirect-loop', 'tc-sitemap-format', 'co-canonical-several'):
            self.assertEqual(R[rid]['status'], 'fail', (rid, R[rid].get('why_not_measured'), R[rid]['examples']))
        self.assertEqual(R['co-canonical-in-body']['status'], 'warn')               # the head holds one too
        self.assertEqual(R['co-canonical-extra-attributes']['status'], 'pass')      # class= is harmless

    def test_curl_transport(self):
        d, rows, _ = self.crawl('capcurl', '--curl')
        self.assertTrue(d['transport']['curl'])
        self.check_home(rows['/'])
        self.assertEqual(rows['/refresh']['refresh_header'], '0; url=/')
        loop = rows['/loop1']                         # curl gives up after its redirect limit: still a 3xx
        self.assertTrue(loop.get('redirected'))
        self.assertTrue(isinstance(loop.get('status'), int) and 300 <= loop['status'] < 400 or loop.get('fetch_error'),
                        (loop.get('status'), loop.get('fetch_error')))


if __name__ == '__main__':
    unittest.main(verbosity=1)
