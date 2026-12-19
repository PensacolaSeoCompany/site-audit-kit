#!/usr/bin/env python3
"""Links, Images and URL Structure rules (rules/links.py, rules/images.py, rules/urls.py) and the extract
schema 5 capture in full-extract.py (link oddities, contact links, jump links, onclick navigation, local files, image
tags, the opt-in capped image check).
Run: python3 -I tests/test_rules_links.py

Fixtures (hand-made, tests/fixtures/rules/links/, written by make-fixtures.py there):
  bad-crawl.json    linksbad.example: every rule here fails or warns, one page per case (the path names the case)
  good-crawl.json   linksgood.example: every rule here passes
Other cases (an older crawl, a capped crawl, legitimate variants) are built in the test from those two. full-extract.py
capture runs against a local http.server (127.0.0.1 only), on both transports. Output files are overwritten under
tests/_out/rules/rules_links/ (nothing deleted).
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'links')
MARKUPGOOD = os.path.join(HERE, 'fixtures', 'rules', 'markup', 'good-crawl.json')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_links')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'CHECK_IMAGES', 'CHECK_EXTERNAL',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none')
CATS = ('Links', 'Images', 'URL Structure')
# a length, count or ratio line no search engine publishes
THRESHOLD_OPERATOR = {'lk-click-depth', 'lk-many-external-links', 'lk-too-many-links', 'lk-single-inbound',
                      'im-alt-long', 'im-file-size', 'im-inline-svg-large', 'im-css-background-images',
                      'im-lazy-below-fold', 'im-no-srcset', 'ur-long', 'ur-many-parameters',
                      'ur-stop-words'}
# a fix that means renaming live addresses or files
RENAME_OPERATOR = {'ur-uppercase', 'ur-underscores', 'ur-spaces', 'ur-non-ascii', 'ur-slug-not-descriptive',
                   'ur-stop-words', 'im-filename-generic'}
ADVICE_OPERATOR = {'lk-paid-link-unmarked', 'lk-generic-anchor', 'lk-href-whitespace', 'lk-inbound-mixed-follow',
                   'lk-inbound-nav-only', 'im-no-dimensions', 'im-legacy-format', 'im-figure-no-caption'}

BAD = {
    'lk-broken-internal': 'fail', 'lk-external-dead': 'fail', 'lk-no-internal-links': 'fail',
    'lk-http-link-on-https': 'fail', 'lk-invalid-href': 'fail', 'lk-contact-link-format': 'fail',
    'lk-link-to-redirect': 'fail', 'lk-localhost': 'fail', 'lk-local-file-ref': 'fail', 'lk-broken-fragment': 'warn',
    'lk-onclick-navigation': 'warn',     # an onclick on a <div> is a warning (Google may follow it)
    'lk-non-http-link': 'warn', 'lk-inbound-all-nofollow': 'fail',
    'lk-inbound-no-equity': 'warn', 'lk-inbound-generic-anchor': 'warn', 'lk-nofollow-internal': 'warn',
    'lk-paid-link-unmarked': 'warn', 'lk-generic-anchor': 'warn', 'lk-click-depth': 'warn',
    'lk-many-external-links': 'warn', 'lk-too-many-links': 'warn', 'lk-href-whitespace': 'warn',
    'lk-inbound-mixed-follow': 'warn', 'lk-single-inbound': 'warn', 'lk-inbound-nav-only': 'warn',
    'im-alt-missing': 'fail', 'im-alt-generic': 'warn', 'im-broken': 'fail', 'im-picture-no-img': 'fail',
    'im-no-dimensions': 'warn', 'im-lazy-below-fold': 'warn', 'im-legacy-format': 'warn', 'im-file-size': 'warn',
    'im-no-srcset': 'warn', 'im-figure-no-caption': 'warn',
    'im-filename-generic': 'warn', 'im-inline-svg-large': 'warn', 'im-alt-long': 'warn',
    'im-css-background-images': 'warn',
    'ur-double-slash': 'fail', 'ur-repeated-segment': 'fail', 'ur-session-id': 'fail', 'ur-tracking-params': 'fail',
    'ur-internal-search-indexable': 'fail', 'ur-slug-not-descriptive': 'warn', 'ur-stop-words': 'warn',
    'ur-uppercase': 'warn', 'ur-underscores': 'warn', 'ur-spaces': 'warn', 'ur-non-ascii': 'warn', 'ur-long': 'warn',
    'ur-many-parameters': 'fail',
    'lk-link-to-slash-or-host-redirect': 'warn',     # one link to /b, which 301s to /b/
    'im-refused-without-referer': 'warn',            # the site's own image answered 403
}
# rules that read only fields older crawls already have: measured on a schema 4 crawl too
NO5 = {'lk-broken-internal', 'lk-no-internal-links', 'lk-http-link-on-https', 'lk-link-to-redirect', 'lk-localhost',
       'lk-inbound-all-nofollow', 'lk-inbound-no-equity', 'lk-nofollow-internal', 'lk-paid-link-unmarked',
       'lk-generic-anchor', 'lk-click-depth', 'lk-many-external-links', 'lk-too-many-links', 'lk-inbound-mixed-follow',
       'lk-single-inbound', 'lk-inbound-nav-only', 'im-alt-missing',
       'ur-double-slash', 'ur-repeated-segment', 'ur-session-id', 'ur-tracking-params', 'ur-internal-search-indexable',
       'ur-slug-not-descriptive', 'ur-stop-words', 'ur-uppercase', 'ur-underscores', 'ur-spaces', 'ur-non-ascii',
       'ur-long', 'ur-many-parameters',
       'lk-link-to-slash-or-host-redirect'}            # reads redirect_hops (extract schema 3)
GRAPH = {'lk-inbound-all-nofollow', 'lk-inbound-no-equity', 'lk-inbound-generic-anchor', 'lk-click-depth',
         'lk-inbound-mixed-follow', 'lk-single-inbound', 'lk-inbound-nav-only'}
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


def lv(row):
    return {re.sub(r'^https?://links(bad|good)\.example', '', x['url']): x['level'] for x in row['affected_urls']}


def pg(d, path):
    return next(p for p in d['pages'] if p['url'].endswith(path))


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


class Catalog(unittest.TestCase):
    def test_every_rule_has_a_case(self):
        mine = [r for r in CATALOG if r.category in CATS]
        self.assertEqual(set(BAD), {r.id for r in mine})
        self.assertEqual({c: sum(1 for r in mine if r.category == c) for c in CATS},
                         {'Links': 26, 'Images': 15, 'URL Structure': 13})
    def test_operator_only(self):
        for rid in THRESHOLD_OPERATOR | RENAME_OPERATOR | ADVICE_OPERATOR:
            self.assertEqual(by_id(rid).audience, 'operator', rid)
            self.assertFalse(by_id(rid).client_title, rid)
            self.assertIn('Operator only', by_id(rid).false_positives, rid)    # said per rule in the catalog
        client = {r.id for r in CATALOG if r.category in CATS and r.audience == 'client'}
        self.assertEqual(len(client), 26)                    # lk-link-to-slash-or-host-redirect
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            rules = json.load(f)
        pats = [x['re'] for x in rules['page_forbidden'] + rules['finding_forbidden']]
        for rid in client:
            r = by_id(rid)
            for t in [r.name, r.checks, r.why, r.fix] + list(r.client_title or ()):
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker|aggregateRating|star rating|\b\d+ characters', t, re.I),
                                  (r.id, t))
        for rid in client:                                    # a client rule that can fail has a finding title
            r = by_id(rid)
            if not r.overlaps and rid not in ('lk-broken-fragment', 'lk-non-http-link', 'lk-inbound-no-equity',
                                              'lk-inbound-generic-anchor', 'lk-nofollow-internal', 'im-alt-generic'):
                self.assertTrue(r.client_title, rid)

    def test_overlaps_name_the_existing_checks(self):
        self.assertIn('build-crawl-report.js broken internal links', by_id('lk-broken-internal').overlaps)
        self.assertIn('check 15', by_id('lk-link-to-redirect').overlaps)
        self.assertIn('check 6', by_id('lk-link-to-redirect').overlaps)
        self.assertIn('check 10', by_id('lk-localhost').overlaps)
        self.assertIn('missing alt', by_id('im-alt-missing').overlaps)
        self.assertIn('trap-scan', by_id('ur-internal-search-indexable').overlaps)

    def test_rules_md_lists_them_and_the_pointers(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for c in CATS:
            self.assertIn(f'## {c} (', md)
        self.assertIn('see `co-canonical-scheme-mismatch`', md)
        from rules.doc import markdown
        self.assertEqual(md, markdown())                                  # regenerated, not hand-edited


class BadSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d, cls.R, cls.path = run_rules('bad', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY)

    def test_each_rule_status(self):
        for rid, want in BAD.items():
            r = self.R[rid]
            self.assertEqual(r['status'], want, (rid, r.get('why_not_measured'), r['examples']))

    def test_the_right_urls_and_levels(self):
        R = self.R
        self.assertEqual(lv(R['lk-broken-internal']), {'/links-broken/': 'fail'})
        self.assertIn('/gone/ (404)', R['lk-broken-internal']['affected_urls'][0]['note'])
        self.assertNotIn('email-protection', json.dumps(R['lk-broken-internal']['affected_urls']))   # Cloudflare
        self.assertNotIn('/refused/', json.dumps(R['lk-broken-internal']['affected_urls']))         # a 403 is unknown
        self.assertEqual(lv(R['lk-external-dead']), {'/ext-dead/': 'fail', '/ext-5xx/': 'warn'})
        self.assertEqual(lv(R['lk-no-internal-links']), {'/no-links/': 'fail'})
        self.assertEqual(lv(R['lk-http-link-on-https']), {'/http-link/': 'fail'})   # http://localhost is lk-localhost's
        self.assertEqual(lv(R['lk-invalid-href']), {'/invalid/': 'fail', '/js-link/': 'warn'})
        self.assertEqual(lv(R['lk-contact-link-format']), {'/contact-bad/': 'fail', '/tel-bad/': 'warn'})
        self.assertEqual(lv(R['lk-link-to-redirect']), {'/to-chain/': 'fail', '/to-redirect/': 'warn'})
        self.assertEqual(lv(R['lk-onclick-navigation']), {'/onclick/': 'warn'})     # a <div> onclick
        self.assertEqual(lv(R['lk-link-to-slash-or-host-redirect']), {'/b': 'warn'})
        self.assertEqual(lv(R['im-refused-without-referer']), {'/img-refused/': 'warn'})
        self.assertEqual(lv(R['lk-non-http-link']), {'/ftp/': 'warn'})                # sms: is an app link
        self.assertEqual(lv(R['lk-inbound-all-nofollow']), {'/nf-only/': 'fail'})
        self.assertEqual(lv(R['lk-inbound-no-equity']), {'/copy-linked/': 'warn'})
        self.assertEqual(lv(R['lk-inbound-generic-anchor']), {'/generic-target/': 'warn'})
        self.assertEqual(lv(R['lk-inbound-mixed-follow']), {'/mixed/': 'warn'})
        self.assertEqual(lv(R['lk-inbound-nav-only']), {'/nav-only/': 'warn'})
        self.assertEqual(lv(R['lk-nofollow-internal']), {'/a/': 'warn', '/b/': 'warn'})   # /login/ is left out
        self.assertEqual(lv(R['lk-click-depth']), {'/d4/': 'warn'})
        self.assertEqual(lv(R['im-broken']), {'/img-broken/': 'fail'})
        self.assertEqual(lv(R['ur-tracking-params']), {'/track-src/': 'fail'})
        self.assertEqual(lv(R['ur-internal-search-indexable']), {'/?s=pipes': 'fail'})
        self.assertEqual(lv(R['ur-many-parameters']), {'/list/?a=1&a=2': 'fail'})

    def test_share_of_the_judged_sample(self):
        """sampled data is scaled by its sample. External and image checks judge only the pages whose
        links or images got an answer."""
        R = self.R
        self.assertEqual(R['lk-external-dead']['population'], 5)          # 5 pages carry checked external links
        self.assertEqual(R['lk-external-dead']['share'], 0.4)              # 2 of 5 (severity capped at low)
        self.assertGreater(R['im-broken']['population'], 1)
        self.assertIn('image check', R['im-broken']['note'])

    def test_severity_by_share_never_critical(self):
        for rid in BAD:
            self.assertNotEqual(self.R[rid]['severity'], 'critical', rid)
        self.assertEqual(self.R['lk-local-file-ref']['severity'], 'low')   # 1 of 62 pages


class GoodSite(unittest.TestCase):
    def test_every_b3_rule_passes(self):
        _, R, _ = run_rules('good', os.path.join(FIX, 'good-crawl.json'), '--only', ONLY)
        for rid in BAD:
            want = 'pass'
            self.assertEqual(R[rid]['status'], want, (rid, R[rid].get('why_not_measured'), R[rid]['examples']))
        self.assertGreater(R['lk-external-dead']['checked'], 0)
        self.assertGreater(R['im-broken']['checked'], 0)


class NotMeasured_(unittest.TestCase):
    def test_schema4_crawl_is_not_measured_never_pass(self):
        with open(MARKUPGOOD) as f:
            d = json.load(f)
        for p in d['pages']:                                              # schema 1 image counts, as real crawls
            p.update(images_total=1, images_missing_alt=0)
        _, R, _ = run_rules('old', save(d, 'old-crawl.json'), '--only', ONLY)
        for rid in BAD:
            if rid in NO5 or rid in ('lk-external-dead', 'im-broken', 'im-file-size',
                                     'im-refused-without-referer'):                    # image check
                continue
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('extract schema 5', R[rid]['why_not_measured'], rid)
        for rid in NO5 - GRAPH:
            self.assertNotEqual(R[rid]['status'], 'not_measured', (rid, R[rid].get('why_not_measured')))
        self.assertIn('CHECK_EXTERNAL', R['lk-external-dead']['why_not_measured'])
        self.assertIn('CHECK_IMAGES', R['im-broken']['why_not_measured'])
        self.assertIn('CHECK_IMAGES', R['im-refused-without-referer']['why_not_measured'])

    def test_capped_crawl_leaves_the_link_graph_unknown(self):
        d = load('bad-crawl.json')
        d['stage_counters']['stage1.budget'] = 40
        _, R, _ = run_rules('capped', save(d, 'capped-crawl.json'), '--only', ONLY)
        for rid in GRAPH:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('page limit', R[rid]['why_not_measured'])
        self.assertEqual(lv(R['lk-onclick-navigation']), {'/onclick/': 'warn'})   # the normal link may be unread
        self.assertIn('did not fetch', R['lk-broken-internal']['note'] or 'did not fetch')

    def test_checks_that_did_not_run(self):
        d = load('bad-crawl.json')
        d['external_checked'] = False
        for x in d['external_links']:
            x['status'] = None
        d['image_checks'] = None
        _, R, _ = run_rules('nochecks', save(d, 'nochecks-crawl.json'), '--only', ONLY)
        for rid in ('lk-external-dead', 'im-broken', 'im-file-size'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
        d['image_checks'] = {'cap': 5, 'candidates': 9, 'checked': [
            {'url': 'https://linksbad.example/img/missing-photo.webp', 'status': 403, 'content_type': '', 'bytes': None,
             'final': ''}], 'stopped': None}
        _, R, _ = run_rules('refused', save(d, 'refused-crawl.json'), '--only', ONLY)
        self.assertEqual(R['im-broken']['status'], 'not_measured')                # a 403 is unknown, not broken
        self.assertIn('no usable answer', R['im-broken']['why_not_measured'])


class NoFalsePositives(unittest.TestCase):
    """Legitimate variants pass."""
    def good(self):
        return load('good-crawl.json')

    def test_app_shells_are_judged_page_by_page(self):
        """a JavaScript app shell warns, a real page with no links
        still fails, on the same site."""
        d = self.good()
        shell, real = d['pages'][1], d['pages'][2]
        shell.update(internal_links=[], word_count=10, html_tag_inventory={'html': 1, 'body': 1, 'script': 5, 'div': 1})
        real.update(internal_links=[], word_count=600, html_tag_inventory={'html': 1, 'body': 1, 'p': 9, 'script': 2})
        _, R, _ = run_rules('rev4-shell', save(d, 'rev4-shell-crawl.json'), '--only', ONLY)
        self.assertEqual(lv(R['lk-no-internal-links']), {'/gutters/': 'fail'})
        self.assertIn('1 page(s) are JavaScript app shells (warnings, not listed here)', R['lk-no-internal-links']['note'])
        f, _ = run_c2f(self, 'rev4', os.path.join(OUT, 'rev4-shell-rules.json'), d)
        x = [y for y in f['findings'] if y.get('rule_id') == 'lk-no-internal-links'][0]
        self.assertEqual(x['title'], '1 page has no link to any other page of your site')
        self.assertEqual(len(x['urls']), 1)                               # the shell (a warning) is not shipped
        real.update(word_count=10, html_tag_inventory={'html': 1, 'body': 1, 'script': 1})   # only shells left
        _, R, _ = run_rules('rev4-shells', save(d, 'rev4-shells-crawl.json'), '--only', ONLY)
        self.assertEqual(lv(R['lk-no-internal-links']), {'/roofs/': 'warn', '/gutters/': 'warn'})

    def test_utm_copies_and_shells_together(self):
        """A real page with no links fails; 8 app shells on the app subdomains are warnings
        counted in the note; a broken http:// address is not an http link; ?utm copies whose canonical names the clean
        page are no source of tracking links."""
        d = self.good()
        base = copy.deepcopy(pg(d, '/roofs/'))
        web = dict(copy.deepcopy(base), url='https://linksgood.example/webinar/', final_url='https://linksgood.example/webinar/',
                   canonical='https://linksgood.example/webinar/', internal_links=[], word_count=696,
                   html_tag_inventory={'html': 1, 'body': 1, 'p': 12, 'script': 3})
        d['pages'].append(web)
        for i, host in enumerate(['ai'] * 4 + ['app'] * 2 + ['v2'] * 2):
            u = f'https://{host}.linksgood.example/s{i}/'
            d['pages'].append(dict(copy.deepcopy(base), url=u, final_url=u, canonical=u, internal_links=[],
                                   external_links=[], word_count=8,
                                   html_tag_inventory={'html': 1, 'body': 1, 'script': 6, 'div': 2}))
        pg(d, '/gutters/')['external_links'].append(
            {'href': 'http://Retrieving%20data.%20Wait%20a%20few%20seconds%20and%20try%20to%20cut%20or%20copy%20again.',
             'anchor': 'x', 'rel': '', 'pos': 'body'})
        for path in ('/roofs/', '/siding/'):
            cp = copy.deepcopy(pg(d, path))
            cp['url'] = cp['final_url'] = cp['url'] + '?utm_source=Product+Update&utm_medium=Email'
            cp['internal_links'] = cp['internal_links'] + [
                {'href': 'https://linksgood.example/gutters/?utm_source=footer', 'anchor': 'Gutters', 'rel': '', 'pos': 'body'}]
            d['pages'].append(cp)                                          # canonical still names the clean page
        _, R, _ = run_rules('utm-copies', save(d, 'utm-copies-crawl.json'), '--only', ONLY)
        r = R['lk-no-internal-links']
        self.assertEqual([x['url'] for x in r['affected_urls']], ['https://linksgood.example/webinar/'])   # 696 words, no <a>
        self.assertIn('8 page(s) are JavaScript app shells', r['note'])   # ai./app./v2. shells: warnings
        self.assertNotIn('Retrieving', json.dumps(R['lk-http-link-on-https']['affected_urls']))
        utm = [x['url'] for x in R['ur-tracking-params']['affected_urls'] if '?utm_' in x['url']]
        self.assertEqual(utm, [])                                          # no ?utm copy is a source

    def test_query_copies_are_not_source_pages(self):
        """a ?utm copy whose canonical names its clean page is that page, not a second page linking."""
        d = self.good()
        src = d['pages'][1]
        src['internal_links'].append({'href': 'https://linksgood.example/gutters/?utm_source=nav', 'anchor': 'Gutters',
                                      'rel': '', 'pos': 'body'})
        d['pages'].append(dict(copy.deepcopy(pg(d, '/gutters/')), url='https://linksgood.example/gutters/?utm_source=nav',
                               final_url='https://linksgood.example/gutters/?utm_source=nav', canonical=''))
        cp = copy.deepcopy(src)                                            # the copy repeats the tracked link
        cp['url'] = cp['final_url'] = src['url'] + '?utm_source=mail'      # canonical still names the clean page
        d['pages'].append(cp)
        _, R, _ = run_rules('rev3-copy', save(d, 'rev3-copy-crawl.json'), '--only', ONLY)
        self.assertEqual(lv(R['ur-tracking-params']), {'/roofs/': 'fail'})   # the clean page only, not its copy
        cp['canonical'] = cp['url']                                        # a copy naming itself is its own page
        _, R, _ = run_rules('rev3-own', save(d, 'rev3-own-crawl.json'), '--only', ONLY)
        self.assertEqual(lv(R['ur-tracking-params']), {'/roofs/': 'fail', '/roofs/?utm_source=mail': 'fail'})

    def test_http_title_counts_only_own_site_links(self):
        """the finding counts pages that link to this site's http:// addresses; links to other sites stay
        warnings with their own count; a broken address (no real host) is not a link to another site."""
        d = self.good()
        d['pages'][1]['internal_links'].append({'href': 'http://linksgood.example/gutters/', 'anchor': 'Gutters', 'rel': '',
                                                'pos': 'body'})
        for i, h in ((2, 'http://other.example/guide'), (3, 'http://Retrieving%20data.%20Wait%20a%20few%20seconds'),
                     (4, 'http://another.example/x')):
            d['pages'][i]['external_links'].append({'href': h, 'anchor': 'x', 'rel': '', 'pos': 'body'})
        _, R, rj = run_rules('rev2-http', save(d, 'rev2-http-crawl.json'), '--only', ONLY)
        r = R['lk-http-link-on-https']
        self.assertEqual(lv(r), {'/roofs/': 'fail'})
        self.assertIn('2 page(s) link with http:// only to other sites', r['note'])
        self.assertEqual(r['client_title'], '1 secure page links to insecure http:// addresses of your own site')
        f, _ = run_c2f(self, 'rev2', rj, d)
        x = [y for y in f['findings'] if y.get('rule_id') == 'lk-http-link-on-https'][0]
        self.assertEqual((x['title'], len(x['urls'])), (r['client_title'], 1))
        d['pages'][1]['internal_links'].pop()                              # no own-site link: other sites only warn
        _, R, _ = run_rules('rev2-ext', save(d, 'rev2-ext-crawl.json'), '--only', ONLY)
        self.assertEqual(lv(R['lk-http-link-on-https']), {'/gutters/': 'warn', '/about/': 'warn'})

    def test_url_format_is_operator_only(self):
        """tc-url-format follows the renaming rule (no part of it is a fault on its own)."""
        r = by_id('tc-url-format')
        self.assertEqual(r.audience, 'operator')
        self.assertIn('rd-case-variant-served', r.false_positives)
        self.assertIn('broken link', r.false_positives)
        d = load('bad-crawl.json')
        _, R, rj = run_rules('rev5', save(d, 'rev5-crawl.json'), '--only', ONLY + ',tc-url-format')
        self.assertEqual(R['tc-url-format']['status'], 'warn')
        _, op = run_c2f(self, 'rev5', rj, d)
        self.assertIn('tc-url-format', {x['id'] for x in op['rules_operator']})

    def test_contact_links_and_app_links(self):
        d = self.good()
        h = d['pages'][0]
        h['contact_links'] = [{'href': x, 'text': 't'} for x in (
            'tel:+1 (512) 555-0100', 'tel:+15125550100;ext=12', 'tel:911', 'mailto:a@b.example,c@d.example',
            'mailto:info%40b3good.example', 'mailto:?subject=Share')]
        h['href_odd'] = [{'kind': 'scheme', 'href': x, 'text': 't'} for x in
                         ('sms:+1512', 'geo:30.2,-97.7', 'webcal://x.example/c.ics', 'file:///C:/x')]
        _, R, _ = run_rules('fp-contact', save(d, 'fp-contact-crawl.json'), '--only', ONLY)
        for rid in ('lk-contact-link-format', 'lk-non-http-link'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_tracked_link_with_a_clean_canonical_only_warns(self):
        d = self.good()
        src = d['pages'][1]
        src['internal_links'].append({'href': 'https://linksgood.example/roofs/?utm_source=nav', 'anchor': 'Roofs',
                                      'rel': '', 'pos': 'body'})
        cp = copy.deepcopy(pg(d, '/roofs/'))
        cp['url'] = cp['final_url'] = 'https://linksgood.example/roofs/?utm_source=nav'   # canonical names /roofs/
        d['pages'].append(cp)
        _, R, _ = run_rules('fp-utm', save(d, 'fp-utm-crawl.json'), '--only', ONLY)
        self.assertEqual(R['ur-tracking-params']['status'], 'warn')

    def test_search_pages_kept_out_of_google_and_short_ids(self):
        d = self.good()
        base = d['pages'][1]
        for path, kw in (('/search?q=roof', {'noindex': True}), ('/?s=roof', {'canonical': 'https://linksgood.example/'}),
                         ('/shop/?sid=3', {}), ('/tag/', {})):
            p = copy.deepcopy(base)
            p['url'] = p['final_url'] = 'https://linksgood.example' + path
            p['canonical'] = p['url']
            p.update(kw)
            d['pages'].append(p)
        d['robots_txt'] = {'url': 'https://linksgood.example/robots.txt', 'status': 200, 'text': 'User-agent: *\nDisallow:\n',
                           'truncated': False, 'bytes': 24}
        _, R, _ = run_rules('fp-search', save(d, 'fp-search-crawl.json'), '--only', ONLY)
        for rid in ('ur-internal-search-indexable', 'ur-session-id'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_search_blocked_in_robots_txt_passes(self):
        d = self.good()
        p = copy.deepcopy(d['pages'][1])
        p['url'] = p['final_url'] = p['canonical'] = 'https://linksgood.example/?s=roof'
        d['pages'].append(p)
        d['robots_txt'] = {'url': 'https://linksgood.example/robots.txt', 'status': 200,
                           'text': 'User-agent: *\nDisallow: /?s=\n', 'truncated': False, 'bytes': 30}
        _, R, _ = run_rules('fp-robots', save(d, 'fp-robots-crawl.json'), '--only', ONLY)
        self.assertEqual(R['ur-internal-search-indexable']['status'], 'pass')

    def test_redirect_that_only_adds_a_slash_is_not_a_hop(self):
        d = self.good()
        d['pages'][1]['internal_links'].append({'href': 'https://linksgood.example/roofs', 'anchor': 'Roofs', 'rel': '',
                                                'pos': 'body'})
        d['pages'].append({'url': 'https://linksgood.example/roofs', 'final_url': 'https://linksgood.example/roofs/',
                           'status': 200, 'redirected': True,
                           'redirect_hops': [{'url': 'https://linksgood.example/roofs', 'status': 301}],
                           'content_type': 'text/html', 'internal_links': [], 'external_links': []})
        _, R, _ = run_rules('fp-slash', save(d, 'fp-slash-crawl.json'), '--only', ONLY)
        self.assertEqual(R['lk-link-to-redirect']['status'], 'pass')

    def test_paginated_list_pages_are_not_link_graph_targets(self):
        d = self.good()
        p = copy.deepcopy(d['pages'][1])
        p['url'] = p['final_url'] = p['canonical'] = 'https://linksgood.example/blog/page/7/'
        d['pages'].append(p)
        d['pages'][2]['internal_links'].append({'href': p['url'], 'anchor': '7', 'rel': '', 'pos': 'header'})
        _, R, _ = run_rules('fp-paged', save(d, 'fp-paged-crawl.json'), '--only', ONLY)
        for rid in ('lk-single-inbound', 'lk-inbound-nav-only', 'lk-inbound-generic-anchor', 'ur-slug-not-descriptive'):
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid]['examples']))

    def test_image_link_with_alt_text_is_not_a_generic_anchor(self):
        d = self.good()
        t = pg(d, '/siding/')
        for p in d['pages']:
            p['internal_links'] = [dict(l, anchor='', img_alt='Vinyl siding on a farmhouse') if l['href'] == t['url']
                                   else l for l in p['internal_links']]
        _, R, _ = run_rules('fp-imgalt', save(d, 'fp-imgalt-crawl.json'), '--only', ONLY)
        self.assertEqual(R['lk-inbound-generic-anchor']['status'], 'pass')
        for p in d['pages']:
            p['internal_links'] = [dict(l, img_alt='') if l['href'] == t['url'] else l for l in p['internal_links']]
        _, R, _ = run_rules('fp-noalt', save(d, 'fp-noalt-crawl.json'), '--only', ONLY)
        self.assertEqual(lv(R['lk-inbound-generic-anchor']), {'/siding/': 'warn'})


# ------------------------------------------------------------------------------ findings (checks-to-findings.py)
def run_c2f(self, case, rules_json, crawl):
    adir, rdir = os.path.join(OUT, 'c2f', case, 'audit'), os.path.join(OUT, 'c2f', case, 'reports')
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
    def test_client_findings_from_b3_rules(self):
        _, R, path = run_rules('c2f', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY)
        f, op = run_c2f(self, 'linksbad', path, load('bad-crawl.json'))
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        want = {rid for rid, r in R.items() if r['status'] == 'fail' and r['audience'] == 'client' and not r['overlaps']}
        self.assertEqual(set(mine), want)
        for rid in ('lk-broken-internal', 'lk-link-to-redirect', 'lk-localhost', 'im-alt-missing',
                    'ur-internal-search-indexable'):
            self.assertNotIn(rid, mine)                                    # the existing check ships it
        for rid in ('lk-broken-fragment', 'lk-nofollow-internal', 'im-alt-generic'):
            self.assertNotIn(rid, mine)                                    # warnings stay in the checklist
        self.assertEqual(mine['im-broken']['title'], '1 page shows an image that does not load')
        self.assertEqual(len(mine['lk-contact-link-format']['urls']), 2)  # the email fail and the phone warning
        ops = {x['id'] for x in op['rules_operator']}
        self.assertTrue((THRESHOLD_OPERATOR | RENAME_OPERATOR | ADVICE_OPERATOR) <= ops)
        with open(os.path.join(ROOT, 'report-rules.json')) as fh:
            orules = json.load(fh)
        for x in mine.values():
            for p in [y['re'] for y in orules['page_forbidden'] + orules['finding_forbidden']]:
                self.assertIsNone(re.search(p, x['title'] + ' ' + x['detail'], re.I), (x['rule_id'], p))
        txt = json.dumps(f['findings'])
        for w in ('125 characters', '3 clicks', '200 KB', 'stop words', 'underscore'):
            self.assertNotIn(w, txt)


# ------------------------------------------------------------------- full-extract.py capture (local server only)
PORT = None
BIG_SVG = '<svg viewBox="0 0 10 10">' + '<path d="M0 0L10 10"/>' * 400 + '<svg><circle r="1"/></svg></svg>'
PAGE = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Cap | Site</title></head><body>'
        '<nav><a href="/p2">Second page</a></nav>'
        '<a href="">Empty</a><a href="javascript:void(0)">Menu</a><a href=" /p2 ">Spaced</a>'
        '<a href="ftp://files.example/f.zip">FTP</a><a href="sms:+15125550100">Text</a><a href="http//bad.example/x">Bad</a>'
        '<a href="tel:+15125550100">Call</a><a href="mailto:info@example.com">Mail</a>'
        '<a href="#sec">Jump</a><a href="#missing">Lost</a><a href="#top">Top</a><a href="#/route">Route</a>'
        '<a href="#tab=2">State</a><h2 id="sec">Section</h2>'
        '<div onclick="location.href=\'/p3\'">Prices</div>'
        '<a href="/p2" onclick="window.location=\'/p2\'">Works</a>'
        '<button onclick="window.open(\'/p4\')">Open</button>'
        '<img src="file:///C:/Users/bob/Desktop/a.png" alt="Local">'
        '<a href="/home/">Home page</a><a href="/Users/bob/Documents/x.pdf">Doc</a>'
        '<img src="/img/ok.webp" alt="Roof" width="10" height="10">'
        '<img src="/img/missing.jpg" alt="">'
        '<img src="/img/lazy.webp" loading="lazy" alt="Lazy roof">'
        '<img src="data:image/gif;base64,R0lGOD" data-lazy-src="/img/lazy.webp" alt="Lazy roof">'
        '<img src="https://www.facebook.com/tr?id=1" width="1" height="1">'
        '<picture><source srcset="/img/x.webp"></picture>'
        '<picture><source srcset="/img/y.avif"><img src="/img/ok.webp" alt="In picture" srcset="/img/ok.webp 1x"></picture>'
        '<a href="/p2"><img src="/img/ok.webp" alt="Our roof"></a>'
        '<figure><img src="/img/ok.webp" alt="f1"></figure><figure><img src="/img/ok.webp" alt="f2"><figcaption>c</figcaption></figure>'
        + BIG_SVG +
        '<div style="background-image: url(\'/img/bg.jpg\')">x</div><div style="background:url(data:image/png;base64,xx)">y</div>'
        '</body></html>')
P2 = '<!DOCTYPE html><html><head><title>P2</title></head><body><a href="/">Home</a></body></html>'


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass

    def route(self):
        if self.path == '/':
            return 200, 'text/html; charset=utf-8', PAGE.encode()
        if self.path == '/p2':
            return 200, 'text/html; charset=utf-8', P2.encode()
        if self.path == '/img/ok.webp':
            return 200, 'image/webp', b'RIFF' + b'x' * 2000
        if self.path == '/robots.txt':
            return 200, 'text/plain', b'User-agent: *\nDisallow:\n'
        return 404, 'text/html', b'nf'

    def send(self, head):
        st, ct, b = self.route()
        self.send_response(st)
        self.send_header('Content-Type', ct)
        self.send_header('Content-Length', str(len(b))); self.end_headers()
        if not head:
            self.wfile.write(b)

    def do_GET(self):
        self.send(False)

    def do_HEAD(self):
        self.send(True)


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
        self.assertGreaterEqual(d['extract_schema'], 5)
        self.assertIs(d['external_checked'], False)
        h = rows['/']
        self.assertEqual(h['href_odd_n'], {'empty': 1, 'javascript': 1, 'whitespace': 1, 'scheme': 2, 'malformed': 1})
        self.assertEqual({x['kind'] for x in h['href_odd']}, {'empty', 'javascript', 'whitespace', 'scheme', 'malformed'})
        self.assertEqual([c['href'] for c in h['contact_links']], ['tel:+15125550100', 'mailto:info@example.com'])
        self.assertEqual(h['fragment_links'], {'n': 2, 'missing': ['missing']})
        self.assertEqual([(o['tag'], o['target']) for o in h['onclick_nav']], [('div', '/p3'), ('button', '/p4')])
        self.assertEqual(h['local_file_refs'], [{'attr': 'href', 'value': '/Users/bob/Documents/x.pdf'},
                                                {'attr': 'src', 'value': 'file:///C:/Users/bob/Desktop/a.png'}])
        tags = h['img_tags']
        self.assertEqual(len(tags), h['images_total'])                     # the same image set (pixel left out)
        by = {}
        for t in tags:
            by.setdefault(t['src'].split(str(PORT))[-1], t)                # first image per address
        self.assertEqual(by['/img/missing.jpg']['alt'], '')                 # alt="" kept as empty, not missing
        self.assertTrue(by['/img/lazy.webp']['lazy'])
        self.assertEqual(sum(1 for t in tags if t['src'].endswith('lazy.webp')), 1)   # the data: stub is left out
        self.assertEqual((by['/img/ok.webp']['w'], by['/img/ok.webp']['h']), ('10', '10'))
        self.assertTrue(any(t['pic'] and t['srcset'] for t in tags))
        self.assertEqual(h['picture_no_img'], 1)
        self.assertEqual(h['figures'], {'n': 2, 'no_caption': 1})
        self.assertEqual(h['inline_svg']['n'], 1)                           # the nested svg is part of the outer one
        self.assertGreater(h['inline_svg']['bytes'][0], 5 * 1024)
        self.assertEqual(h['bg_images'], {'n': 1, 'samples': ['/img/bg.jpg']})
        self.assertIn('Our roof', [l.get('img_alt') for l in h['internal_links']])
        self.assertNotIn('img_alt', [k for l in h['internal_links'] if l.get('anchor') for k in l])
        self.assertEqual(rows['/p2']['href_odd'], [])
        ic = d['image_checks']
        got = {c['url'].split(str(PORT))[-1]: c['status'] for c in ic['checked']}
        self.assertEqual(got, {'/img/ok.webp': 200, '/img/missing.jpg': 404, '/img/lazy.webp': 404})
        self.assertEqual(ic['candidates'], 3)
        self.assertEqual([c['bytes'] for c in ic['checked'] if c['url'].endswith('ok.webp')], [2004])

    def test_aiohttp_transport(self):
        d, rows, out = self.crawl('cap', '--check-images', '5')
        self.check(d, rows)
        _, R, _ = run_rules('capture', out, '--only', ONLY)
        for rid in ('im-broken', 'im-picture-no-img', 'lk-local-file-ref', 'lk-invalid-href', 'lk-onclick-navigation'):
            self.assertEqual(R[rid]['status'], 'fail', (rid, R[rid].get('why_not_measured'), R[rid]['examples']))
        # the note counts both pages by carrier and shows the failing <button> first
        note = R['lk-onclick-navigation']['examples'][0]['note']
        self.assertIn('2 page(s) reached only by a click handler', note)
        self.assertIn('1 on controls no search engine follows', note)                  # the <button> -> /p4
        self.assertIn('1 in onclick on elements Google may follow', note)               # the <div> -> /p3
        self.assertIn('<button> onclick -> ', note)
        self.assertTrue(note.rstrip().endswith('/p4'), note)
        self.assertEqual(R['lk-broken-fragment']['status'], 'warn')

    def test_curl_transport(self):
        d, rows, _ = self.crawl('capcurl', '--curl', '--check-images', '5')
        self.check(d, rows)

    def test_image_check_is_off_by_default(self):
        d, _, out = self.crawl('capoff')
        self.assertIsNone(d['image_checks'])
        _, R, _ = run_rules('capoff', out, '--only', ONLY)
        self.assertEqual(R['im-broken']['status'], 'not_measured')


# ------------------------------------------------------- the opt-in image check: polite and bounded
class HI(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    MODE, LOG = 'img429', []
    def log_message(self, *a): pass

    def go(self, body):
        import time as _t
        HI.LOG.append((_t.time(), self.command, self.path))
        if self.path.startswith('/img'):
            if HI.MODE == 'slow':
                _t.sleep(6)
            st = 429 if HI.MODE == 'img429' else 200
            self.send_response(st); self.send_header('Content-Type', 'image/webp'); self.end_headers()
            return
        if self.path in ('/', '/a', '/b'):
            st = 429 if (HI.MODE == 'page429' and self.path == '/b') else 200
            imgs = ''.join(f'<img src="/img{i}.webp" alt="Photo {i}">' for i in range(6))
            html = f'<html><head><title>T{self.path}</title></head><body><a href="/a">a</a><a href="/b">b</a>{imgs}</body></html>'
            self.send_response(st); self.send_header('Content-Type', 'text/html'); self.end_headers()
            if body:
                self.wfile.write(html.encode())
            return
        self.send_response(404); self.send_header('Content-Type', 'text/html'); self.end_headers()

    def do_GET(self):
        self.go(True)

    def do_HEAD(self):
        self.go(False)


class ImageCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _TS(('127.0.0.1', 0), HI)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def run_crawl(self, name, mode, env=None, term_after=None, flags=('--curl',)):
        import crawl_io, signal, time as _t
        HI.MODE, HI.LOG = mode, []
        out = os.path.join(OUT, 'imgcheck', f'{name}-full.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        py = VPY if os.path.exists(VPY) else sys.executable
        t0 = _t.time()
        pr = subprocess.Popen([py, os.path.join(ROOT, 'full-extract.py'), f'http://127.0.0.1:{self.port}/', '--out', out,
                               '--no-reuse', '--check-images', '6', *flags], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, env=dict(ENV, **(env or {})), stdin=subprocess.DEVNULL)
        if term_after:
            while not any(m == 'HEAD' for _, m, _ in HI.LOG) and _t.time() - t0 < 60:
                _t.sleep(0.1)
            _t.sleep(term_after)
            pr.send_signal(signal.SIGTERM)
        so, se = pr.communicate(timeout=300)
        self.assertEqual(pr.returncode, 0, se[-3000:])
        return crawl_io.load_crawl(out), _t.time(), se

    def heads(self):
        return [x for x in HI.LOG if x[1] == 'HEAD']

    def test_stops_at_the_first_429(self):
        for fl in (('--curl',), ()):
            d, _, _ = self.run_crawl('img429', 'img429', flags=fl)
            self.assertEqual(len(self.heads()), 1, (fl, self.heads()))      # not all 6
            ic = d['image_checks']
            self.assertEqual([c['status'] for c in ic['checked']], [429])
            self.assertIn('429', ic['stopped'])

    def test_never_starts_when_the_crawl_was_rate_limited(self):
        d, _, _ = self.run_crawl('page429', 'page429')
        self.assertEqual(self.heads(), [])
        self.assertTrue(d['image_checks']['stopped'].startswith('not started'), d['image_checks'])
        _, R, _ = run_rules('page429', os.path.join(OUT, 'imgcheck', 'page429-full.json'), '--only', ONLY)
        self.assertEqual(R['im-broken']['status'], 'not_measured')

    def test_budget_is_a_hard_wall_clock(self):
        for fl in (('--curl',), ()):
            d, t_end, _ = self.run_crawl('slow', 'slow', env={'CHECK_IMAGES_BUDGET_S': '3'}, flags=fl)
            last_page = max(t for t, m, p in HI.LOG if m == 'GET')
            self.assertLess(t_end - last_page, 3 + 2.5, fl)                 # the 6-second request was cut at 3
            self.assertLessEqual(len(self.heads()), 1, fl)
            self.assertIn(d['image_checks']['checked'][0]['status'], (None,))

    def test_sigterm_during_the_check_writes_the_complete_crawl(self):
        d, _, se = self.run_crawl('term', 'slow', term_after=1)
        self.assertFalse(d.get('partial'))
        self.assertEqual(len(d['pages']), 3)
        self.assertIn('SIGTERM', d['image_checks']['stopped'])
        self.assertTrue(all('inlinks' in p for p in d['pages']))


if __name__ == '__main__':
    unittest.main(verbosity=1)
