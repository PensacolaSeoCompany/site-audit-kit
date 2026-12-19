#!/usr/bin/env python3
"""What kind of site is this, which address is its main one, and what is hidden on purpose: the findings must
follow. Also how rules.json, the crawl cap, a failing server and trap-scan.py reach the findings file.
Run: python3 -I tests/test_site_rules.py

Each false finding here once shipped on real sites (2026-10-15: a third of the findings dropped by hand came from
five causes). Every fixture is synthetic: hosts end in .test (they never resolve), phone numbers are made up, the
one live server is on 127.0.0.1. Each rule has a false finding that must not appear and a true one that must stay.
Writes only under tests/_out/site-rules/."""
import http.server, json, os, re, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, '_out', 'site-rules')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import site_identity as si

ENV = {k: v for k, v in os.environ.items()
       if k not in ('CRAWL_PROXY', 'CRAWL_CURL', 'CRAWL_CURL_SSH', 'http_proxy', 'https_proxy', 'HTTP_PROXY',
                    'HTTPS_PROXY', 'SERPAPI_KEY', 'SERP_API_KEY', 'GBP_FTID')}
ENV['NO_PROXY'] = ENV['no_proxy'] = '127.0.0.1,localhost'


def row(url, status=200, **kw):
    d = {'url': url, 'final_url': url, 'status': status, 'redirected': False, 'content_type': 'text/html; charset=utf-8',
         'indexable': status == 200, 'title': 'Page ' + url, 'meta_description': 'About this page.', 'meta_robots': '',
         'canonical': url, 'word_count': 300, 'heading_counts': {'h1': 1}, 'headings': {'h1': ['x']},
         'internal_links': [], 'external_links': [], 'jsonld_types': []}
    d.update(kw)
    return d


def site(host, rows, seed=None, **kw):
    seed = seed or f'https://{host}/'
    return dict({'site': host, 'seed': seed, 'pages': rows}, **kw)


def case(name, crawl):
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    for f in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log',
              'cms-deepdive.log'):
        with open(os.path.join(d, f), 'w') as fh:
            fh.write('')
    for f, empty in (('rules.json', None), (f'{name}-trapscan.json', {})):
        with open(os.path.join(d, f), 'w') as fh:
            json.dump(empty if empty is not None else {'schema': 'rules.v1', 'run_status': 'ok', 'rules': []}, fh)
    with open(os.path.join(d, f'{name}-full.json'), 'w') as fh:
        json.dump(crawl, fh)
    return d


