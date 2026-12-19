#!/usr/bin/env python3
"""Internationalization (rules/i18n.py), Social (rules/social.py), E-E-A-T (rules/eeat.py) and AI/GEO Readiness
(rules/geo.py) rules, their shared helpers (rules/sitepages.py), the extract schema 8 fields of full-extract.py, the
client findings (checks-to-findings.py) and the checklist (build-crawl-report.js).
Run: python3 -I tests/test_rules_i18n_social_geo.py

Fixtures (hand-made, tests/fixtures/rules/intl/, written by make-fixtures.py there):
  good-crawl.json   intlgood.example: every rule here passes (ee-ymyl-topics lists its one money page: a note)
  bad-crawl.json    intlbad.example: every rule here fails or warns, one page per case
The capture test crawls a local server only (127.0.0.1).
Output files are overwritten under tests/_out/rules/rules_i18n_social_geo/ (nothing deleted).
"""
import copy, http.server, json, os, re, socketserver, subprocess, sys, threading, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
FIX = os.path.join(HERE, 'fixtures', 'rules', 'intl')
OUT = os.path.join(HERE, '_out', 'rules', 'rules_i18n_social_geo')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
sys.path.insert(0, ROOT)
from rules.catalog import CATALOG, POINTERS, by_id, title      # noqa: E402
from rules import i18n as I                                    # noqa: E402

ENV = {k: v for k, v in os.environ.items() if k not in ('CRAWL_CURL', 'CRAWL_PROXY', 'CRAWL_CURL_SSH', 'CRAWL_DELAY',
                                                         'CHECK_IMAGES', 'CHECK_EXTERNAL', 'CHECK_TLS', 'CRAWL_NO_AE',
                                                         'RUN_TMP', 'http_proxy', 'https_proxy', 'HTTP_PROXY',
                                                         'HTTPS_PROXY')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', GBP_FTID='none', CHECK_TLS='0')
CATS = ('Internationalization', 'Social', 'E-E-A-T', 'AI/GEO Readiness')
MINE = [r for r in CATALOG if r.category in CATS]
IDS = [r.id for r in MINE]
ONLY = ','.join(IDS)

CLIENT = {'in-lang-unknown-code', 'in-hreflang-bad-code', 'in-hreflang-relative-url', 'in-hreflang-target-broken',
          'in-hreflang-target-redirects', 'in-hreflang-conflict', 'in-hreflang-no-self-reference',
          'in-hreflang-on-noindex-page', 'in-hreflang-target-not-canonical', 'in-hreflang-lang-mismatch',
          'in-hreflang-incoming-bad-code', 'so-og-title', 'so-og-description', 'so-og-image', 'so-share-image-relative',
          'so-og-image-reachable', 'so-og-url-canonical', 'so-og-shared-text', 'ee-about-page', 'ee-contact-page',
          'ee-privacy-page', 'ee-nap-consistency', 'ai-search-bots-blocked'}
WARN_ONLY = {'in-hreflang-target-redirects', 'in-hreflang-no-self-reference', 'in-hreflang-lang-mismatch',
             'so-og-description', 'so-og-shared-text', 'ee-nap-consistency'}
OVERLAP = {'in-hreflang-incoming-bad-code', 'so-og-title', 'so-og-image', 'ee-nap-consistency'}
# the failing client rules that ship a finding of their own
SHIPS = sorted(CLIENT - WARN_ONLY - OVERLAP)
BAD = {rid: ('fail' if rid in CLIENT and rid not in WARN_ONLY else 'warn') for rid in IDS}


def run_rules(name, crawl, *extra):
    out = os.path.join(OUT, name, 'rules.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    only = [] if '--only' in extra else ['--only', ONLY]
    r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'rules', 'run.py'), crawl, '--out', out, *only,
                        '--no-lighthouse', '--no-render', *extra],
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
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f:
        json.dump(d, f)
    return p


def fx(kind, crawl=None, name=None):
    c = save(crawl, f'{name}-crawl.json') if crawl is not None else os.path.join(FIX, f'{kind}-crawl.json')
    return run_rules(name or kind, c)


def lv(row):
    return {x['url'].split('.example', 1)[-1]: x['level'] for x in row['affected_urls']}


def page_of(c, path):
    return next(p for p in c['pages'] if p['url'].endswith('.example' + path))


