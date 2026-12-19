#!/usr/bin/env python3
"""The rules built on what Google reads: page size (hv-html-size), redirect loops and long chains (rd-redirect-loop),
slash and www redirects (lk-link-to-slash-or-host-redirect), click handlers (lk-onclick-navigation) and nofollow or
sponsored links. Run: python3 -I tests/test_rules_google_limits.py

Fixture: tests/fixtures/rules/limits/new-crawl.json (hand-made crawl record, extract schema 9; make-fixtures.py there).
The "crawl made before schema 9" case is built here by removing the schema 9 fields. No network. The capture side is
tests/test_capture_limits.py. Output is overwritten under tests/_out/rules/rules_google_limits/ (nothing deleted).
"""
import json, os, re, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'limits')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_google_limits')
sys.path.insert(0, ROOT)
from rules.catalog import by_id      # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'CHECK_IMAGES', 'CHECK_EXTERNAL',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none', CRAWL_ROBOTS_RETRY_S='0.3')
SCHEMA9 = ('header_bytes', 'body_bytes_raw', 'past_cut', 'redirect_hops_n', 'onclick_nav_n', 'click_attr_urls',
           'click_attr_urls_n', 'click_attr_other', 'click_attr_other_n')
CHANGED = ('hv-html-size', 'rd-redirect-loop', 'lk-onclick-navigation', 'lk-link-to-slash-or-host-redirect',
           'lk-nofollow-internal', 'lk-inbound-all-nofollow', 'lk-link-to-redirect')
BANNED = re.compile(r"\bour tests?\b|\bn = 1\b|250 ?KB|500 ?KB", re.I)


def load(name='new-crawl.json'):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def save(d, name):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def old_crawl():
    """The same site as a saved crawl made before extract schema 9: no schema 9 fields, and the long chain stored
    the way the 10-redirect limit stored it (an error, as if a loop)."""
    d = load()
    d['extract_schema'] = 8
    d.pop('robots_attempts', None)
    d['transport'].pop('max_redirects', None)
    for p in d['pages']:
        for k in SCHEMA9:
            p.pop(k, None)
        if p['url'].endswith('/long0'):
            p['loop_hops'] = p['loop_hops'][:10]
            p['fetch_error'] = 'too many redirects (10 hops)'
    return d


def old_crawl_without_loops():
    """A saved crawl whose only redirect failure is a non-repeating chain stopped at the old 10-redirect limit."""
    d = old_crawl()
    d['pages'] = [p for p in d['pages'] if not p['url'].endswith(('/loop1', '/curl-long0'))]
    return d


def run_rules(name, crawl):
    out = os.path.join(OUT, f'{name}-rules.json')
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(out) as f:
        return {x['id']: x for x in json.load(f)['rules']}


def lv(row):
    return {x['url'].split('f.example', 1)[1] if 'f.example' in x['url'] else x['url']: x['level']
            for x in row['affected_urls']}