def findings(name, crawl, **files):
    """checks-to-findings.py on a case folder; files: log name (dots as _) -> text, or an object -> JSON."""
    d = case(name, crawl)
    for k, v in files.items():
        fn = {'rules': 'rules.json', 'trapscan': f'{name}-trapscan.json', 'cms': 'cms-deepdive.log'}.get(k, k + '.log')
        with open(os.path.join(d, fn), 'w') as fh:
            fh.write(v if isinstance(v, str) else json.dumps(v))
    r = subprocess.run([PY, os.path.join(ROOT, 'checks-to-findings.py'), name, d, d], env=ENV, capture_output=True,
                       text=True, stdin=subprocess.DEVNULL, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(os.path.join(d, f'{name}-findings.json')) as fh:
        side = json.load(fh)
    with open(os.path.join(d, f'{name}-operator-findings.json')) as fh:
        return side, json.load(fh), r.stdout


def titles(side):
    return [f.get('title', '') for f in side['findings']]


def audit_checks(name, crawl):
    d = case(name, crawl)
    r = subprocess.run([PY, os.path.join(ROOT, 'audit-checks.py'), os.path.join(d, f'{name}-full.json')], env=ENV,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    assert 'Traceback' not in r.stderr, r.stderr[-3000:]
    return r.stdout


def section(log, num):
    m = re.search(rf'(?ms)^{re.escape(num)}\.\s.*?(?=^\d+b?\.\s|\Z)', log)
    return m.group(0) if m else ''


# ---------------------------------------------------------------- 1. local findings only on local businesses
LOCAL_LOG = """3. STRUCTURED DATA
   🚩 has Organization schema but NO LocalBusiness node of any type. Organization alone carries no address.
9. CONTACT INTEGRITY
   🚩 NO PHONE NUMBER anywhere on the site
23. FORMS
   🚩 ZERO forms anywhere on the site
"""
LOCAL_T = re.compile(r"local business|No phone number|no way to contact you except", re.I)


class SiteType(unittest.TestCase):
    SAAS = site('saas.test', [row('https://saas.test/', title='Plan your week', jsonld_types=['Organization', 'SoftwareApplication'])])
    LOCAL = site('roofer.test', [row('https://roofer.test/', title='Roof repair in Phoenix, AZ', jsonld_types=['Organization'])])
    NONE = site('blog.test', [row('https://blog.test/', title='Notes')])
    MIXED = site('dir.test', [row('https://dir.test/', jsonld_types=['ProfessionalService', 'SoftwareApplication'])])
    TRADE = site('builder.test', [row('https://builder.test/', jsonld_types=['GeneralContractor'])])

    def test_decisions(self):
        got = [si.site_type(c)[0] for c in (self.SAAS, self.LOCAL, self.NONE, self.MIXED, self.TRADE)]
        self.assertEqual(got, ['not_local', 'local', 'unknown', 'unknown', 'local'])

    def test_software_and_unknown_sites_get_no_local_findings(self):
        for name, c in (('saas', self.SAAS), ('untyped', self.NONE), ('mixed', self.MIXED)):
            side, _, _ = findings(name, c, checks=LOCAL_LOG)
            self.assertEqual([t for t in titles(side) if LOCAL_T.search(t)], [], name)

    def test_local_business_keeps_them(self):
        side, _, _ = findings('roofer', self.LOCAL, checks=LOCAL_LOG)
        self.assertTrue([t for t in titles(side) if LOCAL_T.search(t)], titles(side))
        self.assertEqual(side['site']['site_type'], 'local')

    def test_check3_flags_the_local_business_only(self):
        want = 'has Organization schema but NO LocalBusiness'
        self.assertIn(want, section(audit_checks('roofer-checks', self.LOCAL), '3'))
        self.assertNotIn(want, section(audit_checks('saas-checks', self.SAAS), '3'))


# ---------------------------------------------------------------- 2. the main address
def www_site(links_to):
    """typed bare, the home page redirects to www; /about links to <links_to>/contact"""
    home = row('https://shop.test/', final_url='https://www.shop.test/', redirected=True, canonical='https://www.shop.test/')
    about = row('https://www.shop.test/about', internal_links=[{'href': f'https://{links_to}/contact', 'anchor': 'Contact'}])
    return site('shop.test', [home, about])


class MainAddress(unittest.TestCase):
    def test_redirect_target_is_the_main_address(self):
        self.assertEqual(si.canonical_host(www_site('www.shop.test'))[0], 'www.shop.test')

    def test_links_to_the_main_address_are_right_and_links_to_the_other_are_flagged(self):
        good = section(audit_checks('www-good', www_site('www.shop.test')), '6')
        self.assertNotIn('https://www.shop.test/contact', good)
        bad = section(audit_checks('www-bad', www_site('shop.test')), '6')
        self.assertIn('https://shop.test/contact', bad)

    def test_a_sitemap_on_the_main_address_is_not_a_contradiction(self):
        line = "13. SITEMAP INTEGRITY\n   sitemap URLs: 40\n   🚩 sitemap lists host ['{}'] but the site/canonical host is shop.test\n"
        side, _, _ = findings('sm-good', www_site('www.shop.test'), checks=line.format('www.shop.test'))
        self.assertNotIn('sitemap lists host', json.dumps(side))
        side, _, _ = findings('sm-bad', www_site('www.shop.test'), checks=line.format('old.test'))
        self.assertTrue([t for t in titles(side) if 'sitemap' in t.lower()], titles(side))


# ---------------------------------------------------------------- 3. hidden on purpose
class HiddenOnPurpose(unittest.TestCase):
    def _site(self, *paths):
        return site('app.test', [row('https://app.test/')] + [row('https://app.test' + p, noindex=True, indexable=False,
                                                                   meta_robots='noindex') for p in paths])

    def _noindex(self, side):
        return [f for f in side['findings'] if 'asking Google not to show' in f['title']]

    LOG = "17. NOINDEX\n   ⚠️ page(s) carry noindex\n     https://app.test/x\n"

    def test_login_cart_and_signup_pages_are_not_a_finding(self):
        side, _, _ = findings('hidden', self._site('/login', '/cart', '/sign-up'), checks=self.LOG)
        self.assertEqual(self._noindex(side), [], titles(side))

    def test_a_real_page_with_noindex_stays(self):
        side, _, _ = findings('hidden-real', self._site('/login', '/services'), checks=self.LOG)
        f = self._noindex(side)
        self.assertEqual(len(f), 1, titles(side))
        self.assertEqual(f[0]['urls'], ['https://app.test/services'])
        self.assertTrue(f[0]['title'].startswith('1 of your pages'), f[0]['title'])

    def test_noindex_on_the_whole_site_is_critical(self):
        rows = [row(f'https://app.test/{p}', noindex=True, indexable=False, meta_robots='noindex') for p in ('', 'a', 'b')]
        side, _, _ = findings('hidden-all', site('app.test', rows), checks=self.LOG)
        self.assertEqual([f['severity'] for f in self._noindex(side)], ['critical'], titles(side))

    def test_public_sign_up_is_a_choice_an_indexable_login_is_flagged(self):
        sec = section(audit_checks('signup', site('app.test', [row('https://app.test/'), row('https://app.test/register')])), '7')
        self.assertNotIn('🚩', sec, sec)
        sec = section(audit_checks('signin', site('app.test', [row('https://app.test/'), row('https://app.test/auth/signin')])), '7')
        self.assertIn('/auth/signin', sec)

    def test_login_subdomains_are_not_extra_websites(self):
        rows = [row('https://main.test/'), row('https://app.main.test/', title='Log in'), row('https://careers.main.test/', title='Jobs')]
        disc = ''.join(f'   {h}.main.test  200  <-- LIVE, not the main site\n' for h in ('app', 'careers', 'cpanel'))
        side, _, _ = findings('subs', site('main.test', rows), discovery=disc)
        blob = json.dumps([f for f in side['findings'] if 'live website' in f['title']])
        self.assertIn('careers.main.test', blob)
        self.assertNotIn('app.main.test', blob)
        self.assertNotIn('cpanel.main.test', blob)


# ---------------------------------------------------------------- 4. unknown is not a pass, a failing server is not a block
class NotMeasured(unittest.TestCase):
    HOME = site('wp.test', [row('https://wp.test/')])

    def test_refused_user_list_is_not_measured_and_minor(self):
        side, _, _ = findings('userlist', self.HOME, cms='W3. USERS\n   UNKNOWN — REST user list NOT MEASURED (403)\n')
        nm = {n['step']: n for n in side['not_measured']}
        self.assertTrue(nm['cmsdeep']['minor'])

    def test_our_own_search_quota_goes_to_the_operator_file_only(self):
        log = 'INDEX-CHECK: site:wp.test inurl:sort -> error HTTP 429\nINDEXED-PARAMS: UNKNOWN\n'
        side, op, _ = findings('quota', self.HOME, filterscan=log)
        self.assertNotIn('filterscan', [n['step'] for n in side['not_measured']])
        self.assertEqual([n['step'] for n in op['not_measured_operator']], ['filterscan'])

    def test_server_errors_are_a_site_finding(self):
        rows = [row(f'https://wp.test/{i}') for i in range(6)] + [row(f'https://wp.test/e{i}', 503) for i in range(4)]
        side, _, _ = findings('server', site('wp.test', rows))
        self.assertIn('Your server failed 4 of 10 requests while we checked the site', titles(side))

    def test_blocked_answers_are_not_a_server_finding(self):
        rows = [row(f'https://wp.test/{i}') for i in range(6)] + [row(f'https://wp.test/e{i}', 403) for i in range(4)]
        side, _, _ = findings('blocked', site('wp.test', rows))
        self.assertFalse([t for t in titles(side) if t.startswith('Your server failed')])

    ORPHANS = 'in sitemap but NOT reached by crawl (orphans): 30\n' + ''.join(f'      https://wp.test/o{i}\n' for i in range(30))

    def test_a_crawl_that_hit_its_limit_reports_no_orphans(self):
        rows = [row(f'https://wp.test/{i}') for i in range(10)]
        full, _, _ = findings('orphans', site('wp.test', rows), hack=self.ORPHANS)
        capped, _, _ = findings('orphans-cap', site('wp.test', rows, stage_counters={'stage1.budget': 500}), hack=self.ORPHANS)
        rx = re.compile(r'sitemap|link', re.I)
        self.assertTrue([t for t in titles(full) if rx.search(t)], titles(full))
        self.assertEqual([t for t in titles(capped) if rx.search(t)], [])
        self.assertIn('crawl', [n['step'] for n in capped['not_measured']])


# ---------------------------------------------------------------- 5. known false patterns
class FalsePatterns(unittest.TestCase):
    def test_fiction_range_only(self):
        self.assertEqual([si.is_fiction_phone(n) for n in ('(208) 555-0147', '+1 313 555 0118', '(212) 555-2368', '555-0199', '555-0200')],
                         [True, True, False, True, False])

    def test_demo_numbers_are_not_inconsistent_phones(self):
        def check9(name, a, b):
            body = f'<html><head><title>Demo</title></head><body><h1>Demo</h1><p>Call {a}</p><p>or {b}</p></body></html>'.encode()

            class H(http.server.BaseHTTPRequestHandler):
                def log_message(self, *x): pass
                def do_GET(self):
                    ok = self.path == '/'
                    self.send_response(200 if ok else 404)
                    self.send_header('Content-Type', 'text/html'); self.send_header('Content-Length', str(len(body) if ok else 0))
                    self.end_headers()
                    if ok and self.command == 'GET': self.wfile.write(body)
                do_HEAD = do_GET
            srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f'http://127.0.0.1:{srv.server_address[1]}'
            try:
                return section(audit_checks(name, site(base.split('//')[1], [row(base + '/')], seed=base + '/')), '9')
            finally:
                srv.shutdown(); srv.server_close()
        self.assertNotIn('555-01', check9('demo-phones', '(208) 555-0147', '(313) 555-0118'))
        self.assertIn('555-2368', check9('real-phones', '(212) 555-2368', '(212) 555-2369'))

    def test_cloudflare_email_link_is_never_a_finding(self):
        u = 'https://mail.test/cdn-cgi/l/email-protection'
        side, _, _ = findings('cfemail', site('mail.test', [row('https://mail.test/', internal_links=[{'href': u}]), row(u, 404)]),
                              trace=f'[404] {u}   — BROKEN LINK\n      linked from: https://mail.test/\n')
        self.assertNotIn('email-protection', json.dumps(side['findings']))


# ---------------------------------------------------------------- severity by share, rules.json, trap-scan
class RulesToFindings(unittest.TestCase):
    HOME = site('rules.test', [row('https://rules.test/')] + [row(f'https://rules.test/p{i}') for i in range(9)])

    def _rule(self, **kw):
        u = [{'url': f'https://rules.test/p{i}', 'note': f'note {i}', 'level': 'fail'} for i in range(3)]
        return dict({'id': 'made-up-rule', 'name': 'A made-up rule', 'category': 'Links', 'audience': 'client', 'status': 'fail',
                     'severity': 'medium', 'affected': 3, 'checked': 10, 'population': 10, 'share': .3, 'overlaps': None,
                     'checks': 'Something.', 'why': 'It matters.', 'fix': 'Do this.', 'client_title': '3 pages have the made-up problem',
                     'examples': u, 'affected_urls': u, 'needs': 'crawl'}, **kw)

    def _run(self, name, *rules, **kw):
        return findings(name, self.HOME, rules=dict({'schema': 'rules.v1', 'run_status': 'ok', 'rules': list(rules)}, **kw))

    def test_a_failing_client_rule_ships_with_its_addresses(self):
        side, _, _ = self._run('rule-fail', self._rule())
        f = [x for x in side['findings'] if x.get('rule_id') == 'made-up-rule']
        self.assertEqual([(x['title'], x['severity'], len(x['urls'])) for x in f], [('3 pages have the made-up problem', 'medium', 3)])

    def test_warnings_and_overlapping_rules_do_not_ship(self):
        side, op, _ = self._run('rule-quiet', self._rule(status='warn'), self._rule(id='covered', overlaps='check 8'))
        self.assertEqual([x for x in side['findings'] if x.get('source') == 'rules.json'], [])
        self.assertEqual([x['id'] for x in op['rules_left_to_existing_checks']], ['covered'])

    def test_operator_rules_go_to_the_operator_file_only(self):
        side, op, _ = self._run('rule-op', self._rule(id='secret-rule', audience='operator', client_title='Secret title'))
        self.assertNotIn('ecret', json.dumps(side))
        self.assertEqual([x['id'] for x in op['rules_operator']], ['secret-rule'])

    def test_accessibility_rules_ship_as_one_grouped_finding(self):
        from rules.catalog import CATALOG                      # real ids: the titles come from the catalog
        ids = [r.id for r in CATALOG if r.category == 'Accessibility' and r.audience == 'client'][:2]
        side, _, _ = self._run('rule-a11y', *[self._rule(category='Accessibility', id=i) for i in ids])
        f = [x for x in side['findings'] if x['title'].startswith('Accessibility: 2 problems')]
        self.assertEqual(len(f), 1, titles(side))
        self.assertEqual([len(g['urls']) for g in f[0]['groups']], [3, 3])

    def test_an_unread_catalog_is_declared(self):
        side, _, _ = self._run('rule-nm', run_status='not_measured', why='crawl not readable')
        self.assertIn('rules', [n['step'] for n in side['not_measured']])

    def test_check13_severity_follows_the_share(self):  # 2 dead of 428 sitemap addresses once shipped as critical
        log = '13. SITEMAP INTEGRITY\n   sitemap URLs: {}\n   🚩 2 sitemap URL(s) do NOT load\n     https://rules.test/x 404\n     https://rules.test/y 404\n'
        sev = {}
        for n in (428, 3):
            side, _, _ = findings(f'share-{n}', self.HOME, checks=log.format(n))
            sev[n] = [f['severity'] for f in side['findings'] if 'sitemap' in f['title'].lower()]
        self.assertEqual(sev[428], ['low'])
        self.assertIn(sev[3][0], ('high', 'critical'))

    def test_operator_notes_in_a_check_never_reach_the_client(self):
        side, _, _ = findings('opnote', self.HOME, checks='15. INTERNAL LINKS TO REDIRECTS\n   🚩 5 link(s) point at redirects\n'
                                                          '   operator note: judged by the rule internal-rule-id\n')
        self.assertNotIn('internal-rule-id', json.dumps(side))

    def test_trap_scan_canonical_mismatch_ships(self):
        ts = {'verdicts': ['CANONICAL-MISMATCH'], 'site': 'https://rules.test', 'canonical_check': [
            {'url': 'https://rules.test/blog?page=2', 'canonical': 'https://rules.test/blog', 'verdict': 'CANONICAL-MISMATCH',
             'shared_with_target': 0, 'posts_on_page': 10}]}
        side, _, _ = findings('trap', self.HOME, trapscan=ts)
        self.assertIn('1 of 1 filter and page-number addresses we checked name a main version that lists different posts', titles(side))


class LongRedirectChains(unittest.TestCase):
    """A link into a long chain was left to check 15, which says "ok" unless the whole template links that way."""
    OK15 = '15. INTERNAL LINKS POINTING AT REDIRECTS\n   ok — 1 redirecting URL(s), linked 1x (10% of crawl). A few redirect hops are normal.\n'
    SAID15 = '15. INTERNAL LINKS POINTING AT REDIRECTS\n   ⚠️ 1 internal URL(s) redirect, linked 12x\n       12x  https://chain.test/old\n'

    def _run(self, name, hops, log, linked=True):
        old = row('https://chain.test/old', final_url='https://chain.test/new', redirected=True, redirect_hops_n=hops,
                  redirect_hops=[{'url': f'https://chain.test/h{i}', 'status': 301} for i in range(hops)])
        home = row('https://chain.test/', internal_links=[{'href': 'https://chain.test/old'}] if linked else [])
        side, _, _ = findings(name, site('chain.test', [home, old]), checks=log)
        return [f for f in side['findings'] if f.get('rule_id') == 'lk-link-to-redirect']

    def test_fifteen_redirects_reach_the_client(self):
        f = self._run('chain15', 15, self.OK15)
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0]['urls'][0].startswith('https://chain.test/old  — 15 redirects, ends at https://chain.test/new'), f[0]['urls'])

    def test_short_unlinked_or_already_reported_chains_do_not(self):
        self.assertEqual(self._run('chain5', 5, self.OK15), [])
        self.assertEqual(self._run('chain-unlinked', 15, self.OK15, linked=False), [])
        self.assertEqual(self._run('chain-said', 15, self.SAID15), [])

    def test_a_flag_about_another_address_does_not_cover_it(self):
        self.assertEqual(len(self._run('chain-other', 15, self.SAID15.replace('/old', '/else'))), 1)


