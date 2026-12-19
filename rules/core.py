"""Rule records, outcomes and the severity policy.

A rule = one catalog entry (Rule) + one function fn(ctx) -> Outcome, or raise NotMeasured(why).
  Outcome.checked    how many things the rule looked at (pages, sitemap URLs, files ...)
  Outcome.items      one Item per affected thing: url, note, level 'fail' | 'warn', serious flag
  Outcome.population the denominator of the share (default: the HTML pages of the crawl)
Status: fail if any item fails, warn if only warnings, pass otherwise. NotMeasured -> 'not_measured'
with the reason. A rule never returns pass when its input is missing: the function raises NotMeasured.

SEVERITY scales with the SHARE of the population affected, capped by the rule's max_severity (a fixed severity once
made 2 bad addresses in a sitemap of several hundred a critical finding).
  share >= 50% -> high, >= 10% -> medium, else low; a warning is one step lower (floor low).
  ALWAYS SERIOUS: an item flagged with an ALWAYS_SERIOUS condition (sitewide noindex, canonical to another
  site, home page blocked, hacked content, robots.txt failing on every try) makes the result critical whatever
  the share.
"""
LEVELS = ["low", "medium", "high", "critical"]

# ALWAYS SERIOUS. Conditions, not rule ids: any rule or existing check whose finding shows one of them is critical
# whatever the share. Rules flag the item (Item.serious) with the condition name; checks-to-findings.py applies the
# same list to the existing checks (check 1 = canonical-other-site, check 17 = sitewide-noindex, hack-scan =
# hacked-content).
ALWAYS_SERIOUS = {
    "sitewide-noindex": "the home page, or 90% or more of the site's HTML pages, carry noindex",
    "canonical-other-site": "pages name a page on another website as their canonical",
    "home-blocked": "robots.txt blocks Google from the home page",
    "hacked-content": "injected or hacked content (hack-scan.py)",
    # Google stops crawling a whole site while its robots.txt answers 429 or 5xx. Flagged by
    # tc-robots-txt-error-answer only when every try failed and the audit read the site's pages normally.
    "robots-error": "robots.txt answered 5xx or 429 on every try, so Google stops crawling the whole site",
}


class NotMeasured(Exception):
    pass


class Item:
    """serious: '' or a key of ALWAYS_SERIOUS (True is accepted as 'serious, unnamed').
    covered_by: an existing check that ships THIS item when it measured (e.g. '2b'); checks-to-findings.py
    leaves such items to that check and ships only the rest."""
    __slots__ = ("url", "note", "level", "serious", "covered_by")

    def __init__(self, url, note="", level="fail", serious="", covered_by=None):
        self.url, self.note, self.level, self.serious, self.covered_by = url, note, level, serious, covered_by


class Outcome:
    def __init__(self, checked, items=(), population=None, note="", pages_affected=None):
        """pages_affected: when the items are not pages (a blocked CSS file), the number of HTML pages
        they touch; the share is then pages_affected / HTML pages."""
        self.checked, self.items, self.population, self.note = checked, list(items), population, note
        self.pages_affected = pages_affected


class Rule:
    FIELDS = ("id", "category", "name", "checks", "why", "fix", "needs", "audience",
              "scope", "max_severity", "overlaps", "client_title", "false_positives")

    def __init__(self, fn, **kw):
        self.fn = fn
        for k in self.FIELDS:
            setattr(self, k, kw.get(k))
        self.scope = self.scope or "page"
        self.needs = self.needs or "crawl"
        self.audience = self.audience or "client"
        self.max_severity = self.max_severity or "medium"
        assert self.needs in ("none", "crawl", "render", "mobile-render"), self.id
        assert self.audience in ("client", "operator"), self.id
        assert self.max_severity in LEVELS, self.id

    def entry(self):
        return {k: getattr(self, k) for k in self.FIELDS}


REGISTRY = []

