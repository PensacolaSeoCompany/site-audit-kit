#!/usr/bin/env python3
"""What the rules say when the server answers with errors or refusals: robots.txt that fails, a crawl that robots.txt
kept out, 403 and 429 pages, refused images; and the advice on Content-Security-Policy and caching.
Run: python3 -I tests/test_rules_robots_errors.py

Fixtures (hand-made, tests/fixtures/rules/robots-errors/):
  site.json       a tiny healthy site, robots.txt answered 200 once (robots_attempts)
  old-crawl.json  the same site saved by an older crawler: no robots_attempts, robots.txt answered 503
Every other case is derived in the test by changing a few fields. No network. Output (one rules.json from
rules/run.py) is overwritten under tests/_out/rules/rules_robots_errors/ (nothing deleted).
"""
import copy, json, os, re, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'robots-errors')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_robots_errors')
sys.path.insert(0, ROOT)
from rules.catalog import by_id, title                     # noqa: E402
from rules.context import Ctx                              # noqa: E402
from rules.core import evaluate, ALWAYS_SERIOUS            # noqa: E402
from rules.technical import REFUSED_NOTE, AUDIT_REFUSED_NOTE, NO_PAGE_READ_NOTE   # noqa: E402
from rules.images import HOTLINK_NOTE                      # noqa: E402

B = 'https://small-site.example'
CHANGED = ['tc-robots-txt-missing', 'tc-robots-txt-error-answer', 'tc-4xx-other', 'tc-refused-requests',
           'im-broken', 'im-refused-without-referer', 'sc-csp-missing', 'sc-csp-weak', 'pf-html-cache-headers',
           'pf-asset-cache']
PRIVATE = re.compile(r'\bour tests?\b|\bn = 1\b', re.I)


def load(name='site.json'):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def run(rid, crawl):
    return evaluate(by_id(rid), Ctx(crawl))


def lv(row):
    return {x['url'].replace(B, ''): x['level'] for x in row['affected_urls']}


def with_attempts(*statuses, nested=False):
    d = load()
    att = [{'status': s, 'at': f'2026-12-17T10:0{i}:{"00" if i % 2 == 0 else "30"}Z'} for i, s in enumerate(statuses)]
    if nested:
        del d['robots_attempts']
        d['robots_txt']['robots_attempts'] = att
    else:
        d['robots_attempts'] = att
    d['robots_txt']['status'] = statuses[-1]
    return d


def set_status(d, path, st):
    for p in d['pages']:
        if p['url'] == B + path:
            p['status'] = st
    return d


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


