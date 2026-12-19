#!/usr/bin/env python3
"""The rule catalog and its 39 Crawlability / sitemap / indexing rules.
Run: python3 -I tests/test_rules_crawl.py

Fixtures (hand-made, tests/fixtures/rules/crawl/):
  bad-crawl.json + robots-bad.txt + sitemap-bad.xml + sitemap-bad-2.xml   every rule fires (fail or warn)
  good-crawl.json + robots-good.txt + sitemap-good.xml                     every rule passes
  limits-crawl.json / limits-ok-crawl.json   sitemap files over / under 50,000 entries and 50 MB
  old-crawl.json                             a crawl made before extract schema 2 (not measured, never pass)
The share case (428 sitemap URLs, 2 bad) is built in the test. full-extract.py capture is tested against a
local http.server (127.0.0.1 only). Output files are overwritten under tests/_out/rules/rules_crawl/ (nothing deleted).
"""
import http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'crawl')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_crawl')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id, title          # noqa: E402
from rules.core import severity, Rule                     # noqa: E402
from rules.robots import Robots                           # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none')


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, f'{name}-rules.json')
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *extra],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    d = json.load(open(out))
    return d, {x['id']: x for x in d['rules']}, out


def bad():
    return run_rules('bad', os.path.join(FIX, 'bad-crawl.json'), '--robots', os.path.join(FIX, 'robots-bad.txt'),
                     '--sitemap', os.path.join(FIX, 'sitemap-bad.xml'), '--sitemap', os.path.join(FIX, 'sitemap-bad-2.xml'))


def good():
    return run_rules('good', os.path.join(FIX, 'good-crawl.json'), '--robots', os.path.join(FIX, 'robots-good.txt'),
                     '--sitemap', os.path.join(FIX, 'sitemap-good.xml'))


# what each rule must say on the bad site (the two limit rules fire on limits-crawl.json instead)
BAD = {
    'cr-schema-on-noindex-page': 'fail', 'cr-paged-canonical-elsewhere': 'fail', 'cr-sitemap-offsite-urls': 'fail',
    'cr-noindex-in-sitemap': 'fail', 'cr-robots-blocked-page': 'fail', 'cr-canonical-target-redirects': 'fail',
    'cr-sitemap-duplicate-entries': 'warn', 'cr-sitemap-only-pages': 'warn',
    'cr-indexable-page-missing-from-sitemap': 'warn', 'cr-robots-blocks-css-js': 'fail',
    'cr-robots-blocks-images': 'fail', 'cr-robots-crawl-delay-high': 'warn', 'cr-robots-no-sitemap-line': 'warn',
    'cr-sitemap-lastmod-quality': 'warn', 'cr-rel-next-prev-unparseable': 'fail', 'cr-rel-next-prev-self': 'fail',
    'cr-rel-next-equals-prev': 'fail', 'cr-paged-page-noindex': 'warn', 'cr-paged-url-no-rel-tags': 'warn',
    'cr-paged-url-no-anchor-links': 'fail', 'cr-sitemap-url-not-200': 'fail',
    'cr-sitemap-url-canonicalised-away': 'fail', 'cr-sitemap-url-robots-blocked': 'fail',
    'cr-url-in-several-sitemaps': 'warn', 'cr-canonical-target-noindex': 'fail',
    'cr-canonical-target-robots-blocked': 'fail', 'cr-canonical-chain': 'warn', 'cr-canonical-loop': 'fail',
    'cr-hreflang-target-noindex': 'fail', 'cr-hreflang-target-robots-blocked': 'fail',
    'cr-robots-blocked-page-has-hreflang-in': 'fail', 'cr-hreflang-incoming-codes-disagree': 'fail',
    'cr-hreflang-no-return-link': 'warn', 'cr-reachable-only-through-noindex': 'fail',
    'cr-canonical-form-mixed': 'warn', 'cr-sitemap-lastmod-vs-schema-date': 'warn', 'cr-linked-pdf-over-10mb': 'warn',
}
LIMITS = {'cr-sitemap-file-too-many-urls', 'cr-sitemap-file-too-big'}


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


class Catalog(unittest.TestCase):
    def test_39_crawlability_rules(self):
        crawl = [r for r in CATALOG if r.category == 'Crawlability']
        self.assertEqual(len(crawl), 39)
        self.assertEqual(len({r.id for r in CATALOG}), len(CATALOG))
        self.assertEqual(set(BAD) | LIMITS, {r.id for r in crawl})
    def test_every_entry_is_complete(self):
        for r in CATALOG:
            for f in ('id', 'category', 'name', 'checks', 'why', 'fix', 'needs', 'audience', 'max_severity',
                      'false_positives'):
                self.assertTrue(getattr(r, f), (r.id, f))
            self.assertIn(r.needs, ('none', 'crawl', 'render', 'mobile-render'))
            self.assertIn(r.audience, ('client', 'operator'))

    def test_pointers_name_a_category_and_a_rule(self):
        cats = {r.category for r in CATALOG}
        for p in POINTERS:
            self.assertEqual(set(p), {'category', 'subject', 'points_at', 'why'})
            self.assertIn(p['category'], cats)
            by_id(p['points_at'])
    def test_client_text_passes_the_report_rules(self):
        """Titles and copy must never trip report-rules.json (no length, rating, llms.txt, multiple-H1,
        consent wording) and never the operator filter (consent|tracker in a title)."""
        rules = json.load(open(os.path.join(ROOT, 'report-rules.json')))
        pats = [x['re'] for x in rules['page_forbidden'] + rules['finding_forbidden']]
        for r in CATALOG:
            texts = [r.name, r.checks, r.why, r.fix] + list(r.client_title or ())
            for t in texts:
                for p in pats:
                    self.assertIsNone(re.search(p, t, re.I), (r.id, p, t))
                self.assertIsNone(re.search(r'consent|tracker', t, re.I), (r.id, t))

    def test_rules_md_is_generated_from_the_catalog(self):
        from rules.doc import markdown
        self.assertEqual(open(os.path.join(ROOT, 'RULES.md')).read(), markdown(),
                         'RULES.md is stale: python3 -I rules/doc.py RULES.md')

    def test_titles_count_what_they_list(self):
        r = by_id('cr-noindex-in-sitemap')
        self.assertEqual(title(r, 1), 'Your sitemap lists 1 page that tells Google not to index it')
        self.assertEqual(title(r, 7), 'Your sitemap lists 7 pages that tell Google not to index them')


