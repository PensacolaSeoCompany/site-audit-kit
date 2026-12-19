#!/usr/bin/env python3
"""Security and Performance rules (rules/security.py, rules/performance.py), the extract schema 6 capture in
full-extract.py (answer headers, cookies without values, scripts, styles, forms, masked credentials, the DOM, one TLS
handshake per https host) and the Lighthouse summary fields lh-summary.py now keeps.
Run: python3 -I tests/test_rules_security_performance.py

Fixtures (hand-made, tests/fixtures/rules/security/, written by make-fixtures.py there):
  bad-crawl.json + bad-mobile-4g.json / bad-desktop.json    securitybad.example: every rule here fails or warns
  good-crawl.json + good-mobile-4g.json                     securitygood.example: every rule here passes
Other cases (an older crawl, no or stale Lighthouse, legitimate variants) are built in the test from those. The capture
tests run full-extract.py against local servers only (127.0.0.1, http and https with a throw-away self-signed
certificate). Output files are overwritten under tests/_out/rules/rules_security_performance/ (nothing deleted).
"""
import copy, gzip, http.server, json, os, random, re, socketserver, ssl, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'security')
LINKSGOOD = os.path.join(HERE, 'fixtures', 'rules', 'links', 'good-crawl.json')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_security_performance')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'CHECK_IMAGES', 'CHECK_EXTERNAL', 'CHECK_TLS', 'CRAWL_NO_AE',
                                                         'SSL_CERT_FILE', 'SSL_CERT_DIR',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none')
CATS = ('Security', 'Performance')
# a size, count or timing line no search engine publishes
THRESHOLD_OPERATOR = {'pf-dom-size', 'pf-css-size', 'pf-inline-js-size', 'pf-minify-css', 'pf-minify-js',
                      'pf-unused-js', 'pf-unused-css', 'pf-asset-cache', 'pf-asset-compression', 'pf-image-encoding',
                      'pf-lcp-hints', 'pf-lcp-lazy', 'sc-obfuscated-script'}
# advice that is no fault on its own (or no client document: software versions)
ADVICE_OPERATOR = {'sc-version-disclosure', 'sc-permissions-policy-missing', 'sc-coop-missing', 'sc-csp-weak',
                   'sc-trusted-types-missing', 'sc-blank-target-opener', 'sc-paste-blocked', 'sc-protocol-relative',
                   'sc-cookie-flags', 'sc-cookie-lifetime', 'sc-sri-missing', 'sc-brand-signin-offsite',
                   'pf-font-display', 'pf-preconnect', 'pf-render-blocking', 'pf-brotli', 'pf-html-cache-headers',
                   'pf-http2', 'pf-gif-animation', 'pf-legacy-js', 'pf-duplicate-js', 'pf-source-maps'}
VITALS = {'pf-lcp', 'pf-cls', 'pf-ttfb', 'pf-fcp'}

BAD = {
    'sc-http-pages': 'fail', 'sc-http-no-redirect': 'fail', 'sc-hsts-missing': 'fail', 'sc-csp-missing': 'fail',
    'sc-frame-protection-missing': 'fail', 'sc-nosniff-missing': 'fail', 'sc-referrer-policy-missing': 'fail',
    'sc-form-insecure-action': 'fail', 'sc-password-on-http': 'fail', 'sc-leaked-secret': 'fail',
    'sc-tls-certificate': 'fail', 'sc-tls-protocol': 'fail', 'sc-version-disclosure': 'warn',
    'sc-permissions-policy-missing': 'warn', 'sc-coop-missing': 'warn', 'sc-csp-weak': 'warn',
    'sc-trusted-types-missing': 'warn', 'sc-blank-target-opener': 'warn', 'sc-paste-blocked': 'fail',
    'sc-protocol-relative': 'warn', 'sc-cookie-flags': 'fail', 'sc-cookie-lifetime': 'warn', 'sc-sri-missing': 'warn',
    'sc-obfuscated-script': 'warn', 'sc-brand-signin-offsite': 'warn',
    'pf-lcp': 'fail', 'pf-cls': 'fail', 'pf-ttfb': 'warn', 'pf-fcp': 'warn',
    'pf-text-compression': 'fail', 'pf-dom-size': 'fail', 'pf-css-size': 'fail', 'pf-inline-js-size': 'warn',
    'pf-font-display': 'warn', 'pf-preconnect': 'warn', 'pf-render-blocking': 'warn', 'pf-lcp-lazy': 'fail',
    'pf-lcp-hints': 'warn', 'pf-brotli': 'warn', 'pf-html-cache-headers': 'warn', 'pf-minify-css': 'warn',
    'pf-minify-js': 'warn', 'pf-unused-js': 'warn', 'pf-unused-css': 'warn', 'pf-asset-cache': 'warn',
    'pf-asset-compression': 'warn', 'pf-image-encoding': 'fail', 'pf-http2': 'warn', 'pf-gif-animation': 'warn',
    'pf-legacy-js': 'fail', 'pf-duplicate-js': 'warn', 'pf-source-maps': 'warn',
}
# rules that read only fields older crawls already have (or nothing of the crawl): measured on a schema 5 crawl
OLD_FIELDS = {'sc-http-pages', 'pf-dom-size', 'pf-gif-animation', 'sc-http-no-redirect', 'pf-lcp-lazy',
              'pf-image-encoding'}
LH_RULES = VITALS | {'pf-lcp-hints', 'pf-unused-js', 'pf-unused-css', 'pf-asset-cache', 'pf-asset-compression'}
ONLY = ','.join(BAD)


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, f'{name}-rules.json')
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *extra],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(out) as f:
        d = json.load(f)
    return d, {x['id']: x for x in d['rules']}, out


def bad_rules(name='bad', crawl=None, lh=('bad-mobile-4g.json', 'bad-desktop.json')):
    args = ['--only', ONLY]
    for x in lh:
        args += ['--lighthouse', os.path.join(FIX, x)]
    if not lh:
        args.append('--no-lighthouse')
    return run_rules(name, crawl or os.path.join(FIX, 'bad-crawl.json'), *args)