# ======================================================================================================= catalog
class Catalog(unittest.TestCase):
    def test_counts_audiences_and_fields(self):
        self.assertEqual(len(MINE), 58)
        self.assertEqual({r.id for r in MINE if r.audience == 'client'}, CLIENT)
        for r in MINE:
            for f in ('name', 'checks', 'why', 'fix', 'false_positives'):
                self.assertTrue(getattr(r, f), (r.id, f))
            self.assertEqual(r.needs, 'crawl', r.id)
        for rid in SHIPS:
            self.assertTrue(by_id(rid).client_title, rid)
            self.assertNotIn('{', title(by_id(rid), 3))

    def test_policy(self):
        op = lambda rid: by_id(rid).audience == 'operator'
        # llms.txt is never a finding; social profile links and share buttons operator only
        for rid in ('ai-llms-txt', 'so-share-buttons', 'so-profile-links'):
            self.assertTrue(op(rid), rid)
        # E-E-A-T advice operator only; About, Contact, privacy pages client; NAP points at check 9
        for r in MINE:
            if r.category == 'E-E-A-T' and r.id not in ('ee-about-page', 'ee-contact-page', 'ee-privacy-page',
                                                        'ee-nap-consistency'):
                self.assertTrue(op(r.id), r.id)
        self.assertIn('check 9', by_id('ee-nap-consistency').overlaps)
        # og:type is never read; no star rating
        import inspect
        from rules import social, eeat, geo, sitepages
        for m in (I, social, eeat, geo, sitepages):
            code = inspect.getsource(m)
            self.assertNotIn('"og:type"', code)
            self.assertNotIn("'og:type'", code)
            self.assertNotRegex(code, r'(?i)aggregaterating"\)|\[.aggregateRating.\]')
        # client text never trips the forbidden patterns of report-rules.json
        with open(os.path.join(ROOT, 'report-rules.json')) as f:
            orules = json.load(f)
        pats = [x['re'] for x in orules['page_forbidden'] + orules['finding_forbidden']]
        for r in MINE:
            if r.audience != 'client':
                continue
            txt = ' '.join([r.name, r.checks, r.why, r.fix] + list(r.client_title or ()))
            for p in pats:
                self.assertIsNone(re.search(p, txt, re.I), (r.id, p))

    def test_rules_md_lists_them(self):
        with open(os.path.join(ROOT, 'RULES.md')) as f:
            md = f.read()
        for c in CATS:
            self.assertIn(f'## {c} (', md)
        self.assertIn('see `ax-page-language`', md)


# ================================================================================================ code helpers
class Codes(unittest.TestCase):
    def test_hreflang_codes(self):
        ok = ('en', 'EN-gb', 'en-GB', 'zh-Hant', 'zh-Hans-US', 'x-default', 'X-Default', 'uk', 'pt-BR', 'sr-Latn')
        for c in ok:
            self.assertIsNone(I.hreflang_code(c)[0], c)
        bad = ('', 'en_US', 'english', 'en-UK', 'es-419', 'gb', 'jp', 'en-US-x', 'e', 'en-12')
        for c in bad:
            self.assertEqual(I.hreflang_code(c)[0], 'fail', c)
        for c in ('fil', 'en-EU'):
            self.assertEqual(I.hreflang_code(c)[0], 'warn', c)
        self.assertIn('the United Kingdom is GB', I.hreflang_code('en-uk')[1])

    def test_page_language_codes(self):
        self.assertEqual(I.lang_subtags('en-US'), ([], []))
        self.assertEqual(I.lang_subtags('es-419'), ([], []))           # a registered region in BCP 47
        self.assertEqual(I.lang_subtags('en-EU'), ([], []))
        self.assertEqual(I.lang_subtags('fil'), ([], []))              # three letters: not judged
        self.assertEqual(I.lang_subtags('iw'), ([], []))               # deprecated, browsers accept it
        self.assertTrue(I.lang_subtags('gb')[0])
        self.assertTrue(I.lang_subtags('en-UK')[1])


