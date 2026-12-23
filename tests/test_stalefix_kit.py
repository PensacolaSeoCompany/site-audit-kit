#!/usr/bin/env python3
"""Four report rules, checked end to end. Run: python3 tests/test_stalefix_kit.py

1. A site's own Review markup is not a finding: check 16 does not flag it, a checks.log written by an older version
   builds no finding from it, and the publish gate refuses the wording. The same holds for its own star rating.
   A real conflict (two unlinked business nodes with different names) is still flagged.
2. The tracking check (check 18) prints no legal claim and never makes a run critical. Its findings stay in the
   operator file, as before, and are never critical.
3. Two <title> elements or two meta descriptions on a page are allowed: the two catalog rules are operator notes and
   the publish gate refuses the wording. A page with no title is still a fair finding.
4. The retired wording is gone from the code, the gate file and the two agent documents.

Every fixture is synthetic: hosts end in .test (they never resolve) and no request leaves the machine, because the
audit-checks.py runs here get their pages from a table in this file, not from a server. Writes only under
tests/_out/stalefix-kit/."""
import glob, json, os, re, shutil, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, '_out', 'stalefix-kit')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
GATE = os.path.join(ROOT, 'publish-run.sh')
sys.path.insert(0, ROOT)

ENV = {k: v for k, v in os.environ.items()
       if k not in ('CRAWL_PROXY', 'CRAWL_CURL', 'CRAWL_CURL_SSH', 'http_proxy', 'https_proxy', 'HTTP_PROXY',
                    'HTTPS_PROXY', 'SERPAPI_KEY', 'SERP_API_KEY', 'GBP_FTID')}
ENV['NO_PROXY'] = ENV['no_proxy'] = '127.0.0.1,localhost'

# The retired wording, built from parts so that this file itself never holds it.
SELF = 'self-' + 'serving'
WROTE = 'wrote about ' + 'itself'
STARS_CLAIM = 'ineligible for ' + 'rich'
LEGAL = re.compile('|'.join(['CI' + 'PA', 'Cal' + 'OPPA', 'GD' + 'PR', 'penal ' + 'code', 'demand[- ]' + 'letters?',
                             r'5,0' + r'00', 'law' + 'suit', 'plain' + 'tiffs?', 'law ' + 'firms?',
                             'legal ' + 'exposure', 'these ' + 'letters']), re.I)

# audit-checks.py with every request answered from a table: {address: html}. An address not in the table fails like
# a host that does not answer.
DRIVER = r'''
import sys, json, io, runpy, email.message, urllib.request, urllib.response, urllib.error
pages = json.load(open(sys.argv[1])); tool = sys.argv[3]
def fake(req, *a, **k):
    u = req.full_url if hasattr(req, 'full_url') else str(req)
    if u in pages:
        m = email.message.Message(); m['Content-Type'] = 'text/html; charset=utf-8'
        return urllib.response.addinfourl(io.BytesIO(pages[u].encode()), m, u, 200)
    raise urllib.error.URLError('fixture: no such address ' + u)
urllib.request.urlopen = fake
urllib.request.OpenerDirector.open = lambda self, req, *a, **k: fake(req)
sys.argv = [tool, sys.argv[2]]
runpy.run_path(tool, run_name='__main__')
'''

PATHS = ['', 'drains', 'heaters', 'leaks', 'about', 'contact', 'areas', 'prices']
NODE = {'@context': 'https://schema.org', '@type': 'Plumber', 'name': 'Example Plumbing',
        'telephone': '+1-555-555-0100',
        'address': {'@type': 'PostalAddress', 'streetAddress': '1 Main St', 'addressLocality': 'Springfield'}}
OWN_REVIEWS = dict(NODE, aggregateRating={'@type': 'AggregateRating', 'ratingValue': '5', 'reviewCount': '2'},
                   review=[{'@type': 'Review', 'author': {'@type': 'Person', 'name': 'A. Customer'},
                            'reviewBody': 'Fast and tidy.'},
                           {'@type': 'Review', 'author': {'@type': 'Person', 'name': 'B. Customer'},
                            'reviewBody': 'On time.'}])
