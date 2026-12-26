"""JavaScript Rendering rules: what changes when a browser runs the page's scripts. Ids: js-*.

INPUT: the browser render this audit already makes (render-check.py, step 4: the home, service and deep pages and up to
two pages the crawl read with no words; rules/renderdata.py), compared with the crawl record of the same address (raw
HTML). When render-check.py's own raw fetch disagrees with the crawl on the compared value, the page changed between the
crawl and the render and is not judged for that value. Two rules read the crawl only (extract schema 7: #! links,
document.write). Shares are of the rendered sample, never of the whole site.
OVERLAPS, no second finding: the missing title / description / H1 findings of the raw crawl; checks-to-findings.py's
"JavaScript rewrites your page titles" (render.log TITLE DIFFERS) and "empty shells until JavaScript runs" (render-check
CONTENT: CSR) findings; content-attribution.py (step 9) explains a raw-vs-rendered word gap; session-title-check.py (a
stale <head> on soft navigation) is a different fact: here one cold load is compared with its raw HTML.
THE 5-SECOND READ: the render is read at 5 s of page time in a window as tall as the page (render-check.py's verdict
read), the way Google's renderer reads it. js-content-rendered, js-server-rendering, js-links-rendered, js-failed-files
and js-console-errors judge only pages read that way (R.timed_sample): an older record is not measured. js-failed-files
reports the site's own scripts refused by its Content-Security-Policy (a warning); js-own-files-refused (operator only)
lists the site's own scripts, stylesheets and data requests answered 429 (a renderer does not retry a file);
js-console-errors reports inline scripts and event handlers the page's own policy refuses (a warning, operator only).
ITEM BY ITEM (R.snapped: the 5 s read, the late read at 15 s, the scroll read):
  js-content-after-5s     links, JSON-LD, head tags or main text only in the late read.
  js-scroll-only-content  items only in the scroll read (not in the 5 s or late read).
  js-schema-only-rendered JSON-LD types only after scripts run. Text that only scripts add is js-content-rendered /
                          js-server-rendering, links are js-script-only-links: one client finding per fault.
  js-script-only-links    pages linked only by script-added links on the rendered pages. js-links-rendered stays the
                          operator count.
OPERATOR ONLY: console errors (no count of errors is a search engine's line), the "more than twice the links" line,
document.write (advice, no fault on its own).
"""
import re
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host, strip_slash_key, page_number
from rules.core_rules import html_
from rules.links import on_site
from rules.security import real
from rules import renderdata as R
import crawl_transport as _tx

CAT = "JavaScript Rendering"

POINTERS = [
    {"category": CAT, "subject": "Scripts and stylesheets robots.txt blocks", "points_at": "cr-robots-blocks-css-js",
     "why": "It reads robots.txt for Googlebot (Allow lines too) against the site's own scripts and stylesheets."},
]

_SAMPLE_FP = ("A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up "
              "to two pages the crawl read with no words), not the whole site. A page whose code changed between the "
              "crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages "
              "the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown).")