# ===================================================================================================== fixtures
class GoodAndBad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gd, cls.good, _ = fx('good')
        cls.bd, cls.bad, _ = fx('bad')

    def test_every_rule_passes_on_the_good_site(self):
        for rid in IDS:
            want = 'warn' if rid == 'ee-ymyl-topics' else 'pass'    # a note listing the money page, never a fault
            self.assertEqual(self.good[rid]['status'], want, (rid, self.good[rid].get('why_not_measured'),
                                                              self.good[rid]['examples'][:2]))

    def test_every_rule_fails_or_warns_on_the_bad_site(self):
        for rid in IDS:
            self.assertEqual(self.bad[rid]['status'], BAD[rid], (rid, self.bad[rid].get('why_not_measured')))

    def test_bad_items_name_their_case(self):
        R = self.bad
        self.assertEqual(lv(R['in-lang-unknown-code']), {'/c-lang-unknown': 'fail', '/c-lang-region': 'warn'})
        self.assertEqual(lv(R['in-hreflang-bad-code']), {'/h-badcode': 'fail'})
        self.assertEqual(lv(R['in-hreflang-relative-url']), {'/h-relative': 'fail'})
        self.assertEqual(lv(R['in-hreflang-target-broken']), {'/h-broken': 'fail'})
        self.assertEqual(lv(R['in-hreflang-target-redirects']), {'/h-redirect': 'warn'})
        self.assertEqual(lv(R['in-hreflang-conflict']), {'/h-conflict': 'fail'})
        self.assertEqual(lv(R['in-hreflang-no-self-reference']), {'/h-noself': 'warn'})
        self.assertEqual(lv(R['in-hreflang-on-noindex-page']), {'/h-noindex': 'fail'})
        self.assertEqual(lv(R['in-hreflang-target-not-canonical']), {'/h-noncanon': 'fail'})
        self.assertEqual(lv(R['in-hreflang-lang-mismatch']), {'/h-langmismatch': 'warn'})
        self.assertEqual(lv(R['in-hreflang-incoming-bad-code']), {'/target-x': 'fail'})
        self.assertEqual(lv(R['in-hreflang-x-default-shared']), {'/h-xdshared': 'warn'})
        self.assertEqual(lv(R['in-hreflang-two-methods']), {'/h-twomethods': 'warn'})
        self.assertEqual(lv(R['in-hreflang-missing-locale-twin']), {'/en/docs/guide': 'warn'})
        self.assertEqual(lv(R['so-og-title']), {'/s-noog': 'fail'})
        self.assertEqual(lv(R['so-og-image']), {'/s-noog': 'fail'})
        self.assertEqual(lv(R['so-share-image-relative']), {'/s-relimg': 'fail'})
        self.assertEqual(lv(R['so-og-image-reachable']), {'/s-deadimg': 'fail'})
        self.assertEqual(lv(R['so-og-url-canonical']), {'/s-ogurl': 'fail', '/fr/copy': 'fail'})
        self.assertEqual(lv(R['so-og-shared-text']), {'/s-dup2': 'warn'})
        self.assertEqual(lv(R['so-meta-repeated']), {'/s-repeat': 'warn'})
        self.assertEqual(lv(R['so-twitter-property-attr']), {'/s-twprop': 'warn'})
        self.assertEqual(lv(R['so-twitter-card']), {'/s-noog': 'warn', '/s-badcard': 'warn'})
        self.assertEqual(lv(R['ee-affiliate-disclosure']), {'/e-aff': 'warn'})
        self.assertEqual(lv(R['ee-author-byline']), {'/blog/post-1': 'warn'})
        self.assertEqual(lv(R['ee-author-expertise']), {'/blog/post-2': 'warn'})
        self.assertEqual(lv(R['ee-disclaimers']), {'/e-ymyl': 'warn'})
        self.assertEqual(lv(R['ai-noai-directives']), {'/g-noai': 'warn'})
        self.assertEqual(lv(R['ai-content-structure']), {'/g-long': 'warn'})
        self.assertEqual(lv(R['ai-schema-drift']), {'/blog/post-1': 'warn'})
        self.assertEqual(lv(R['ai-pay-per-crawl']), {'/paid': 'warn'})
        self.assertIn('OAI-SearchBot', R['ai-search-bots-blocked']['examples'][0]['note'])
        self.assertIn('GPTBot', R['ai-search-bots-blocked']['note'])                  # training: note only
        self.assertEqual(R['ai-search-bots-blocked']['severity'], 'medium')
        self.assertIn("ai-input=maybe", R['ai-content-signal']['examples'][0]['note'])
        self.assertIn('ai-train=yes but GPTBot', R['ai-content-signal']['examples'][0]['note'])

    def test_good_site_notes_say_what_was_found(self):
        G = self.good
        self.assertIn('/about/', G['ee-about-page']['note'])
        self.assertIn('/contact/', G['ee-contact-page']['note'])
        self.assertIn('privacy-policy', G['ee-privacy-page']['note'])
        self.assertIn('training crawlers blocked: GPTBot', G['ai-search-bots-blocked']['note'])
        self.assertIn('1 profile link', G['so-profile-links']['note'])

    def test_no_ymyl_page_no_note(self):
        c = load('good-crawl.json')
        c['pages'] = [p for p in c['pages'] if 'mortgage' not in p['url']]
        _, R, _ = fx('good', crawl=c, name='noymyl')
        self.assertEqual(R['ee-ymyl-topics']['status'], 'pass')
        self.assertEqual(R['ee-disclaimers']['status'], 'pass')
        self.assertEqual(R['ee-disclaimers']['checked'], 0)