SECOND = dict(NODE, name='Springfield Drain Experts')          # a second node, another name, no link between them
PIXEL = '<script src="https://connect.facebook.net/en_US/fbevents.js"></script>'


def html(nodes, head=''):
    ld = ''.join(f'<script type="application/ld+json">{json.dumps(n)}</script>' for n in nodes)
    return ('<!doctype html><html lang="en"><head><title>Example Plumbing in Springfield</title>' + ld + head +
            '</head><body><h1>Example Plumbing</h1><p>Call <a href="tel:+15555550100">555-555-0100</a></p>'
            '<form action="/contact"><input name=q></form><img src="/a.jpg" alt="van">'
            '<a href="/privacy">Privacy</a></body></html>')


def crawl(host):
    urls = [f'https://{host}/{p}' for p in PATHS]
    rows = [{'url': u, 'final_url': u, 'status': 200, 'redirected': False, 'content_type': 'text/html; charset=utf-8',
             'indexable': True, 'title': 'Page ' + u, 'meta_description': 'About ' + u, 'meta_robots': '',
             'canonical': u, 'word_count': 300, 'heading_counts': {'h1': 1}, 'headings': {'h1': ['Page ' + u]},
             'internal_links': [{'href': x, 'anchor': 'go'} for x in urls], 'external_links': [],
             'jsonld_types': ['Plumber']} for u in urls]
    return {'site': host, 'seed': f'https://{host}/', 'pages': rows}


def case(name, crawl_):
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    for f in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log',
              'cms-deepdive.log'):
        with open(os.path.join(d, f), 'w') as fh:
            fh.write('')
    for f, empty in (('rules.json', {'schema': 'rules.v1', 'run_status': 'ok', 'rules': []}),
                     (f'{name}-trapscan.json', {})):
        with open(os.path.join(d, f), 'w') as fh:
            json.dump(empty, fh)
    with open(os.path.join(d, f'{name}-full.json'), 'w') as fh:
        json.dump(crawl_, fh)
    return d


def start_checks(name, page):
    """Start audit-checks.py on a crawl of <name>.test whose every page is <page>. Returns the process."""
    host = f'{name}.test'
    c = crawl(host)
    d = case(name, c)
    with open(os.path.join(d, 'pages.json'), 'w') as fh:
        json.dump({r['url']: page for r in c['pages']}, fh)
    drv = os.path.join(OUT, 'driver.py')
    return subprocess.Popen([PY, '-u', drv, os.path.join(d, 'pages.json'), os.path.join(d, f'{name}-full.json'),
                             os.path.join(ROOT, 'audit-checks.py')], env=ENV, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL)