class Robots_(unittest.TestCase):
    def test_longest_match_wins_and_allow_wins_a_tie(self):
        r = Robots("User-agent: *\nDisallow: /a\nAllow: /a/b\nDisallow: /x\nAllow: /x\n")
        self.assertFalse(r.allowed('https://s/a/c'))
        self.assertTrue(r.allowed('https://s/a/b/c'))
        self.assertTrue(r.allowed('https://s/x'))

    def test_wildcard_and_end_anchor(self):
        r = Robots("User-agent: *\nDisallow: /*.pdf$\nDisallow: /$\nDisallow: /*?s=\n")
        self.assertFalse(r.allowed('https://s/files/a.pdf'))
        self.assertTrue(r.allowed('https://s/files/a.pdf?x=1'))
        self.assertFalse(r.allowed('https://s/'))
        self.assertTrue(r.allowed('https://s/about'))
        self.assertFalse(r.allowed('https://s/?s=shoes'))

    def test_most_specific_group_and_image_fallback(self):
        r = Robots("User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nDisallow: /private/\n")
        self.assertTrue(r.allowed('https://s/page', 'googlebot'))
        self.assertTrue(r.allowed('https://s/page', 'googlebot-image'))      # falls back to the googlebot group
        self.assertFalse(r.allowed('https://s/page', 'bingbot'))             # the * group
        r2 = Robots("User-agent: Googlebot-Image\nDisallow: /img/\nUser-agent: *\nDisallow:\n")
        self.assertFalse(r2.allowed('https://s/img/a.jpg', 'googlebot-image'))
        self.assertTrue(r2.allowed('https://s/img/a.jpg', 'googlebot'))

    def test_grouped_agents_share_rules_and_percent_escapes_match(self):
        r = Robots("User-agent: bingbot\nUser-agent: googlebot\nDisallow: /caf%c3%a9\n")
        self.assertFalse(r.allowed('https://s/caf%C3%A9/menu', 'googlebot'))
        self.assertFalse(r.allowed('https://s/caf%C3%A9', 'bingbot'))

    def test_4xx_means_allowed_5xx_means_unknown(self):
        self.assertTrue(Robots('', 404).allowed('https://s/x'))
        with self.assertRaises(ValueError):
            Robots('', 503).allowed('https://s/x')
        self.assertFalse(Robots('', 429).known)

    def test_crawl_delay_and_sitemaps(self):
        r = Robots("User-agent: *\nCrawl-delay: 20\nSitemap: https://s/sm.xml\n")
        self.assertEqual(r.crawl_delay('bingbot'), (20.0, '*'))
        self.assertEqual(r.sitemaps, ['https://s/sm.xml'])


class BadSite(unittest.TestCase):
    """Every rule fires on bad.example, with the status its policy gives."""
    @classmethod
    def setUpClass(cls):
        cls.d, cls.R, cls.path = bad()

    def test_each_rule_status(self):
        for rid, want in BAD.items():
            self.assertEqual(self.R[rid]['status'], want, (rid, self.R[rid].get('why_not_measured'), self.R[rid]['examples']))
        for rid in LIMITS:
            self.assertEqual(self.R[rid]['status'], 'pass', rid)

    def test_the_right_urls(self):
        u = lambda rid: {x['url'].replace('https://bad.example', '') for x in self.R[rid]['affected_urls']}
        self.assertEqual(u('cr-noindex-in-sitemap'), {'/noidx-sm', '/blog/page/2/'})
        self.assertEqual(u('cr-sitemap-url-robots-blocked'), {'/', '/private/p'})
        self.assertEqual(u('cr-canonical-target-noindex'), {'/c1'})
        self.assertEqual(u('cr-canonical-target-robots-blocked'), {'/c2'})
        self.assertEqual(u('cr-canonical-loop'), {'/loop1', '/loop2'})
        self.assertEqual(u('cr-canonical-chain'), {'/chain1'})
        self.assertEqual(u('cr-reachable-only-through-noindex'), {'/iso1'})
        self.assertEqual(u('cr-hreflang-incoming-codes-disagree'), {'/es/'})
        self.assertEqual(u('cr-sitemap-url-canonicalised-away'), {'/canon-away', '/blog/page/2/'})
        self.assertEqual(u('cr-robots-blocks-css-js'), {'/assets/js/app.js'})
        self.assertEqual(u('cr-robots-blocks-images'), {'/images/blocked/x.jpg'})
        self.assertEqual(u('cr-sitemap-only-pages'), {'/orphan', '/blog/page/2/'})
        self.assertEqual({x['url'] for x in self.R['cr-sitemap-offsite-urls']['affected_urls']},
                         {'https://other.example/x', 'https://other.example/y'})

    def test_home_page_blocked_is_critical(self):
        r = self.R['cr-robots-blocked-page']
        self.assertEqual(r['severity'], 'critical')
        self.assertTrue(any('(the home page)' in x['note'] for x in r['affected_urls']))

    def test_noindexed_sources_are_not_judged(self):
        """A noindexed subdomain whose pages name a noindexed gallery as canonical
        is not a finding (the source page is not asking to be indexed)."""
        notes = json.dumps(self.R['cr-canonical-target-noindex']['affected_urls'])
        self.assertNotIn('/blog/page/2/', notes)

    def test_llms_txt_is_never_judged(self):
        # The operator-only ai-llms-txt names the file in its own catalog text and never reaches a client.
        self.assertNotIn('llms.txt', json.dumps({k: v for k, v in self.d.items() if k != 'rules'}))
        for r in self.d['rules']:
            if r.get('audience') == 'client' or r.get('category') == 'Crawlability':
                self.assertNotIn('llms.txt', json.dumps(r), r['id'])
            else:
                self.assertNotIn('llms.txt', json.dumps(r.get('affected_urls')), r['id'])

    def test_examples_are_capped_and_full_list_kept(self):
        for r in self.d['rules']:
            self.assertLessEqual(len(r['examples']), 20)
            self.assertEqual(len(r['affected_urls']), r['affected'])