def load(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def save(d, name):
    p = os.path.join(OUT, name)
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def lv(row):
    return {re.sub(r'^https?://', '', x['url']): x['level'] for x in row['affected_urls']}


def pg(d, path):
    return next(p for p in d['pages'] if p['url'].endswith(path))


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


class Catalog(unittest.TestCase):
    def test_every_rule_has_a_case(self):
        mine = [r for r in CATALOG if r.category in CATS]
        self.assertEqual(set(BAD), {r.id for r in mine})
        self.assertEqual({c: sum(1 for r in mine if r.category == c) for c in CATS},
                         {'Security': 25, 'Performance': 27})
    def test_operator_only_and_client_text(self):
        for rid in THRESHOLD_OPERATOR | ADVICE_OPERATOR:
            self.assertEqual(by_id(rid).audience, 'operator', rid)
            self.assertFalse(by_id(rid).client_title, rid)
            self.assertIn('Operator only', by_id(rid).false_positives, rid)    # said per rule in the catalog
        client = {r.id for r in CATALOG if r.category in CATS and r.audience == 'client'}
        self.assertEqual(client, set(BAD) - THRESHOLD_OPERATOR - ADVICE_OPERATOR)
        self.assertEqual(len(client), 17)
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            orules = json.load(f)
        pats = [x['re'] for x in orules['page_forbidden'] + orules['finding_forbidden']]
        for rid in client:
            r = by_id(rid)
            for t in [r.name, r.checks, r.why, r.fix] + list(r.client_title or ()):
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker|aggregateRating|star rating', t, re.I), (r.id, t))
            if not r.overlaps:                       # a client rule that can fail has a title
                self.assertTrue(r.client_title, rid)
        for rid in VITALS:                                                # Google's published lines only
            self.assertEqual(by_id(rid).audience, 'client', rid)
            self.assertIn("Google", by_id(rid).checks, rid)

    def test_overlaps_name_the_existing_checks(self):
        for rid in ('sc-hsts-missing', 'sc-csp-missing', 'sc-frame-protection-missing', 'sc-nosniff-missing',
                    'sc-referrer-policy-missing'):
            self.assertIn('check 26', by_id(rid).overlaps, rid)
        self.assertIn('check 12', by_id('sc-http-no-redirect').overlaps)
        self.assertIn('check 27', by_id('sc-version-disclosure').overlaps)
        for rid in VITALS:
            self.assertIn('perf-audit.sh', by_id(rid).overlaps, rid)
        for rid in ('sc-http-pages', 'sc-leaked-secret', 'sc-tls-certificate', 'sc-tls-protocol', 'pf-text-compression',
                    'sc-password-on-http', 'sc-form-insecure-action'):
            self.assertFalse(by_id(rid).overlaps, rid)

    def test_rules_md_lists_them_and_the_pointers(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for c in CATS:
            self.assertIn(f'## {c} (', md)
        self.assertIn('see `rd-http-resource-on-https`', md)
        self.assertIn('see `tc-slow-response`', md)
        from rules.doc import markdown
        self.assertEqual(md, markdown())                                  # regenerated, not hand-edited


class BadSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d, cls.R, cls.path = bad_rules()

    def test_each_rule_status(self):
        for rid, want in BAD.items():
            r = self.R[rid]
            self.assertEqual(r['status'], want, (rid, r.get('why_not_measured'), r['examples']))

    def test_the_right_urls_and_levels(self):
        R, B = self.R, 'securitybad.example'
        self.assertEqual(lv(R['sc-http-pages']), {f'{B}/http-page/': 'fail'})
        self.assertEqual(lv(R['sc-csp-missing']), {f'{B}/no-csp/': 'fail', f'{B}/csp-report-only/': 'warn'})
        self.assertEqual(lv(R['sc-frame-protection-missing']), {f'{B}/no-frame/': 'fail', f'{B}/allow-from/': 'warn'})
        self.assertEqual(lv(R['sc-referrer-policy-missing']), {f'{B}/unsafe-url/': 'fail', f'{B}/no-referrer/': 'warn'})
        self.assertEqual(lv(R['sc-form-insecure-action']), {f'{B}/form-http/': 'fail', f'{B}/search-http/': 'warn'})
        self.assertEqual(lv(R['sc-password-on-http']), {f'{B}/http-page/': 'fail'})
        self.assertEqual(lv(R['sc-leaked-secret']), {f'{B}/secret/': 'fail', f'{B}/aws-id/': 'warn'})
        self.assertEqual(lv(R['sc-tls-certificate']), {f'{B}/': 'fail', f'www.{B}/': 'warn'})   # shop.: no answer
        self.assertEqual(R['sc-tls-certificate']['checked'], 3)
        self.assertIn('expired', R['sc-tls-certificate']['affected_urls'][0]['note'])
        self.assertEqual(lv(R['sc-tls-protocol']), {f'old.{B}/': 'fail'})
        self.assertEqual(lv(R['pf-http2']), {f'old.{B}/': 'warn'})
        self.assertEqual(lv(R['pf-text-compression']), {f'{B}/uncompressed/': 'fail'})
        self.assertEqual(lv(R['pf-lcp-lazy']), {f'{B}/': 'fail', f'{B}/lazy-first/': 'warn'})
        self.assertEqual(lv(R['pf-legacy-js']), {f'{B}/polyfill-io/': 'fail'})
        self.assertEqual(lv(R['sc-sri-missing']), {f'{B}/cdn-script/': 'warn', f'{B}/polyfill-io/': 'warn'})  # fonts left out
        for rid in BAD:                                                   # the bot-check page is never judged
            self.assertNotIn('/challenge/', json.dumps(self.R[rid]['affected_urls']), rid)

    def test_vitals_use_the_phone_tier_and_googles_lines(self):
        R = self.R
        self.assertIn('5.2 s on the phone test', R['pf-lcp']['examples'][0]['note'])   # desktop (1.2 s) not preferred
        self.assertIn('Google: good up to 2.5 s, poor over 4.0 s', R['pf-lcp']['examples'][0]['note'])
        self.assertIn('0.31', R['pf-cls']['examples'][0]['note'])
        self.assertIn('1,000 ms', R['pf-ttfb']['examples'][0]['note'])
        self.assertEqual(R['pf-lcp']['severity'], 'medium')               # scope site, capped at medium

    def test_secrets_are_masked_in_the_output(self):
        with open(self.path) as f:
            txt = json.dumps(json.load(f), ensure_ascii=False)
        self.assertIn('sk_live_… (length 32)', txt)
        self.assertNotRegex(txt, r'sk_live_[0-9A-Za-z]{20,}')

    def test_severity_by_share(self):
        self.assertEqual(self.R['sc-form-insecure-action']['severity'], 'low')    # 2 of 43 pages
        self.assertEqual(self.R['sc-leaked-secret']['severity'], 'high')          # a site problem, whatever the share
        for rid in BAD:
            self.assertNotEqual(self.R[rid]['severity'], 'critical', rid)


class GoodSite(unittest.TestCase):
    def test_every_b4_rule_passes(self):
        _, R, _ = run_rules('good', os.path.join(FIX, 'good-crawl.json'), '--only', ONLY,
                            '--lighthouse', os.path.join(FIX, 'good-mobile-4g.json'))
        for rid in BAD:
            want = 'pass'
            self.assertEqual(R[rid]['status'], want, (rid, R[rid].get('why_not_measured'), R[rid]['examples']))
        self.assertGreater(R['sc-http-no-redirect']['checked'], 0)        # the http:// address that redirects
        self.assertIn('valid until 2027-03-01', R['sc-tls-certificate']['note'])
        self.assertEqual(R['pf-text-compression']['checked'], 5)          # the 600-byte answer is not judged


class NotMeasured_(unittest.TestCase):
    def test_schema5_crawl_is_not_measured_never_pass(self):
        with open(LINKSGOOD) as f:
            d = json.load(f)
        for p in d['pages']:                                              # schema 1 field, as real crawls
            p['html_tag_inventory'] = {'html': 1, 'body': 1, 'div': 900, 'p': 700}
        _, R, _ = run_rules('old', save(d, 'old-crawl.json'), '--only', ONLY, '--no-lighthouse')
        self.assertEqual(R['pf-dom-size']['status'], 'fail')              # the element count is an old field
        for rid in BAD:
            if rid in OLD_FIELDS:
                continue
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertRegex(R[rid]['why_not_measured'], r'extract schema 6|TLS check did not run|Lighthouse', rid)
        for rid in ('sc-http-pages', 'pf-gif-animation', 'pf-lcp-lazy', 'pf-image-encoding'):
            self.assertNotEqual(R[rid]['status'], 'not_measured', (rid, R[rid].get('why_not_measured')))

    def test_no_or_unusable_lighthouse(self):
        _, R, _ = bad_rules('nolh', lh=())
        for rid in LH_RULES:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('Lighthouse', R[rid]['why_not_measured'], rid)
        self.assertEqual(R['pf-lcp-lazy']['status'], 'warn')             # the crawl part still judges
        lh = load('bad-mobile-4g.json')
        for name, change, why in (('stale', {'fetchTime': '2026-11-20T10:00:00.000Z'}, 'the test is from 2026-11-20'),
                                  ('other', {'finalDisplayedUrl': 'https://other.example/',
                                             'requestedUrl': 'https://other.example/'}, 'measured other.example'),
                                  ('noscore', {'categories': {'performance': {'score': None}},
                                               'runtimeError': {'code': 'NO_FCP'}}, 'NO_FCP')):
            p = save(dict(copy.deepcopy(lh), **change), f'{name}-mobile-4g.json')
            _, R, _ = run_rules(f'lh-{name}', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY, '--lighthouse', p)
            self.assertEqual(R['pf-lcp']['status'], 'not_measured', name)
            self.assertIn(why, R['pf-lcp']['why_not_measured'], name)
        # an unscored phone tier falls back to the desktop tier; mobile-3g (our own setting) is never judged
        _, R, _ = run_rules('lh-fallback', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY,
                            '--lighthouse', os.path.join(OUT, 'noscore-mobile-4g.json'),
                            '--lighthouse', os.path.join(FIX, 'bad-desktop.json'))
        self.assertEqual(R['pf-lcp']['status'], 'pass')
        self.assertIn('desktop test', R['pf-lcp']['note'])
        p3 = save(load('bad-mobile-4g.json'), 'only-mobile-3g.json')
        os.replace(p3, os.path.join(OUT, 'x-mobile-3g.json'))
        _, R, _ = run_rules('lh-3g', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY,
                            '--lighthouse', os.path.join(OUT, 'x-mobile-3g.json'))
        self.assertEqual(R['pf-lcp']['status'], 'not_measured')

    def test_nothing_judged_is_not_a_pass(self):
        """no Lighthouse run and no content image = not measured, never pass."""
        d = load('good-crawl.json')
        for p in d['pages']:
            p['img_tags'] = []
        _, R, _ = run_rules('noimg', save(d, 'noimg-crawl.json'), '--only', ONLY, '--no-lighthouse')
        for rid in ('pf-lcp-lazy', 'pf-image-encoding'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('no page has a content image', R[rid]['why_not_measured'], rid)

    def test_old_lighthouse_summary_leaves_the_new_audits_unknown(self):
        lh = load('bad-mobile-4g.json')
        del lh['rule_audits']
        p = save(lh, 'old-mobile-4g.json')
        _, R, _ = run_rules('lh-old', os.path.join(FIX, 'bad-crawl.json'), '--only', ONLY, '--lighthouse', p)
        self.assertEqual(R['pf-lcp']['status'], 'fail')                  # the four metrics were always kept
        for rid in ('pf-ttfb', 'pf-unused-js', 'pf-lcp-hints'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('an older version', R[rid]['why_not_measured'], rid)

    def test_checks_that_did_not_run(self):
        d = load('bad-crawl.json')
        d['tls'] = None
        d['accept_encoding'] = ''
        _, R, _ = bad_rules('notls', crawl=save(d, 'notls-crawl.json'))
        for rid in ('sc-tls-certificate', 'sc-tls-protocol', 'pf-http2'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('CHECK_TLS=0', R[rid]['why_not_measured'])
        self.assertEqual(R['pf-text-compression']['status'], 'not_measured')
        self.assertIn('offered no compression', R['pf-text-compression']['why_not_measured'])
        d['tls'] = {'hosts': [{'host': 'securitybad.example', 'port': 443, 'ok': None, 'error': 'connect: timed out'}],
                    'candidates': 1, 'budget_s': 20, 'stopped': None}
        _, R, _ = bad_rules('tlsnoanswer', crawl=save(d, 'tlsnoanswer-crawl.json'))
        self.assertEqual(R['sc-tls-certificate']['status'], 'not_measured')   # no answer is unknown, not broken


class NoFalsePositives(unittest.TestCase):
    """Legitimate variants pass."""
    def good(self):
        return load('good-crawl.json')

    def good_rules(self, name, d):
        return run_rules(name, save(d, f'{name}-crawl.json'), '--only', ONLY,
                         '--lighthouse', os.path.join(FIX, 'good-mobile-4g.json'))

    def test_hsts_makes_an_unredirected_http_address_a_warning(self):
        d = load('bad-crawl.json')
        for p in d['pages']:
            if (p.get('resp_headers') or {}).get('server'):
                p['resp_headers']['strict-transport-security'] = 'max-age=31536000'
        _, R, _ = bad_rules('hsts-http', crawl=save(d, 'hsts-http-crawl.json'))
        self.assertEqual(lv(R['sc-http-no-redirect']), {'securitybad.example/http-page/': 'warn'})
        self.assertEqual(R['sc-hsts-missing']['status'], 'pass')

    def test_header_variants(self):
        d = self.good()
        p = d['pages'][1]
        h = p['resp_headers']
        del h['content-security-policy']                                  # a <meta> policy counts for CSP
        p['http_equiv'] = [{'name': 'content-security-policy', 'content': "default-src 'self'"}]
        del h['x-frame-options']
        h['content-security-policy-report-only'] = 'x'                    # no frame protection: XFO gone, CSP meta
        _, R, _ = self.good_rules('meta-csp', d)
        self.assertEqual(R['sc-csp-missing']['status'], 'pass')
        self.assertEqual(lv(R['sc-frame-protection-missing']), {'securitygood.example/roofs/': 'fail'})   # meta can't frame
        p = self.good()
        q = p['pages'][2]
        del q['resp_headers']['x-frame-options']                          # frame-ancestors in the header policy
        del q['resp_headers']['referrer-policy']
        q['meta_referrer'] = 'no-referrer'                                # a <meta name=referrer> counts
        _, R, _ = self.good_rules('frame-anc', p)
        self.assertEqual(R['sc-frame-protection-missing']['status'], 'pass')
        self.assertEqual(R['sc-referrer-policy-missing']['status'], 'pass')

    def test_cookie_and_version_variants(self):
        d = self.good()
        p = d['pages'][3]
        p['set_cookies'].append({'name': '__Secure-id', 'secure': False, 'httponly': True, 'samesite': 'none',
                                 'max_age': None, 'expires': 'Wed, 01 Jan 2031 00:00:00 GMT', 'domain': '', 'path': '/'})
        p['resp_headers']['server'] = 'cloudflare'
        p['resp_headers']['x-powered-by'] = 'Next.js'                    # a name without a version passes
        _, R, _ = self.good_rules('cookie-var', d)
        self.assertEqual(R['sc-cookie-flags']['status'], 'pass')          # the prefix means Secure
        self.assertEqual(R['sc-version-disclosure']['status'], 'pass')
        self.assertEqual(R['sc-cookie-lifetime']['status'], 'warn')       # 2031 is over 400 days ahead

    def test_small_or_compressed_answers(self):
        d = self.good()
        d['pages'][0]['resp_headers']['content-encoding'] = 'gzip'
        d['accept_encoding'] = 'gzip, deflate'                            # br not offered: Brotli unknown
        _, R, _ = self.good_rules('ae', d)
        self.assertEqual(R['pf-text-compression']['status'], 'pass')
        self.assertEqual(R['pf-brotli']['status'], 'not_measured')

    def test_tls_chain_and_unknown_hosts(self):
        d = self.good()
        d['tls']['hosts'].append({'host': 'shop.securitygood.example', 'port': 443, 'ok': None, 'error': 'connect: refused'})
        d['tls']['hosts'][1].update(ok=False, error='tls: WRONG_VERSION_NUMBER', version=None, alpn=None)
        _, R, _ = self.good_rules('tls-var', d)
        self.assertEqual(R['sc-tls-certificate']['status'], 'pass')       # a port that is not TLS is not a cert fault
        self.assertEqual(R['sc-tls-protocol']['status'], 'pass')
        self.assertEqual(R['sc-tls-certificate']['checked'], 1)


# ------------------------------------------------------------------- checks-to-findings.py (client vs operator)
def run_c2f(self, case, rules_json, crawl, checks_log=''):
    adir = os.path.join(OUT, 'c2f', case, 'audit')
    rdir = os.path.join(OUT, 'c2f', case, 'reports')
    os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
    for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
        with open(os.path.join(adir, n), 'w') as f:
            f.write(checks_log if n == 'checks.log' else '')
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
    def test_client_findings_from_b4_rules(self):
        _, R, path = bad_rules('c2f')
        f, op = run_c2f(self, 'securitybad', path, load('bad-crawl.json'))
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        want = {rid for rid, r in R.items() if r['status'] == 'fail' and r['audience'] == 'client' and not r['overlaps']}
        self.assertEqual(set(mine), want)
        self.assertEqual(want, {'sc-http-pages', 'sc-form-insecure-action', 'sc-password-on-http', 'sc-leaked-secret',
                                'sc-tls-certificate', 'sc-tls-protocol', 'pf-text-compression'})
        for rid in ('sc-hsts-missing', 'sc-csp-missing', 'pf-lcp', 'pf-cls', 'sc-http-no-redirect'):
            self.assertNotIn(rid, mine)                                    # the existing check ships it
        self.assertEqual(mine['sc-leaked-secret']['title'], '2 pages show access keys or passwords in their code')
        self.assertEqual(len(mine['sc-leaked-secret']['urls']), 2)       # the title counts what it lists
        self.assertEqual(mine['sc-tls-certificate']['title'], '2 web addresses have security certificate problems')
        self.assertNotRegex(json.dumps(f), r'sk_live_[0-9A-Za-z]{20,}')
        ops = {x['id'] for x in op['rules_operator']}
        self.assertTrue((THRESHOLD_OPERATOR | ADVICE_OPERATOR) <= ops, (THRESHOLD_OPERATOR | ADVICE_OPERATOR) - ops)
        with open(os.path.join(ROOT, 'report-rules.json')) as fh:
            orules = json.load(fh)
        for x in mine.values():
            for p in [y['re'] for y in orules['page_forbidden'] + orules['finding_forbidden']]:
                self.assertIsNone(re.search(p, x['title'] + ' ' + x['detail'] + ' ' + ' '.join(x['urls']), re.I),
                                  (x['rule_id'], p))
        txt = json.dumps(f['findings'])
        for w in ('Apache/2.4', 'PHP/8.1', '1,500', '50 KB', 'polyfill'):
            self.assertNotIn(w, txt)                                       # versions and invented limits stay out

    def test_check_12_ships_its_own_certificate_host(self):
        _, R, path = bad_rules('c2f12')
        log = ('12. HOST DUPLICATION\n   🚩 securitybad.example has a BROKEN HTTPS CERTIFICATE — the padlock fails: expired\n'
               '   ⚠️ (duplication itself remains UNKNOWN this run)\n')
        f, _ = run_c2f(self, 'securitybad12', path, load('bad-crawl.json'), checks_log=log)
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        self.assertNotIn('sc-tls-certificate', mine)                       # left: only the www warning, no problem
        log2 = log.replace('🚩 securitybad.example', '🚩 www.securitybad.example')
        f, _ = run_c2f(self, 'securitybad12w', path, load('bad-crawl.json'), checks_log=log2)
        mine = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        self.assertEqual(mine['sc-tls-certificate']['title'], '1 web address has a security certificate problem')


# ------------------------------------------------------------------- lh-summary.py keeps the rule audits
def lighthouse_report():
    """A Lighthouse desktop report cut to what lh-summary.py reads (invented numbers)."""
    h = 'https://example.com/'
    num = lambda title, v, shown, score=1: {'id': title, 'title': title, 'score': score, 'scoreDisplayMode': 'numeric',
                                            'numericValue': v, 'displayValue': shown}
    return {'lighthouseVersion': '12.0.0', 'requestedUrl': h, 'mainDocumentUrl': h, 'finalDisplayedUrl': h, 'finalUrl': h,
            'fetchTime': '2026-10-14T20:00:00.000Z', 'environment': {'benchmarkIndex': 2100},
            'configSettings': {'formFactor': 'desktop'}, 'runWarnings': [],
            'categories': {'performance': {'id': 'performance', 'title': 'Performance', 'score': 0.9, 'auditRefs': []}},
            'audits': {
                'first-contentful-paint': num('First Contentful Paint', 700, '0.7 s'),
                'largest-contentful-paint': num('Largest Contentful Paint', 1200, '1.2 s'),
                'total-blocking-time': num('Total Blocking Time', 40, '40 ms'),
                'cumulative-layout-shift': num('Cumulative Layout Shift', 0.01, '0.01'),
                'speed-index': num('Speed Index', 900, '0.9 s'),
                'server-response-time': num('Server response', 90, 'Root document took 90 ms'),
                'prioritize-lcp-image': {'id': 'prioritize-lcp-image', 'title': 'Preload LCP image', 'score': None,
                                         'scoreDisplayMode': 'notApplicable'},
                'unused-javascript': {
                    'id': 'unused-javascript', 'title': 'Reduce unused JavaScript', 'score': 0,
                    'scoreDisplayMode': 'metricSavings', 'displayValue': 'Potential savings of 77 KiB',
                    'details': {'type': 'opportunity', 'overallSavingsBytes': 78848, 'items': [
                        {'url': 'https://www.googletagmanager.com/gtm.js?id=GTM-X', 'totalBytes': 120000,
                         'wastedBytes': 78848, 'wastedPercent': 65}]}},
            }}


class LighthouseSummary(unittest.TestCase):
    def test_rule_audits_kept_small_and_read_by_the_rules(self):
        o = os.path.join(OUT, 'lh')
        os.makedirs(o, exist_ok=True)
        out = os.path.join(o, 'ex-desktop.json')
        raw = json.dumps(lighthouse_report()).encode()
        r = subprocess.run(['python3', os.path.join(ROOT, 'lh-summary.py'), out], input=raw, capture_output=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertLess(os.path.getsize(out), 20_000)
        with open(out) as f:
            s = json.load(f)
        full = json.loads(raw)
        self.assertEqual(s['rule_audits']['server-response-time']['num'], full['audits']['server-response-time']['numericValue'])
        self.assertEqual(s['finalDisplayedUrl'], 'https://example.com/')
        for k in ('first-contentful-paint', 'largest-contentful-paint', 'total-blocking-time', 'cumulative-layout-shift'):
            self.assertEqual(s['audits'][k]['displayValue'], full['audits'][k]['displayValue'])   # unchanged
        d = load('good-crawl.json')
        d['site'], d['seed'], d['crawled_at'] = 'example.com', 'https://example.com/', '2026-10-14T20:00:00Z'
        for p in d['pages']:
            p['url'] = p['final_url'] = p['url'].replace('securitygood.example', 'example.com')
        _, R, _ = run_rules('lh-example', save(d, 'ex-full.json'), '--only', ONLY, '--lighthouse', out)
        self.assertEqual(R['pf-ttfb']['status'], 'pass')
        self.assertIn('90 ms on the desktop test', R['pf-ttfb']['note'])
        self.assertEqual(R['pf-unused-js']['status'], 'warn')               # Lighthouse score 0, 77 KiB
        self.assertIn('googletagmanager', R['pf-unused-js']['examples'][0]['note'])
        self.assertEqual(R['pf-lcp-hints']['status'], 'pass')               # not applicable on that page

    def test_auto_discovery_next_to_the_crawl(self):
        rep = os.path.join(OUT, 'disc')
        os.makedirs(rep, exist_ok=True)
        d = load('bad-crawl.json')
        with open(os.path.join(rep, 'acme-full.json'), 'w') as f:
            json.dump(d, f)
        with open(os.path.join(FIX, 'bad-mobile-4g.json')) as a, open(os.path.join(rep, 'acme-mobile-4g.json'), 'w') as b:
            b.write(a.read())
        x, R, _ = run_rules('disc', os.path.join(rep, 'acme-full.json'), '--only', ONLY)
        self.assertEqual(x['inputs']['lighthouse'], {'mobile-4g': 'acme-mobile-4g.json'})
        self.assertEqual(R['pf-lcp']['status'], 'fail')

    def test_pipeline_runs_the_catalog_again_after_lighthouse(self):
        with open(os.path.join(ROOT, 'run-full-audit.sh')) as f:
            sh = f.read()
        i_perf = sh.index('perf-audit.sh" "$URL" all')
        i_again = sh.index('step 5c "Rule catalog again')
        i_find = sh.index('step 6b')
        self.assertLess(i_perf, i_again)
        self.assertLess(i_again, i_find)
        self.assertIn('run_rules', sh[i_again:i_find])


# ------------------------------------------------------------------- full-extract.py capture (local servers only)
FAKE_STRIPE = 'sk_live_' + 'T3st0nlyF4k3' * 2                            # never a real key; 32 characters
FAKE_PW = 'Xk29fQpZ'
FAKE_AWS = 'AKIA' + 'ABCDEFGHIJKLMNOP'
random.seed(46)
BLOB = ''.join(random.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/') for _ in range(1600))
PAGE = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Cap | Site</title>'
        '<meta name="referrer" content="strict-origin">'
        '<link rel="preconnect" href="https://fonts.gstatic.com"><link rel="dns-prefetch" href="//cdn.other.example">'
        '<link rel="preload" href="/img/hero.webp" as="image" fetchpriority="high">'
        '<link rel="stylesheet" href="/css/a.css"><link rel="stylesheet" href="https://cdn.other.example/b.css" integrity="sha384-x">'
        '<script src="/js/head.js"></script><script src="/js/d.js" defer></script><script type="module" src="/js/m.js"></script>'
        '<script src="//cdn.other.example/lib.js"></script>'
        '<style>@font-face{font-family:A;src:url(/f.woff2)}  @font-face{font-family:B;font-display:swap}\n\n  body { color : red ; }</style>'
        '<script type="application/ld+json">{"@type":"Organization"}</script>'
        '</head><body><!-- ' + FAKE_AWS + ' old key -->'
        f'<script>var stripe = "{FAKE_STRIPE}"; var maps = "AIza' + "SyA1234567890abcdefghijklmnopqrstu\";"
        ' var u = "https://bucket.s3.amazonaws.com/x?X-Amz-Credential=AKIA' + 'Z' * 16 + '/2026";'
        ' var docs = "postgres://user:password@localhost/db";'
        f' var db = "mysql://admin:{FAKE_PW}@db.other.example/prod";\n/* a comment */\n//# sourceMappingURL=app.js.map\n</script>'
        f'<script>eval(atob("{BLOB}"));</script>'
        '<form action="http://other.example/send" method="post"><input type="password" name="pw" onpaste="return false">'
        '<input type="text" name="n"></form><form><input name="q"></form>'
        '<a href="https://other.example/" target="_blank">Other</a><a href="https://other.example/2" target="_blank" rel="noopener">Safe</a>'
        '<a href="/p2" target="_blank">Own tab</a>'
        '<a href="https://login.evil.example/ms">Sign in with Microsoft</a><a href="https://accounts.google.com/x">Continue with Google</a>'
        '<img src="//cdn.other.example/i.png" alt="x"><div><div><p>Deep</p></div></div>'
        '</body></html>')
P2 = '<!DOCTYPE html><html><head><title>P2</title></head><body><a href="/">Home</a></body></html>'


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path == '/':
            b, ct = PAGE.encode(), 'text/html; charset=utf-8'
        elif self.path == '/p2':
            b, ct = P2.encode(), 'text/html; charset=utf-8'
        elif self.path == '/robots.txt':
            b, ct = b'User-agent: *\nDisallow:\n', 'text/plain'
        else:
            self.send_response(404); self.send_header('Content-Length', '2'); self.end_headers(); self.wfile.write(b'nf')
            return
        self.send_response(200)
        self.send_header('Content-Type', ct)
        if self.path == '/':
            self.send_header('Strict-Transport-Security', 'max-age=300')
            self.send_header('Content-Security-Policy', "default-src 'self'")
            self.send_header('Content-Security-Policy', "script-src 'self'")
            self.send_header('X-Powered-By', 'PHP/7.4.3')
            self.send_header('Set-Cookie', 'sess=c00kieV4lue; Path=/; HttpOnly; SameSite=Lax')
            self.send_header('Set-Cookie', 'pref=dark; Max-Age=99999999; Secure')
            self.send_header('X-Unrelated', 'kept-out')
        if 'gzip' in (self.headers.get('Accept-Encoding') or '') and self.path != '/robots.txt':
            b = gzip.compress(b)
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def crawl(self, url, name, *flags, env=None):
    import crawl_io
    out = os.path.join(OUT, 'capture', f'{name}-full.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    py = VPY if os.path.exists(VPY) else sys.executable
    r = subprocess.run([py, os.path.join(ROOT, 'full-extract.py'), url, '--out', out, '--no-reuse', *flags],
                       capture_output=True, text=True, env=dict(ENV, **(env or {})), stdin=subprocess.DEVNULL, timeout=300)
    self.assertEqual(r.returncode, 0, r.stderr[-3000:])
    return crawl_io.load_crawl(out), out, r.stderr


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def check(self, d, out, curl):
        import crawl_io
        self.assertGreaterEqual(d['extract_schema'], 6)
        h = next(p for p in d['pages'] if p['url'].rstrip('/').endswith(str(self.port)))
        rh = h['resp_headers']
        self.assertEqual(rh['x-powered-by'], 'PHP/7.4.3')
        self.assertEqual(rh['content-security-policy'], "default-src 'self', script-src 'self'")
        self.assertEqual(rh['content-encoding'], 'gzip')
        self.assertNotIn('x-unrelated', rh)
        self.assertEqual([c['name'] for c in h['set_cookies']], ['sess', 'pref'])
        self.assertEqual(h['set_cookies'][0]['samesite'], 'lax')
        self.assertTrue(h['set_cookies'][1]['secure'])
        self.assertEqual(h['set_cookies'][1]['max_age'], 99999999)
        self.assertEqual(h['http_version'], '1.0' if curl else None)
        sx = {x['src'].split(str(self.port))[-1]: x for x in h['scripts_ext']}
        self.assertTrue(sx['/js/head.js']['head'] and not sx['/js/head.js']['defer'])
        self.assertTrue(sx['/js/d.js']['defer'] and sx['/js/m.js']['module'])
        self.assertEqual(h['scripts_ext_n'], 4)
        self.assertEqual(h['inline_js']['n'], 2)                          # the JSON-LD block is not a script
        self.assertEqual(h['inline_js']['sourcemap'], 1)
        self.assertEqual(h['inline_js']['block_comments'], 1)
        self.assertEqual(h['inline_js']['obfuscated'][0]['calls'], ['eval', 'atob'])
        self.assertEqual(h['stylesheets_n'], 2)
        self.assertTrue(h['stylesheets'][1]['integrity'])
        self.assertEqual((h['inline_css']['font_face'], h['inline_css']['font_display']), (2, 1))
        self.assertEqual(h['hints']['preconnect'], ['https://fonts.gstatic.com'])
        self.assertEqual(h['hints']['dns_prefetch'], ['http://cdn.other.example'])
        self.assertEqual(h['hints']['preload'][0]['fetchpriority'], 'high')
        self.assertEqual((h['blank_links']['n'], h['blank_links']['unsafe']), (2, 1))   # own-site tab not counted
        self.assertEqual([(f['action'], f['method'], f['password']) for f in h['forms_sec']],
                         [('http://other.example/send', 'post', True), ('', 'get', False)])
        self.assertEqual(h['password_inputs'], 1)
        self.assertEqual(h['paste_blocked']['n'], 1)
        self.assertEqual(h['protocol_relative']['n'], 3)                   # dns-prefetch, script, img
        kinds = {s['kind']: s for s in h['secrets']}
        self.assertEqual(set(kinds), {'Stripe secret key', 'AWS access key ID', 'database address with password'})
        self.assertEqual(kinds['Stripe secret key']['masked'], 'sk_live_… (length 32)')
        self.assertEqual(kinds['Stripe secret key']['where'], 'script')
        self.assertEqual(kinds['AWS access key ID']['where'], 'comment')
        self.assertEqual(kinds['database address with password']['masked'], 'mysql://ad…:•••@db.other.example')
        self.assertEqual([s['brand'] for s in h['signin_links']], ['microsoft', 'google'])
        self.assertGreaterEqual(h['dom']['depth'], 5)
        self.assertEqual(h['meta_referrer'], 'strict-origin')
        self.assertIn('gzip', d['accept_encoding'])
        self.assertTrue(d['crawled_at'].endswith('Z'))
        self.assertEqual(d['tls']['stopped'], 'not started: no https page was crawled')
        raw = gzip.open(crawl_io.resolve(out)).read().decode('utf-8')   # nothing secret reaches the crawl record
        for s in (FAKE_STRIPE, FAKE_PW, 'c00kieV4lue', FAKE_AWS):
            self.assertNotIn(s, raw)

    def test_aiohttp_transport(self):
        d, out, _ = crawl(self, f'http://127.0.0.1:{self.port}/', 'cap')
        self.check(d, out, False)
        _, R, _ = run_rules('capture', out, '--only', ONLY, '--no-lighthouse')
        self.assertEqual(R['sc-leaked-secret']['status'], 'fail')
        self.assertEqual(R['sc-password-on-http']['status'], 'fail')
        self.assertEqual(R['sc-version-disclosure']['status'], 'warn')
        self.assertEqual(R['sc-tls-certificate']['status'], 'not_measured')
        self.assertEqual(R['pf-text-compression']['status'], 'pass')
        with open(os.path.join(OUT, 'capture-rules.json')) as f:
            self.assertNotIn(FAKE_STRIPE, f.read())

    def test_curl_transport(self):
        d, out, _ = crawl(self, f'http://127.0.0.1:{self.port}/', 'capcurl', '--curl')
        self.check(d, out, True)

    def test_no_accept_encoding_is_declared(self):
        d, out, _ = crawl(self, f'http://127.0.0.1:{self.port}/', 'capnoae', '--curl', env={'CRAWL_NO_AE': '1'})
        self.assertEqual(d['accept_encoding'], '')
        _, R, _ = run_rules('capnoae', out, '--only', ONLY, '--no-lighthouse')
        self.assertEqual(R['pf-text-compression']['status'], 'not_measured')


class TLSHandshake(unittest.TestCase):
    """One handshake per https host, against a local server with a throw-away self-signed certificate."""
    @classmethod
    def setUpClass(cls):
        d = os.path.join(OUT, 'tls')
        os.makedirs(d, exist_ok=True)
        cls.cert, cls.key = os.path.join(d, 'cert.pem'), os.path.join(d, 'key.pem')
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', cls.key, '-out', cls.cert,
                        '-days', '2', '-subj', '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1'],
                       check=True, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        cls.srv = _TS(('127.0.0.1', 0), H)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cls.cert, cls.key)
        ctx.set_alpn_protocols(['http/1.1'])
        cls.srv.socket = ctx.wrap_socket(cls.srv.socket, server_side=True)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def test_untrusted_certificate_is_a_problem(self):
        d, out, _ = crawl(self, f'https://127.0.0.1:{self.port}/', 'tls-self')
        hs = d['tls']['hosts']
        self.assertEqual([(h['host'], h['port'], h['ok']) for h in hs], [('127.0.0.1', self.port, False)])
        self.assertRegex(hs[0]['error'], r'self.signed')
        _, R, _ = run_rules('tls-self', out, '--only', ONLY, '--no-lighthouse')
        self.assertEqual(R['sc-tls-certificate']['status'], 'fail')
        self.assertIn('self-signed', R['sc-tls-certificate']['examples'][0]['note'])

    def test_trusted_certificate_records_version_alpn_and_expiry(self):
        d, out, _ = crawl(self, f'https://127.0.0.1:{self.port}/', 'tls-ok', env={'SSL_CERT_FILE': self.cert})
        h = d['tls']['hosts'][0]
        self.assertTrue(h['ok'], h)
        self.assertIn(h['version'], ('TLSv1.2', 'TLSv1.3'))
        self.assertEqual(h['alpn'], 'http/1.1')
        self.assertIn(h['days_left'], (0, 1, 2))
        _, R, _ = run_rules('tls-ok', out, '--only', ONLY, '--no-lighthouse')
        self.assertEqual(R['sc-tls-certificate']['status'], 'pass')
        self.assertEqual(R['sc-tls-protocol']['status'], 'pass')
        self.assertEqual(R['pf-http2']['status'], 'warn')                 # the server chose http/1.1
        self.assertEqual(list(lv(R['sc-hsts-missing'])), [f'127.0.0.1:{self.port}/p2'])   # the home page sends it

    def test_budget_is_a_hard_limit(self):
        d, out, _ = crawl(self, f'https://127.0.0.1:{self.port}/', 'tls-budget', env={'CHECK_TLS_BUDGET_S': '0.5'})
        self.assertEqual(d['tls']['hosts'], [])                          # under 1 s left: no handshake starts
        self.assertEqual(d['tls']['stopped'], 'the 0.5-second limit')
        _, R, _ = run_rules('tls-budget', out, '--only', ONLY, '--no-lighthouse')
        self.assertIn('0.5-second limit', R['sc-tls-certificate']['why_not_measured'])

    def test_crawl_is_written_before_the_tls_step(self):
        d, out, err = crawl(self, f'https://127.0.0.1:{self.port}/', 'tls-order')
        i_rows, i_tls = err.index('linked in crawls.jsonl'), err.index('[tls]')
        self.assertLess(i_rows, i_tls)
        self.assertIn('meta row updated', err[i_tls:])
        self.assertEqual(len(d['tls']['hosts']), 1)                        # the rewrite kept the result

    def test_check_tls_0_turns_it_off(self):
        d, out, _ = crawl(self, f'https://127.0.0.1:{self.port}/', 'tls-off', env={'CHECK_TLS': '0'})
        self.assertIsNone(d['tls'])


def fake_values():
    """Credentials of the right shape, made here so that no file of the repository holds one (secret-site.json names
    them <<sk_live>>, <<aws_secret>> ...). Seeded: the same values on every run. None was ever real."""
    rnd = random.Random(7)
    up, low, dig = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz', '0123456789'

    def s(n, chars=up + low + dig):
        while True:
            v = ''.join(rnd.choice(chars) for _ in range(n))
            if all(any(c in g for c in v) for g in (up, low, dig) if set(g) & set(chars)):
                return v
    hx = lambda: s(32, 'abcdef' + dig)
    jwt = lambda: 'eyJhbGciOiJIUzI1NiIs' + 'InR5cCI6IkpXVCJ9.' + s(120) + '.' + s(43)
    return {'S': {'sk_live': 'sk_' + 'live_' + s(28), 'aws_secret': s(40), 'db_pw': s(14),
                  'slack_hook': 'https://hooks.slack' + '.com/services/T' + s(8, up + dig) + '/B' + s(8, up + dig) + '/' + s(24),
                  'cfg_pw': s(16), 'sk_live2': 'sk_' + 'live_' + s(30), 'gh': 'ghp' + '_' + s(36),
                  'openai': 'sk-' + 'proj-' + s(60), 'env_pw': s(12), 'wp_pw': s(13), 'json_pw': s(4) + '!' + s(5),
                  'wp_salt': s(3) + '#' + s(3) + '@' + s(4) + '!' + s(3) + '^' + s(3) + '&' + s(3) + '*' + s(4) + '%' + s(4)},
            'P': {'aiza': 'AIza' + s(35), 'pk_live': 'pk_' + 'live_' + s(40), 'recaptcha': '6L' + s(38),
                  'turnstile': '0x4AAAAAAA' + s(14),
                  'sentry': 'https://' + hx() + '@' + 'o0.ingest.sentry.io/0', 'algolia': hx(),
                  'mapbox_pk': 'pk.' + 'eyJ1IjoiZ9' + s(40) + '.' + s(22), 'supabase_anon': jwt(), 'ga': 'G-' + s(10, up + dig)}}


class SecretSite(unittest.TestCase):
    """Every credential is masked in EVERY output (the
    crawl record, rules.json, the findings and operator files, the report page), passwords in configuration are found,
    and keys that only look like one (cache-key-<md5>, data-key-<md5>, public browser keys, placeholders, labels, form
    field names) are not. fake_values(): S = fake credentials that must never appear, P = public keys."""
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(FIX, 'secret-site.json')) as f:
            site = json.load(f)
        cls.vals = fake_values()
        flat = {**cls.vals['S'], **cls.vals['P'], 'placeholder': 'database_' + 'password_here'}
        site = {k: re.sub(r'<<(\w+)>>', lambda m: flat[m.group(1)], v) for k, v in site.items()}

        class SH(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                b = site.get(self.path.split('?')[0])
                self.send_response(200 if b else 404)
                self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers()
                self.wfile.write((b or 'nf').encode())
        cls.srv = _TS(('127.0.0.1', 0), SH)
        port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = os.path.join(OUT, 'secret')
        rep, case = os.path.join(cls.base, 'reports'), os.path.join(cls.base, 'case')
        os.makedirs(rep, exist_ok=True); os.makedirs(case, exist_ok=True)
        for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
            with open(os.path.join(case, n), 'w') as f:
                f.write('')
        py = VPY if os.path.exists(VPY) else sys.executable
        crawl_ = os.path.join(rep, 'sec-full.json')
        cls.cr = subprocess.run([py, os.path.join(ROOT, 'full-extract.py'), f'http://127.0.0.1:{port}/', '--out', crawl_,
                                 '--no-reuse'], capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
        cls.rr = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl_, '--out',
                                 os.path.join(case, 'rules.json')], capture_output=True, text=True, env=ENV,
                                stdin=subprocess.DEVNULL, timeout=120)
        cls.cf = subprocess.run(['python3', os.path.join(ROOT, 'checks-to-findings.py'), 'sec', case, rep],
                                capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
        cls.bc = subprocess.run(['node', os.path.join(ROOT, 'build-crawl-report.js'), crawl_,
                                 os.path.join(case, 'site-audit.html'), 'Sec'], capture_output=True, text=True, env=ENV,
                                stdin=subprocess.DEVNULL, timeout=300)
        import crawl_io
        cls.d = crawl_io.load_crawl(crawl_)
        cls.port = port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def page(self, path):
        return next(p for p in self.d['pages'] if p['url'].endswith(f'{self.port}{path}'))

    def test_every_step_ran(self):
        for r in (self.cr, self.rr, self.cf, self.bc):
            self.assertEqual(r.returncode, 0, (r.stdout or '')[-1500:] + (r.stderr or '')[-1500:])

    def test_no_output_holds_a_credential(self):
        """Every file the steps wrote and everything they printed, scanned for every value of fake_values()["S"]."""
        hits, n = [], 0
        for root, _, files in os.walk(self.base):
            for f in files:
                p = os.path.join(root, f)
                with open(p, 'rb') as fh:
                    b = fh.read()
                t = (gzip.decompress(b) if p.endswith('.gz') else b).decode('utf-8', 'replace')
                n += 1
                hits += [(p, k) for k, v in self.vals['S'].items() if v in t]
        for r in (self.cr, self.rr, self.cf, self.bc):
            hits += [('printed', k) for k, v in self.vals['S'].items() if v in (r.stdout or '') + (r.stderr or '')]
        self.assertGreaterEqual(n, 6)                                    # crawl, rules, findings x2, page ...
        self.assertEqual(hits, [])

    def test_found_and_masked_where_they_were(self):
        leak = self.page('/leak')
        self.assertEqual(leak['secrets_n'], 8)
        self.assertIn('sk_live_… (length 38)', leak['scripts_ext'][0]['src'])            # a script address
        self.assertIn('sk_live_… (length 38)', leak['js_redirects'][0])                  # a script redirect
        self.assertEqual(leak['href_odd'][0]['href'], 'mongodb://ad…:•••@db.leakhost.example/prod')
        self.assertEqual(leak['external_links'][0]['href'], 'https://… (length 77)')    # the Slack webhook
        cfg = self.page('/config')
        self.assertEqual(sorted(s['kind'] for s in cfg['secrets']),
                         ['WordPress config secret', 'WordPress config secret', 'password in a settings line',
                          'password in code'])
        self.assertTrue(all(s['masked'].startswith('••• (length') for s in cfg['secrets']))
        with open(os.path.join(self.base, 'case', 'rules.json')) as f:
            R = {x['id']: x for x in json.load(f)['rules']}
        self.assertEqual({re.sub(r'^.*?\d/', '/', x['url']) for x in R['sc-leaked-secret']['affected_urls']},
                         {'/leak', '/config'})

    def test_lookalikes_are_not_credentials(self):
        self.assertEqual(self.page('/public')['secrets'], [])             # cache-key-<md5>, public browser keys
        self.assertEqual(self.page('/forms')['secrets'], [])              # labels, placeholders, field names
        with open(os.path.join(self.base, 'reports', 'sec-findings.json')) as f:
            fs = json.load(f)['findings']
        sec = [x for x in fs if x.get('rule_id') == 'sc-leaked-secret'][0]
        self.assertFalse(any('/public' in u or '/forms' in u for u in sec['urls']), sec['urls'])

    def test_a_credential_address_is_never_requested(self):
        self.assertFalse(any('app.js' in p['url'] or 'sk_live' in p['url'] for p in self.d['pages']))


if __name__ == '__main__':
    unittest.main(verbosity=1)