# ============================================================================================ catalog
class Catalog(unittest.TestCase):
    def test_new_rules_registered(self):
        r = by_id('tc-robots-txt-error-answer')
        self.assertEqual((r.audience, r.scope, r.max_severity), ('client', 'site', 'high'))
        self.assertEqual(title(r, 1), 'Your robots.txt file answers with an error')
        self.assertEqual((by_id('tc-refused-requests').audience, by_id('tc-refused-requests').max_severity),
                         ('operator', 'high'))
        self.assertEqual(by_id('im-refused-without-referer').audience, 'operator')
        self.assertFalse(by_id('tc-refused-requests').client_title)
        self.assertFalse(by_id('im-refused-without-referer').client_title)

    def test_robots_error_always_serious(self):               # robots-error added
        self.assertEqual(set(ALWAYS_SERIOUS), {'sitewide-noindex', 'canonical-other-site', 'home-blocked',
                                               'hacked-content', 'robots-error'})

    def test_public_wording(self):
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            o = json.load(f)
        pats = [x['re'] for x in o['page_forbidden'] + o['finding_forbidden']]
        for rid in CHANGED:
            r = by_id(rid)
            for t in [r.name, r.checks, r.why, r.fix, r.false_positives or ''] + list(r.client_title or ()):
                self.assertIsNone(PRIVATE.search(t), (rid, t))
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (rid, p, t))
        for t in (REFUSED_NOTE, HOTLINK_NOTE, AUDIT_REFUSED_NOTE, NO_PAGE_READ_NOTE):
            self.assertIsNone(PRIVATE.search(t))

    def test_rules_md_regenerated(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for rid in ('tc-robots-txt-error-answer', 'tc-refused-requests', 'im-refused-without-referer'):
            self.assertIn(f'### {rid}:', md)
        self.assertNotIn("Replace 'unsafe-inline' with nonces or hashes", md)
        self.assertIn("Google's crawler revalidates with If-Modified-Since", md)


# ================================================================================ robots.txt
class RobotsErrorAnswer(unittest.TestCase):
    def test_old_crawl_not_measured(self):
        """An older crawl (no robots_attempts, robots.txt 503): not measured, never pass or fail."""
        d = load('old-crawl.json')
        self.assertEqual(run('tc-robots-txt-error-answer', d)['status'], 'not_measured')
        self.assertIn('robots_attempts', run('tc-robots-txt-error-answer', d)['why_not_measured'])
        self.assertEqual(run('tc-robots-txt-missing', d)['status'], 'not_measured')      # old behaviour kept

    def test_old_crawl_200_also_not_measured(self):
        d = load()
        del d['robots_attempts']
        self.assertEqual(run('tc-robots-txt-error-answer', d)['status'], 'not_measured')

    def test_every_try_503_fails_was_unknown(self):
        """Once wrong: robots.txt 503 on every try was only 'unknown'. Now a client fail."""
        d = with_attempts(503, 503, 503)
        self.assertEqual(run('tc-robots-txt-missing', d)['status'], 'not_measured')      # unchanged: not 'no file'
        row = run('tc-robots-txt-error-answer', d)
        # every try failed and the audit was not refused = critical (robots-error)
        self.assertEqual((row['status'], row['severity'], row['serious']), ('fail', 'critical', 'robots-error'))
        note = row['affected_urls'][0]['note']
        self.assertEqual(row['affected_urls'][0]['url'], B + '/robots.txt')
        self.assertIn('503 at 2026-12-17T10:00:00Z', note)
        self.assertEqual(note.count('503'), 3)

    def test_every_try_429_fails(self):
        row = run('tc-robots-txt-error-answer', with_attempts(429, 429, 429))
        self.assertEqual(row['status'], 'fail')
        self.assertIn('429', row['affected_urls'][0]['note'])

    def test_two_of_three_fail(self):
        self.assertEqual(run('tc-robots-txt-error-answer', with_attempts(503, 503, 200))['status'], 'fail')

    def test_one_5xx_then_200_warns(self):
        row = run('tc-robots-txt-error-answer', with_attempts(503, 200))
        self.assertEqual((row['status'], row['severity']), ('warn', 'medium'))
        self.assertIn('the other try answered normally', row['affected_urls'][0]['note'])

    def test_single_try_5xx_warns(self):
        self.assertEqual(run('tc-robots-txt-error-answer', with_attempts(500))['status'], 'warn')

    def test_200_and_404_pass(self):
        self.assertEqual(run('tc-robots-txt-error-answer', with_attempts(200))['status'], 'pass')
        self.assertEqual(run('tc-robots-txt-error-answer', with_attempts(404))['status'], 'pass')

    def test_later_tries_no_answer_wording(self):
        """a 503 then two timeouts must not say 'asked once only'."""
        note = run('tc-robots-txt-error-answer', with_attempts(503, None, None))['affected_urls'][0]['note']
        self.assertIn('the other tries got no answer', note)
        self.assertNotIn('asked once only', note)

    def test_whole_audit_refused_is_operator_warn_not_client_fail(self):
        """every page 429 and robots.txt 429 = the audit was refused, never a client fail."""
        d = with_attempts(429, 429, 429)
        for path in ('/', '/a/', '/b/'):
            set_status(d, path, 429)
        row = run('tc-robots-txt-error-answer', d)
        self.assertEqual(row['status'], 'warn')
        self.assertIn(AUDIT_REFUSED_NOTE, row['affected_urls'][0]['note'])
        self.assertIn('the home page also answered 429', row['affected_urls'][0]['note'])

    def test_half_the_pages_5xx_is_warn(self):
        d = set_status(set_status(with_attempts(503, 503, 503), '/a/', 503), '/b/', 403)
        row = run('tc-robots-txt-error-answer', d)
        self.assertEqual(row['status'], 'warn')
        self.assertIn('2 of 3 pages also answered', row['affected_urls'][0]['note'])

    def test_one_inner_page_refused_still_fails(self):
        d = set_status(with_attempts(503, 503, 503), '/a/', 403)              # 1 of 3: under half, home 200
        self.assertEqual(run('tc-robots-txt-error-answer', d)['status'], 'fail')

    def test_no_answer_not_measured(self):
        self.assertEqual(run('tc-robots-txt-error-answer', with_attempts(None, None, None))['status'], 'not_measured')

    def test_field_under_robots_txt_read(self):
        self.assertEqual(run('tc-robots-txt-error-answer', with_attempts(503, 503, 503, nested=True))['status'], 'fail')

    def test_run_py_end_to_end(self):
        p = os.path.join(OUT, 'robots-503-crawl.json')
        with open(p, 'w') as f:
            json.dump(with_attempts(503, 503, 503), f)
        out = os.path.join(OUT, 'robots-503-rules.json')
        env = {k: v for k, v in os.environ.items() if not k.lower().endswith('_proxy')}
        r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), p, '--out', out,
                            '--only', 'tc-robots-txt-error-answer,tc-robots-txt-missing', '--no-lighthouse',
                            '--no-render'], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL,
                           timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        with open(out) as f:
            R = {x['id']: x for x in json.load(f)['rules']}
        self.assertEqual(R['tc-robots-txt-error-answer']['status'], 'fail')
        self.assertEqual(R['tc-robots-txt-error-answer']['severity'], 'critical')


