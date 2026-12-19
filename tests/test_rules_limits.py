#!/usr/bin/env python3
"""robots.txt failing on every try is ALWAYS_SERIOUS "robots-error", and the edges of four other rules
(lk-onclick-navigation, hv-html-size, lk-link-to-slash-or-host-redirect, tc-refused-requests), with the findings
checks-to-findings.py ships for them.
Run: python3 -I tests/test_rules_limits.py

Fixtures: tests/fixtures/rules/limit-edges/*.json (hand-made crawl records, written by make-fixtures.py there). Small variants
are made here by changing a few fields. No network. Output (rules.json, findings) is overwritten under
tests/_out/rules/rules_limits/ (nothing deleted).
"""
import copy, json, os, re, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'limit-edges')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_limits')
sys.path.insert(0, ROOT)
from rules.catalog import by_id                            # noqa: E402
from rules.context import Ctx                              # noqa: E402
from rules.core import evaluate, ALWAYS_SERIOUS            # noqa: E402
from rules.technical import AUDIT_REFUSED_NOTE             # noqa: E402

B = 'https://c.example'
ENV = {k: v for k, v in os.environ.items() if not k.lower().endswith('_proxy')}
PRIVATE = re.compile(r'\bour tests?\b|\bn = 1\b', re.I)
MINE = ['tc-robots-txt-error-answer', 'tc-refused-requests', 'tc-slash-mixed-links', 'lk-onclick-navigation',
        'hv-html-size', 'lk-link-to-slash-or-host-redirect']


def load(name='site.json'):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def run(rid, crawl):
    return evaluate(by_id(rid), Ctx(crawl))


def lv(row):
    return {x['url'].replace(B, '') or '/': x['level'] for x in row['affected_urls']}


def robots(*statuses):
    d = load()
    d['robots_attempts'] = [{'status': s, 'at': f'2026-12-17T15:0{i}:{"00" if i % 2 == 0 else "30"}Z'}
                            for i, s in enumerate(statuses)]
    d['robots_txt']['status'] = statuses[-1]
    return d


def set_status(d, path, st):
    for p in d['pages']:
        if p['url'] == B + path:
            p['status'] = st
    return d


def save(d, name):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def rules_json(case, crawl, only):
    """rules/run.py on a fixture crawl -> the rules.json path (the way run-full-audit.sh step 2a makes it)."""
    out = os.path.join(OUT, f'{case}-rules.json')
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), save(crawl, f'{case}-crawl.json'),
                        '--out', out, '--only', only, '--no-lighthouse', '--no-render'],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    return out


