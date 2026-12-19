"""The catalog: every rule, in one list.

CATALOG       [Rule]  (rules.core.Rule: id, category, name, checks, why, fix, needs, audience, scope, max_severity,
                       overlaps, client_title, false_positives; .fn = the check)
by_id(id)     -> Rule
title(rule, n, m) -> the client finding title for n listed items (of m judged)
POINTERS      [{category, subject, points_at, why}] subjects a reader may look for in one category that a rule of
              another category measures (RULES.md lists them)
Severity policy and statuses: rules/core.py.
"""
from rules.core import REGISTRY, ALWAYS_SERIOUS, LEVELS, severity, evaluate   # noqa: F401
import rules.crawl  # noqa: F401  (registers the Crawlability rules)
import rules.core_rules  # noqa: F401  (Core)
import rules.redirects  # noqa: F401  (Redirects)
import rules.technical  # noqa: F401  (Technical SEO)
import rules.schema  # noqa: F401  (Structured Data)
import rules.htmlval  # noqa: F401  (HTML Validation)
import rules.content  # noqa: F401  (Content)
import rules.links  # noqa: F401  (Links)
import rules.images  # noqa: F401  (Images)
import rules.urls  # noqa: F401  (URL Structure)
import rules.security  # noqa: F401  (Security)
import rules.performance  # noqa: F401  (Performance)
import rules.render  # noqa: F401  (JavaScript Rendering; reads <case>/render.json via rules/renderdata.py)
import rules.mobile  # noqa: F401  (Mobile)
import rules.a11y  # noqa: F401  (Accessibility; axe-core in render.json, Lighthouse's accessibility audits)
import rules.i18n  # noqa: F401  (Internationalization)
import rules.social  # noqa: F401  (Social)
import rules.eeat  # noqa: F401  (E-E-A-T)
import rules.geo  # noqa: F401  (AI/GEO Readiness)

CATALOG = list(REGISTRY)
POINTERS = [p for m in (rules.core_rules, rules.content, rules.links, rules.urls, rules.security, rules.performance,
                        rules.render, rules.a11y, rules.i18n) for p in m.POINTERS]
_BY_ID = {r.id: r for r in CATALOG}
assert len(_BY_ID) == len(CATALOG), "duplicate rule id"
assert all(p["points_at"] in _BY_ID for p in POINTERS), "pointer to an unknown rule"


def by_id(rid):
    return _BY_ID[rid]


def title(rule_, n, m=None):
    """m: the population the n are counted in (sampled rules say "on n of m sampled pages")."""
    t = rule_.client_title
    if t:
        return (t[0] if n == 1 else t[1]).format(n=n, m=m if m is not None else n)
    return f"{rule_.name} ({n})"


def catalog_json():
    return [r.entry() for r in CATALOG]