# ================================================================= the audit obeys robots.txt: what it left unread
def kept_out(robots_text, urls=(), pages=True):
    """site.json as the crawl records it when robots.txt keeps the audit out of urls (pages=False: out of every page)."""
    d = load()
    d['robots_txt'].update(status=200, text=robots_text)
    if not pages:
        d['pages'] = []
    d['robots_disallowed'] = [{'url': B + u, 'status': None, 'note': 'robots-disallowed'} for u in urls]
    return d


def run_py(name, crawl):
    p, out = os.path.join(OUT, f'{name}-crawl.json'), os.path.join(OUT, f'{name}-rules.json')
    with open(p, 'w') as f:
        json.dump(crawl, f)
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith('_proxy')}
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), p, '--out', out, '--no-lighthouse',
                        '--no-render'], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    with open(out) as f:
        d = json.load(f)
    return d, {x['id']: x for x in d['rules']}


LINK_RULES = ('lk-inbound-all-nofollow', 'lk-inbound-no-equity', 'lk-click-depth', 'cr-reachable-only-through-noindex')


class KeptOut(unittest.TestCase):
    def test_pages_closed_to_everyone_are_listed_not_judged(self):
        d = kept_out('User-agent: *\nDisallow: /secret/\n', ['/secret/a/', '/secret/file.pdf', '/wp-admin/x', '/login/'])
        row = run('cr-robots-blocked-page', d)
        self.assertEqual(lv(row), {'/secret/a/': 'warn'})               # files, CMS endpoints and logins are left out
        self.assertIn('Disallow: /secret/', row['affected_urls'][0]['note'])
        self.assertIn('not fetched by this audit', row['affected_urls'][0]['note'])
        self.assertFalse(Ctx(d).capped)                                  # Google cannot read their links either

    def test_pages_open_to_google_leave_the_link_rules_unmeasured(self):
        d = kept_out('User-agent: *\nDisallow: /shop/\n\nUser-agent: Googlebot\nAllow: /\n', ['/shop/a/'])
        self.assertEqual(run('cr-robots-blocked-page', d)['status'], 'pass')
        for rid in LINK_RULES:
            row = run(rid, d)
            self.assertEqual(row['status'], 'not_measured', rid)
            self.assertIn('keeps this audit, but not Google, out of 1 address', row['why_not_measured'], rid)

    def test_a_kept_out_link_target_is_never_a_broken_link(self):
        d = kept_out('User-agent: *\nDisallow: /secret/\n', ['/secret/a/'])
        d['pages'][0]['internal_links'].append({'href': B + '/secret/a/', 'anchor': 'Secret'})
        self.assertNotEqual(run('lk-broken-internal', d)['status'], 'fail')

    def test_home_page_forbidden_to_everyone(self):
        d, R = run_py('home-blocked', kept_out('User-agent: *\nDisallow: /\n', ['/'], pages=False))
        self.assertEqual(d['run_status'], 'ok')
        self.assertIn('the crawl read no page: robots.txt forbids the home page', d['why'])
        r = R['cr-robots-blocked-page']
        self.assertEqual((r['status'], r['severity'], r['serious'], r['affected']), ('fail', 'critical', 'home-blocked', 1))
        self.assertIn('the home page', r['affected_urls'][0]['note'])

    def test_home_page_forbidden_to_the_audit_only(self):
        _, R = run_py('home-closed', kept_out('User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nAllow: /\n', ['/'],
                                              pages=False))
        self.assertEqual(R['cr-robots-blocked-page']['status'], 'pass')  # Google may read it: nothing critical
        self.assertIsNone(R['cr-robots-blocked-page']['serious'])
        self.assertEqual(R['ai-search-bots-blocked']['status'], 'fail')  # what closed the audit out closes them out

    def test_robots_error_with_no_page_crawled(self):
        crawl = with_attempts(503, 503, 503)
        crawl['pages'] = []
        d, R = run_py('robots-503-nothing', crawl)
        self.assertEqual(d['run_status'], 'ok')
        self.assertIn('robots.txt answered 503, 503, 503', d['why'])
        r = R['tc-robots-txt-error-answer']
        self.assertEqual((r['status'], r['serious']), ('warn', None))       # no evidence against the site: no finding
        self.assertNotIn('serious', r['affected_urls'][0])
        self.assertIn(NO_PAGE_READ_NOTE, r['affected_urls'][0]['note'])
        self.assertEqual({i for i, x in R.items() if x['status'] != 'not_measured'}, {'tc-robots-txt-error-answer'})
        self.assertTrue(all(x['why_not_measured'] for x in R.values() if x['status'] == 'not_measured'))

    def test_every_kind_of_robots_failure_with_no_page_only_warns(self):
        for tries in ((429, 429, 429), (503, None, 503), (503,)):
            crawl = with_attempts(*tries)
            crawl['pages'] = []
            self.assertEqual(run('tc-robots-txt-error-answer', crawl)['status'], 'warn', tries)
        crawl = with_attempts(503, 503, 503)
        for p in crawl['pages']:                                         # rows, but not one answer
            p['status'] = None
        self.assertEqual(run('tc-robots-txt-error-answer', crawl)['status'], 'warn')

    def test_no_page_and_no_robots_record_is_an_unreadable_crawl(self):
        d, R = run_py('nothing', {'site': 'small-site.example', 'seed': B + '/', 'pages': []})
        self.assertEqual(d['run_status'], 'not_measured')
        self.assertEqual({x['status'] for x in R.values()}, {'not_measured'})


