"""The rule catalog beside the numbered checks. One entry + one function per rule; see rules/catalog.py.

    python3 -I rules/run.py <crawl>-full.json --out <case>/rules.json

Modules: crawl.py (Crawlability, sitemap and indexing), core_rules.py (Core), redirects.py, technical.py, with
directives.py (robots directives and canonical tags read one way); schema.py (Structured Data), htmlval.py (HTML
Validation), content.py; links.py, images.py, urls.py; security.py, performance.py (reads the audit's saved Lighthouse
summaries, never runs Lighthouse); render.py (JavaScript Rendering) and mobile.py, with renderdata.py: they read the
audit's browser render (render-check.py -> <case>/render.json), never start a browser; a11y.py (Accessibility): axe-core's
result in render.json's phone-width render, the same run's Lighthouse accessibility audits, and the crawl's viewport and
<html lang>; i18n.py, social.py, eeat.py and geo.py (AI/GEO Readiness), with sitepages.py: crawl and robots.txt only, no
new request. To add a module: write its rules and import it in rules/catalog.py.
"""