def need7(ctx, *names):
    """Fields added by extract schema 7. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or ctx.pages
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 7)")


# ---- raw (crawl) vs rendered -------------------------------------------------------------------------------------
def _crawl_value(field, row):
    if field == "title":
        return (row.get("title") or "").strip()
    if field == "description":
        return (row.get("meta_description") or "").strip()
    if field == "h1":
        return [x for x in ((row.get("headings") or {}).get("h1") or [])]
    if field == "canonical":
        return _abs(row.get("final_url") or row["url"], row.get("canonical"))
    if field == "robots":
        v = row.get("meta_robots_tag")
        return _flags(v if v is not None else ([x.get("content") for x in row.get("robots_meta_raw") or []
                                                 if re.match(r"^(robots|googlebot)$", x.get("name") or "", re.I)]))
    if field == "links":
        return len(row.get("internal_links") or []) + len(row.get("external_links") or [])
    raise KeyError(field)


def _dom_value(field, d, base):
    if field == "title":
        return (d.get("title") or "").strip()
    if field == "description":
        return (d.get("description") or "").strip()
    if field == "h1":
        return list(d.get("h1") or [])
    if field == "canonical":
        return _abs(d.get("final_url") or base, d.get("canonical")) if d.get("has_canonical") or d.get("canonical") else ""
    if field == "robots":
        return _flags(d.get("robots") or [])
    if field == "links":
        return int(d.get("links") or 0)
    raise KeyError(field)


def _abs(base, href):
    href = (href or "").strip()
    if not href:
        return ""
    try:
        return urljoin(base, href).split("#")[0]
    except ValueError:
        return href


def _flags(v):
    """-> (noindex, nofollow) of meta robots values (one definition of noindex: crawl_transport.robots_noindex)."""
    vals = v if isinstance(v, list) else [v or ""]
    txt = ", ".join(str(x or "") for x in vals)
    return (_tx.robots_noindex(vals), bool(re.search(r"(?<![\w-])(nofollow|none)(?![\w-])", txt, re.I)))


def _same(field, a, b):
    if field in ("title", "description"):
        return R.same_text(a, b)
    if field == "h1":
        return [" ".join(x.split()) for x in a] == [" ".join(x.split()) for x in b]
    if field == "canonical":
        return (not a and not b) or (bool(a) and bool(b) and url_key(a) == url_key(b))
    return a == b


def compare(ctx, field, timed=False):
    """-> (pairs [(page, raw value, rendered value, note)], skipped [why]). raw = the crawl's value; when the crawl did
    not read the address, render-check.py's own raw fetch (said in the note). timed=True: only pages read at
    5 s of page time in a stretched window (R.timed_sample; NotMeasured on a record made before that)."""
    pairs, skipped = [], []
    for p in (R.timed_sample(ctx) if timed else R.sample(ctx)):
        rendered = _dom_value(field, p.desktop, p.url)
        own_raw = _dom_value(field, dict(p.raw, final_url=p.url), p.url) if p.raw else None
        if p.row is not None and p.row.get("status") == 200:
            raw = _crawl_value(field, p.row)
            if own_raw is not None and not _same(field, raw, own_raw):
                skipped.append(f"{p.url}: the page's code changed between the crawl and the render")
                continue
            pairs.append((p, raw, rendered, ""))
        elif own_raw is not None:
            pairs.append((p, own_raw, rendered, " (the crawl did not read this page; compared with the raw HTML our "
                                                "browser check fetched)"))
        else:
            skipped.append(f"{p.url}: no raw HTML to compare")
    if not pairs:
        raise NotMeasured("no rendered page could be compared with its raw HTML: " + "; ".join(skipped[:3]))
    return pairs, skipped


def _note(ctx, n, skipped):
    return R.sample_note(ctx, n) + (f"; {len(skipped)} not compared ({skipped[0]})" if skipped else "")


def _short(s, n=70):
    s = " ".join((s or "").split())
    return (s[:n] + "…") if len(s) > n else s


# =================================================================================================== present after JS
def _missing(ctx, field, label):
    pages = R.sample(ctx)
    items = []
    for p in pages:
        if not _dom_value(field, p.desktop, p.url):
            had = None
            if p.row is not None:
                had = _crawl_value(field, p.row)
            items.append(Item(p.url, f"no {label} after scripts run" + (
                f"; the raw HTML had one" if had else "; the raw HTML has none either" if had is not None else "")))
    return Outcome(len(pages), items, population=len(pages), note=R.sample_note(ctx, len(pages)))


@rule(id="js-title-missing-rendered", category=CAT,
      name="Rendered pages without a title",
      checks="Pages of the browser render whose title is missing or empty after the page's scripts run.",
      why="Google indexes the page as its browser sees it; with no title there, Google writes its own headline.",
      fix="Write the title in the page's HTML on the server, so it is there before and after scripts run.",
      needs="render", audience="client", max_severity="medium",
      overlaps="the crawl's missing-title finding (raw HTML) and checks-to-findings.py 'JavaScript rewrites your page "
               "titles' (a title the scripts removed); this rule adds no finding",
      false_positives=_SAMPLE_FP)
def r_title_missing_rendered(ctx):
    return _missing(ctx, "title", "title")


@rule(id="js-description-missing-rendered", category=CAT,
      name="Rendered pages without a meta description",
      checks="Pages of the browser render with no meta description (or an empty one) after the scripts run.",
      why="Without a description Google picks a sentence from the page for the text under the headline.",
      fix="Write the meta description in the page's HTML on the server.",
      needs="render", audience="client", max_severity="low",
      overlaps="build-crawl-report.js missing meta description finding (raw HTML) and js-description-changed (a "
               "description the scripts removed); this rule adds no finding",
      false_positives=_SAMPLE_FP)
def r_description_missing_rendered(ctx):
    return _missing(ctx, "description", "meta description")


@rule(id="js-h1-missing-rendered", category=CAT,
      name="Rendered pages without a main heading (H1)",
      checks="Pages of the browser render with no H1 heading (or only empty ones) after the scripts run.",
      why="The H1 tells readers and Google what the page is about.",
      fix="Put the page's main heading in its HTML as an H1.",
      needs="render", audience="client", max_severity="low",
      overlaps="the crawl's missing-H1 finding (raw HTML) and checks-to-findings.py 'empty shells until JavaScript "
               "runs'; this rule adds no finding",
      false_positives=_SAMPLE_FP + " A heading drawn as an image or styled <div> is not an H1.")
def r_h1_missing_rendered(ctx):
    pages = R.sample(ctx)
    items = [Item(p.url, "no H1 after scripts run") for p in pages
             if not any((x or "").strip() for x in p.desktop.get("h1") or [])]
    return Outcome(len(pages), items, population=len(pages), note=R.sample_note(ctx, len(pages)))


@rule(id="js-canonical-missing-rendered", category=CAT,
      name="Rendered pages without a canonical tag",
      checks="Pages of the browser render with no <link rel=canonical> after the scripts run.",
      why="The canonical tells Google which address to keep when one page answers at several addresses.",
      fix="Write the canonical tag in the page's HTML on the server.",
      needs="render", audience="client", max_severity="low",
      overlaps="co-canonical-missing (the same fact in the raw HTML) and js-canonical-changed (a canonical the "
               "scripts removed); this rule adds no finding",
      false_positives=_SAMPLE_FP + " A canonical is optional on a page with one address.")
def r_canonical_missing_rendered(ctx):
    pages = R.sample(ctx)
    items = [Item(p.url, "no canonical after scripts run", "warn") for p in pages
             if not (p.desktop.get("canonical") or "").strip()]
    return Outcome(len(pages), items, population=len(pages), note=R.sample_note(ctx, len(pages)))


# =================================================================================================== raw vs rendered
@rule(id="js-canonical-changed", category=CAT,
      name="Pages whose canonical tag is changed by JavaScript",
      checks="The canonical address in the raw HTML compared with the one after the scripts run: a different "
             "address, or a canonical the scripts removed, is a problem; a canonical added only by scripts is a "
             "warning.",
      why="Google reads the raw HTML first and the rendered page later. Two different canonicals make Google choose, "
          "and its choice may not be the page you want in search.",
      fix="Write the one correct canonical in the HTML on the server and stop the script (or plugin) from changing it.",
      needs="render", audience="client", max_severity="medium",
      false_positives=_SAMPLE_FP + " The same address written differently (a trailing slash, letter case of the "
                      "host) is the same canonical. X-Robots-Tag and Link headers are not compared.")
def r_canonical_changed(ctx):
    pairs, skipped = compare(ctx, "canonical")
    items = []
    for p, raw, ren, why in pairs:
        if _same("canonical", raw, ren):
            continue
        if raw and ren:
            items.append(Item(p.url, f"raw HTML {_short(raw)}, after scripts {_short(ren)}{why}"))
        elif raw:
            items.append(Item(p.url, f"raw HTML {_short(raw)}, removed by scripts{why}"))
        else:
            items.append(Item(p.url, f"none in the raw HTML, added by scripts: {_short(ren)}{why}", "warn"))
    return Outcome(len(pairs), items, population=len(pairs), note=_note(ctx, len(pairs), skipped))


@rule(id="js-robots-changed", category=CAT,
      name="Pages whose noindex or nofollow is changed by JavaScript",
      checks="noindex and nofollow in <meta name=robots> (and googlebot) in the raw HTML compared with the page after "
             "the scripts run: a different noindex is a problem, a different nofollow a warning.",
      why="Google stops at a noindex in the raw HTML and may never run the scripts that remove it; a noindex added "
          "by a script can drop a page from search that the raw HTML lets in.",
      fix="Set the robots tag in the HTML on the server, the same as the page should end up, and remove the script "
          "that changes it.",
      needs="render", audience="client", max_severity="high",
      false_positives=_SAMPLE_FP + " The X-Robots-Tag header is not compared (scripts cannot change it).")
def r_robots_changed(ctx):
    pairs, skipped = compare(ctx, "robots")
    items = []
    for p, raw, ren, why in pairs:
        if raw[0] != ren[0]:
            items.append(Item(p.url, ("noindex in the raw HTML, removed by scripts" if raw[0]
                                      else "noindex added by scripts") + why))
        elif raw[1] != ren[1]:
            items.append(Item(p.url, ("nofollow in the raw HTML, removed by scripts" if raw[1]
                                      else "nofollow added by scripts") + why, "warn"))
    return Outcome(len(pairs), items, population=len(pairs), note=_note(ctx, len(pairs), skipped))


@rule(id="js-title-changed", category=CAT,
      name="Pages whose title is changed by JavaScript",
      checks="The <title> in the raw HTML compared with the title after the scripts run (spaces ignored).",
      why="Google may index either title, depending on whether its rendering pass runs; other search engines and "
          "some AI crawlers read only the raw one.",
      fix="Write the final title in the HTML on the server; retire the script or tag-manager test that changes it.",
      needs="render", audience="client", max_severity="medium",
      overlaps="checks-to-findings.py 'JavaScript rewrites your page titles' (render-check.py TITLE DIFFERS, the same "
               "pages); this rule adds no finding",
      false_positives=_SAMPLE_FP + " A title that changes on its own (a counter, a rotating test) reads as changed.")
def r_title_changed(ctx):
    pairs, skipped = compare(ctx, "title")
    items = [Item(p.url, f"raw HTML '{_short(raw, 60)}', after scripts '{_short(ren, 60)}'{why}")
             for p, raw, ren, why in pairs if not _same("title", raw, ren)]
    return Outcome(len(pairs), items, population=len(pairs), note=_note(ctx, len(pairs), skipped))


@rule(id="js-description-changed", category=CAT,
      name="Pages whose meta description is changed by JavaScript",
      checks="The meta description in the raw HTML compared with the one after the scripts run. A warning.",
      why="Which description Google shows then depends on its rendering pass.",
      fix="Write the final description in the HTML on the server.",
      needs="render", audience="client", max_severity="low",
      false_positives=_SAMPLE_FP + " A warning only: the description is a suggestion to Google, not a ranking signal.")
def r_description_changed(ctx):
    pairs, skipped = compare(ctx, "description")
    items = [Item(p.url, f"raw HTML '{_short(raw, 50)}', after scripts '{_short(ren, 50)}'{why}", "warn")
             for p, raw, ren, why in pairs if not _same("description", raw, ren)]
    return Outcome(len(pairs), items, population=len(pairs), note=_note(ctx, len(pairs), skipped))


@rule(id="js-h1-changed", category=CAT,
      name="Pages whose H1 headings are changed by JavaScript",
      checks="The H1 headings in the raw HTML compared with those after the scripts run (text and order). A warning.",
      why="Crawlers that do not run scripts, some AI crawlers among them, read a different main heading than "
          "visitors and Google's renderer.",
      fix="Write the final H1 in the HTML on the server.",
      needs="render", audience="client", max_severity="low",
      false_positives=_SAMPLE_FP + " Sliders and typing effects that rewrite a heading read as changed; a warning.")
def r_h1_changed(ctx):
    pairs, skipped = compare(ctx, "h1")
    items = [Item(p.url, f"raw HTML {[_short(x, 40) for x in raw[:2]]}, after scripts {[_short(x, 40) for x in ren[:2]]}"
                  f"{why}", "warn")
             for p, raw, ren, why in pairs if not _same("h1", raw, ren)]
    return Outcome(len(pairs), items, population=len(pairs), note=_note(ctx, len(pairs), skipped))


# =================================================================================================== content in the HTML
def _verdicts(ctx):
    """The content verdict counts only when it was read at 5 s of page time (R.timed_sample)."""
    pages = [p for p in R.timed_sample(ctx) if p.rec.get("content") in ("SSR", "PARTIAL", "CSR")]
    if not pages:
        raise NotMeasured("the browser render record has no content verdict")
    return pages


@rule(id="js-content-rendered", category=CAT,
      name="Pages whose text appears only after JavaScript runs",
      checks="render-check.py's verdict per rendered page, with the rendered page read at 5 seconds of page time in a "
             "window as tall as the page (the way Google's renderer reads it): the raw HTML holds under 40% of the "
             "words the browser shows (client-rendered) is a problem; 40% to 85% (partly rendered) is a warning.",
      why="Some AI crawlers never or almost never run a page's scripts (ClaudeBot and GPTBot when measured), so for "
          "them the raw HTML is the whole page; others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts. "
          "GPTBot and OAI-SearchBot are both OpenAI's: GPTBot gathers training data, OAI-SearchBot feeds ChatGPT "
          "search. Google and Bing read the raw HTML first and render later. Text that only scripts add is missed by "
          "some AI crawlers, is not guaranteed to reach any of them, and can be late or missing in Google and Bing.",
      fix="Render the page's text on the server (server-side rendering or static generation).",
      needs="render", audience="client", max_severity="high",
      overlaps="checks-to-findings.py 'pages are empty shells until JavaScript runs' (render-check.py CONTENT: CSR) "
               "and content-attribution.py (which block holds the script-only words); this rule adds no finding",
      false_positives=_SAMPLE_FP + " Review widgets, chat boxes and sliders that add text count as script-only words "
                      "(content-attribution.py names the block); carousel copies are not counted (render-check.py). "
                      "Text a script adds after 5 seconds of page time is not in the rendered side (Google's renderer "
                      "has stopped by then). A render record made before the 5-second read is not judged.")
def r_content_rendered(ctx):
    pages = _verdicts(ctx)
    items = []
    for p in pages:
        v, wr = p.rec.get("content"), p.rec.get("words_ratio")
        note = (f"raw HTML holds {wr:.0%} of the {p.rec.get('words_rendered')} words shown"
                if isinstance(wr, (int, float)) else v)
        if v == "CSR":
            items.append(Item(p.url, note))
        elif v == "PARTIAL":
            items.append(Item(p.url, note, "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages)))


@rule(id="js-server-rendering", category=CAT,
      name="Site renders its pages in the browser instead of the server",
      checks="Whether render-check.py found any rendered page client-rendered (the raw HTML under 40% of the words "
             "the browser shows at 5 seconds of page time): one is a problem for the site.",
      why="A client-rendered site depends on Google's deferred rendering pass for every page. Some AI crawlers never "
          "or almost never run a page's scripts (ClaudeBot and GPTBot when measured), so they see empty pages; others "
          "do run scripts, but no AI crawler is sure to. GPTBot gathers OpenAI's training data; ChatGPT search "
          "reads through OAI-SearchBot, which did run scripts when measured.",
      fix="Turn on server-side rendering, static generation or pre-rendering in the site's framework.",
      needs="render", audience="client", max_severity="high", scope="site",
      overlaps="checks-to-findings.py 'pages are empty shells until JavaScript runs' (the same verdict); this rule "
               "adds no finding",
      false_positives=_SAMPLE_FP + " One page built by a widget can be client-rendered on an otherwise server-rendered "
                      "site: the note lists which. A render record made before the 5-second read is not judged.")
def r_server_rendering(ctx):
    pages = _verdicts(ctx)
    csr = [p for p in pages if p.rec.get("content") == "CSR"]
    items = [Item(ctx.seed or csr[0].url, f"{len(csr)} of {len(pages)} rendered pages client-rendered, e.g. {csr[0].url}")] if csr else []
    return Outcome(len(pages), items, population=1, note=R.untimed_note(ctx, len(pages)))


@rule(id="js-links-rendered", category=CAT,
      name="Pages whose links are mostly added by JavaScript",
      checks="Rendered pages (read at 5 seconds of page time in a window as tall as the page) with more than twice "
             "the links of their raw HTML and at least 10 more (a convention). Operator only: the line is "
             "not Google's.",
      why="Links that exist only after scripts run are found late by Google and are missed by crawlers that do not "
          "run scripts. Some AI crawlers are of that kind (ClaudeBot ran none and GPTBot almost none when measured); "
          "others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts, but no AI crawler is sure to.",
      fix="Write the menu and the main links in the HTML on the server.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only (no search engine publishes a limit). " + _SAMPLE_FP +
                      " Cookie boxes, chat and share widgets add links that are not navigation. Links a script adds "
                      "after 5 seconds of page time are not counted. A render record made before the 5-second read "
                      "is not judged.")
def r_links_rendered(ctx):
    pairs, skipped = compare(ctx, "links", timed=True)
    items = [Item(p.url, f"{raw} links in the raw HTML, {ren} after scripts{why}", "warn")
             for p, raw, ren, why in pairs if ren > 2 * raw and ren - raw >= 10]
    return Outcome(len(pairs), items, population=len(pairs), note=_note(ctx, len(pairs), skipped))


# =================================================================================================== crawl-only
@rule(id="js-hashbang-links", category=CAT,
      name="Pages that link with #! addresses (the retired AJAX crawling scheme)",
      checks="HTML pages with links to #! routes on this site (/#!/page) or <meta name=fragment content=\"!\". A bare "
             "href=\"#!\" (a do-nothing link) is not counted.",
      why="Google stopped supporting the #! scheme in 2018 and drops everything after # from an address, so every #! "
          "route reads as one page.",
      fix="Give each view a real address (the History API: /page instead of /#!/page) and link to those.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Links written by scripts after load are not in the raw crawl. A site that only uses #! for "
                      "in-page widgets (tabs) is listed too: check that the links lead to content of their own.")
def r_hashbang(ctx):
    need7(ctx, "hashbang", "meta_fragment")
    pages = real(ctx)          # each address once, ?utm copies and bot-check pages out
    items = []
    for p in pages:
        hb = p.get("hashbang") or {}
        if hb.get("n") or p.get("meta_fragment"):
            items.append(Item(p["url"], (f"{hb.get('n')} #! link(s), e.g. {(hb.get('samples') or [''])[0][:80]}"
                                         if hb.get("n") else "") + ("; " if hb.get("n") and p.get("meta_fragment") else "")
                              + ("meta fragment tag" if p.get("meta_fragment") else "")))
    return Outcome(len(pages), items, population=len(pages))


@rule(id="js-document-write", category=CAT,
      name="Pages whose inline scripts use document.write",
      checks="HTML pages with an inline script that calls document.write() or document.writeln(). Operator only: "
             "advice, no fault on its own.",
      why="Chrome refuses scripts inserted with document.write on slow connections, and it delays the page.",
      fix="Insert the element with the DOM (appendChild) or load the script with async.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (no fault on its own). Scripts loaded from files are not read; a call inside a "
                      "branch that never runs is counted.")
def r_document_write(ctx):
    need7(ctx, "document_write")
    pages = real(ctx)          # each address once, ?utm copies and bot-check pages out
    return Outcome(len(pages), [Item(p["url"], f"{p['document_write']} inline script(s)", "warn")
                                for p in pages if p.get("document_write")], population=len(pages))


# =================================================================================================== console and files
@rule(id="js-console-errors", category=CAT,
      name="Pages with script errors in the browser",
      checks="Uncaught script errors (a problem) and console errors (a warning) while the browser rendered the page "
             "(up to 5 seconds of page time), and inline scripts or event handlers of the page that its own "
             "Content-Security-Policy refuses (a warning). Operator only: no number of errors is a Google line.",
      why="A script that stops can leave menus, forms or content missing for visitors and for Google's renderer.",
      fix="Open the page with the browser's developer tools and fix the first error listed.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only (no search engine publishes a limit). " + _SAMPLE_FP + " Our headless browser "
                      "has no extensions or logins. What the site's own security policy refuses is not counted as a "
                      "console error; refused inline code of the page itself is a warning (a report-only policy "
                      "refuses nothing and is not counted). An inline script that a third-party script inserts is "
                      "counted as the page's own. A render record made before the 5-second read is not judged.")
def r_console_errors(ctx):
    pages = R.timed_sample(ctx)
    items = []
    for p in pages:
        c = p.desktop.get("console") or {}
        inl = refused_inline(ctx, p)
        said = (f"; its security policy refused {len(inl)} inline script(s) or event handler(s) of its own "
                f"({inl[0].get('directive') or 'no directive named'})") if inl else ""
        if c.get("exceptions"):
            items.append(Item(p.url, f"{c['exceptions']} uncaught error(s), {c.get('errors', 0)} console error(s): "
                                     f"{(c.get('samples') or [''])[0][:120]}{said}"))
        elif c.get("errors"):
            items.append(Item(p.url, f"{c['errors']} console error(s): {(c.get('samples') or [''])[0][:120]}{said}",
                              "warn"))
        elif inl:
            items.append(Item(p.url, said[2:], "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages)))


def _csp_refusals(p):
    """What the page's own Content-Security-Policy refused in the render (render-check.py
    console.policy), report-only policies left out (they refuse nothing)."""
    return [x for x in (p.desktop.get("console") or {}).get("policy") or []
            if isinstance(x, dict) and x.get("csp") and not x.get("report_only")]


def refused_inline(ctx, p):
    """Inline scripts and event handlers of the page (the entry names this site's page) refused by its policy."""
    return [x for x in _csp_refusals(p) if x.get("blocked") == "inline" and x.get("kind") in ("script", "handler")
            and (not x.get("page") or on_site(ctx, x["page"]))]


_MAIN_TYPES = ("Script", "Stylesheet", "Font", "Document")
_RATE_TYPES = ("Script", "Stylesheet", "Fetch", "XHR")  # the site's own code and data files
_SKIP_PATH = re.compile(r"/cdn-cgi/", re.I)          # the CDN's own files (Cloudflare), not the site's


def failed_files(ctx, p):
    """-> [(row, level)] files of one render that failed (a redirect that ends on an error is rd-resource-redirect-
    broken's): own-site scripts, stylesheets, fonts and frames = fail; other files and other hosts = warning. 401, 403
    406 and 429 are unknown (a refusal of the audit's request: a 429 on the site's own code and data files is
    js-own-files-refused's, operator only). This site's own scripts refused by the page's own
    Content-Security-Policy are a warning (row['why'] says so)."""
    redir = {r.get("url") for r in (p.desktop.get("requests") or {}).get("redirected") or []}
    declared = {url_key(_abs((p.row or {}).get("final_url") or p.url, x.get("href")))
                for x in ((p.row or {}).get("icon_links") or []) if isinstance(x, dict) and x.get("href")}
    out = []
    for r in (p.desktop.get("requests") or {}).get("failed") or []:
        u, st = r.get("url") or "", r.get("status")
        if u in redir or _SKIP_PATH.search(u):
            continue
        if st in R.UNKNOWN_ST:
            continue
        if urlsplit(u).path == "/favicon.ico" and not urlsplit(u).query and url_key(u) not in declared:
            continue                     # the browser asks every site for /favicon.ico on its own; not the page's file
        own = on_site(ctx, u)
        out.append((r, "fail" if own and r.get("type") in _MAIN_TYPES else "warn"))
    seen = set()
    why_csp = "refused by the page's own security policy (Content-Security-Policy)"
    for r in (p.desktop.get("requests") or {}).get("blocked") or []:
        u = r.get("url") or ""
        if r.get("reason") == "csp" and r.get("type") == "Script" and on_site(ctx, u) and u not in seen:
            seen.add(u)
            out.append((dict(r, why=why_csp), "warn"))
    for x in _csp_refusals(p):          # the console names refusals the request list may not hold
        u = x.get("blocked") or ""
        if x.get("kind") == "script" and u.startswith("http") and on_site(ctx, u) and u not in seen:
            seen.add(u)
            out.append(({"url": u, "type": "Script", "status": None, "error": None,
                         "why": why_csp + (f": {x['directive']}" if x.get("directive") else "")}, "warn"))
    return out


@rule(id="js-failed-files", category=CAT,
      name="Pages that load files which fail",
      checks="Files the browser requested while rendering the page (up to 5 seconds of page time) that answered 404, "
             "410 or 5xx or did not load (a network error): this site's scripts, stylesheets, fonts and frames are a "
             "problem; images, data requests and other sites' files are warnings. This site's own scripts that the "
             "page's own Content-Security-Policy refuses are warnings.",
      why="A missing script or stylesheet can break the menu, the layout or a form, for visitors and for Google's "
          "renderer. Google's renderer asks for each file once and does not try again, so a file that fails during "
          "the render is missing from what Google sees.",
      fix="Fix or remove the reference to each failing file (the address is listed); allow the site's own scripts in "
          "its security policy.",
      needs="render", audience="client", max_severity="medium",
      false_positives=_SAMPLE_FP + " The browser's own /favicon.ico request is left out unless the page names that "
                      "icon. Answers 401, 403, 406 and 429 are unknown (a refusal of our browser; a 429 on the "
                      "site's own code and data files is listed by js-own-files-refused, operator only). Files the "
                      "browser refused under the site's "
                      "security policy are not failures, except the site's own scripts (a warning); a cancelled "
                      "request is not counted. A file that redirects to an error is listed by "
                      "rd-resource-redirect-broken. A render record made before the 5-second read is not judged.")
def r_failed_files(ctx):
    pages = R.timed_sample(ctx)
    items = []
    for p in pages:
        ff = failed_files(ctx, p)
        if not ff:
            continue
        lvl = "fail" if any(l == "fail" for _r, l in ff) else "warn"
        r0 = next(r for r, l in ff if l == lvl)
        items.append(Item(p.url, f"{len(ff)} file(s), e.g. {r0.get('type') or 'file'} {r0.get('url', '')[:90]} "
                                 f"({r0.get('why') or r0.get('status') or r0.get('error')})", lvl))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages)))