# ======================================================================== refusals, hotlinks
class Refusals(unittest.TestCase):
    def test_two_403_pages_listed_for_operator(self):
        """Once wrong: 403/429 were only a count in tc-4xx-other's note. Now an operator item each."""
        d = set_status(set_status(load(), '/a/', 403), '/b/', 429)
        cl = run('tc-4xx-other', d)
        self.assertEqual(cl['status'], 'pass')                                         # never a client finding
        self.assertIn('tc-refused-requests', cl['note'])
        row = run('tc-refused-requests', d)
        self.assertEqual(row['audience'], 'operator')
        self.assertEqual(lv(row), {'/a/': 'warn', '/b/': 'warn'})
        self.assertIn(REFUSED_NOTE, row['affected_urls'][0]['note'])
        self.assertIn('server: nginx', row['affected_urls'][0]['note'])

    def test_home_page_alone_listed(self):
        row = run('tc-refused-requests', set_status(load(), '/', 403))
        self.assertEqual(lv(row), {'/': 'warn'})
        self.assertIn('the home page', row['affected_urls'][0]['note'])

    def test_one_inner_page_is_a_note(self):
        row = run('tc-refused-requests', set_status(load(), '/a/', 403))
        self.assertEqual(row['status'], 'pass')
        self.assertIn('not repeated', row['note'])

    def test_401_and_406_stay_unknown(self):
        d = set_status(set_status(load(), '/a/', 401), '/b/', 406)
        self.assertEqual(run('tc-refused-requests', d)['status'], 'pass')
        self.assertEqual(run('tc-4xx-other', d)['status'], 'pass')

    def test_other_4xx_still_client(self):
        self.assertEqual(lv(run('tc-4xx-other', set_status(load(), '/a/', 400))), {'/a/': 'fail'})

    def test_image_403_hotlink_operator_warn(self):
        """Once wrong: a 403 on the site's own image was dropped silently. Now an operator warning."""
        d = load()
        d['image_checks']['checked'][1]['status'] = 403
        self.assertEqual(run('im-broken', d)['status'], 'pass')                          # still not 'broken'
        row = run('im-refused-without-referer', d)
        self.assertEqual((row['audience'], lv(row)), ('operator', {'/a/': 'warn'}))
        self.assertIn(HOTLINK_NOTE, row['affected_urls'][0]['note'])
        self.assertIn('/img/b.jpg (403)', row['affected_urls'][0]['note'])

    def test_image_401_counted(self):
        d = load()
        d['image_checks']['checked'][0]['status'] = 401
        self.assertEqual(lv(run('im-refused-without-referer', d)), {'/': 'warn'})

    def test_images_fine_pass(self):
        self.assertEqual(run('im-refused-without-referer', load())['status'], 'pass')

    def test_off_site_image_not_counted(self):
        d = load()
        d['pages'][1]['img_tags'] = [{'src': 'https://cdn.other.example/b.jpg', 'alt': 'b'}]
        d['image_checks']['checked'][1] = {'url': 'https://cdn.other.example/b.jpg', 'status': 403, 'bytes': None}
        self.assertEqual(run('im-refused-without-referer', d)['status'], 'pass')   # /'s image judged

    def test_nothing_judged_not_measured(self):
        """when no checked image is on a crawled page, not measured (was pass with checked 0)."""
        d = load()
        for p in d['pages']:
            p['img_tags'] = []
        self.assertEqual(run('im-refused-without-referer', d)['status'], 'not_measured')

    def test_no_image_check_not_measured(self):
        d = load()
        del d['image_checks']
        self.assertEqual(run('im-refused-without-referer', d)['status'], 'not_measured')