# Rules that read robots.txt alone. The audit obeys robots.txt, so a robots.txt that keeps failing, or one that forbids
# the home page, leaves a crawl with no page: these rules are still judged then, every other one is not measured.
ROBOTS_ALONE = {"tc-robots-txt-error-answer", "tc-robots-txt-syntax", "cr-robots-blocked-page",
                "cr-robots-crawl-delay-high", "ai-search-bots-blocked"}


def rule(**kw):
    def deco(fn):
        REGISTRY.append(Rule(fn, **kw))
        return fn
    return deco


def severity(rule_, status, share, serious=False):
    if status not in ("fail", "warn"):
        return None
    if status == "fail" and serious:
        return "critical"
    lvl = LEVELS.index(share_level(share))
    lvl = min(lvl, LEVELS.index(rule_.max_severity))
    if status == "warn":
        lvl = max(0, lvl - 1)
    return LEVELS[lvl]


def share_level(share):
    """The one share scale: 50% or more = high, 10% or more = medium, less = low."""
    return "high" if share >= 0.5 else "medium" if share >= 0.1 else "low"


def check_severity(base, share, serious=""):
    """Severity of an EXISTING check's finding by share. The check keeps its meaning; its severity is the share level
    capped at its old severity, and critical only for an ALWAYS_SERIOUS condition. share None = unknown: the old severity stands."""
    if serious:
        return "critical"
    if share is None:
        return base
    return LEVELS[min(LEVELS.index(share_level(share)), LEVELS.index(base))]


def evaluate(rule_, ctx, max_examples=20, max_affected=2000):
    """Run one rule -> the JSON row rules.json carries for it."""
    row = {"id": rule_.id, "name": rule_.name, "category": rule_.category, "audience": rule_.audience,
           "scope": rule_.scope, "needs": rule_.needs, "overlaps": rule_.overlaps}
    try:
        out = rule_.fn(ctx)
    except NotMeasured as e:
        return dict(row, status="not_measured", why_not_measured=str(e), checked=0, affected=0,
                    share=None, severity=None, examples=[], affected_urls=[])
    except Exception as e:                       # a broken rule is unknown, never a pass
        return dict(row, status="not_measured", why_not_measured=f"rule error: {type(e).__name__}: {e}"[:300],
                    checked=0, affected=0, share=None, severity=None, examples=[], affected_urls=[])
    items, seen = [], set()
    for it in out.items:                         # one line per URL; a fail beats a warning on the same URL
        if it.url in seen:
            if it.level == "fail":
                for j, x in enumerate(items):
                    if x.url == it.url and x.level == "warn":
                        items[j] = it
            continue
        seen.add(it.url)
        items.append(it)
    status = "fail" if any(i.level == "fail" for i in items) else "warn" if items else "pass"
    pop = out.population if out.population is not None else (1 if rule_.scope == "site" else len(ctx.html))
    affected = len(items)
    if out.pages_affected is not None:
        share = min(1.0, out.pages_affected / len(ctx.html)) if ctx.html else (1.0 if affected else 0.0)
    elif rule_.scope == "site":
        share = 1.0 if affected else 0.0
    else:
        share = min(1.0, affected / pop) if pop else 0.0
    ser = next((i.serious if isinstance(i.serious, str) else "serious" for i in items if i.serious and i.level == "fail"), "")
    sev = severity(rule_, status, share, ser)
    items.sort(key=lambda i: (i.level != "fail", not i.serious, i.url))
    lines = [dict({"url": i.url, "note": i.note, "level": i.level},
                  **({"serious": i.serious if isinstance(i.serious, str) else "serious"} if i.serious else {}),
                  **({"covered_by": i.covered_by} if i.covered_by else {})) for i in items]
    return dict(row, status=status, why_not_measured=None, checked=out.checked, population=pop,
                pages_affected=out.pages_affected, serious=ser or None,
                affected=affected, share=round(share, 4), severity=sev, note=out.note,
                examples=lines[:max_examples], affected_urls=lines[:max_affected],
                affected_truncated=len(lines) > max_affected)