class NonStandardPort(unittest.TestCase):
    BAD = 'OFF-DOMAIN'

    def _check1(self, name, canonical):
        b = 'https://port.test:8443'
        c = site('port.test', [row(b + p, canonical=canonical + p) for p in ('/', '/about')], seed=b + '/')
        return section(audit_checks(name, c), '1')

    def test_its_own_address_is_not_another_website(self):
        self.assertIn('ok', self._check1('port-own', 'https://port.test:8443'))
        self.assertNotIn('🚩', self._check1('port-own', 'https://port.test:8443'))

    def test_the_same_name_without_the_port_is_not_another_website(self):
        self.assertNotIn('🚩', self._check1('port-none', 'https://port.test'))

    def test_another_website_is_still_flagged(self):
        self.assertIn('🚩', self._check1('port-other', 'https://other.test:8443'))


class ClientText(unittest.TestCase):
    def test_no_client_rule_names_an_operator_rule(self):
        from rules.catalog import CATALOG
        ops = [r.id for r in CATALOG if r.audience == 'operator']
        bad = [(r.id, o) for r in CATALOG if r.audience == 'client' for o in ops + ['operator']
               if re.search(rf'(?<![\w-]){re.escape(o)}(?![\w-])', ' '.join(str(getattr(r, f) or '') for f in ('name', 'checks', 'why', 'fix', 'client_title')))]
        self.assertEqual(bad, [])

    def test_software_findings_never_name_the_exact_version(self):
        log = '   🚩 the pages announce the exact WordPress version (4.9.22)\n   🚩 WordPress 4.9.22 is SEVERELY out of date\n'
        side, _, _ = findings('versions', site('ver.test', [row('https://ver.test/')]), cms=log)
        self.assertTrue([t for t in titles(side) if 'WordPress version' in t], titles(side))
        self.assertNotIn('4.9.22', json.dumps(side))


