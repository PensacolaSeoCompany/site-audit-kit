#!/usr/bin/env python3
"""Write RULES.md from the catalog. The catalog is the source; never edit RULES.md by hand.

  python3 -I rules/doc.py RULES.md          (tests/test_rules_core.py fails when RULES.md is stale)
"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

INTRO = """# RULES.md: the rule catalog

Generated from `rules/` by `python3 -I rules/doc.py RULES.md`. Do not edit by hand: change the catalog entry (the
`@rule(...)` above each function) and regenerate.

{n} rules in {c} categories: {client} can reach a report's reader (audience `client`), {operator} are notes for the person
or bot that runs the audit (audience `operator`). They run beside the numbered checks of `audit-checks.py`. Each entry says
what the rule looks at, why it matters, how to fix it, and when it can be wrong. Read that last line before you repeat a
result to anyone.

## What a rule reads

No rule makes a request. `rules/run.py` reads what the audit already saved:

- the crawl record (`full-extract.py`), with the robots.txt and the sitemap files it read: step 2a;
- the browser render of up to ten pages (`render-check.py`, `render.json`) for the JavaScript Rendering, Mobile and
  Accessibility rules and the three file-redirect rules;
- the Lighthouse summaries (`perf-audit.sh`) for the Performance rules, and for Accessibility on the home page when the
  render has no axe-core result. Step 5c runs the rules again once both exist.

    python3 -I rules/run.py <crawl>-full.json --out <case>/rules.json

The audit obeys the site's robots.txt. An address it forbids is never fetched, so no rule judges its content: it is listed
by `cr-robots-blocked-page` when Googlebot is kept out too. When robots.txt keeps this audit out of pages that Google may
read, the rules that need the whole link picture are not measured. When robots.txt fails on every try, or forbids the home
page, nothing is crawled and only the rules that read robots.txt alone are judged. A failing robots.txt is then a warning,
not a finding: with no page read, the audit cannot tell a site problem from a firewall that refuses only the audit.

## What the status means

- **pass**, **warn**, **fail**, or **not measured** with the reason. A rule whose input is missing is not measured, never a
  pass: a crawl made by an older version that did not record the field, no render, no Lighthouse result, a robots.txt
  that answered 401, 403, 429 or 5xx, or a crawl that stopped at its page limit (for the rules about links). Answers such
  as 401, 403 and 429 mean the site refused the audit; they are unknown, not broken.
- A pass with `checked: 0` means there was nothing of that kind to check.
- Rules on the render judge a sample. Their share is of the rendered pages and their titles say so ("on N of M sampled
  pages").

## Severity

Severity follows the share of pages (or files, or addresses) affected, capped by the rule's max severity: 50% or more is
high, 10% or more medium, less is low. A warning is one step lower. These conditions are critical whatever the share:

{serious}

## How a rule becomes a finding

- `checks-to-findings.py` adds one grouped finding per client rule that **fails**. Warnings stay in the checklist.
- A rule that names an existing check under *Overlaps* adds no finding: that check already ships the fact.
- Operator rules go to the operator file only, never to the report, `report.md` or `findings.json`.
- The Accessibility rules that fail ship as one finding with a group per rule.
- The report's "Technical checklist" shows every client rule with its status.

Verify a finding before you pass it on: open two of the listed addresses and confirm the fact. The note after each address
says what the rule saw (the Disallow line, the canonical, the noindex). An Accessibility note names the axe rule id and up
to two element selectors: open the page at phone width and find the element with the browser's developer tools.

## What the catalog never reports

The length of a title or a meta description; several H1 elements on one page; a site's own star rating; llms.txt in a
sitemap; og:type. Hidden text, tabs, social profile links, authorship and "trust signal" advice are operator notes only.
"""


def markdown():
    from rules.catalog import CATALOG, POINTERS
    from rules.core import ALWAYS_SERIOUS
    cats = list(dict.fromkeys(r.category for r in CATALOG))
    out = [INTRO.format(n=len(CATALOG), c=len(cats), client=sum(1 for r in CATALOG if r.audience == "client"),
                        operator=sum(1 for r in CATALOG if r.audience == "operator"),
                        serious="\n".join(f"- {v};" for v in ALWAYS_SERIOUS.values()).rstrip(";") + ".")]
    for c in cats:
        rs = [r for r in CATALOG if r.category == c]
        out += [f"## {c} ({len(rs)} rules)", "",
                "| id | name | audience | max severity | overlaps an existing check |", "|---|---|---|---|---|"]
        for r in rs:
            out.append(f"| `{r.id}` | {r.name} | {r.audience} | {r.max_severity} | {'yes' if r.overlaps else 'no'} |")
        out.append("")
        ps = [p for p in POINTERS if p["category"] == c]
        for p in ps:
            out.append(f"{p['subject']}: see `{p['points_at']}`. {p['why']}")
            out.append("")
        for r in rs:
            out += [f"### {r.id}: {r.name}", "",
                    f"- **Checks:** {r.checks}",
                    f"- **Why it matters:** {r.why}",
                    f"- **Fix:** {r.fix}",
                    f"- **Can be wrong when:** {r.false_positives}",
                    f"- **Needs:** {r.needs} · **audience:** {r.audience} · **scope:** {r.scope} · "
                    f"**max severity:** {r.max_severity}"]
            if r.overlaps:
                out.append(f"- **Overlaps:** {r.overlaps}. This rule adds no finding of its own.")
            if r.client_title:
                out.append(f"- **Finding title:** \"{r.client_title[1]}\"")
            out.append("")
    return "\n".join(out).rstrip() + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: rules/doc.py RULES.md")
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        f.write(markdown())
    print(f"wrote {sys.argv[1]}")