# ===================================================================================================== variants
class Variants(unittest.TestCase):
    """Legitimate variants are no fault; 401/403/429 unknown; capped crawls are not proof of
    absence; nothing judged is not measured; old crawls are not measured, never pass."""

    def test_legitimate_hreflang_variants_are_not_conflicts(self):
        c = load('good-crawl.json')
        p = page_of(c, '/en/pipes/')
        G = 'https://intlgood.example'
        p['hreflang'] = [{'lang': 'en-gb', 'href': G + '/en/pipes/'}, {'lang': 'en-IE', 'href': G + '/en/pipes/'},
                         {'lang': 'x-default', 'href': G + '/en/pipes/'}, {'lang': 'fr', 'href': G + '/fr/pipes/'},
                         {'lang': 'fr', 'href': G + '/fr/pipes/'}]            # the same line twice
        _, R, _ = fx('good', crawl=c, name='variants')
        for rid in ('in-hreflang-conflict', 'in-hreflang-bad-code', 'in-hreflang-no-self-reference',
                    'in-hreflang-lang-mismatch'):
            self.assertEqual(R[rid]['status'], 'pass', rid)
        self.assertEqual(lv(R['in-hreflang-x-default-shared']), {'/en/pipes/': 'warn'})   # operator note only

    def test_two_languages_on_one_address_conflict(self):
        c = load('good-crawl.json')
        p = page_of(c, '/en/pipes/')
        p['hreflang'] = p['hreflang'] + [{'lang': 'de', 'href': 'https://intlgood.example/en/pipes/'}]
        _, R, _ = fx('good', crawl=c, name='twolangs')
        self.assertEqual(lv(R['in-hreflang-conflict']), {'/en/pipes/': 'fail'})
        self.assertIn('this page is named as de, en', R['in-hreflang-conflict']['examples'][0]['note'])

    def test_refused_targets_are_unknown(self):
        c = load('bad-crawl.json')
        for st in (401, 403, 429):
            page_of(c, '/fr/missing')['status'] = st
            _, R, _ = fx('bad', crawl=c, name=f'refused{st}')
            self.assertNotIn('/h-broken', lv(R['in-hreflang-target-broken']), st)

    def test_a_target_nobody_fetched_is_not_measured(self):
        c = load('good-crawl.json')
        c['pages'] = [p for p in c['pages'] if '/fr/pipes/' not in p['url'] and '/choose/' not in p['url']]
        _, R, _ = fx('good', crawl=c, name='unfetched')
        self.assertEqual(R['in-hreflang-target-broken']['status'], 'not_measured')
        self.assertEqual(R['in-hreflang-target-not-canonical']['status'], 'pass')   # the page's own line is judged
        for p in c['pages']:
            p['hreflang'] = [h for h in p.get('hreflang') or [] if '/en/pipes/' not in h['href']]
        _, R, _ = fx('good', crawl=c, name='unfetched2')
        self.assertEqual(R['in-hreflang-target-not-canonical']['status'], 'not_measured')

    def test_a_noindexed_version_named_by_another_page_is_a_warning(self):
        c = load('bad-crawl.json')
        page_of(c, '/h-broken')['hreflang'].append({'lang': 'de', 'href': 'https://intlbad.example/h-noindex'})
        _, R, _ = fx('bad', crawl=c, name='named-noindex')
        self.assertEqual(lv(R['in-hreflang-on-noindex-page']), {'/h-noindex': 'warn'})

    def test_capped_crawl_is_not_proof_of_absence(self):
        c = load('bad-crawl.json')
        c['stage_counters']['stage1.budget'] = 40
        _, R, _ = fx('bad', crawl=c, name='capped')
        for rid in ('ee-about-page', 'ee-contact-page', 'ee-privacy-page', 'ee-terms-page', 'ee-editorial-policy'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('page limit', R[rid]['why_not_measured'])

    def test_a_site_with_no_business_signal_is_not_judged(self):
        c = load('bad-crawl.json')
        for p in c['pages']:
            p['jsonld_types'], p['jsonld_data'] = [], []
            p['title'] = (p.get('title') or '').replace('Plumbing', 'Notes')
        _, R, _ = fx('bad', crawl=c, name='nobiz')
        for rid in ('ee-about-page', 'ee-contact-page', 'ee-privacy-page'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('does not show a business', R[rid]['why_not_measured'])

    def _site(self, home_ld, page_ld, tel=False, types=('Organization', 'WebSite')):
        c = load('bad-crawl.json')
        for i, p in enumerate(c['pages']):
            if 'jsonld_data' not in p:
                continue
            p['jsonld_data'] = copy.deepcopy(home_ld if i == 0 else page_ld)
            p['jsonld_types'] = list(types)
            if tel:
                p['contact_links'] = [{'href': 'tel:+15125550100', 'text': 'Call Acme Plumbing'}]
        return c

    def test_blogs_news_sites_and_directories_are_not_business_sites(self):
        """a Yoast/Rank Math Organization node, a news publisher and listed businesses' tel: links are not
        evidence of a business behind the site."""
        yoast = [{'@context': 'https://schema.org', '@graph': [{'@type': 'WebSite', 'name': 'My blog'},
                                                              {'@type': 'Organization', 'name': 'My blog',
                                                               'logo': 'https://intlbad.example/l.png'}]}]
        news_home = [{'@context': 'https://schema.org', '@graph': [{'@type': 'WebSite'},
                                                                  {'@type': 'NewsMediaOrganization', 'name': 'Town News'}]}]
        news_page = [{'@context': 'https://schema.org', '@type': 'NewsArticle', 'headline': 'x',
                      'publisher': {'@type': 'Organization', 'name': 'Town News', 'telephone': '+1 512 555 0100',
                                    'address': {'@type': 'PostalAddress', 'streetAddress': '1 Press Row'}}}]
        directory = [{'@context': 'https://schema.org', '@graph': [{'@type': 'ItemList'}]}]
        for name, c in (('yoast-blog', self._site(yoast, yoast)),
                        ('news', self._site(news_home, news_page, types=('NewsArticle',))),
                        ('directory', self._site(yoast, directory, tel=True, types=('ItemList',)))):
            _, R, _ = fx('bad', crawl=c, name=name)
            for rid in ('ee-about-page', 'ee-contact-page', 'ee-privacy-page'):
                self.assertEqual(R[rid]['status'], 'not_measured', (name, rid))
                self.assertIn('does not show a business', R[rid]['why_not_measured'])

    def test_a_real_business_is_judged(self):
        org = [{'@context': 'https://schema.org', '@graph': [
            {'@type': 'Organization', 'name': 'Acme Accounting', 'telephone': '+1 850 555 0199',
             'address': {'@type': 'PostalAddress', 'streetAddress': '9 Bay St', 'addressLocality': 'Springfield'}}]}]
        _, R, _ = fx('bad', crawl=self._site(org, []), name='org-own-address')
        for rid in ('ee-about-page', 'ee-contact-page', 'ee-privacy-page'):
            self.assertEqual(R[rid]['status'], 'fail', rid)
            self.assertIn('own address or phone', R[rid]['examples'][0]['note'])
        lb = [{'@context': 'https://schema.org', '@type': 'Plumber', 'name': 'Bad Plumbing'}]   # LocalBusiness: local
        _, R, _ = fx('bad', crawl=self._site(lb, lb, types=('Plumber',)), name='localbusiness')
        for rid in ('ee-about-page', 'ee-contact-page', 'ee-privacy-page'):
            self.assertEqual(R[rid]['status'], 'fail', rid)

    def test_a_non_english_site_is_not_judged_on_english_words(self):
        c = load('bad-crawl.json')
        for p in c['pages']:
            if 'lang' in p:
                p['lang'] = 'de'
        _, R, _ = fx('bad', crawl=c, name='german')
        self.assertEqual(R['ee-about-page']['status'], 'not_measured')
        self.assertEqual(R['ee-privacy-page']['status'], 'not_measured')
        c2 = copy.deepcopy(c)
        c2['pages'].append(dict(page_of(c2, '/'), url='https://intlbad.example/datenschutz',
                                final_url='https://intlbad.example/datenschutz', canonical='https://intlbad.example/datenschutz'))
        _, R2, _ = fx('bad', crawl=c2, name='german2')
        self.assertEqual(R2['ee-privacy-page']['status'], 'pass')                     # found by its address

    def test_a_click_to_call_link_is_a_way_to_contact(self):
        c = load('bad-crawl.json')
        page_of(c, '/')['contact_links'] = [{'href': 'tel:+18505552001', 'text': 'Call'}]
        _, R, _ = fx('bad', crawl=c, name='tel')
        self.assertEqual(R['ee-contact-page']['status'], 'pass')
        c['pages'][0]['contact_links'] = []
        page_of(c, '/e-aff')['forms'] = [{'method': 'get', 'action': '/', 'text_inputs': ['s']}]   # a search form
        _, R, _ = fx('bad', crawl=c, name='searchform')
        self.assertEqual(R['ee-contact-page']['status'], 'fail')

    def test_robots_refused_is_unknown(self):
        c = load('bad-crawl.json')
        c['robots_txt']['status'] = 403
        _, R, _ = fx('bad', crawl=c, name='robots403')
        for rid in ('ai-search-bots-blocked', 'ai-content-signal', 'ai-robots-license'):
            self.assertEqual(R[rid]['status'], 'not_measured', rid)

    def test_robots_that_blocks_everyone_is_left_to_b0(self):
        c = load('bad-crawl.json')
        c['robots_txt']['text'] = 'User-agent: *\nDisallow: /\n'
        _, R, _ = fx('bad', crawl=c, name='robots-all')
        self.assertEqual(R['ai-search-bots-blocked']['status'], 'warn')
        self.assertIn('cr-robots-blocked-page', R['ai-search-bots-blocked']['examples'][0]['note'])

    def test_some_ai_search_crawlers_blocked_is_a_warning(self):
        c = load('bad-crawl.json')
        c['robots_txt']['text'] = 'User-agent: PerplexityBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n'
        _, R, _ = fx('bad', crawl=c, name='robots-some')
        self.assertEqual(R['ai-search-bots-blocked']['status'], 'warn')
        c['robots_txt']['status'], c['robots_txt']['text'] = 404, ''
        _, R, _ = fx('bad', crawl=c, name='robots-none')
        self.assertEqual(R['ai-search-bots-blocked']['status'], 'pass')               # no robots.txt: all allowed

    def test_an_older_crawl_leaves_the_schema_8_rules_not_measured(self):
        c = load('bad-crawl.json')
        c['extract_schema'] = 7
        for p in c['pages']:
            for k in ('social_meta', 'social_meta_n', 'link_header_hreflang', 'geo_meta', 'llms_refs',
                      'author_signals', 'text_flags'):
                p.pop(k, None)
        _, R, _ = fx('bad', crawl=c, name='schema7')
        need8 = {'in-hreflang-two-methods', 'so-meta-repeated', 'so-twitter-property-attr', 'ee-affiliate-disclosure',
                 'ee-author-byline', 'ee-disclaimers', 'ee-geo-meta'}
        for rid in need8:
            self.assertEqual(R[rid]['status'], 'not_measured', rid)
            self.assertIn('extract schema 8', R[rid]['why_not_measured'])
        for rid in set(IDS) - need8:
            self.assertEqual(R[rid]['status'], BAD[rid], rid)                       # the rest still judged
        self.assertEqual(lv(R['so-og-title']), {'/s-noog': 'fail'})                  # name= is unknown, not a warning

    def test_tracking_copies_count_once(self):
        c = load('bad-crawl.json')
        cp = copy.deepcopy(page_of(c, '/s-noog'))
        cp['url'] = cp['final_url'] = 'https://intlbad.example/s-noog?utm_source=x'
        cp['canonical'] = 'https://intlbad.example/s-noog'
        c['pages'].append(cp)
        c['pages'].append(dict(page_of(c, '/s-relimg')))                             # the same address twice
        _, R, _ = fx('bad', crawl=c, name='copies')
        self.assertEqual(lv(R['so-og-title']), {'/s-noog': 'fail'})
        self.assertEqual(lv(R['so-share-image-relative']), {'/s-relimg': 'fail'})


# ===================================================================================================== findings
def run_c2f(self, case, rules_json, crawl):
    adir = os.path.join(OUT, 'c2f', case, 'audit')
    rdir = os.path.join(OUT, 'c2f', case, 'reports')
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
    with open(os.path.join(rdir, f'{case}-findings.json')) as f1, \
            open(os.path.join(rdir, f'{case}-operator-findings.json')) as f2:
        return json.load(f1), json.load(f2), rdir


def _builder_ready(c):
    for p in c['pages']:
        p.setdefault('open_graph', {}); p.setdefault('twitter', {}); p.setdefault('heading_counts', {'h1': 1})
        p.setdefault('images_total', 0); p.setdefault('images_missing_alt', 0)
        p.setdefault('headings', {'h1': []}); p.setdefault('internal_links', []); p.setdefault('external_links', [])
    return c


class Findings(unittest.TestCase):
    def test_failing_client_rules_ship_one_finding_each(self):
        _, R, path = fx('bad', name='c2f-rules')
        f, op, _ = run_c2f(self, 'intlbad', path, load('bad-crawl.json'))
        got = sorted(x['rule_id'] for x in f['findings'] if x.get('source') == 'rules.json')
        self.assertEqual(got, SHIPS)
        by = {x['rule_id']: x for x in f['findings'] if x.get('source') == 'rules.json'}
        self.assertEqual(by['ee-about-page']['title'], 'Your site has no About page')
        self.assertEqual(by['in-lang-unknown-code']['title'],
                         '2 pages have a language code that names no real language or country')
        self.assertEqual(len(by['in-lang-unknown-code']['urls']), 2)                 # the title counts what it lists
        self.assertEqual(by['ai-search-bots-blocked']['title'], 'robots.txt blocks AI search crawlers from your home page')
        with open(os.path.join(ROOT, 'report-rules.json')) as fo:
            orules = json.load(fo)
        txt = json.dumps(f['findings'])
        for p in [x['re'] for x in orules['page_forbidden'] + orules['finding_forbidden']]:
            self.assertIsNone(re.search(p, txt, re.I), p)
        self.assertNotIn('llms', txt.lower())
        ops = {x['id'] for x in op['rules_operator']}
        want_ops = {rid for rid in IDS if by_id(rid).audience == 'operator'}
        self.assertTrue(want_ops <= ops, want_ops - ops)
        self.assertFalse(ops & CLIENT)

    def test_no_b7_finding_on_the_good_site(self):
        _, _, path = fx('good', name='c2f-good')
        f, _, _ = run_c2f(self, 'intlgood', path, load('good-crawl.json'))
        self.assertFalse([x for x in f['findings'] if x.get('source') == 'rules.json'])

    def test_the_checklist_shows_client_rules_only(self):
        _, _, path = fx('bad', name='c2f-builder')
        c = _builder_ready(load('bad-crawl.json'))
        f, _, rdir = run_c2f(self, 'intlbuild', path, c)
        crawl = os.path.join(rdir, 'intlbuild-full.json')
        with open(path) as fh:
            rj = json.load(fh)
        rj['crawl'] = crawl
        case = os.path.join(OUT, 'c2f', 'intlbuild', 'case')
        os.makedirs(case, exist_ok=True)
        with open(os.path.join(case, 'rules.json'), 'w') as fh:
            json.dump(rj, fh)
        html = os.path.join(case, 'site-audit.html')
        r = subprocess.run(['node', os.path.join(ROOT, 'build-crawl-report.js'), crawl, html, 'Local Bad'],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        with open(html) as fh:
            page = fh.read()
        i = page.index('<h3>Technical checklist')
        j = page.find('<div class=sec>', i)
        sec = page[i:j if j > 0 else len(page)]
        esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        for rid in IDS:
            if rid in CLIENT:
                self.assertIn(esc(by_id(rid).name), sec, rid)
            else:
                self.assertNotIn(esc(by_id(rid).name), page, rid)
        self.assertNotIn('llms', sec.lower())             # (the raw-data tab lists every crawl field by name)


# ====================================================================================================== capture
HOME = """<!doctype html><html lang="en"><head><title>Local capture home</title>
<meta property="og:title" content="Share title"><meta name="og:description" content="Share text">
<meta property="og:title" content="Second share title"><meta property="twitter:card" content="summary">
<meta name="twitter:title" content="X title"><meta property="article:published_time" content="2026-11-01">
<meta name="geo.position" content="30.4;-87.2"><meta name="ICBM" content="30.4, -87.2">
<meta name="author" content="Ann Lee"><link rel="llms" href="/llms.txt">
<link rel="alternate" hreflang="en" href="/"></head>
<body><main><div class="post-byline"><a rel="author" href="/about">Ann Lee</a></div>
<p>This post contains affiliate links. For informational purposes only.</p><a href="/p2">next</a></main></body></html>"""
P2 = """<!doctype html><html lang="en"><head><title>Local capture two</title></head><body><p>Plain page, nothing
to see.</p><a href="/">home</a></body></html>"""


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *a):
        pass

    def do_GET(self):
        p = self.path.split('?')[0]
        body, code, link = (HOME, 200, True) if p == '/' else (P2, 200, False) if p == '/p2' else ('nope', 404, False)
        b = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        if link:
            port = self.server.server_address[1]
            self.send_header('Link', f'<http://127.0.0.1:{port}/fr/>; rel="alternate"; hreflang="fr", '
                                     f'<http://127.0.0.1:{port}/>; rel="canonical"')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def crawl_local(script, out, port):
    py = VPY if os.path.exists(VPY) else sys.executable
    r = subprocess.run([py, script, f'http://127.0.0.1:{port}/', '--out', out, '--no-reuse'], capture_output=True,
                       text=True, env=dict(ENV, PYTHONPATH=ROOT), stdin=subprocess.DEVNULL, timeout=300)
    assert r.returncode == 0, r.stderr[-3000:]
    import crawl_io
    return crawl_io.load_crawl(out)


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _TS(('127.0.0.1', 0), H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.makedirs(os.path.join(OUT, 'capture'), exist_ok=True)
        cls.crawl = crawl_local(os.path.join(ROOT, 'full-extract.py'), os.path.join(OUT, 'capture', 'new-full.json'),
                                cls.port)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def row(self, path):
        return next(p for p in self.crawl['pages'] if p['url'].rstrip('/') == f'http://127.0.0.1:{self.port}{path}'.rstrip('/'))

    def test_schema_8_fields(self):
        self.assertGreaterEqual(self.crawl['extract_schema'], 8)
        h = self.row('/')
        self.assertEqual(h['social_meta'][:3], [{'attr': 'property', 'key': 'og:title', 'content': 'Share title'},
                                                {'attr': 'name', 'key': 'og:description', 'content': 'Share text'},
                                                {'attr': 'property', 'key': 'og:title', 'content': 'Second share title'}])
        self.assertEqual(h['social_meta_n'], 6)
        self.assertEqual(h['open_graph']['og:title'], 'Second share title')       # old field: last value wins, as before
        self.assertEqual(h['link_header_hreflang'], [{'lang': 'fr', 'href': f'http://127.0.0.1:{self.port}/fr/'}])
        self.assertEqual(h['geo_meta'], {'geo.position': '30.4;-87.2', 'icbm': '30.4, -87.2'})
        self.assertEqual(h['llms_refs'], ['/llms.txt'])
        self.assertEqual(h['author_signals'], {'meta': 'Ann Lee', 'rel_author': 1, 'byline': 1})
        self.assertEqual(h['text_flags'], {'affiliate_disclosure': True, 'disclaimer': True})
        p2 = self.row('/p2')
        self.assertEqual((p2['social_meta'], p2['link_header_hreflang'], p2['geo_meta'], p2['llms_refs']), ([], [], {}, []))
        self.assertEqual(p2['text_flags'], {'affiliate_disclosure': False, 'disclaimer': False})

    def test_rules_read_the_captured_fields(self):
        p = save(self.crawl, 'capture/rules-crawl.json')
        _, R, _ = run_rules('capture-rules', p)
        self.assertEqual(lv(R['so-meta-repeated']) and list(lv(R['so-meta-repeated']).values()), ['warn'])
        self.assertEqual(list(lv(R['so-twitter-property-attr']).values()), ['warn'])
        self.assertEqual(list(lv(R['in-hreflang-two-methods']).values()), ['warn'])
        self.assertEqual(R['ai-llms-txt']['status'], 'pass')

    def test_a_capture_error_never_costs_the_row(self):
        """_b7_safe returns only b7_error when the capture raises."""
        import ast
        with open(os.path.join(ROOT, 'full-extract.py')) as f:
            tree = ast.parse(f.read())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_b7_safe')
        ns = {}

        def boom(*a):
            raise ValueError('odd markup')
        ns['_b7_fields'] = boom
        exec(compile(ast.Module(body=[fn], type_ignores=[]), 'full-extract.py', 'exec'), ns)
        self.assertEqual(ns['_b7_safe'](None, {}, ''), {'b7_error': 'ValueError: odd markup'})
        self.assertIn('**_b7_safe(soup, resp, html)', open(os.path.join(ROOT, 'full-extract.py')).read())



if __name__ == '__main__':
    unittest.main(verbosity=1)