def refused_own_files(ctx, p):
    """The site's own scripts, stylesheets and data requests the server answered 429 during the render
    (a refusal of the audit's request; whether Google is refused too only the server's log shows)."""
    redir = {r.get("url") for r in (p.desktop.get("requests") or {}).get("redirected") or []}
    return [r for r in (p.desktop.get("requests") or {}).get("failed") or []
            if r.get("status") == 429 and r.get("type") in _RATE_TYPES and (r.get("url") or "") not in redir
            and not _SKIP_PATH.search(r.get("url") or "") and on_site(ctx, r.get("url") or "")]


@rule(id="js-own-files-refused", category=CAT,
      name="Pages whose own files the server refused (429) during the render",
      checks="The site's own scripts, stylesheets and data requests (fetch, XHR) that the server answered 429 (too "
             "many requests) while the browser rendered the page, up to 5 seconds of page time. A warning. Operator "
             "only: the server refused the audit's request, and whether it refuses Google too only the server's log "
             "shows.",
      why="Google's renderer asks for each file once and does not retry a failed one, so a file the server refuses "
          "during a render is missing from what Google indexes for that page.",
      fix="Check the server's log for 429 answers to verified Googlebot on script, style and data paths; if there are "
          "any, exempt those paths from rate limits or serve them from a cache.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only (a refusal of the audit's own request is not a client finding until the server's "
                      "log shows Google refused too). " + _SAMPLE_FP + " Bot protection that limits the audit server's "
                      "address but not Googlebot reads the same. Other sites' files are not listed. A render record "
                      "made before the 5-second read is not judged.")