class GoodSite(unittest.TestCase):
    def test_every_rule_passes(self):
        d, R, _ = good()
        for rid in BAD:
            self.assertEqual(R[rid]['status'], 'pass', (rid, R[rid].get('why_not_measured'), R[rid]['examples']))
        nm = [x['id'] for x in d['rules'] if x['status'] == 'not_measured' and x['category'] == 'Crawlability']
        self.assertEqual(nm, [], nm)                      # the other categories have their own fixtures


class Limits(unittest.TestCase):
    def test_over_and_near_the_limits(self):
        _, R, _ = run_rules('limits', os.path.join(FIX, 'limits-crawl.json'))
        for rid in LIMITS:
            self.assertEqual(R[rid]['status'], 'fail', rid)
            lv = {x['url'].rsplit('/', 1)[1]: x['level'] for x in R[rid]['affected_urls']}
            self.assertEqual(lv, {'sm1.xml': 'fail', 'sm2.xml': 'warn'}, rid)   # the index file is never judged

    def test_under_the_limits(self):
        _, R, _ = run_rules('limits-ok', os.path.join(FIX, 'limits-ok-crawl.json'))
        for rid in LIMITS:
            self.assertEqual(R[rid]['status'], 'pass', rid)


class NotMeasured(unittest.TestCase):
    NEEDS_NEW = {'cr-sitemap-offsite-urls', 'cr-noindex-in-sitemap', 'cr-robots-blocked-page',
                 'cr-sitemap-file-too-many-urls', 'cr-sitemap-file-too-big', 'cr-sitemap-duplicate-entries',
                 'cr-sitemap-only-pages', 'cr-indexable-page-missing-from-sitemap', 'cr-robots-blocks-css-js',
                 'cr-robots-blocks-images', 'cr-robots-crawl-delay-high', 'cr-robots-no-sitemap-line',
                 'cr-sitemap-lastmod-quality', 'cr-rel-next-prev-unparseable', 'cr-rel-next-prev-self',
                 'cr-rel-next-equals-prev', 'cr-paged-url-no-rel-tags', 'cr-sitemap-url-not-200',
                 'cr-sitemap-url-canonicalised-away', 'cr-sitemap-url-robots-blocked', 'cr-url-in-several-sitemaps',
                 'cr-canonical-target-robots-blocked', 'cr-hreflang-target-noindex', 'cr-hreflang-target-robots-blocked',
                 'cr-robots-blocked-page-has-hreflang-in', 'cr-hreflang-incoming-codes-disagree',
                 'cr-hreflang-no-return-link', 'cr-sitemap-lastmod-vs-schema-date'}

    def test_old_crawl_is_not_measured_never_pass(self):
        _, R, _ = run_rules('old', os.path.join(FIX, 'old-crawl.json'))
        for rid in self.NEEDS_NEW:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertTrue(R[rid]['why_not_measured'], rid)

    def test_robots_that_could_not_be_read(self):
        _, R, _ = run_rules('robots503', os.path.join(FIX, 'good-crawl.json'), '--robots',
                            os.path.join(FIX, 'robots-good.txt'), '--robots-status', '503',
                            '--sitemap', os.path.join(FIX, 'sitemap-good.xml'))
        for rid in ('cr-robots-blocked-page', 'cr-sitemap-url-robots-blocked', 'cr-robots-blocks-css-js'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('503', R[rid]['why_not_measured'])

    def test_capped_crawl_leaves_link_rules_not_measured(self):
        d = json.load(open(os.path.join(FIX, 'good-crawl.json')))
        d['stage_counters']['stage1.budget'] = 40
        p = os.path.join(OUT, 'capped-crawl.json')
        json.dump(d, open(p, 'w'))
        _, R, _ = run_rules('capped', p, '--robots', os.path.join(FIX, 'robots-good.txt'),
                            '--sitemap', os.path.join(FIX, 'sitemap-good.xml'))
        for rid in ('cr-sitemap-only-pages', 'cr-paged-url-no-anchor-links', 'cr-reachable-only-through-noindex'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)

    def test_unreadable_crawl_still_writes_rules_json(self):
        p = os.path.join(OUT, 'broken-crawl.json')
        open(p, 'w').write('{not json')
        d, R, _ = run_rules('broken', p)
        self.assertEqual(d['run_status'], 'not_measured')
        self.assertTrue(all(x['status'] == 'not_measured' for x in d['rules']))
        self.assertEqual(len(d['rules']), len(CATALOG))


class WholeCatalog(unittest.TestCase):
    def test_rules_do_not_change_each_other(self):
        """Rules share what they read through the context: a whole run must say what each category says on its own."""
        crawl = os.path.join(HERE, 'fixtures', 'rules', 'intl', 'bad-crawl.json')
        _, whole, _ = run_rules('whole', crawl)
        for c in dict.fromkeys(r.category for r in CATALOG):
            ids = [r.id for r in CATALOG if r.category == c]
            _, alone, _ = run_rules('alone', crawl, '--only', ','.join(ids))
            for i in ids:
                self.assertEqual({k: whole[i][k] for k in ('status', 'checked', 'affected', 'affected_urls')},
                                 {k: alone[i][k] for k in ('status', 'checked', 'affected', 'affected_urls')}, i)


class Severity(unittest.TestCase):
    def test_two_of_428_sitemap_urls_is_not_critical(self):
        """2 bad addresses in a sitemap of 428 are a low finding (a fixed severity once made them critical)."""
        rows, locs = [], []
        for i in range(428):
            u = f'https://big-sitemap.example/p{i}'
            locs.append(f'<url><loc>{u}</loc></url>')
            rows.append({'url': u, 'final_url': u, 'status': 200, 'redirected': False, 'content_type': 'text/html',
                         'noindex': i in (1, 2), 'canonical': u, 'internal_links': [{'href': f'https://big-sitemap.example/p{(i + 1) % 428}'}]})
        cp, sp = os.path.join(OUT, 'c25-crawl.json'), os.path.join(OUT, 'c25-sitemap.xml')
        json.dump({'site': 'big-sitemap.example', 'seed': 'https://big-sitemap.example/p0', 'pages': rows, 'extract_schema': 2}, open(cp, 'w'))
        open(sp, 'w').write('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(locs) + '</urlset>')
        _, R, _ = run_rules('c25', cp, '--sitemap', sp)
        r = R['cr-noindex-in-sitemap']
        self.assertEqual((r['status'], r['affected']), ('fail', 2))
        self.assertEqual(r['severity'], 'low')

    def test_share_scale_cap_and_warning_step(self):
        r = Rule(lambda c: None, id='t', category='x', name='n', max_severity='high')
        self.assertEqual(severity(r, 'fail', 0.6), 'high')
        self.assertEqual(severity(r, 'fail', 0.2), 'medium')
        self.assertEqual(severity(r, 'fail', 0.004), 'low')
        self.assertEqual(severity(r, 'warn', 0.6), 'medium')
        self.assertEqual(severity(r, 'fail', 0.004, serious=True), 'critical')
        self.assertIsNone(severity(r, 'pass', 0.0))
        low = Rule(lambda c: None, id='t2', category='x', name='n', max_severity='low')
        self.assertEqual(severity(low, 'fail', 1.0), 'low')


def run_c2f(self, case, rules_json, checks_log='', crawl=None):
    adir, rdir = os.path.join(OUT, 'c2f', case, 'audit'), os.path.join(OUT, 'c2f', case, 'reports')
    os.makedirs(adir, exist_ok=True); os.makedirs(rdir, exist_ok=True)
    for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
        open(os.path.join(adir, n), 'w').write(checks_log if n == 'checks.log' else '')
    crawl = crawl or json.load(open(os.path.join(FIX, 'bad-crawl.json')))
    json.dump(crawl, open(os.path.join(rdir, f'{case}-full.json'), 'w'))
    if rules_json:
        open(os.path.join(adir, 'rules.json'), 'w').write(open(rules_json).read())
    r = subprocess.run(['python3', os.path.join(ROOT, 'checks-to-findings.py'), case, adir, rdir],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
    self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])
    return (json.load(open(os.path.join(rdir, f'{case}-findings.json'))),
            json.load(open(os.path.join(rdir, f'{case}-operator-findings.json'))), r.stdout)


class Findings(unittest.TestCase):
    """checks-to-findings.py reads <case>/rules.json: one grouped finding per failing CLIENT rule that no
    existing check covers; operator rules go to the operator file only."""
    def c2f(self, case, rules_json, checks_log='', crawl=None):
        return run_c2f(self, case, rules_json, checks_log, crawl)

    def test_findings_from_rules(self):
        _, R, path = bad()
        f, op, log = self.c2f('rulesbad', path)
        mine = [x for x in f['findings'] if x.get('source') == 'rules.json']
        got = {x['rule_id'] for x in mine}
        want = {rid for rid, r in R.items() if r['status'] == 'fail' and r['audience'] == 'client' and not r['overlaps']}
        self.assertEqual(got, want)
        for x in mine:                                     # COUNTS rule: the list holds every counted item
            self.assertEqual(len(x['urls']), R[x['rule_id']]['affected'], x['title'])
            self.assertIn(x['severity'], ('critical', 'high', 'medium', 'low'))
        self.assertIn('robots.txt blocks Google from 2 of your pages, the home page included',
                      [x['title'] for x in mine])
        self.assertEqual([x['severity'] for x in mine if x['rule_id'] == 'cr-robots-blocked-page'], ['critical'])
        ops = {x['id'] for x in op['rules_operator']}
        self.assertEqual(ops, {rid for rid, r in R.items() if r['audience'] == 'operator' and r['status'] in ('fail', 'warn')})
        self.assertNotIn('rel=next', json.dumps(f))       # operator rules never reach the client sidecar
        left = {x['id'] for x in op['rules_left_to_existing_checks']}
        self.assertIn('cr-noindex-in-sitemap', left)        # check 17 ships these pages
        self.assertFalse(f.get('not_measured'))

    def test_rules_not_measured_is_declared(self):
        p = os.path.join(OUT, 'nm-rules.json')
        json.dump({'schema': 'rules.v1', 'run_status': 'not_measured', 'why': 'x', 'rules': []}, open(p, 'w'))
        f, _, _ = self.c2f('rulesnm', p)
        self.assertEqual([x['step'] for x in f['not_measured']], ['rules'])
        self.assertFalse([x for x in f['findings'] if x.get('source') == 'rules.json'])


def builder_crawl(path):
    """The bad-site fixture with the page fields the builder's own findings read (OG, headings, meta)."""
    d = json.load(open(os.path.join(FIX, 'bad-crawl.json')))
    for p in d['pages']:
        p.setdefault('open_graph', {}); p.setdefault('twitter', {}); p.setdefault('meta_description', 'd')
        p.setdefault('headings', {'h1': ['x']}); p.setdefault('heading_counts', {'h1': 1})
        p.setdefault('images_total', 0); p.setdefault('images_missing_alt', 0); p.setdefault('external_links', [])
    json.dump(d, open(path, 'w'))


class Builder(unittest.TestCase):
    def test_checklist_lists_client_rules_only(self):
        _, R, path = bad()
        case = os.path.join(OUT, 'builder', 'case')
        os.makedirs(case, exist_ok=True)
        rj = json.load(open(path))
        crawl = os.path.join(OUT, 'builder', 'bad-full.json')
        builder_crawl(crawl)
        rj['crawl'] = crawl
        json.dump(rj, open(os.path.join(case, 'rules.json'), 'w'))
        html = os.path.join(case, 'site-audit.html')
        r = subprocess.run(['node', os.path.join(ROOT, 'build-crawl-report.js'), crawl, html, 'Bad Example'],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        page = open(html).read()
        self.assertIn('Technical checklist', page)
        for rid, x in R.items():
            nm = x['name'].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
            if x['audience'] == 'client':
                self.assertIn(nm, page, rid)
            else:
                self.assertNotIn(nm, page, rid)
        self.assertIn('Problem found', page)

    def test_checklist_from_another_crawl_is_not_shown(self):
        _, _, path = bad()
        case = os.path.join(OUT, 'builder', 'case2')
        os.makedirs(case, exist_ok=True)
        rj = json.load(open(path)); rj['crawl'] = '/elsewhere/other-crawl.json'
        json.dump(rj, open(os.path.join(case, 'rules.json'), 'w'))
        crawl = os.path.join(OUT, 'builder', 'bad2-full.json')
        builder_crawl(crawl)
        r = subprocess.run(['node', os.path.join(ROOT, 'build-crawl-report.js'), crawl, os.path.join(case, 'site-audit.html'), 'X'],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn('Technical checklist', open(os.path.join(case, 'site-audit.html')).read())
        self.assertIn('not shown', r.stderr)


class Guards(unittest.TestCase):
    """One test per false positive or wrong severity the rules once gave."""

    @staticmethod
    def c25_crawl(n=428):
        rows = []
        for i in range(n):
            u = f'https://big-sitemap.example/p{i}'
            rows.append({'url': u, 'final_url': u, 'status': 200, 'redirected': False, 'content_type': 'text/html',
                         'noindex': False, 'canonical': u, 'title': 'T', 'internal_links': [{'href': 'https://big-sitemap.example/p0'}]})
        return {'site': 'big-sitemap.example', 'seed': 'https://big-sitemap.example/p0', 'pages': rows}

    # check 13 follows severity by share
    def test_1_check13_severity_by_share(self):
        log = open(os.path.join(FIX, 'big-sitemap-checks.log')).read()
        f, _, out = run_c2f(self, 'rev1', None, log, self.c25_crawl())
        c13 = [x for x in f['findings'] if 'sitemap' in x['title'].lower()]
        self.assertTrue(c13, [x['title'] for x in f['findings']])
        self.assertEqual({x['severity'] for x in c13}, {'low'}, out)
        # the meaning is kept: a sitemap listing another host than the main address is the whole sitemap
        host = log.replace('   🚩 2 sitemap URL(s) do NOT load', "   🚩 sitemap lists host ['x.example'] but the site/canonical host is big-sitemap.example (seed). ⚠️ 2 sitemap URL(s) do NOT load")
        f2, _, _ = run_c2f(self, 'rev1b', None, host, self.c25_crawl())
        self.assertIn('high', {x['severity'] for x in f2['findings'] if 'sitemap' in x['title'].lower()})

    # sitewide noindex and canonical to another site are always serious
    def test_2_sitewide_noindex_is_critical(self):
        _, R, path = run_rules('rev2', os.path.join(FIX, 'noidx-crawl.json'))
        self.assertEqual((R['cr-noindex-in-sitemap']['status'], R['cr-noindex-in-sitemap']['severity'],
                          R['cr-noindex-in-sitemap']['serious']), ('fail', 'critical', 'sitewide-noindex'))
        crawl = json.load(open(os.path.join(FIX, 'noidx-crawl.json')))
        log17 = ('17. NOINDEX INVENTORY\n   ⚠️ 3 crawled page(s) carry noindex — CONFIRM each group is deliberate:\n'
                 + ''.join(f"       {p['url']}\n" for p in crawl['pages'] if p.get('noindex')))
        f, _, _ = run_c2f(self, 'rev2', path, log17, crawl)
        c17 = [x for x in f['findings'] if 'asking Google not to show' in x['title']]
        self.assertEqual([x['severity'] for x in c17], ['critical'])

    def test_2_noindex_on_a_few_pages_stays_by_share(self):
        f, _, _ = run_c2f(self, 'rev2b', None, '17. NOINDEX INVENTORY\n   ⚠️ 1 crawled page(s) carry noindex\n'
                          '       https://bad.example/noidx-sm\n')
        self.assertEqual([x['severity'] for x in f['findings'] if 'asking Google not to show' in x['title']], ['medium'])

    def test_2_sitemap_page_canonical_to_another_site_is_critical(self):
        d = json.load(open(os.path.join(FIX, 'good-crawl.json')))
        d['pages'][1]['canonical'] = 'https://elsewhere.example/a/'
        p = os.path.join(OUT, 'rev2c-crawl.json'); json.dump(d, open(p, 'w'))
        _, R, _ = run_rules('rev2c', p, '--robots', os.path.join(FIX, 'robots-good.txt'),
                            '--sitemap', os.path.join(FIX, 'sitemap-good.xml'))
        r = R['cr-sitemap-url-canonicalised-away']
        self.assertEqual((r['severity'], r['serious']), ('critical', 'canonical-other-site'))
        self.assertEqual(r['affected_urls'][0]['covered_by'], '1')

    # no second finding for check 13's host mismatch ...
    def partial_rules(self):
        locs = [f'https://big-sitemap.example/p{i}' for i in range(300)] + [f'https://old.example/p{i}' for i in range(128)]
        sp = os.path.join(OUT, 'partial-sitemap.xml')
        open(sp, 'w').write('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                            + ''.join(f'<url><loc>{u}</loc></url>' for u in locs) + '</urlset>')
        cp = os.path.join(OUT, 'partial-crawl.json'); json.dump(self.c25_crawl(300), open(cp, 'w'))
        return run_rules('partial', cp, '--sitemap', sp)

    def test_3_offsite_sitemap_urls_left_to_check13_when_it_flagged(self):
        _, R, path = self.partial_rules()
        log = open(os.path.join(FIX, 'mixed-sitemap-checks.log')).read().replace(
            "   sitemap URLs: 428  ·  hosts in sitemap: {'big-sitemap.example': 300, 'old.example': 128}",
            "   sitemap URLs: 428  ·  hosts in sitemap: {'old.example': 428}\n   🚩 sitemap lists host ['old.example'] "
            "but the site/canonical host is big-sitemap.example (seed) — the sitemap contradicts your canonical choice.")
        f, _, _ = run_c2f(self, 'rev3', path, log, self.c25_crawl(300))
        self.assertNotIn('cr-sitemap-offsite-urls', {x.get('rule_id') for x in f['findings']})

    # ... a sitemap MIXING this site with another domain, which check 13 does not
    # flag, ships as the rule's own finding, severity by share (128 of 428 = 30% = medium)
    def test_3_mixed_sitemap_ships_from_the_rule(self):
        _, R, path = self.partial_rules()
        self.assertEqual((R['cr-sitemap-offsite-urls']['status'], R['cr-sitemap-offsite-urls']['affected']), ('fail', 128))
        log = open(os.path.join(FIX, 'mixed-sitemap-checks.log')).read()
        f, _, _ = run_c2f(self, 'rev3b', path, log, self.c25_crawl(300))
        x = [y for y in f['findings'] if y.get('rule_id') == 'cr-sitemap-offsite-urls']
        self.assertEqual(len(x), 1, [y['title'] for y in f['findings']])
        self.assertEqual((x[0]['severity'], len(x[0]['urls'])), ('medium', 128))
        self.assertEqual(x[0]['title'], 'Your sitemap lists 128 addresses on another website')

    # a sampled dead count is a share of the SAMPLE, not of the sitemap
    def test_1_sampled_check13_share(self):
        log = open(os.path.join(FIX, 'sampled-checks.log')).read()
        f, _, out = run_c2f(self, 'rev1s', None, log, self.c25_crawl())
        c13 = [x for x in f['findings'] if 'sitemap' in x['title'].lower()]
        self.assertEqual([x['severity'] for x in c13], ['high'], out)      # 30/40 x 3000 of 4000 = about 56%
        self.assertIn('estimated from a sample of 40', json.dumps(c13))

    # a robots.txt that answers 401/403 is UNKNOWN; a BOM before User-agent is read
    def test_4_robots_401_403_is_not_measured(self):
        _, R, _ = run_rules('rev4', os.path.join(FIX, 'waf403-crawl.json'))
        for rid in ('cr-robots-blocked-page', 'cr-robots-no-sitemap-line', 'cr-sitemap-url-robots-blocked',
                    'cr-robots-blocks-css-js', 'cr-robots-crawl-delay-high'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('403', R[rid]['why_not_measured'])
        self.assertFalse(Robots('', 401).known)
        self.assertTrue(Robots('', 410).known)

    def test_4_bom_robots_is_read(self):
        _, R, _ = run_rules('rev4b', os.path.join(FIX, 'noidx-bom-crawl.json'))
        self.assertEqual(R['cr-robots-blocked-page']['status'], 'fail')
        self.assertEqual(R['cr-robots-blocked-page']['severity'], 'critical')

    # a crawl that may have stopped at its limit never passes the link rules
    def test_5_capped_crawls(self):
        links = ('cr-sitemap-only-pages', 'cr-paged-url-no-anchor-links', 'cr-reachable-only-through-noindex')
        base = json.load(open(os.path.join(FIX, 'good-crawl.json')))
        cases = {'no-counters': lambda d: d.pop('stage_counters'),
                 'at-max': lambda d: d.update(max_pages=len(d['pages']), pages_crawled=len(d['pages'])),
                 'queued': lambda d: d['stage_counters'].update({'stage1.budget_queued': 12})}
        for name, fn in cases.items():
            d = json.loads(json.dumps(base)); fn(d)
            p = os.path.join(OUT, f'rev5-{name}.json'); json.dump(d, open(p, 'w'))
            _, R, _ = run_rules(f'rev5-{name}', p, '--robots', os.path.join(FIX, 'robots-good.txt'),
                                '--sitemap', os.path.join(FIX, 'sitemap-good.xml'))
            for rid in links:
                self.assertEqual(R[rid]['status'], 'not_measured', (name, rid))
        d = json.loads(json.dumps(base)); d.update(max_pages=500)
        p = os.path.join(OUT, 'rev5-under.json'); json.dump(d, open(p, 'w'))
        _, R, _ = run_rules('rev5-under', p, '--robots', os.path.join(FIX, 'robots-good.txt'),
                            '--sitemap', os.path.join(FIX, 'sitemap-good.xml'))
        self.assertEqual({R[r]['status'] for r in links}, {'pass'})

    # false positives
    def test_6_one_page_for_several_regions_is_not_a_conflict(self):
        _, R, _ = run_rules('rev6a', os.path.join(FIX, 'waf403-crawl.json'))
        self.assertEqual(R['cr-hreflang-incoming-codes-disagree']['status'], 'pass')

    def test_6_tracking_copies_with_a_canonical_are_not_isolated(self):
        d = json.load(open(os.path.join(FIX, 'bad-crawl.json')))
        u = 'https://bad.example/iso1?from=board'
        d['pages'].append({'url': u, 'final_url': u, 'status': 200, 'redirected': False, 'content_type': 'text/html',
                           'noindex': False, 'canonical': 'https://bad.example/iso1', 'internal_links': []})
        for p in d['pages']:
            if p['url'].endswith('/noidx-target'):
                p['internal_links'].append({'href': u})
        p = os.path.join(OUT, 'rev6b.json'); json.dump(d, open(p, 'w'))
        _, R, _ = run_rules('rev6b', p)
        urls = {x['url'] for x in R['cr-reachable-only-through-noindex']['affected_urls']}
        self.assertEqual(urls, {'https://bad.example/iso1'})

    def test_6_subdomain_canonicals_are_not_www_drift(self):
        d = json.load(open(os.path.join(FIX, 'good-crawl.json')))
        for p in d['pages']:                       # every main-host canonical with www., except /b/
            if p.get('canonical') and not p['url'].endswith('/b/'):
                p['canonical'] = p['canonical'].replace('://good.example', '://www.good.example')
        for i, u in enumerate(('https://careers.good.example/', 'https://careers.good.example/jobs/1/')):
            d['pages'].append({'url': u, 'final_url': u, 'status': 200, 'redirected': False, 'content_type': 'text/html',
                               'noindex': False, 'canonical': u, 'internal_links': []})
        p = os.path.join(OUT, 'rev6c.json'); json.dump(d, open(p, 'w'))
        _, R, _ = run_rules('rev6c', p)
        rows = R['cr-canonical-form-mixed']['affected_urls']
        self.assertEqual([x['url'] for x in rows], ['https://good.example/b/'])   # the real drift stays
        self.assertNotIn('careers', json.dumps(rows))
        self.assertNotIn('True', json.dumps(rows))
        self.assertIn('uses no www.; most canonicals use www.', rows[0]['note'])

    # item 7
    def test_7_pdf_without_length_is_not_measured(self):
        _, R, _ = run_rules('rev7a', os.path.join(FIX, 'waf403-crawl.json'))
        self.assertEqual(R['cr-linked-pdf-over-10mb']['status'], 'not_measured')

    def test_7_noindex_in_sitemap_left_to_check17(self):
        self.assertIn('check 17', by_id('cr-noindex-in-sitemap').overlaps)

    def test_7_canonical_failures_ship_redirects_left_to_2b_when_measured(self):
        self.assertFalse(by_id('cr-canonical-target-redirects').overlaps)
        _, R, path = bad()
        f, _, _ = run_c2f(self, 'rev7c', path, '2b. CANONICAL → REDIRECT (canonical URL is not a 200)\n'
                          '   🚩 1 page(s) declare a canonical that itself REDIRECTS (301).\n')
        x = [y for y in f['findings'] if y.get('rule_id') == 'cr-canonical-target-redirects']
        self.assertEqual(len(x), 1)
        self.assertEqual([u.split('  ')[0] for u in x[0]['urls']], ['https://bad.example/c4'])   # the 404 only
        self.assertTrue(x[0]['title'])
        f2, _, _ = run_c2f(self, 'rev7d', path, '2b. CANONICAL → REDIRECT (canonical URL is not a 200)\n'
                           '   UNKNOWN — host unreachable from here; canonical HTTP status not probed this run\n')
        x2 = [y for y in f2['findings'] if y.get('rule_id') == 'cr-canonical-target-redirects']
        self.assertEqual(len(x2[0]['urls']), 2)                    # 2b did not measure: the redirect ships too


# ---------------------------------------------------------------- full-extract.py capture (local server only)
PORT = None
SITEMAP = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           '<url><loc>{h}/</loc><lastmod>2026-11-01</lastmod></url><url><loc>{h}/p2</loc></url>'
           '<url><loc>{h}/p2</loc><lastmod>2026-11-02</lastmod></url></urlset>')
HOME = ('<!doctype html><html><head><title>Home</title><meta name="robots" content="index, follow">'
        '<meta name="googlebot" content="max-snippet:-1"><link rel="canonical" href="/"><link rel="canonical" href="/x">'
        '<link rel="next" href="/page/2/"><link rel="alternate" hreflang="es" href="/es/">'
        '<link rel="stylesheet" href="/s.css"><script src="/a.js"></script>'
        '<script type="application/ld+json">{"@type":"Article","dateModified":"2026-10-30"}</script></head>'
        '<body><h1>x</h1><img src="/i.jpg" alt=""><img src="data:x" data-src="/lazy.jpg" alt="">'
        '<a href="/p2">p2</a><a href="/doc.pdf">pdf</a></body></html>')


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def do_GET(self):
        h = f'http://127.0.0.1:{PORT}'
        body, ct = {'/': (HOME, 'text/html'), '/p2': ('<html><head><title>P2</title></head><body>p</body></html>', 'text/html'),
                    '/robots.txt': ('User-agent: *\nDisallow: /a.js\nCrawl-delay: 0\n', 'text/plain'),
                    '/sitemap.xml': (SITEMAP.format(h=h), 'application/xml'),
                    '/doc.pdf': ('%PDF-1.4 ' + 'x' * 500, 'application/pdf')}.get(self.path, ('nf', 'text/html'))
        b = body.encode()
        self.send_response(200 if self.path in ('/', '/p2', '/robots.txt', '/sitemap.xml', '/doc.pdf') else 404)
        self.send_header('Content-Type', ct); self.send_header('Content-Length', str(len(b))); self.end_headers()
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

    def test_new_fields_and_site_files(self):
        import crawl_io
        out = os.path.join(OUT, 'capture', 'cap-full.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        py = VPY if os.path.exists(VPY) else sys.executable
        r = subprocess.run([py, os.path.join(ROOT, 'full-extract.py'), f'http://127.0.0.1:{PORT}/', '--out', out, '--no-reuse'],
                           capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=240)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        d = crawl_io.load_crawl(out)
        self.assertGreaterEqual(d['extract_schema'], 2)
        self.assertEqual(d['robots_txt']['status'], 200)
        self.assertIn('Disallow: /a.js', d['robots_txt']['text'])
        f = [x for x in d['sitemaps']['files'] if x['url'].endswith('/sitemap.xml')][0]
        self.assertEqual((f['kind'], f['n_entries']), ('urlset', 3))          # the duplicate is kept
        ents = d['sitemaps']['entries'][f['url']]
        self.assertEqual([e[1] for e in ents], ['2026-11-01', None, '2026-11-02'])
        rows = {p['url'].split(str(PORT))[1]: p for p in d['pages']}
        h = rows['/']
        self.assertEqual(h['canonical'], '/')                                  # unchanged meaning: first, as written
        self.assertEqual(h['canonical_all'], ['/', '/x'])
        self.assertEqual([m['name'] for m in h['robots_meta_raw']], ['robots', 'googlebot'])
        self.assertEqual(h['rel_next'], ['/page/2/'])
        self.assertEqual(h['hreflang'], [{'lang': 'es', 'href': '/es/'}])
        self.assertEqual(h['jsonld_date_modified'], ['2026-10-30'])
        self.assertTrue(h['resources']['css'][0].endswith('/s.css'))
        self.assertTrue(h['resources']['js'][0].endswith('/a.js'))
        self.assertEqual([u.rsplit('/', 1)[1] for u in h['resources']['img']], ['i.jpg', 'lazy.jpg'])
        self.assertEqual(rows['/doc.pdf']['content_length'], '509')
        # and the rules read it: /a.js blocked by robots.txt
        _, R, _ = run_rules('capture', out)
        self.assertEqual(R['cr-robots-blocks-css-js']['status'], 'fail')
        self.assertEqual(R['cr-sitemap-duplicate-entries']['status'], 'warn')
        self.assertGreater(d['max_pages'], 1)

    def test_page_limit_is_recorded(self):
        """sitemap seeds still queued at the limit are counted (stage1.budget_queued), and
        --max is kept as max_pages, so the link rules are not measured on a capped crawl."""
        import crawl_io
        out = os.path.join(OUT, 'capture', 'cap1-full.json')
        py = VPY if os.path.exists(VPY) else sys.executable
        r = subprocess.run([py, os.path.join(ROOT, 'full-extract.py'), f'http://127.0.0.1:{PORT}/', '--max', '1', '--concurrency', '1',
                            '--out', out, '--no-reuse'], capture_output=True, text=True, env=ENV,
                           stdin=subprocess.DEVNULL, timeout=240)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        d = crawl_io.load_crawl(out)
        self.assertEqual(d['max_pages'], 1)
        self.assertGreater(d['stage_counters'].get('stage1.budget_queued', 0), 0)
        _, R, _ = run_rules('cap1', out)
        self.assertEqual(R['cr-sitemap-only-pages']['status'], 'not_measured')


if __name__ == '__main__':
    unittest.main(verbosity=1)