def c2f(case, crawl, rules_path):
    """checks-to-findings.py on a fixture: audit dir and reports dir under OUT (never the defaults)."""
    adir, rdir = os.path.join(OUT, 'c2f', case, 'audit'), os.path.join(OUT, 'c2f', case, 'reports')
    os.makedirs(adir, exist_ok=True)
    os.makedirs(rdir, exist_ok=True)
    for n in ('checks.log', 'trace.log', 'hack.log', 'discovery.log', 'filterscan.log', 'render.log'):
        with open(os.path.join(adir, n), 'w') as f:
            f.write('')
    with open(os.path.join(rdir, f'{case}-full.json'), 'w') as f:
        json.dump(crawl, f)
    with open(rules_path) as a, open(os.path.join(adir, 'rules.json'), 'w') as b:
        b.write(a.read())
    r = subprocess.run(['python3', os.path.join(ROOT, 'checks-to-findings.py'), case, adir, rdir],
                       capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    with open(os.path.join(rdir, f'{case}-findings.json')) as f1, \
            open(os.path.join(rdir, f'{case}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2)


def setUpModule():
    os.makedirs(OUT, exist_ok=True)


# ===================================================================== robots.txt error, always serious
class RobotsError(unittest.TestCase):
    def test_condition_is_on_the_list(self):
        self.assertIn('robots-error', ALWAYS_SERIOUS)
        self.assertIn('every try', ALWAYS_SERIOUS['robots-error'])
        self.assertIn('whole site', ALWAYS_SERIOUS['robots-error'])

    def test_fail_every_try_503_is_critical(self):
        """/robots.txt always answers 503, every page 200."""
        row = run('tc-robots-txt-error-answer', robots(503, 503, 503))
        self.assertEqual((row['status'], row['severity'], row['serious']), ('fail', 'critical', 'robots-error'))
        self.assertEqual(row['affected_urls'][0]['serious'], 'robots-error')
        self.assertIn('every try failed', row['affected_urls'][0]['note'])

    def test_fail_every_try_429_is_critical(self):
        row = run('tc-robots-txt-error-answer', robots(429, 429, 429))
        self.assertEqual((row['status'], row['severity'], row['serious']), ('fail', 'critical', 'robots-error'))

    def test_mixed_5xx_and_429_every_try_is_critical(self):
        self.assertEqual(run('tc-robots-txt-error-answer', robots(503, 429, 500))['severity'], 'critical')

    def test_pass_200_or_404(self):
        """robots.txt 200, or 404 (no file)."""
        for st in (200, 404):
            row = run('tc-robots-txt-error-answer', robots(st))
            self.assertEqual((row['status'], row['serious']), ('pass', None), st)

    def test_one_failure_then_200_stays_warn(self):
        row = run('tc-robots-txt-error-answer', robots(503, 200))
        self.assertEqual((row['status'], row['severity'], row['serious']), ('warn', 'medium', None))

    def test_two_of_three_fail_but_not_serious(self):
        """A 200 among the tries: Google could read the file at times, so a problem (high), not always serious."""
        row = run('tc-robots-txt-error-answer', robots(503, 503, 200))
        self.assertEqual((row['status'], row['severity'], row['serious']), ('fail', 'high', None))

    def test_unanswered_try_is_not_every_try(self):
        row = run('tc-robots-txt-error-answer', robots(503, 503, None))
        self.assertEqual((row['status'], row['severity'], row['serious']), ('fail', 'high', None))
        self.assertEqual(run('tc-robots-txt-error-answer', robots(503, None, None))['status'], 'warn')

    def test_single_try_is_warn_not_serious(self):
        row = run('tc-robots-txt-error-answer', robots(503))
        self.assertEqual((row['status'], row['serious']), ('warn', None))

    def test_edge_audit_refused_never_serious(self):
        """The audit itself refused (home page 429 too): a warning for the operator, never critical."""
        d = robots(429, 429, 429)
        for path in ('/', '/a/', '/b/'):
            set_status(d, path, 429)
        row = run('tc-robots-txt-error-answer', d)
        self.assertEqual((row['status'], row['serious']), ('warn', None))
        self.assertNotEqual(row['severity'], 'critical')
        self.assertIn(AUDIT_REFUSED_NOTE, row['affected_urls'][0]['note'])
        self.assertNotIn('serious', row['affected_urls'][0])

    def test_half_the_pages_5xx_not_serious(self):
        d = set_status(set_status(robots(503, 503, 503), '/a/', 503), '/b/', 503)
        self.assertEqual(run('tc-robots-txt-error-answer', d)['serious'], None)

    def test_saved_crawl_not_measured(self):
        d = robots(503, 503, 503)
        del d['robots_attempts']
        self.assertEqual(run('tc-robots-txt-error-answer', d)['status'], 'not_measured')

    def test_rule_text(self):
        r = by_id('tc-robots-txt-error-answer')
        self.assertIn('Google stops crawling your whole site until it can read the file', r.why)
        self.assertIn('that is only a warning', r.false_positives)
        self.assertIn('always serious', r.checks)

    def test_checks_to_findings_ships_it_critical(self):
        d = robots(503, 503, 503)
        f, op = c2f('robots-503', d, rules_json('robots-503', d, 'tc-robots-txt-error-answer'))
        mine = [x for x in f['findings'] if x.get('rule_id') == 'tc-robots-txt-error-answer']
        self.assertEqual(len(mine), 1, f['findings'])
        self.assertEqual(mine[0]['severity'], 'critical')
        self.assertEqual(mine[0]['title'], 'Your robots.txt file answers with an error')
        self.assertEqual(f['findings'][0]['rule_id'], 'tc-robots-txt-error-answer')   # critical sorts first

    def test_checks_to_findings_refused_audit_not_shipped(self):
        d = robots(429, 429, 429)
        for path in ('/', '/a/', '/b/'):
            set_status(d, path, 429)
        f, _ = c2f('robots-refused', d, rules_json('robots-refused', d, 'tc-robots-txt-error-answer'))
        self.assertFalse([x for x in f['findings'] if x.get('rule_id') == 'tc-robots-txt-error-answer'])

    def test_checks_to_findings_two_of_three_ships_high(self):
        d = robots(503, 503, 200)
        f, _ = c2f('robots-2of3', d, rules_json('robots-2of3', d, 'tc-robots-txt-error-answer'))
        self.assertEqual([x['severity'] for x in f['findings'] if x.get('rule_id') == 'tc-robots-txt-error-answer'],
                         ['high'])


# ============================================================ lk-onclick-navigation
class ClickOnly(unittest.TestCase):
    def test_fail_button_only(self):
        row = run('lk-onclick-navigation', load('onclick-fail.json'))
        self.assertEqual(lv(row), {'/': 'fail'})
        self.assertIn('/services/roofing', row['affected_urls'][0]['note'])

    def test_pass_button_plus_plain_link(self):
        self.assertEqual(run('lk-onclick-navigation', load('onclick-pass.json'))['status'], 'pass')

    def test_edge_span_is_warn(self):
        self.assertEqual(lv(run('lk-onclick-navigation', load('onclick-edge.json'))), {'/': 'warn'})

    def test_capped_crawl_warns_only(self):
        d = load('onclick-fail.json')
        d['max_pages'], d['pages_crawled'] = 3, 3
        d['stage_counters'] = {'stage1.budget': 1}
        row = run('lk-onclick-navigation', d)
        self.assertEqual(lv(row), {'/': 'warn'})
        self.assertIn('page limit', row['affected_urls'][0]['note'])

    def test_more_controls_than_recorded_is_said(self):
        d = load('onclick-fail.json')
        d['pages'][0]['onclick_nav_n'] = 14
        self.assertIn('more click controls than the crawl recorded', run('lk-onclick-navigation', d)['note'])
        self.assertEqual(run('lk-onclick-navigation', load('onclick-fail.json'))['note'], '')

    def test_saved_crawl_not_measured(self):
        d = load('onclick-fail.json')
        for p in d['pages']:
            p.pop('click_attr_urls', None)
        self.assertEqual(run('lk-onclick-navigation', d)['status'], 'not_measured')


# ======================================================================== hv-html-size
class HtmlSize(unittest.TestCase):
    def test_fail_links_and_jsonld_past_the_cut(self):
        row = run('hv-html-size', load('size-fail.json'))
        self.assertEqual(lv(row), {'/big': 'fail'})
        note = row['affected_urls'][0]['note']
        self.assertIn('3 internal link(s)', note)
        self.assertIn('1 JSON-LD block(s)', note)

    def test_pass_40k(self):
        self.assertEqual(run('hv-html-size', load('size-pass.json'))['status'], 'pass')

    def test_edge_script_only_warn_and_headers_count(self):
        row = run('hv-html-size', load('size-edge.json'))
        self.assertEqual(lv(row), {'/script-tail': 'warn', '/hdr-edge': 'fail'})

    def test_band_1_5_to_2_mb_is_a_warning_alone(self):
        row = run('hv-html-size', load('size-band.json'))
        self.assertEqual((row['status'], lv(row)), ('warn', {'/near': 'warn'}))
        self.assertIn('1,600,300 bytes', row['affected_urls'][0]['note'])

    def test_band_never_listed_beside_a_fail(self):
        """A shipped finding lists every item (checks-to-findings.py): a page Google reads whole stays out of it."""
        d = load('size-fail.json')
        d['pages'] += [p for p in load('size-band.json')['pages'] if p['url'].endswith('/near')]
        row = run('hv-html-size', d)
        self.assertEqual(lv(row), {'/big': 'fail'})
        self.assertIn('1 more page(s) between 1,500,000 and 2,000,000 bytes', row['note'])

    def test_exactly_2_000_000_passes(self):
        d = load('size-band.json')
        d['pages'][-1].update(body_bytes=1_999_700, body_bytes_raw=1_999_700, header_bytes=300)
        self.assertEqual(lv(run('hv-html-size', d)), {'/near': 'warn'})      # in the band, not over
        d['pages'][-1].update(body_bytes=1_500_000, body_bytes_raw=1_499_700)
        self.assertEqual(run('hv-html-size', d)['status'], 'pass')            # 1,500,000 total: not above it

    def test_saved_crawl_not_measured(self):
        d = load('size-fail.json')
        for p in d['pages']:
            p.pop('header_bytes', None)
        self.assertEqual(run('hv-html-size', d)['status'], 'not_measured')


# ============================================ lk-link-to-slash-or-host-redirect
class SlashOrHost(unittest.TestCase):
    def test_fail_template_link_10_times(self):
        row = run('lk-link-to-slash-or-host-redirect', load('slash-fail.json'))
        self.assertEqual(lv(row), {'/about': 'fail'})
        self.assertIn('slash added', row['affected_urls'][0]['note'])

    def test_warn_under_10_links(self):
        d = load('slash-fail.json')
        for p in d['pages'][3:10]:
            p['internal_links'] = [l for l in p['internal_links'] if not l['href'].endswith('/about')]
        self.assertEqual(lv(run('lk-link-to-slash-or-host-redirect', d)), {'/about': 'warn'})

    def test_pass_links_the_answering_form(self):
        self.assertEqual(run('lk-link-to-slash-or-host-redirect', load('slash-pass.json'))['status'], 'pass')

    def test_edge_no_hop_not_counted(self):
        self.assertEqual(run('lk-link-to-slash-or-host-redirect', load('slash-edge.json'))['status'], 'pass')

    def test_slash_mixed_text_points_here(self):
        self.assertIn('lk-link-to-slash-or-host-redirect', by_id('tc-slash-mixed-links').false_positives)


# ============================================================== tc-refused-requests
class HostRefuses(unittest.TestCase):
    def test_operator_only_by_decision_2(self):
        r = by_id('tc-refused-requests')
        self.assertEqual(r.audience, 'operator')
        self.assertFalse(r.client_title)
        self.assertNotIn('pending', r.false_positives)
        self.assertIn('only when the client gives access', r.false_positives)

    def test_fail_case_home_refused_is_an_operator_warning(self):
        d = set_status(load(), '/', 429)
        row = run('tc-refused-requests', d)
        self.assertEqual(lv(row), {'/': 'warn'})

    def test_pass_all_200(self):
        self.assertEqual(run('tc-refused-requests', load())['status'], 'pass')

    def test_edge_one_inner_page_note_only(self):
        row = run('tc-refused-requests', set_status(load(), '/a/', 429))
        self.assertEqual(row['status'], 'pass')
        self.assertIn('not repeated', row['note'])

    def test_never_a_client_finding(self):
        d = load()
        for path in ('/', '/a/', '/b/'):
            set_status(d, path, 403)
        f, op = c2f('refused', d, rules_json('refused', d, 'tc-refused-requests'))
        self.assertFalse([x for x in f['findings'] if x.get('rule_id') == 'tc-refused-requests'])
        self.assertIn('tc-refused-requests', {x['id'] for x in op['rules_operator']})


# ============================================================================================ public text
class PublicText(unittest.TestCase):
    def test_public_wording(self):
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            o = json.load(f)
        pats = [x['re'] for x in o['page_forbidden'] + o['finding_forbidden']]
        texts = [ALWAYS_SERIOUS['robots-error']]
        for rid in MINE:
            r = by_id(rid)
            texts += [r.name, r.checks, r.why, r.fix, r.false_positives or ''] + list(r.client_title or ())
        for t in texts:
            self.assertIsNone(PRIVATE.search(t), t)
            for p in pats:
                self.assertIsNone(re.search(p, t, re.I), (p, t))

    def test_rules_md_regenerated(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        self.assertIn('Google stops crawling your whole site until it can read the file', md)
        self.assertIn('between 1,500,000 and 2,000,000 bytes', md)


if __name__ == '__main__':
    unittest.main(verbosity=1)