def r_own_files_refused(ctx):
    pages = R.timed_sample(ctx)
    items = []
    for p in pages:
        rr = refused_own_files(ctx, p)
        if rr:
            items.append(Item(p.url, f"{len(rr)} own file(s) answered 429, e.g. {rr[0].get('type')} "
                                     f"{(rr[0].get('url') or '')[:90]}: the server refused the audit's request; Google's "
                                     f"renderer does not retry a failed file inside a render", "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages)))


# =================================================================================== the later reads
MIN_BLOCK_WORDS = 1      # a block of numbers only is not text; clocks and counters keep their shape
_ASSET = re.compile(r"\.(?:jpe?g|png|gif|webp|avif|svg|ico|css|js|mjs|woff2?|ttf|otf|eot|mp4|webm|mp3)$", re.I)


def _k(u):
    """One page, whatever the form of its address (www., trailing slash): strip_slash_key."""
    return strip_slash_key(u)


def _path(u):
    s = urlsplit(u or "")
    return (s.path or "/") + (f"?{s.query}" if s.query else "")


def _eg(xs, n=2):
    return ", ".join(_path(x) for x in xs[:n]) + (" ..." if len(xs) > n else "")


def _quote(snap, hs, n=1):
    q = [snap.samples.get(h) for h in hs if snap.samples.get(h)]
    return ", ".join("'" + _short(x, 60) + "'" for x in q[:n])


def _new_text(after, before_list):
    """Blocks of the later read that no earlier read had: a new text (hash) whose shape is new too (a clock or a counter
    that ticks keeps its shape) and that has at least MIN_BLOCK_WORDS words."""
    hs, shapes = set(), set()
    for b in before_list:
        hs |= set(b.blocks)
        shapes |= b.shapes
    return [h for h, (shape, w) in after.blocks.items() if h not in hs and shape not in shapes and w >= MIN_BLOCK_WORDS]


def _new_links(ctx, after, before_list):
    have = {_k(u) for b in before_list for u in b.links}
    return [u for u in after.links if _k(u) not in have and not ctx.hidden_on_purpose(u)]


def _same_shape(a, b):
    n = lambda x: re.sub(r"\d+", "#", " ".join((x or "").split()).lower())
    return n(a) == n(b)


def _linked_raw(ctx):
    """Every address a crawled page links with <a href> in its raw HTML (ctx.inlinks), in _k form."""
    if not hasattr(ctx, "_memo_linked"):
        ctx._memo_linked = {_k(k) for k in ctx.inlinks}
    return ctx._memo_linked


def _cap_note(ctx):
    return (f"; the crawl was not complete ({ctx.capped_why}), so an HTML link may sit on a page it did not reach: "
            f"listed as a warning") if ctx.capped else ""


_B_FP = ("Only the pages rendered for the audit are judged (the home page, the service and deep pages named for the "
         "audit, up to two pages the crawl read with no words), not the whole site. Pages the browser could not load, "
         "a bot-check page, answers 401, 403 or 429, and a render not read at 5 seconds of page time are left out. A "
         "render record made before these reads is not judged.")


@rule(id="js-content-after-5s", category=CAT,
      name="Pages that add content more than 5 seconds after they load",
      checks="The browser render read at 5 seconds of page time (the way Google's phone renderer reads a page) "
             "compared with a second read at 15 seconds: internal links, structured data (JSON-LD types), a changed "
             "title, canonical or meta robots, or main text (headings, paragraphs and list items with words, not only "
             "numbers) that appear only in the later read are a problem. Pop-ups, cookie notices and chat widgets are "
             "left out, and so are clocks and counters (text whose only change is a number).",
      why="Google's renderer runs a page's scripts for only about 5 seconds of page time. Text, links or business "
          "details your page adds after that are not in the version Google indexes.",
      fix="Put that content in the page's HTML, or insert it as soon as the page loads instead of after a delay.",
      needs="render", audience="client", max_severity="high",
      false_positives="Pop-ups, cookie notices, chat and review widgets that appear late are not page content; they "
                      "are filtered by position and name, but some will slip through. A third-party script that is "
                      "slow only from the audit server can push content past 5 s; page time pauses while files are "
                      "loading, so this is rare. Hydration that re-renders the same words is not new content (text is "
                      "compared by content). A slider or typing effect that swaps one text for another after 5 "
                      "seconds reads as late text; the note quotes it. Google's desktop renderer stops earlier (about "
                      "3 seconds), which is not checked here. "
                      + _B_FP)
def r_content_after_5s(ctx):
    pages = R.snapped(ctx, ("snap", "late"))
    items, skipped = [], []
    for p in pages:
        a, b, late = p.snap(), p.snap("late"), p.desktop.get("late") or {}
        if a.t0 is not None and b.t0 is not None and a.t0 != b.t0:
            skipped.append(f"{p.url}: the page opened another page before the late read")
            continue
        got = []
        links = [] if a.capped else _new_links(ctx, b, [a])
        if links:
            got.append(f"{len(links)} internal link(s) (e.g. {_eg(links)})")
        ld = [t for t in late.get("jsonld_types") or [] if t not in (p.desktop.get("jsonld_types") or [])]
        if ld:
            got.append("structured data " + ", ".join(ld[:3]))
        if "title" in late and not _same_shape(late.get("title"), p.desktop.get("title")):
            got.append(f"the title changes to '{_short(late.get('title'), 50)}'")
        if "canonical" in late:
            c5, cl = _dom_value("canonical", p.desktop, p.url), _dom_value("canonical", dict(late, final_url=p.desktop.get("final_url")), p.url)
            if not _same("canonical", c5, cl):
                got.append(f"the canonical changes to {_short(cl, 60) or 'none'}")
        if "robots" in late and _flags(late.get("robots") or []) != _flags(p.desktop.get("robots") or []):
            got.append("meta robots changes to '" + _short(", ".join(late.get("robots") or []) or "none", 40) + "'")
        text = [] if a.capped else _new_text(b, [a])
        if text:
            got.append(f"{len(text)} text block(s) (e.g. {_quote(b, text)})" if _quote(b, text) else f"{len(text)} text block(s)")
        if got:
            items.append(Item(p.url, f"added after 5 seconds of page time (read at {late.get('at_ms') or '?'} ms): "
                                     + "; ".join(got)))
    note = R.untimed_note(ctx, len(pages) - len(skipped)) + (f"; {len(skipped)} not compared ({skipped[0]})" if skipped else "")
    return Outcome(len(pages) - len(skipped), items, population=len(pages) - len(skipped), note=note)


@rule(id="js-scroll-only-content", category=CAT,
      name="Pages that load items only when a visitor scrolls",
      checks="After the 5-second read in a window as tall as the page (the way Google's renderer reads a page: it "
             "never scrolls), the page is set to a visitor's screen, scrolled to the bottom in 5 steps and read "
             "again. A second, clean load of the page (no cookies or stored data), never scrolled, read at the same "
             "page time, tells scrolling from timers; a page that changes on its own without scrolling is left out. "
             "Internal links that appear only after scrolling and that no crawled page links with a plain link are a "
             "problem; main text or links that crawled pages already link, appearing only after scrolling, are a "
             "warning. Bars fixed or sticky on the screen are left out. Content that loads when it comes into view "
             "(lazy loading) is already in the tall window and is not counted.",
      why="Google and Bing never scroll a page. Items your page loads only when someone scrolls (infinite scroll) are "
          "never seen by them, and pages linked only from those items are not found.",
      fix="Give the list numbered pages with normal links (page 2, page 3), or load the next items when they come into "
          "view instead of on scroll.",
      needs="render", audience="client", max_severity="high",
      false_positives="Back-to-top buttons, sticky headers and scroll animations change on scroll but add no new "
                      "words or links. A loader that combines a scroll listener with an in-view test loads in the "
                      "tall window too and is correctly not flagged. The tall window is capped at 30,000 px; on "
                      "longer pages content below that can read as scroll-only. Content a timer adds is told apart by "
                      "a second load that is never scrolled; a page that changes on its own (a rotating testimonial, "
                      "a news ticker) is not judged, so scroll loading on such a page is missed. "
                      + _B_FP)
def r_scroll_only(ctx):
    pages = R.snapped(ctx, ("snap", "scrolled"))
    linked = _linked_raw(ctx)
    items, skipped = [], []
    for p in pages:
        sc = p.desktop.get("scrolled") or {}
        a, l, s = p.snap(), p.snap("late"), p.snap("scrolled")
        if not sc.get("same_document"):
            skipped.append(f"{p.url}: the page opened another page while it was scrolled")
            continue
        if a.capped or s.capped or (l is not None and l.capped):
            skipped.append(f"{p.url}: too many text blocks or links to compare")
            continue
        if not sc.get("scrolled"):
            continue                                   # no taller than the screen: nothing to scroll, nothing added
        before = [a] + ([l] if l is not None else [])
        # what sits in an element fixed or sticky on the screen (a bar shown on scroll) is left out
        links = [u for u in _new_links(ctx, s, before) if u not in s.pinned_links]
        text = [h for h in _new_text(s, before) if h not in s.pinned_blocks]
        if not links and not text:
            continue
        # only what a load never scrolled lacks at the same page time loaded on scroll (timers are not)
        c = p.control()
        if c is None:
            skipped.append(f"{p.url}: the no-scroll control read failed, so scrolling cannot be told from timers")
            continue
        chg = ((sc.get("control") or {}).get("self_change")) or {}
        if chg.get("changed") is not False:            # a page that changes on its own
            skipped.append(f"{p.url}: the page changes on its own without scrolling (" + (
                f"{chg.get('links', 0)} link(s), {chg.get('blocks', 0)} text block(s) between 15 s and "
                f"{(sc.get('control') or {}).get('at_ms')} ms" if "changed" in chg else "not measured")
                + "), so scrolling cannot be told from it")
            continue
        ck = {_k(u) for u in c.links}
        links = [u for u in links if _k(u) not in ck]
        text = [h for h in text if h not in c.blocks and s.blocks[h][0] not in c.shapes]
        if not links and not text:
            continue
        own = {_k(u) for u in (p.raw_links or [])}
        orphan = [u for u in links if _k(u) not in linked and _k(u) not in own]
        numbered = any((page_number(x.get("href") if isinstance(x, dict) else x) or 0) >= 2
                       for x in ((p.row or {}).get("internal_links") or [])) or \
            any((page_number(u) or 0) >= 2 for u in (p.raw_links or []))
        lst = sc.get("listeners") or {}
        tail = (f"; scroll listeners: {(lst.get('window') or 0) + (lst.get('document') or 0)}"
                if any(isinstance(v, int) for v in lst.values()) else "")
        parts = []
        if links:
            parts.append(f"{len(links)} internal link(s) (e.g. {_eg(links)})"
                         + (f", {len(orphan)} of them linked by no crawled page" if orphan else ", all linked by crawled pages"))
        if text:
            parts.append(f"{len(text)} text block(s) (e.g. {_quote(s, text)})" if _quote(s, text) else f"{len(text)} text block(s)")
        if orphan:
            lvl, why = ("warn", _cap_note(ctx)) if ctx.capped else ("fail", "")
        elif links:
            lvl, why = "warn", "; the pages are reached through other links"
        else:                                          # text alone is a warning (the spec's line)
            lvl, why = "warn", ("; the page has numbered-page links" if numbered else "; text only, no new links")
        items.append(Item(p.url, "only after scrolling: " + "; ".join(parts) + why + tail, lvl))
    n = len(pages) - len(skipped)
    note = R.untimed_note(ctx, n) + (f"; {len(skipped)} not compared ({skipped[0]})" if skipped else "")
    return Outcome(n, items, population=n, note=note)


_CSR_NOTE = ("; {n} client-rendered page(s) left out (e.g. {u}): the finding that their text appears only after "
             "JavaScript runs covers them")


def _types(v):
    """JSON-LD types as a set (the crawl joins a list of types with commas)."""
    out = set()
    for t in v or []:
        out |= {x.strip() for x in str(t).split(",") if x.strip()}
    return out


@rule(id="js-schema-only-rendered", category=CAT,
      name="Pages whose structured data exists only after JavaScript runs",
      checks="The JSON-LD types in the browser render at 5 seconds of page time compared with those in the raw HTML: "
             "a type that only scripts add is a problem. A second copy of a type already in the raw HTML is not "
             "counted. Text and links that only scripts add are reported in their own findings, and a page whose text "
             "appears only after JavaScript runs is left to that finding.",
      why="Some AI crawlers read only the HTML your server sends: ClaudeBot ran no scripts and GPTBot almost none "
          "when measured. Others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts. GPTBot and "
          "OAI-SearchBot are both OpenAI's: GPTBot gathers training data, OAI-SearchBot feeds ChatGPT search. "
          "Business details in structured data that scripts add are invisible to the first kind and not guaranteed "
          "to reach any AI crawler.",
      fix="Have the server put the structured data in the page's HTML (server-side rendering, static generation or "
          "prerendering).",
      needs="render", audience="client", max_severity="medium",
      false_positives="Cookie, chat and review widgets can add structured data that is not the site's own. A page "
                      "whose code changed between the crawl and the render is not judged (render-check.py's own raw "
                      "fetch decides). Some AI crawlers ran no page scripts or almost none when measured (ClaudeBot, "
                      "GPTBot) and others did run them (OAI-SearchBot, Meta-ExternalAgent); how much AI tools use "
                      "structured data is not known, so the severity is at most medium. Structured data a script adds "
                      "after 5 seconds is reported as late content, not here. " + _B_FP)
def r_schema_only_rendered(ctx):
    pages = R.timed_sample(ctx)
    items, skipped, n, csr = [], [], 0, []
    for p in pages:
        if p.rec.get("content") == "CSR":       # one fault, one finding (js-content-rendered)
            csr.append(p.url)
            continue
        if "jsonld_types" not in p.desktop:
            skipped.append(f"{p.url}: the render kept no structured data types")
            continue
        own = _types(p.raw.get("jsonld_types")) if "jsonld_types" in p.raw else None
        why = ""
        if p.row is not None and p.row.get("status") == 200 and "jsonld_types" in p.row:
            raw = _types(p.row.get("jsonld_types"))
            if own is not None and own != raw:
                skipped.append(f"{p.url}: the page's code changed between the crawl and the render")
                continue
        elif own is not None:
            raw, why = own, " (the crawl did not read this page; compared with the raw HTML our browser check fetched)"
        else:
            skipped.append(f"{p.url}: no raw HTML to compare")
            continue
        n += 1
        added = [t for t in p.desktop.get("jsonld_types") or [] if t not in raw]
        if added:
            items.append(Item(p.url, "structured data only after scripts run: " + ", ".join(added[:5]) + why))
    cn = _CSR_NOTE.format(n=len(csr), u=csr[0]) if csr else ""
    if not n and not csr:
        raise NotMeasured("no rendered page could be compared with its raw HTML: " + "; ".join(skipped[:3]))
    return Outcome(n, items, population=n, note=_note(ctx, n, skipped) + cn)


@rule(id="js-script-only-links", category=CAT,
      name="Pages linked only by links that scripts add",
      checks="For each rendered page, the addresses of its internal links in the browser render at 5 seconds of page "
             "time, minus those in its raw HTML and minus every address that any crawled page links in its raw HTML. "
             "Cookie, chat and share boxes and login, cart and account addresses are left out. A page linked this way "
             "that is indexable or that the crawl never reached is a problem; one listed in the sitemap is a warning. "
             "Only the rendered pages are compared, a sample of the site; a page whose text appears only after "
             "JavaScript runs is left to that finding.",
      why="Some of your menu or page links are written by JavaScript in the visitor's browser. Crawlers that do not "
          "run JavaScript, some AI crawlers among them, do not see them (ClaudeBot ran no scripts and GPTBot almost "
          "none when measured), and Google follows such links late and only some of the time. GPTBot gathers "
          "OpenAI's training data; ChatGPT search reads through OAI-SearchBot, which did run scripts when "
          "measured, though no AI crawler is sure to.",
      fix="Write the menu and the main links into the page's HTML on the server (most site builders have a "
          "server-rendered menu option).",
      needs="render", audience="client", max_severity="medium",
      false_positives="A sample: only the rendered pages are compared, so on a crawl stopped at its page limit the "
                      "HTML link may sit on a page not reached (every item is then a warning). Personalised, rotating "
                      "or test-variant links differ between renders. Links a script adds after 5 seconds of page time "
                      "are reported as late content, not here. " + _B_FP)
def r_script_only_links(ctx):
    pages = R.snapped(ctx, ("snap", "raw"))
    linked = _linked_raw(ctx)
    items, csr = [], []
    for p in pages:
        if p.rec.get("content") == "CSR":       # one fault, one finding (js-content-rendered)
            csr.append(p.url)
            continue
        a = p.snap()
        own = {_k(u) for u in p.raw_links or []} | {_k(x.get("href") if isinstance(x, dict) else x)
                                                    for x in ((p.row or {}).get("internal_links") or [])}
        own |= {_k(p.url), _k(ctx.seed)}
        fails, warns = [], []
        for u in a.links:
            k = _k(u)
            if k in own or k in linked or ctx.hidden_on_purpose(u) or _ASSET.search(urlsplit(u).path or ""):
                continue
            row = ctx.row(u) or ctx.page(u)
            if row is not None and (row.get("status") != 200 or row.get("redirected") or ctx.noindex(row)):
                continue                          # not an indexable page: a broken or redirected link is another rule's
            insm = bool(ctx.sitemap) and k in ctx.sitemap.loose
            (warns if insm or ctx.capped else fails).append((u, insm, row is None))
            own.add(k)
        if not fails and not warns:
            continue
        allx = fails + warns
        desc = ", ".join(_path(u) + (" (in the sitemap)" if sm else " (not reached by the crawl)" if nr else "")
                         for u, sm, nr in allx[:3]) + (" ..." if len(allx) > 3 else "")
        items.append(Item(p.url, f"{len(allx)} page(s) linked only by script-added links on this rendered page: {desc}"
                                 + (_cap_note(ctx) if ctx.capped else ""), "fail" if fails else "warn"))
    n = len(pages) - len(csr)
    return Outcome(n, items, population=n, note=R.untimed_note(ctx, n)
                   + (_CSR_NOTE.format(n=len(csr), u=csr[0]) if csr else ""))


CLIENT_TITLES = {
    "js-content-after-5s": ("1 page adds content too late for Google to see it",
                            "{n} pages add content too late for Google to see it"),
    "js-scroll-only-content": ("1 page loads items only when a visitor scrolls",
                               "{n} pages load items only when a visitor scrolls"),
    "js-schema-only-rendered": ("1 page has structured data that exists only after JavaScript runs",
                                "{n} pages have structured data that exists only after JavaScript runs"),
    "js-script-only-links": ("1 page links to pages only through links that scripts add",
                             "{n} pages link to pages only through links that scripts add"),
    "js-canonical-changed": ("1 page changes its canonical tag with JavaScript",
                             "{n} pages change their canonical tag with JavaScript"),
    "js-robots-changed": ("1 page changes its noindex or nofollow setting with JavaScript",
                          "{n} pages change their noindex or nofollow setting with JavaScript"),
    "js-description-changed": ("1 page changes its meta description with JavaScript",
                               "{n} pages change their meta description with JavaScript"),
    "js-h1-changed": ("1 page changes its main heading with JavaScript",
                      "{n} pages change their main heading with JavaScript"),
    "js-hashbang-links": ("1 page links with #! addresses Google no longer reads",
                          "{n} pages link with #! addresses Google no longer reads"),
    "js-failed-files": ("1 page loads files that fail", "{n} pages load files that fail"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