# ============================================================================== CSP advice
class CspAdvice(unittest.TestCase):
    def test_weak_no_longer_says_remove_unsafe_inline_alone(self):
        fix = by_id('sc-csp-weak').fix
        self.assertFalse(fix.startswith("Replace 'unsafe-inline'"))                     # old advice gone
        self.assertIn("Never remove 'unsafe-inline' on its own", fix)
        i_move, i_remove = fix.index('move'), fix.index("Only then remove 'unsafe-inline'")
        self.assertLess(i_move, i_remove)                                                # order: move first
        self.assertIn('onclick', fix)
        self.assertIn('inline script blocks may instead get a nonce or hash', fix)   # handlers cannot take one

    def test_missing_moves_inline_code_before_adding_policy(self):
        fix = by_id('sc-csp-missing').fix
        self.assertTrue(fix.startswith('First move inline scripts and on* handlers (onclick ...) into script files'))
        self.assertLess(fix.index('onclick'), fix.index('Then add a Content-Security-Policy'))
        self.assertIn('inline script blocks may instead get a nonce or hash', fix)


# ============================================================================ cache advice
class CacheAdvice(unittest.TestCase):
    def test_etag_alone_warns_was_pass(self):
        """Once wrong: an ETag alone counted as a validator (pass). Now a warning naming Last-Modified."""
        d = load()
        p = d['pages'][1]
        p['etag'], p['last_modified'] = '"abc"', None
        p['resp_headers'] = {'server': 'nginx', 'cache-control': 'max-age=60', 'etag': '"abc"'}
        row = run('pf-html-cache-headers', d)
        self.assertEqual(lv(row), {'/a/': 'warn'})
        self.assertIn("send Last-Modified; Google's crawler almost never sends If-None-Match, so an ETag alone rarely helps", row['affected_urls'][0]['note'])

    def test_last_modified_passes(self):
        self.assertEqual(run('pf-html-cache-headers', load())['status'], 'pass')

    def test_no_headers_still_warns(self):
        d = load()
        p = d['pages'][2]
        p['etag'], p['last_modified'], p['resp_headers'] = None, None, {'server': 'nginx'}
        row = run('pf-html-cache-headers', d)
        self.assertEqual(lv(row), {'/b/': 'warn'})
        self.assertIn('no Cache-Control age', row['affected_urls'][0]['note'])

    def test_asset_cache_text_versions_scripts(self):
        r = by_id('pf-asset-cache')
        self.assertNotEqual(r.fix, 'Serve static files with Cache-Control: max-age of a year (with versioned file names).')
        self.assertIn('cache headers are not the fix', r.fix)
        self.assertIn('version or content hash in its address', r.fix)
        self.assertIn('no-store', r.why)


if __name__ == '__main__':
    unittest.main(verbosity=1)