class OperatorNotes(unittest.TestCase):
    """Checks 13 and 15 leave two things to the rules; their log says so on an "operator note:" line, with no flag."""

    def _log(self, name, **kw):
        home = row('https://notes.test/', internal_links=[{'href': 'https://notes.test/team'}, {'href': 'https://notes.test/team'}])
        team = row('https://notes.test/team', final_url='https://notes.test/team/', redirected=True, canonical='https://notes.test/team/',
                   redirect_hops=kw.pop('hops', [{'url': 'https://notes.test/team', 'status': 301}]))
        return audit_checks(name, site('notes.test', [home, team], **kw))

    def _note(self, sec):
        return [l.strip() for l in sec.splitlines() if 'operator note:' in l]

    def test_check15_counts_slash_only_redirects_for_the_operator(self):
        sec = section(self._log('note15'), '15')
        self.assertEqual(len(self._note(sec)), 1, sec)
        self.assertIn('1 more address(es) redirect only to add or remove a trailing slash or www', sec)
        self.assertIn('linked 2 time(s)', sec)
        self.assertIn('lk-link-to-slash-or-host-redirect', sec)
        self.assertNotIn('🚩', sec)

    def test_check15_needs_a_recorded_hop(self):
        self.assertEqual(self._note(section(self._log('note15-nohop', hops=[]), '15')), [])

    def test_check13_names_every_failing_robots_answer(self):
        at = '2026-01-01T00:00:00Z'
        sec = section(self._log('note13', robots_attempts=[{'status': s, 'at': at} for s in (503, 429, 200)]), '13')
        note = self._note(sec)
        self.assertEqual(len(note), 1, sec)
        self.assertIn('answered 503, 429, 200 (3 request(s))', note[0])
        self.assertIn('tc-robots-txt-error-answer', note[0])
        self.assertNotIn('🚩', note[0])

    def test_check13_says_nothing_when_robots_answered(self):
        self.assertEqual(self._note(section(self._log('note13-ok', robots_attempts=[{'status': 200, 'at': ''}]), '13')), [])


class DocsMatchTheCatalog(unittest.TestCase):
    def test_rule_counts_in_the_docs(self):
        from rules.catalog import CATALOG
        client = sum(1 for r in CATALOG if r.audience == 'client')
        want = {'README.md': (f'{len(CATALOG)} rules in {len({r.category for r in CATALOG})} categories', f'The {client} client rules',
                              f'The {len(CATALOG) - client} operator rules'),
                'SKILL.md': (f'a catalog of {len(CATALOG)} rules',), 'CHANGELOG.md': (f'catalog of {len(CATALOG)} rules',),
                'docs/03-CHECKS-AND-FALSE-POSITIVES.md': (f'{len(CATALOG)} rules, {client} for the client',)}
        for f, texts in want.items():
            with open(os.path.join(ROOT, f), encoding='utf-8') as fh:
                doc = fh.read()
            for x in texts:
                self.assertIn(x, doc, f'{f}: update the rule count (python3 -I rules/doc.py RULES.md, then the docs)')


if __name__ == '__main__':
    unittest.main(verbosity=1)
