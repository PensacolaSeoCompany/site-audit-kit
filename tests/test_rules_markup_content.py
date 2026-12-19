#!/usr/bin/env python3
"""Structured Data, HTML Validation and Content rules (rules/schema.py, rules/htmlval.py,
rules/content.py), the extract schema 4 capture in full-extract.py, and check 3 reading broken JSON-LD.
Run: python3 -I tests/test_rules_markup_content.py

Fixtures (hand-made, tests/fixtures/rules/markup/, written by make-fixtures.py there):
  bad-crawl.json    markupbad.example: every rule here fails or warns, one page per case (the path names the case)
  good-crawl.json   markupgood.example: every rule here passes
Other cases (an older crawl, legitimate variants) are built in the test from those two. full-extract.py capture
runs against a local http.server (127.0.0.1 only), on both transports. Output files are overwritten under
tests/_out/rules/rules_markup_content/ (nothing deleted).
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'markup')
COREGOOD = os.path.join(HERE, 'fixtures', 'rules', 'core', 'good-crawl.json')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_markup_content')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id, title      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none')
CATS = ('Structured Data', 'HTML Validation', 'Content')
# no search engine publishes a length, count or ratio for these: they never reach a client page
THRESHOLD_OPERATOR = {'ct-word-count', 'ct-reading-level', 'ct-keyword-repetition', 'ct-link-density',
                      'ct-heading-short-or-long', 'ct-text-html-ratio', 'ct-thin-vs-site', 'ct-duplicate-near',
                      'ct-title-template', 'ct-hidden-text'}
# hv-html-size now judges Google's 2,000,000-byte cut, not an invented threshold: client
NOT_SEARCH_OPERATOR = {'hv-doctype-missing', 'hv-noscript-in-head', 'ct-heading-skip', 'ct-heading-repeated',
                       'ct-title-equals-h1', 'ct-duplicate-ids', 'sd-search-box-action', 'sd-entity-id',
                       'sd-entity-dangling', 'sd-entity-type-drift', 'sd-entity-split'}

BAD = {
    'sd-structured-data-missing': 'warn', 'sd-jsonld-broken': 'fail', 'sd-type-missing': 'fail',
    'sd-required-fields': 'fail', 'sd-article': 'fail', 'sd-breadcrumb': 'fail', 'sd-faq': 'fail',
    'sd-local-business': 'fail', 'sd-organization': 'warn', 'sd-product': 'fail', 'sd-video': 'fail',
    'sd-search-box-action': 'warn', 'sd-entity-id': 'warn', 'sd-entity-conflict': 'fail',
    'sd-entity-dangling': 'warn', 'sd-entity-type-drift': 'warn', 'sd-entity-split': 'warn',
    'hv-doctype-missing': 'fail', 'hv-charset-late': 'warn', 'hv-head-invalid-element': 'fail',
    'hv-noscript-in-head': 'warn', 'hv-head-several': 'fail', 'hv-html-size': 'warn', 'hv-lorem-ipsum': 'fail',
    'hv-title-several': 'fail', 'hv-description-several': 'fail', 'hv-title-outside-head': 'fail',
    'hv-base-href': 'fail', 'hv-document-structure': 'fail',
    'ct-description-duplicate': 'fail', 'ct-h1-duplicate': 'fail', 'ct-duplicate-exact': 'fail',
    'ct-title-equals-description': 'fail', 'ct-mojibake': 'fail', 'ct-markdown-visible': 'warn',
    'ct-template-code-visible': 'fail', 'ct-head-tags-in-body': 'fail', 'ct-copyright-year-old': 'warn',
    'ct-date-disagree': 'warn', 'ct-word-count': 'warn', 'ct-reading-level': 'warn', 'ct-keyword-repetition': 'warn',
    'ct-link-density': 'warn', 'ct-duplicate-ids': 'warn', 'ct-heading-skip': 'warn', 'ct-heading-short-or-long': 'warn',
    'ct-heading-repeated': 'warn', 'ct-text-html-ratio': 'warn', 'ct-title-equals-h1': 'warn',
    'ct-duplicate-near': 'warn', 'ct-hidden-text': 'warn', 'ct-thin-vs-site': 'warn', 'ct-title-template': 'warn',
}
# rules that read only fields older crawls already have: measured on a schema 3 crawl too
NO4 = {'ct-description-duplicate', 'ct-h1-duplicate', 'ct-title-equals-description', 'ct-word-count',
       'ct-link-density', 'ct-heading-short-or-long', 'ct-heading-repeated', 'ct-title-equals-h1', 'ct-thin-vs-site',
       'ct-title-template'}
# hv-html-size needs header_bytes (extract schema 9), so an older crawl leaves it not measured
NEEDS9 = {'hv-html-size'}
ONLY = ','.join(BAD)


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, f'{name}-rules.json')
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *extra],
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
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def urls(row):
    return {re.sub(r'^https://(www\.)?markup(bad|good)\.example', '', x['url']) for x in row['affected_urls']}


def lv(row):
    return {re.sub(r'^https://markup(bad|good)\.example', '', x['url']): x['level'] for x in row['affected_urls']}


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


class Catalog(unittest.TestCase):
    def test_every_rule_has_a_case(self):
        mine = [r for r in CATALOG if r.category in CATS]
        self.assertEqual(set(BAD), {r.id for r in mine})
        self.assertEqual({c: sum(1 for r in mine if r.category == c) for c in CATS},
                         {'Structured Data': 17, 'HTML Validation': 12, 'Content': 24})
    def test_policy(self):
        for rid in THRESHOLD_OPERATOR | NOT_SEARCH_OPERATOR:     # hv-doctype-missing too
            self.assertEqual(by_id(rid).audience, 'operator', rid)
            self.assertFalse(by_id(rid).client_title, rid)
        self.assertEqual(by_id('hv-html-size').audience, 'client')
        self.assertFalse([r.id for r in CATALOG if r.category in CATS and re.search(r'review|rating|pixel', r.id)])
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            rules = json.load(f)
        pats = [x['re'] for x in rules['page_forbidden'] + rules['finding_forbidden']]
        for r in CATALOG:
            if r.category not in CATS or r.audience != 'client':
                continue
            for t in [r.name, r.checks, r.why, r.fix] + list(r.client_title or ()):
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker|aggregateRating|apple.touch|star rating', t, re.I), (r.id, t))

    def test_overlaps_name_the_existing_checks(self):
        self.assertIn('check 3', by_id('sd-structured-data-missing').overlaps)
        self.assertIn('check 16', by_id('sd-local-business').overlaps)
        self.assertIn('check 5', by_id('hv-lorem-ipsum').overlaps)

    def test_rules_md_lists_them_and_the_pointer(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for c in CATS:
            self.assertIn(f'## {c} (', md)
        self.assertIn('see `tc-content-type`', md)


class BadSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d, cls.R, cls.path = run_rules('bad', os.path.join(FIX, 'bad-crawl.json'))

    def test_each_rule_status(self):
        for rid, want in BAD.items():
            r = self.R[rid]
            self.assertEqual(r['status'], want, (rid, r.get('why_not_measured'), r['examples']))

    def test_the_right_urls_and_levels(self):
        R = self.R
        self.assertEqual(lv(R['sd-jsonld-broken']), {'/broken-json/': 'fail', '/empty-json/': 'warn'})
        self.assertEqual(urls(R['sd-structured-data-missing']), {'/no-schema/'})   # broken is not "missing"
        self.assertEqual(lv(R['sd-article']), {'/article-bad/': 'fail', '/article-warn/': 'warn'})
        self.assertEqual(urls(R['sd-local-business']), {'/'})
        self.assertEqual(urls(R['sd-entity-conflict']), {'/phone2/'})
        self.assertEqual(lv(R['hv-head-invalid-element']), {'/img-head/': 'fail', '/img-head-canon/': 'warn'})
        self.assertEqual(lv(R['ct-template-code-visible']), {'/template/': 'fail', '/todo/': 'warn'})
        self.assertEqual(lv(R['ct-head-tags-in-body']), {'/meta-body/': 'fail', '/og-body/': 'warn'})
        self.assertEqual(urls(R['ct-description-duplicate']), {'/dup-desc-b/'})
        self.assertEqual(urls(R['ct-h1-duplicate']), {'/dup-h1-b/'})       # /copy-b/ left to the exact rule
        self.assertEqual(urls(R['ct-duplicate-exact']), {'/copy-b/'})
        self.assertEqual(urls(R['ct-date-disagree']), {'/blog/2019/old-post/'})
        self.assertEqual(urls(R['ct-duplicate-near']), {'/near-b/'})
        self.assertEqual(lv(R['hv-html-size']), {'/big/': 'warn'})            # only scripts past the cut

    def test_tags_pushed_out_by_an_early_head_end_are_not_counted_twice(self):
        self.assertNotIn('/img-head/', urls(self.R['ct-head-tags-in-body']))
        self.assertNotIn('/php-warning/', urls(self.R['hv-title-outside-head']))

    def test_severity_by_share_never_critical(self):
        for rid in BAD:
            self.assertNotEqual(self.R[rid]['severity'], 'critical', rid)
        self.assertEqual(self.R['sd-jsonld-broken']['severity'], 'low')          # 1 of 58 pages


class GoodSite(unittest.TestCase):
    def test_every_b2_rule_passes(self):
        _, R, _ = run_rules('good', os.path.join(FIX, 'good-crawl.json'))
        for rid in BAD:
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid].get('why_not_measured'), R[rid]['examples']))
        self.assertIn('not judged', R['ct-template-code-visible']['note'])       # the Vue page


class Fails(unittest.TestCase):
    def test_no_structured_data_anywhere_is_a_problem(self):
        d = load('good-crawl.json')
        for p in d['pages']:
            p.update(jsonld_blocks=[], jsonld_data=[], jsonld_types=[], microdata_types=[], rdfa_types=[])
        _, R, _ = run_rules('nosd', save(d, 'nosd-crawl.json'), '--only', ONLY)
        self.assertEqual(R['sd-structured-data-missing']['status'], 'fail')
        self.assertEqual(R['sd-structured-data-missing']['affected'], len(d['pages']))

    def test_only_broken_json_ld_is_broken_not_missing(self):
        d = load('good-crawl.json')
        for p in d['pages']:
            p.update(jsonld_blocks=[{'ok': False, 'error': 'JSONDecodeError: x', 'lenient': False, 'bytes': 9,
                                     'in_head': True}], jsonld_data=[], jsonld_types=[], microdata_types=[])
        _, R, _ = run_rules('allbroken', save(d, 'allbroken-crawl.json'), '--only', ONLY)
        self.assertEqual(R['sd-structured-data-missing']['status'], 'pass')
        self.assertEqual(R['sd-jsonld-broken']['status'], 'fail')
        self.assertEqual(R['sd-jsonld-broken']['severity'], 'high')               # every page


class NotMeasured_(unittest.TestCase):
    def test_schema3_crawl_is_not_measured_never_pass(self):
        _, R, _ = run_rules('old', COREGOOD, '--only', ONLY)
        for rid in BAD:
            if rid in NO4:
                self.assertNotEqual(R[rid]['status'], 'not_measured', (rid, R[rid].get('why_not_measured')))
            elif rid in NEEDS9:
                self.assertEqual(R[rid]['status'], 'not_measured', rid)
                self.assertIn('extract schema 9', R[rid]['why_not_measured'], rid)
            else:
                self.assertEqual(R[rid]['status'], 'not_measured', rid)
                self.assertIn('extract schema 4', R[rid]['why_not_measured'], rid)

    def test_capped_crawl_leaves_dangling_references_unknown(self):
        d = load('bad-crawl.json')
        d['stage_counters']['stage1.budget'] = 40
        _, R, _ = run_rules('capped', save(d, 'capped-crawl.json'), '--only', ONLY)
        self.assertEqual(R['sd-entity-dangling']['status'], 'not_measured')

    def test_json_ld_over_the_cap_is_judged_on_what_was_kept_and_said(self):
        """jsonld_data keeps whole blocks up to 20 KB; jsonld_data_cut says something was left out."""
        d = load('bad-crawl.json')
        p = [p for p in d['pages'] if p['url'].endswith('/product-bad/')][0]
        p.update(jsonld_data=p['jsonld_data'][:0], jsonld_data_cut=True)        # the Product block was the big one
        _, R, _ = run_rules('cut', save(d, 'cut-crawl.json'), '--only', ONLY)
        self.assertEqual(R['sd-product']['status'], 'pass')
        self.assertEqual(R['sd-product']['checked'], 0)
        self.assertIn('20 KB cap', R['sd-product']['note'])
        self.assertEqual(R['sd-entity-dangling']['status'], 'not_measured')   # a declaration may sit in the cut block


class NoFalsePositives(unittest.TestCase):
    """Legitimate variants pass."""
    def rows(self, *pages, name):
        d = load('good-crawl.json')
        base = d['pages'][1]
        for kw in pages:
            u = 'https://markupgood.example' + kw.pop('path')
            p = copy.deepcopy(base)
            p.update(url=u, final_url=u, canonical=u, canonical_all=[u],
                     canonical_tags=[{'href': u, 'in_head': True, 'extra': []}], text_hash='h' + u, text_simhash='0f0f0f0f0f0f0f0f',
                     headings={'h1': ['Headline of ' + u], 'h2': []}, meta_description='Words about ' + u,
                     meta_descriptions=[{'content': 'Words about ' + u, 'in_head': True}])
            p.update(kw)
            d['pages'].append(p)
        return run_rules(name, save(d, f'{name}-crawl.json'), '--only', ONLY)[1]

    def test_structured_data_variants(self):
        ref = {'@context': 'https://schema.org', '@graph': [
            {'@id': 'https://markupgood.example/#business'},                                   # a bare reference
            {'@type': 'BlogPosting', 'headline': 'H', 'author': {'@id': 'https://markupgood.example/#ann'},
             'datePublished': '2026-01-05T08:00:00Z', 'image': 'x.jpg'},
            {'@type': 'Person', '@id': 'https://markupgood.example/#ann', 'name': 'Ann'},
            {'@type': 'Product', 'name': 'Kit', 'offers': {'@type': 'AggregateOffer', 'lowPrice': '5', 'priceCurrency': 'USD'}},
            {'@type': 'Product', 'name': 'Spec', 'offers': {'@type': 'Offer', 'availability': 'InStock',
                                                            'priceSpecification': {'price': 3, 'priceCurrency': 'USD'}}},
            {'@type': 'FAQPage', 'mainEntity': [{'@id': 'https://markupgood.example/#q1'}]},
            {'@type': 'Question', '@id': 'https://markupgood.example/#q1', 'name': 'Q?',
             'acceptedAnswer': {'@type': 'Answer', 'text': 'A.'}}]}
        R = self.rows({'path': '/lenient/', 'jsonld_blocks': [{'ok': True, 'error': None, 'lenient': True, 'bytes': 99,
                                                                'in_head': True}]},
                      {'path': '/refs/', 'jsonld_data': [ref], 'jsonld_types': ['BlogPosting', 'Person', 'Product', 'FAQPage']},
                      name='fp-sd')
        for rid in ('sd-jsonld-broken', 'sd-type-missing', 'sd-article', 'sd-product', 'sd-faq', 'sd-entity-dangling'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_list_pages_by_query_and_home_breadcrumb(self):
        d = load('good-crawl.json')
        home = d['pages'][0]
        g = home['jsonld_data'][0]['@graph']
        g.append({'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': 'Home',
                                                                  'item': 'https://markupgood.example/'}]})
        a = d['pages'][1]
        for q in ('?author=12', '?s=leak', '?category=pipes'):
            p = copy.deepcopy(a)
            p.update(url=a['url'] + q, final_url=a['url'] + q, canonical='', canonical_all=[], canonical_tags=[],
                     text_hash='q' + q)
            d['pages'].append(p)
        _, R, _ = run_rules('fp-list', save(d, 'fp-list-crawl.json'), '--only', ONLY)
        for rid in ('sd-breadcrumb', 'ct-h1-duplicate', 'ct-description-duplicate'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_tracking_copies_with_a_clean_canonical_are_not_duplicates(self):
        """?utm_source= copies whose canonical names the clean page are copies, not pages."""
        d = load('good-crawl.json')
        for src in list(d['pages'][1:4]):
            p = copy.deepcopy(src)
            p['url'] = p['final_url'] = src['url'] + '?utm_source=mail'
            d['pages'].append(p)                                      # canonical still names the clean page
        _, R, _ = run_rules('fp-utm', save(d, 'fp-utm-crawl.json'), '--only', ONLY)
        for rid in ('ct-description-duplicate', 'ct-h1-duplicate', 'ct-duplicate-exact'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))
        d2 = copy.deepcopy(d)                                         # a copy WITHOUT a canonical is its own page
        for p in d2['pages']:
            if '?utm_source' in p['url']:
                p.update(canonical='', canonical_all=[], canonical_tags=[])
        _, R, _ = run_rules('utm-nocanon', save(d2, 'utm-nocanon-crawl.json'), '--only', ONLY)
        self.assertEqual(R['ct-description-duplicate']['status'], 'fail')

    def test_head_and_charset_variants(self):
        R = self.rows({'path': '/meta-first/', 'head_scan': {'heads': 1, 'bodies': 1, 'htmls': 1, 'explicit_head': True,
                                                             'body_before_html': False, 'before_head': [],
                                                             'invalid_in_head': [], 'moved': [], 'noscript_bad': []}},
                      {'path': '/latin/', 'content_type': 'text/html; charset=ISO-8859-1',
                       'charset_meta': [{'charset': 'windows-1252', 'offset': 3000, 'how': 'http-equiv'}]},
                      {'path': '/microdata-meta/', 'body_head_tags': []},
                      {'path': '/base-ok/', 'base_tags': [{'href': '/', 'in_head': True}]},
                      {'path': '/base-target/', 'base_tags': [{'href': None, 'in_head': True}]},
                      name='fp-hv')
        for rid in ('hv-charset-late', 'hv-head-invalid-element', 'hv-base-href', 'ct-head-tags-in-body'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_check21_sets_are_left_to_check_21(self):
        d = load('bad-crawl.json')
        src = [p for p in d['pages'] if p['url'].endswith('/copy-a/')][0]
        for i in (1, 2):
            p = copy.deepcopy(src)
            p['url'] = p['final_url'] = p['canonical'] = f'https://markupbad.example/copy-{i}x/'
            d['pages'].append(p)
        _, R, _ = run_rules('c21', save(d, 'c21-crawl.json'), '--only', ONLY)
        self.assertEqual({x.get('covered_by') for x in R['ct-duplicate-exact']['affected_urls']}, {'21'})


# ------------------------------------------------------------------------------ findings and check 3
def run_c2f(self, case, rules_json, checks_log='', crawl=None):
    adir, rdir = os.path.join(OUT, 'c2f', case, 'audit'), os.path.join(OUT, 'c2f', case, 'reports')
    os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
    for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
        with open(os.path.join(adir, n), 'w') as f:
            f.write(checks_log if n == 'checks.log' else '')
    with open(os.path.join(rdir, f'{case}-full.json'), 'w') as f:
        json.dump(crawl or load('bad-crawl.json'), f)
    if rules_json:
        with open(rules_json) as a, open(os.path.join(adir, 'rules.json'), 'w') as b:
            b.write(a.read())
    r = subprocess.run(['python3', os.path.join(ROOT, 'checks-to-findings.py'), case, adir, rdir],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
    self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])
    with open(os.path.join(rdir, f'{case}-findings.json')) as f1, open(os.path.join(rdir, f'{case}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2), r.stdout


class Findings(unittest.TestCase):
    def test_client_findings_from_b2_rules(self):
        _, R, path = run_rules('c2f', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY)
        f, op, _ = run_c2f(self, 'markupbad', path)
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        want = {rid for rid, r in R.items() if r['status'] == 'fail' and r['audience'] == 'client' and not r['overlaps']}
        self.assertEqual(set(mine), want)
        self.assertNotIn('sd-local-business', mine)                       # check 3 / 16 ship it
        self.assertNotIn('hv-lorem-ipsum', mine)                          # checks 5 / 11 ship it
        self.assertEqual(mine['sd-jsonld-broken']['title'], '2 pages have structured data Google cannot read')
        self.assertEqual(len(mine['sd-jsonld-broken']['urls']), 2)       # the fail and the empty-block warning
        ops = {x['id'] for x in op['rules_operator']}
        self.assertTrue(THRESHOLD_OPERATOR <= ops, THRESHOLD_OPERATOR - ops)
        with open(os.path.join(ROOT, 'report-rules.json')) as fh:
            orules = json.load(fh)
        for x in mine.values():
            for p in [y['re'] for y in orules['page_forbidden'] + orules['finding_forbidden']]:
                self.assertIsNone(re.search(p, x['title'] + ' ' + x['detail'], re.I), (x['rule_id'], p))
        txt = json.dumps(f['findings'])
        for w in ('Flesch', 'simhash', 'hidden by an inline style', 'median'):
            self.assertNotIn(w, txt)

    def test_exact_copies_left_to_check_21_when_it_measured(self):
        d = load('bad-crawl.json')
        src = [p for p in d['pages'] if p['url'].endswith('/copy-a/')][0]
        for i in (1, 2):
            p = copy.deepcopy(src)
            p['url'] = p['final_url'] = p['canonical'] = f'https://markupbad.example/copy-{i}x/'
            d['pages'].append(p)
        path = save(d, 'c2f21-crawl.json')
        _, R, rj = run_rules('c2f21', path, '--only', ONLY)
        log = '21. IDENTICAL-CONTENT PAGE SETS\n   🚩 4 pages serve IDENTICAL content (600 words each)\n'
        f, _, _ = run_c2f(self, 'check21', rj, log, crawl=d)
        self.assertNotIn('ct-duplicate-exact', {x.get('rule_id') for x in f['findings']})
        f, _, _ = run_c2f(self, 'check21b', rj, '', crawl=d)                 # check 21 did not run: the rule ships
        self.assertIn('ct-duplicate-exact', {x.get('rule_id') for x in f['findings']})


def _ac_crawl(name, pages):
    d = load('bad-crawl.json')
    d['pages'] = pages
    return save(d, f'ac-{name}-crawl.json')


def _ac_section3(paths):
    """Run audit-checks.py on each crawl (in parallel, unbuffered) -> {path: (section 3 text, stdout)}."""
    py = VPY if os.path.exists(VPY) else sys.executable
    procs = {p: subprocess.Popen([py, '-u', os.path.join(ROOT, 'audit-checks.py'), p], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, env=ENV, stdin=subprocess.DEVNULL, cwd=OUT)
             for p in paths}
    out = {}
    for p, pr in procs.items():
        try:
            so, _ = pr.communicate(timeout=600)
        except subprocess.TimeoutExpired:
            pr.kill(); so, _ = pr.communicate()
        m = re.search(r'\n3\. STRUCTURED DATA\n(.*?)(?=\n\d+\. [A-Z])', so, re.S)
        out[p] = (m.group(1) if m else '', so)
    return out


class Check3(unittest.TestCase):
    """Broken JSON-LD is reported as broken, never as 'no schema'; theme microdata changes nothing."""
    @classmethod
    def setUpClass(cls):
        d = load('bad-crawl.json')
        br = [p for p in d['pages'] if p['url'].endswith('/broken-json/')][0]
        ok = [p for p in d['pages'] if p['url'].endswith('/a/')][0]
        def mk(src, i, **kw):
            q = copy.deepcopy(src)
            q['url'] = q['final_url'] = q['canonical'] = f'https://markupbad.example/p-{i}/'
            q.update(kw)
            return q
        none = dict(jsonld_blocks=[], jsonld_data=[], jsonld_types=[])
        cls.paths = {
            'broken': _ac_crawl('broken', [mk(br, i) for i in range(3)]),
            'theme': _ac_crawl('theme', [mk(ok, i, microdata_types=['WPFooter', 'WPHeader', 'WebPage'], **none) for i in range(3)]),
            'lowcov': _ac_crawl('lowcov', [mk(ok, i) for i in range(5)] +
                                [mk(ok, i, microdata_types=['WPHeader'], **none) for i in range(5, 30)]),
            'entity': _ac_crawl('entity', [mk(ok, i, microdata_types=['LocalBusiness'], **none) for i in range(3)]),
        }
        cls.s3 = _ac_section3(list(cls.paths.values()))

    def sec(self, k):
        s, so = self.s3[self.paths[k]]
        self.assertTrue(s, so[-2000:])
        return s

    def test_broken_json_ld_is_not_zero_schema(self):
        s = self.sec('broken')
        self.assertNotIn('ZERO with JSON-LD', s)
        self.assertIn('does not parse', s)
        with open(self.paths['broken']) as fh:
            d = json.load(fh)
        f, _, _ = run_c2f(self, 'check3', None, self.s3[self.paths['broken']][1], crawl=d)
        self.assertFalse([x for x in f['findings'] if 'structured description' in x.get('title', '')])

    def test_theme_microdata_is_not_structured_data(self):
        self.assertIn('ZERO with JSON-LD', self.sec('theme'))         

    def test_coverage_test_still_runs_beside_theme_microdata(self):
        s = self.sec('lowcov')                                          # 5 of 30 = 16%
        self.assertIn('5/30 pages have schema (16%)', s)
        self.assertIn('SCHEMA COVERAGE 16%', s)

    def test_entity_microdata_counts(self):
        s = self.sec('entity')
        self.assertNotIn('ZERO with JSON-LD', s)
        self.assertIn('business/entity microdata', s)


# ------------------------------------------------------------------- full-extract.py capture (local server only)
PORT = None
PAGE = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Cap | Site</title>'
        '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"X",}</script>'
        '<script type="application/ld+json"><!-- {"@type":"WebSite","name":"Y","url":"/"} --></script>'
        '<script type="application/ld+json"></script>'
        '<script type="application/ld+json">{"@type":"Thing","name":"' + 'x' * 25000 + '"}</script>'
        '<noscript><img src="/px.gif"></noscript>'
        '<img src="/x.gif"><meta name="description" content="Desc"><link rel="canonical" href="/cap">'
        '</head><body><div itemscope itemtype="https://schema.org/BreadcrumbList">'
        '<span itemprop="itemListElement">a</span><span itemprop="itemListElement">b</span></div>'
        '<h1>Head line here</h1><h3>Sub head line</h3>'
        '<p>Donâ€™t wait. SÃO PAULO office. Read **this** now. Hello {{ name }} and TODO: fix it. '
        'Lorem ipsum dolor.</p><pre>{{ code }} **code**</pre>'
        '<title>Second title</title><meta name="robots" content="index, follow"><meta itemprop="price" content="1">'
        '<div style="display:none">This is a long hidden text block with more than eighty characters in it, '
        'for sure, yes it is.</div><nav><div style="display:none">Menu text that is long enough to count if it '
        'were not inside the navigation element.</div></nav>'
        '<article><time datetime="2021-05-01">May</time></article>'
        '<footer>© 2019–2023 Acme</footer><span id="a"></span><span id="a"></span><base href="https://other.example/">'
        '</body></html>')
PLAIN = ('<!DOCTYPE html><html lang="pt"><head><meta charset="utf-8"><title>Plain</title></head>'
         '<body><h1>SÃO PAULO</h1><p>Olá mundo</p></body></html>')
PHP = ('Warning: something on line 3\n<!DOCTYPE html><html><head><title>P</title><link rel="canonical" href="/php">'
       '</head><body><p>x</p></body></html>')


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def do_GET(self):
        st, ct = 200, 'text/html; charset=utf-8'
        if self.path == '/':
            body = PAGE.replace('</body>', '<a href="/plain">p</a><a href="/php">w</a></body>')
        elif self.path == '/plain':
            body = PLAIN
        elif self.path == '/php':
            body = PHP
        elif self.path == '/robots.txt':
            body, ct = 'User-agent: *\nDisallow:\n', 'text/plain'
        else:
            body, st = 'nf', 404
        b = body.encode('utf-8')
        self.send_response(st)
        self.send_header('Content-Type', ct)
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

    def check(self, d, rows):
        self.assertGreaterEqual(d["extract_schema"], 4)
        h = rows['/']
        self.assertEqual([(b['ok'], b['lenient']) for b in h['jsonld_blocks']],
                         [(False, False), (True, True), (False, False), (True, False)])
        self.assertIn('JSONDecodeError', h['jsonld_blocks'][0]['error'])
        self.assertEqual(h['jsonld_blocks'][2]['error'], 'empty')
        self.assertEqual(h['jsonld_types'], ['Thing'])              # unchanged meaning: only blocks json.loads reads
        self.assertEqual(h['jsonld_data'], [{'@type': 'WebSite', 'name': 'Y', 'url': '/'}])   # the 25 KB block left out
        self.assertIs(h['jsonld_data_cut'], True)
        self.assertNotIn('jsonld_data_cut', rows['/plain'])
        self.assertEqual((h['microdata_types'], h['markup_breadcrumb_items']), (['BreadcrumbList'], 2))
        self.assertEqual(h['doctype'], 'html')
        self.assertEqual(h['charset_meta'][0]['charset'], 'utf-8')
        hs = h['head_scan']
        self.assertEqual((hs['heads'], hs['invalid_in_head'], hs['moved'], hs['noscript_bad']),
                         (1, ['img'], ['description', 'canonical'], ['img']))
        self.assertEqual([t['in_head'] for t in h['title_tags']], [True, False])
        self.assertEqual(h['base_tags'], [{'href': 'https://other.example/', 'in_head': False}])
        self.assertEqual({t['what'] for t in h['body_head_tags']}, {'description', 'robots'})   # itemprop left out
        self.assertEqual(h['heading_seq'], [1, 3])
        m = h['text_markers']
        self.assertEqual(len(m['mojibake']), 1)
        self.assertIn('â€™', m['mojibake'][0])
        self.assertEqual(len(m['template']), 1)                     # the {{ code }} in <pre> is left out
        self.assertEqual((len(m['todo']), len(m['markdown']), m['lorem']), (1, 1, 1))
        self.assertEqual(h['copyright_years'], [2023])
        self.assertEqual(h['time_first'], '2021-05-01')
        self.assertEqual(h['hidden_text']['count'], 1)              # the nav block is left out
        self.assertEqual(h['id_dupes'], [['a', 2]])
        self.assertTrue(h['text_hash'] and isinstance(h['visible_words'], int))
        pl = rows['/plain']
        self.assertEqual(pl['text_markers']['mojibake'], [])        # SÃO is a word, not mojibake
        self.assertIsNone(pl['readability']['flesch'])              # not English
        self.assertEqual(pl['copyright_years'], None)               # no footer
        self.assertEqual(rows['/php']['head_scan']['before_head'], ['#text'])
        self.assertEqual(rows['/php']['doctype'], '')

    def test_aiohttp_transport(self):
        d, rows, out = self.crawl('cap')
        self.check(d, rows)
        _, R, _ = run_rules('capture', out, '--only', ONLY)
        self.assertEqual(R['hv-title-outside-head']['status'], 'warn')     # the head holds a title too
        for rid in ('sd-jsonld-broken', 'hv-head-invalid-element', 'hv-title-several', 'hv-base-href',
                    'hv-document-structure', 'ct-mojibake', 'ct-template-code-visible', 'hv-doctype-missing'):
            self.assertEqual(R[rid]['status'], 'fail', (rid, R[rid].get('why_not_measured'), R[rid]['examples']))

    def test_curl_transport(self):
        d, rows, _ = self.crawl('capcurl', '--curl')
        self.check(d, rows)


if __name__ == '__main__':
    unittest.main(verbosity=1)