def findings(name, checks='', **files):
    """checks-to-findings.py on the case folder <name> -> (client sidecar, operator file)."""
    d = case(name, crawl(f'{name}.test'))
    files['checks'] = checks
    for k, v in files.items():
        with open(os.path.join(d, k + '.log'), 'w') as fh:
            fh.write(v)
    r = subprocess.run([PY, os.path.join(ROOT, 'checks-to-findings.py'), name, d, d], env=ENV, capture_output=True,
                       text=True, stdin=subprocess.DEVNULL, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(os.path.join(d, f'{name}-findings.json')) as f1, open(os.path.join(d, f'{name}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2)


def section(log, num):
    m = re.search(rf'(?ms)^{re.escape(num)}\.\s.*?(?=^\d+b?\.\s|^=== |\Z)', log)
    return m.group(0) if m else ''


def text_of(f):
    return ' '.join(str(f.get(k) or '') for k in ('title', 'detail', 'why', 'fix', 'youll_see', 'see_it'))


RUNS = {}


def setUpModule():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    with open(os.path.join(OUT, 'driver.py'), 'w') as fh:
        fh.write(DRIVER)
    procs = {'ownreviews': start_checks('ownreviews', html([OWN_REVIEWS])),
             'twonames': start_checks('twonames', html([NODE, SECOND])),
             'pixel': start_checks('pixel', html([NODE], head=PIXEL)),
             'plain': start_checks('plain', html([NODE]))}
    for k, p in procs.items():
        out, err = p.communicate(timeout=400)
        assert 'Traceback' not in err, err[-3000:]
        RUNS[k] = (p.returncode, out)


# The lines an older audit-checks.py printed for the two retired issues (old checks.log files still hold them).
OLD_REVIEW = (f"     - 5 self-authored Review node(s) embedded in the business's own markup — same {SELF}-review "
              "rule: Google shows no rich results for a business reviewing itself, and hand-picked 5-star reviews in "
              "code read as astroturf if inspected")
OLD_RATING = ("     - self-authored aggregateRating (5/5) on the business's own node — Google shows no star-rating "
              "rich results for it")
OLD_NAMES = ("     - conflicting business NAMES across schema nodes, with no @id/founder/employee/worksFor link "
             "declaring how they relate: 'Example Plumbing' vs 'Springfield Drain Experts'")
ADVICE = ("      Google gets two versions of who/where the business is and picks one\n"
          "      (or neither). FIX: keep ONE description of the business.")


def old16(*issues, advice=''):
    return ("16. STRUCTURED-DATA CONSISTENCY (homepage)\n"
            f"   🚩 {len(issues)} STRUCTURED-DATA CONFLICT(S):\n" + '\n'.join(issues) + '\n' + advice + "\n\n"
            "17. NOINDEX INVENTORY\n   ok\n")


REVIEW_WORDS = re.compile(r'review|star rating|aggregateRating|rich results|astroturf', re.I)


class OwnReviewMarkup(unittest.TestCase):
    def test_check16_does_not_flag_it(self):
        rc, out = RUNS['ownreviews']
        s16 = section(out, '16')
        self.assertIn('STRUCTURED-DATA CONSISTENCY', s16)                # the check ran
        self.assertNotIn('🚩', s16, s16)
        self.assertNotRegex(s16, REVIEW_WORDS)
        self.assertEqual(rc, 0, out[-1500:])                             # nothing else fired on this fixture
        side, op = findings('ownreviews', checks=out)
        every = side['findings'] + op['operator_only']
        self.assertEqual([f['title'] for f in every if REVIEW_WORDS.search(text_of(f))], [])
        self.assertEqual([f['title'] for f in every if re.search(r'business (card|details)|conflicting', text_of(f))], [])

    def test_two_unlinked_names_still_flag(self):
        rc, out = RUNS['twonames']
        s16 = section(out, '16')
        self.assertIn('🚩', s16, s16)
        self.assertIn('conflicting business NAMES', s16)
        self.assertEqual(rc, 2)
        side, _ = findings('twonames', checks=out)
        self.assertIn('Your website gives Google two conflicting descriptions of your business',
                      [f['title'] for f in side['findings']])

    def test_old_log_with_only_the_retired_lines_builds_no_finding(self):
        for name, issues in (('old-review', [OLD_REVIEW]), ('old-rating', [OLD_RATING]),
                             ('old-both', [OLD_REVIEW, OLD_RATING])):
            side, op = findings(name, checks=old16(*issues))
            every = side['findings'] + op['operator_only']
            self.assertEqual([f['title'] for f in every if REVIEW_WORDS.search(text_of(f))], [], name)
            self.assertEqual([f['title'] for f in every if re.search(r'business (card|details)|conflicting', text_of(f))],
                             [], name)

    def test_old_log_keeps_the_real_conflict_without_the_retired_text(self):
        side, _ = findings('old-mixed', checks=old16(OLD_NAMES, OLD_REVIEW, OLD_RATING, advice=ADVICE))
        got = [f for f in side['findings'] if 'conflicting descriptions' in f['title']]
        self.assertEqual(len(got), 1, [f['title'] for f in side['findings']])
        self.assertIn('Springfield Drain Experts', text_of(got[0]))
        self.assertNotRegex(text_of(got[0]), REVIEW_WORDS)
        self.assertEqual([f['title'] for f in side['findings'] if REVIEW_WORDS.search(text_of(f))], [])

    def test_no_title_row_for_it(self):
        with open(os.path.join(ROOT, 'checks-to-findings.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertNotIn('publishes reviews', src)


class TrackingCheck(unittest.TestCase):
    def test_a_run_where_only_the_tracking_check_fires_is_not_critical(self):
        rc0, plain = RUNS['plain']
        rc, out = RUNS['pixel']
        self.assertEqual(rc0, 0, plain[-1500:])                          # the control: same site, no tracker
        s18 = section(out, '18')
        self.assertIn('NO CONSENT MANAGER', s18, s18)                    # the tracking check did fire
        self.assertIn('Meta (Facebook) Pixel', s18)
        self.assertNotIn('🚩', out, [l for l in out.splitlines() if '🚩' in l])
        self.assertEqual(rc, 0, out[-1500:])
        self.assertIn('no critical', out.strip().splitlines()[-1])

    def test_its_output_holds_no_legal_claim(self):
        for k in ('pixel', 'plain'):
            self.assertEqual(LEGAL.findall(RUNS[k][1]), [], k)

    def test_its_finding_is_operator_only_never_critical_and_makes_no_legal_claim(self):
        side, op = findings('pixel', checks=RUNS['pixel'][1])
        self.assertEqual([f['title'] for f in side['findings'] if re.search('consent|tracker', text_of(f), re.I)], [])
        got = [f for f in op['operator_only'] if 'before visitors can consent' in f['title']]
        self.assertEqual(len(got), 1, op['operator_only'])
        self.assertEqual(got[0]['severity'], 'medium')
        self.assertIn('Meta (Facebook) Pixel', got[0]['detail'])
        self.assertIn('no consent tool anywhere', got[0]['detail'])
        self.assertEqual(LEGAL.findall(text_of(got[0])), [])

    OLD18 = ("18. PRE-CONSENT TRACKING EXPOSURE\n"
             "   - Meta (Facebook) Pixel — matched `connect.facebook.net` (on 1 of 1 pages checked live; 8 crawled)\n"
             "   🚩 1 TRACKER(S) IN THE PAGE HTML WITH NO CONSENT MANAGER DETECTED — they fire unconditionally, on "
             "first paint, before any consent.\n"
             "      FIX: remove every tracker no active campaign still uses.\n"
             "   🚩 AND the site has NO PRIVACY POLICY at all (common paths 404, no\n"
             "      footer link) — visitor data is being collected with zero disclosure.\n\n"
             "20. BRAND TRANSITION / PREVIOUS-DOMAIN EQUITY\n   ok\n")

    def test_an_older_log_gives_the_same_operator_finding(self):
        side, op = findings('old-pixel', checks=self.OLD18)
        self.assertEqual([f['title'] for f in side['findings'] if re.search('consent|tracker', text_of(f), re.I)], [])
        got = [f for f in op['operator_only'] if 'before visitors can consent' in f['title']]
        self.assertEqual(len(got), 1, op['operator_only'])
        self.assertEqual(got[0]['severity'], 'medium')
        self.assertIn('NO privacy policy', got[0]['detail'])
        self.assertEqual(LEGAL.findall(text_of(got[0])), [])

    PIXEL_LOG = ("🚩 2 TRACKING SERVICE(S) contacted before any interaction\n"
                 "   - Google Analytics 4 — 3 request(s)\n   - Microsoft Clarity — 2 request(s)\n")

    def test_what_the_browser_saw_is_operator_only_and_never_critical(self):
        # the page's own code shows no tracker (check 18 says ok), the live capture saw two
        for name, checks in (('live-ok', "18. PRE-CONSENT TRACKING EXPOSURE\n   ok — no ad/analytics tracker signatures "
                                         "in the page HTML (8 live pages checked)\n"),
                             ('live-nosection', '')):
            side, op = findings(name, checks=checks, pixel=self.PIXEL_LOG)
            self.assertEqual([f['title'] for f in side['findings'] if re.search('consent|tracker', text_of(f), re.I)],
                             [], name)
            got = [f for f in op['operator_only'] if 'before visitors can consent' in f['title']]
            self.assertEqual(len(got), 1, (name, op['operator_only']))
            self.assertEqual(got[0]['severity'], 'medium', name)
            self.assertIn('Microsoft Clarity', got[0]['detail'], name)
            self.assertEqual(LEGAL.findall(text_of(got[0])), [], name)


class TwoTitles(unittest.TestCase):
    def test_the_two_rules_are_operator_notes(self):
        from rules.catalog import CATALOG
        by = {r.id: r for r in CATALOG}
        for rid in ('hv-title-several', 'hv-description-several'):
            self.assertEqual(by[rid].audience, 'operator', rid)
            self.assertFalse(by[rid].client_title, rid)
            self.assertNotRegex(by[rid].fix, r'(?i)\bleave one\b', rid)
        self.assertEqual(by['hv-title-outside-head'].audience, 'client')        # the neighbour rule is untouched

    def test_rules_md_is_what_the_generator_writes(self):
        from rules.doc import markdown
        with open(os.path.join(ROOT, 'RULES.md'), encoding='utf-8') as fh:
            self.assertEqual(fh.read(), markdown(), 'RULES.md is stale: python3 -I rules/doc.py RULES.md')


def page(findings_html):
    return f'<!doctype html><html><body>{findings_html}<p>plain text</p></body></html>'


class Gate(unittest.TestCase):
    """publish-run.sh with its folders redirected into tests/_out/ (the way tests/test_publish_gate.py does it)."""
    def setUp(self):
        if 'kit-paths.sh' not in open(GATE).read():
            self.fail('publish-run.sh does not take its folders from kit-paths.sh; refusing to run')
        g = os.path.join(OUT, 'gate')
        shutil.rmtree(g, ignore_errors=True)
        self.web, self.case, self.work, self.rep = (os.path.join(g, d) for d in ('web', 'case', 'work', 'crawl'))
        for d in (self.web, self.case, self.work, self.rep):
            os.makedirs(d)
        self.env = dict(os.environ, REPORTS_DIR=self.web, CASES_DIR=self.case, KIT_WORK=self.work, CRAWL_DIR=self.rep)
        for k in ('PUBLISH_DOMAIN', 'PUBLISH_REASON', 'PUBLISH_BACKUP_DIR', 'KIT_RULES'):
            self.env.pop(k, None)

    def gate(self, findings_html):
        d = os.path.join(self.case, 'acme')
        os.makedirs(d, exist_ok=True)
        src = os.path.join(d, 'site-audit.html')
        with open(src, 'w') as fh:
            fh.write(page(findings_html))
        with open(os.path.join(d, 'run1.log'), 'w') as fh:
            fh.write('ALL STEPS COMPLETE\n')
        for p in (os.path.join(d, 'findings-verified.json'), os.path.join(self.rep, 'acme-findings.json')):
            with open(p, 'w') as fh:
                json.dump({'findings': []}, fh)
        r = subprocess.run(['bash', GATE, 'acme', 'report', src], env=self.env, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout + r.stderr

    def test_the_gate_file_holds_the_rules(self):
        with open(os.path.join(ROOT, 'report-rules.json')) as fh:
            rules = json.load(fh)
        self.assertEqual([r['id'] for r in rules['page_forbidden']], ['consent-finding'])
        self.assertEqual([r['id'] for r in rules['finding_forbidden']],
                         ['title-meta-length', 'self-rating-schema', 'self-review-schema', 'llms-txt-in-sitemap',
                          'multiple-h1', 'two-titles'])

    def test_refuses_a_finding_about_the_sites_own_reviews(self):
        for t in (f'<span class=ft>Your website publishes reviews it {WROTE}</span>',
                  '<div class=wbody>The page carries 5 self-authored reviews in its code.</div>',
                  '<div class=wbody>These are reviews written by the business about itself.</div>'):
            rc, out = self.gate(t)
            self.assertEqual(rc, 3, t)
            self.assertIn('self-review-schema', out, t)

    def test_other_review_findings_are_fine(self):
        for t in ('<span class=ft>The reviews page answers with an error</span>',
                  '<div class=wbody>12 links to the reviews page lead to a page that is gone.</div>'):
            self.assertEqual(self.gate(t)[0], 0, t)

    def test_refuses_a_two_titles_finding(self):
        for t in ('<span class=ft>3 pages have more than one title tag</span>',
                  '<span class=ft>1 page has more than one meta description</span>',
                  '<div class=wbody>Leave one &lt;title&gt; in the head.</div>',
                  '<div class=wbody>Every page should keep one meta description.</div>'):
            rc, out = self.gate(t)
            self.assertEqual(rc, 3, t)
            self.assertIn('two-titles', out, t)

    def test_missing_title_findings_are_fine(self):
        for t in ('<span class=ft>4 pages have no title</span>',
                  '<span class=ft>2 pages share one title with other pages</span>',
                  '<div class=wbody>Give each page below its own short title and its own meta description.</div>'):
            self.assertEqual(self.gate(t)[0], 0, t)


class Wording(unittest.TestCase):
    FILES = ['audit-checks.py', 'checks-to-findings.py', 'SKILL.md', 'VERIFY-AGENT-BRIEF.md', 'RULES.md']

    def texts(self):
        for f in self.FILES + [os.path.relpath(p, ROOT) for p in sorted(glob.glob(os.path.join(ROOT, 'rules', '*.py')))]:
            with open(os.path.join(ROOT, f), encoding='utf-8') as fh:
                yield f, fh.read()

    def test_the_star_rating_claim_is_stated_nowhere(self):
        for f, t in self.texts():
            self.assertNotIn(STARS_CLAIM, t.lower(), f)
            self.assertNotRegex(t, r'(?i)aggregateRating[^\n]{0,80}since ' + '2019', f)

    def test_no_review_flag_wording(self):
        for f, t in self.texts():
            self.assertNotIn(WROTE, t, f)
            self.assertNotIn(SELF, t, f)

    def test_no_legal_claim_about_tracking(self):
        claim = re.compile('|'.join(['CI' + 'PA', 'Cal' + 'OPPA', 'penal ' + 'code', 'demand[- ]' + 'letter',
                                     r'\$5,0' + '00']), re.I)
        for f, t in self.texts():
            self.assertEqual(claim.findall(t), [], f)

    def test_the_live_tracker_check_states_no_legal_claim(self):
        claim = re.compile('|'.join(['CI' + 'PA', 'Cal' + 'OPPA', 'GD' + 'PR', 'penal ' + 'code', 'demand[- ]' + 'letter',
                                     'law' + 'suit', 'liti' + 'gation', '5,0' + '00']), re.I)
        with open(os.path.join(ROOT, 'pixel-consent-check.py'), encoding='utf-8') as fh:
            t = fh.read()
        self.assertEqual(claim.findall(t), [])
        self.assertIn('Exit 2 if any URL contacted a tracking host pre-consent.', t)
        self.assertIn('sys.exit(2 if any_fired else 0)', t)

    def test_the_documents_do_not_call_them_problems(self):
        for f in ('SKILL.md', 'VERIFY-AGENT-BRIEF.md'):
            with open(os.path.join(ROOT, f), encoding='utf-8') as fh:
                t = fh.read()
            self.assertRegex(t, r'(?i)own review markup', f)
            self.assertRegex(t, r'(?i)two title', f)


if __name__ == '__main__':
    unittest.main(verbosity=1)