def note(row, path):
    return next(x['note'] for x in row['affected_urls'] if x['url'].endswith(path))


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = run_rules('new', os.path.join(FIX, 'new-crawl.json'))
        cls.O = run_rules('old', save(old_crawl(), 'old-crawl.json'))
        cls.O2 = run_rules('old-noloop', save(old_crawl_without_loops(), 'old-noloop-crawl.json'))

    # ---- hv-html-size --------------------------------------------------------------------------------
    def test_size_fails_over_2mb_with_content_past_the_cut(self):
        r = self.R['hv-html-size']
        self.assertEqual(r['status'], 'fail')
        self.assertEqual(lv(r), {'/big': 'fail', '/edge': 'fail', '/cap': 'fail', '/big-scripts': 'warn'})
        self.assertNotIn('/big-close', lv(r))            # only closing markup past the cut loses nothing
        self.assertIn('1 script or style element(s) only', note(r, '/big-scripts'))
        for x in r['affected_urls']:                     # never "0 internal link(s), 0 JSON-LD block(s)"
            self.assertNotRegex(x['note'], r'\b0 (internal|JSON-LD|words|script)', x['url'])
        self.assertIn('2,100,300 bytes (body 2,100,000 + headers 300)', note(r, '/big'))
        self.assertIn('3 internal link(s) (2 to addresses not linked before the cut)', note(r, '/big'))
        self.assertIn('1 JSON-LD block(s)', note(r, '/big'))
        # the edge case: 1,999,600 body bytes are under the limit alone; with 800 bytes of headers they are over
        self.assertIn('2,000,400 bytes', note(r, '/edge'))

    def test_size_old_wrong_lines_are_gone(self):
        r = self.R['hv-html-size']
        self.assertNotIn('/size-300k', lv(r))            # 300 KB is no limit
        self.assertNotIn('/just-under', lv(r))           # 1,999,900 bytes with headers: under the cut
        rule = by_id('hv-html-size')
        self.assertEqual((rule.audience, rule.max_severity), ('client', 'high'))
        text = ' '.join([rule.name, rule.checks, rule.why, rule.fix, rule.false_positives])
        self.assertIn('2,000,000', text)
        self.assertNotRegex(text, r'250|500 KB|15 MB')

    def test_size_not_measured_on_a_saved_crawl(self):
        self.assertEqual(self.O['hv-html-size']['status'], 'not_measured')
        self.assertIn('extract schema 9', self.O['hv-html-size']['why_not_measured'])

    # ---- rd-redirect-loop --------------------------------------------------------------------------
    def test_loop_only_when_an_address_repeats(self):
        r = self.R['rd-redirect-loop']
        self.assertEqual(lv(r), {'/loop1': 'fail', '/long0': 'fail', '/curl-long0': 'fail'})
        self.assertTrue(note(r, '/loop1').startswith('loop after'))
        for p in ('/long0', '/curl-long0'):              # 25 redirects without a repeat: a chain, not a loop
            self.assertTrue(note(r, p).startswith('chain too long'), note(r, p))
            self.assertNotIn('loop', note(r, p))
        # the number of redirects the transport really followed (aiohttp answers the 25th, curl follows 25)
        self.assertIn('after 24 redirect(s) followed', note(r, '/long0'))
        self.assertIn('after 25 redirect(s) followed', note(r, '/curl-long0'))
        self.assertNotIn('/chain12', lv(r))              # a 12-hop chain that reached its page is not listed here

    def test_loop_on_a_saved_crawl(self):
        # a saved crawl still reports a real loop (as before); the non-repeating chain stopped by the old
        # 10-redirect limit (old wrong result: reported as a loop) is not judged
        r = self.O['rd-redirect-loop']
        self.assertEqual(r['status'], 'fail')
        self.assertEqual(lv(r), {'/loop1': 'fail', '/curl-long0': 'fail'})
        self.assertTrue(note(r, '/loop1').startswith('loop after'))
        self.assertTrue(note(r, '/curl-long0').startswith('still 301'))   # curl's old limit was its own (50)
        self.assertIn('1 address(es) not judged', r['note'])
        r2 = self.O2['rd-redirect-loop']                 # nothing but the ambiguous chain: not measured, never pass
        self.assertEqual(r2['status'], 'not_measured')
        self.assertIn('10-redirect limit', r2['why_not_measured'])

    # ---- lk-link-to-slash-or-host-redirect ------------------------------------------------------------
    def test_slash_and_www_redirects_are_items(self):
        r = self.R['lk-link-to-slash-or-host-redirect']
        self.assertEqual(r['status'], 'fail')
        self.assertEqual(lv(r), {'/team': 'fail', '/svc': 'fail', '/blog': 'fail', '/about': 'warn',
                                 '/contact': 'warn', '/svc-www': 'fail'})
        cov = {x['url'].split('f.example', 1)[1]: x.get('covered_by') for x in r['affected_urls']}
        # the existing check that ships each case when it measured
        self.assertEqual(cov, {'/team': None, '/svc': None, '/blog': '2b', '/about': None, '/contact': '6',
                               '/svc-www': '13:host'})
        self.assertIn('slash added', note(r, '/team'))
        self.assertIn('linked 10 time(s) from 1 page(s)', note(r, '/team'))
        self.assertIn('listed in the sitemap', note(r, '/svc'))
        self.assertIn('the canonical of 1 page(s)', note(r, '/blog'))
        self.assertIn('www removed', note(r, '/contact'))
        self.assertNotIn('/textonly', lv(r))             # no hop recorded: the crawler's own spelling
        rule = by_id('lk-link-to-slash-or-host-redirect')
        self.assertEqual((rule.audience, rule.max_severity), ('client', 'medium'))

    def test_link_to_redirect_keeps_its_meaning(self):
        r = self.R['lk-link-to-redirect']
        self.assertEqual(r['status'], 'pass')            # slash/www-only redirects stay out of it (check 15's test)
        self.assertIn('lk-link-to-slash-or-host-redirect', by_id('lk-link-to-redirect').checks)

    # ---- lk-onclick-navigation ---------------------------------------------------------------------
    def test_onclick_graded_by_element(self):
        r = self.R['lk-onclick-navigation']
        self.assertEqual(lv(r), {'/oc-button': 'fail', '/oc-data': 'fail', '/oc-value': 'fail', '/oc-span': 'warn'})
        self.assertNotIn('/oc-assets', lv(r))            # a PDF, an image, a CMS or API address: no page
        self.assertIn('<div data-href>', note(r, '/oc-data'))
        # title and notes true for both kinds
        from rules.catalog import title
        self.assertEqual(title(by_id('lk-onclick-navigation'), 4),
                         '4 pages reach other pages only through click handlers, not plain links')
        self.assertIn('no search engine follows', note(r, '/oc-button'))
        self.assertIn('Google may follow, AI crawlers do not', note(r, '/oc-span'))
        self.assertIn('<button value>', note(r, '/oc-value'))
        why = by_id('lk-onclick-navigation').why
        self.assertNotIn('follows <a href> links only', why)       # the old, wrong why
        self.assertIn('span', why)
        self.assertIn('button', why)

    def test_onclick_capped_crawl_warns_only(self):
        d = load()
        d['stage_counters']['stage1.budget'] = 5
        R = run_rules('capped', save(d, 'capped-crawl.json'))
        self.assertEqual(set(lv(R['lk-onclick-navigation']).values()), {'warn'})

    def test_onclick_not_measured_on_a_saved_crawl(self):
        self.assertEqual(self.O['lk-onclick-navigation']['status'], 'not_measured')

    # ---- sponsored ---------------------------------------------------------------------------------
    def test_sponsored_counts_with_nofollow(self):
        from rules.links import nofollow, page_like
        self.assertTrue(nofollow({'rel': 'sponsored', 'href': 'https://f.example/financing'}))
        # rel=sponsored is the right mark on affiliate links leaving the site
        for path in ('/out/zoho', '/go/x', '/recommends/y', '/refer/z', '/aff/q', '/link/r'):
            self.assertFalse(nofollow({'rel': 'sponsored noopener', 'href': 'https://f.example' + path}), path)
        self.assertTrue(nofollow({'rel': 'nofollow', 'href': 'https://f.example/out/zoho'}))
        self.assertFalse(page_like('/files/menu.pdf') or page_like('/wp-json/x') or page_like('/api/v1'))
        self.assertTrue(page_like('/services/roofing'))
        self.assertTrue(nofollow({'rel': 'noopener nofollow'}))
        self.assertFalse(nofollow({'rel': 'ugc'}))
        self.assertFalse(nofollow({'rel': ''}))
        self.assertEqual(lv(self.R['lk-inbound-all-nofollow']), {'/financing': 'fail'})   # was not counted
        self.assertIn('nofollow or sponsored', note(self.R['lk-nofollow-internal'], '/'))
        # /out/partner and /deals (sponsored, redirecting to other sites) are not counted: only /financing
        self.assertTrue(note(self.R['lk-nofollow-internal'], '/').startswith('1 nofollow or sponsored link(s)'))
        for rid in ('lk-nofollow-internal', 'lk-inbound-all-nofollow'):
            fix = by_id(rid).fix
            self.assertIn('Keep rel=sponsored on affiliate and paid links', fix)
        self.assertNotIn('/ugc-only', lv(self.R['lk-inbound-all-nofollow']))
        # rel was recorded long before schema 9: still measured on a saved crawl
        self.assertEqual(self.O['lk-inbound-all-nofollow']['status'], 'fail')

    # ---- public text ------------------------------------------------------------------------------------------
    def test_rule_text_is_public(self):
        from rules.catalog import title
        for rid in CHANGED:
            r = by_id(rid)
            text = ' '.join(str(getattr(r, k) or '') for k in ('name', 'checks', 'why', 'fix', 'false_positives'))
            text += ' ' + (title(r, 1) + ' ' + title(r, 3) if r.client_title else '')
            self.assertIsNone(BANNED.search(text), (rid, BANNED.search(text)))


if __name__ == '__main__':
    unittest.main(verbosity=1)
