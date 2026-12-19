"""Content rules: duplicates across pages, title/H1/description agreement, text that should not be visible (mojibake,
template code, Markdown), misplaced head tags, dates, and text measures. Ids: ct-*.
Not judged (the kit's policy, report-rules.json): the length or pixel width of a title or description.
OPERATOR ONLY (no search engine publishes a length, count or ratio for these, so they never reach a client page): word
count, reading level, keyword repetition, link density, text-to-HTML ratio, heading length, thin pages against the
site, near duplicates, title template; and hidden text (tabs and hidden copy are allowed).
Heading order, repeated headings, title equal to H1 and duplicate ids are operator notes too: Google says none of them
is a search problem.
"""
import re
import statistics
from collections import defaultdict
from urllib.parse import urljoin, urlsplit, parse_qsl

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import strip_slash_key
from rules.crawl import _crawl_date
from rules.core_rules import html_, indexable, is_listing, title_of
from rules.schema import need4, all_nodes, types_of, first, ARTICLE

CAT = "Content"

POINTERS = [
    {"category": CAT, "subject": "Pages sent with the wrong Content-Type", "points_at": "tc-content-type",
     "why": "It judges the header of every page (not text/html is a problem, no character set anywhere a warning)."},
]


def _norm(t):
    return re.sub(r"\s+", " ", t or "").strip().casefold()


def _words(p):
    v = p.get("visible_words")
    return int(v) if isinstance(v, int) else int(p.get("word_count") or 0)


def _names_itself(p):
    """No canonical, or a canonical that names this address (or its final address); only the trailing slash and
    www. are ignored. A ?utm_source= copy whose canonical names the clean page is a copy, not its own page (a
    looser test that ignored the query string once reported such copies as duplicates)."""
    c = (p.get("canonical") or "").strip()
    if not c:
        return True
    try:
        c = urljoin(p.get("final_url") or p["url"], c).split("#")[0]
    except ValueError:
        return False
    return strip_slash_key(c) in (strip_slash_key(p["url"]), strip_slash_key(p.get("final_url") or p["url"]))


def _own_pages(ctx):
    """Indexable pages that name themselves as the main version, not numbered list pages, each page once
    (x and x/, and its www twin, are one page: tc-host-twin-live reports the twin)."""
    out, done = [], set()
    for p in html_(ctx):
        if not indexable(ctx, p) or not _names_itself(p) or ctx.is_paginated(p) or ctx.hidden_on_purpose(p["url"]):
            continue
        k = strip_slash_key(p.get("final_url") or p["url"])
        if k in done:
            continue
        done.add(k)
        out.append(p)
    return out


def _dupes(pages, key, note):
    """First page of each group kept; every later page with the same key listed."""
    seen, items = {}, []
    for p in pages:
        k = key(p)
        if not k:
            continue
        if k in seen:
            items.append(Item(p["url"], note(p, seen[k])))
        else:
            seen[k] = p["url"]
    return items


_LIST_KEYS = {"author", "category", "cat", "tag", "s", "q", "search", "filter", "sort", "orderby", "order",
              "month", "year", "page", "paged", "offset", "start"}


def _listing_like(u):
    """Category, tag, author and paged list pages (is_listing), and the same lists reached by a query
    (?author=, ?category=, ?s=, ?sort= ...): their H1 and description are the list's, not a page's."""
    return is_listing(u) or bool({k.lower() for k, _ in parse_qsl(urlsplit(u).query, keep_blank_values=True)} & _LIST_KEYS)


def _h1s(p):
    return tuple(_norm(x) for x in ((p.get("headings") or {}).get("h1") or []) if _norm(x))


# ======================================================================================== client
@rule(id="ct-description-duplicate", category=CAT,
      name="Pages that share a meta description",
      checks="Indexable pages that name themselves as the main version and carry the same meta description as "
             "another such page (case and extra spaces ignored), per language. The first page of each group is "
             "not listed. Missing descriptions are the missing-description rule's.",
      why="With one description on many pages, Google shows the same text under different results, or writes "
          "its own for each.",
      fix="Write a description for each page about that page.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Numbered list pages (page 2, 3 ...), category, tag and author lists (also as ?author=, "
                      "?category=, ?s= addresses), and the same page fetched twice are skipped; pages in different "
                      "languages are compared within their language only.")
def r_desc_dup(ctx):
    pages = [p for p in _own_pages(ctx) if not _listing_like(p["url"]) and (p.get("meta_description") or "").strip()]
    items = _dupes(pages, lambda p: (_norm(p.get("meta_description")), (p.get("lang") or "").lower()[:2]),
                   lambda p, u: f"same description as {u}: {(p.get('meta_description') or '').strip()[:70]}")
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ct-h1-duplicate", category=CAT,
      name="Pages whose main headline (H1) repeats another page's",
      checks="Indexable pages that name themselves as the main version and whose H1 text (all H1s together, case "
             "and extra spaces ignored) is the same as another such page's, per language. The first page of each "
             "group is not listed; pages with no H1 are the missing-H1 rule's.",
      why="Two pages with one headline look like one topic to visitors and Google; one of them usually loses.",
      fix="Give each page a headline about that page, not the site name or a generic word such as 'Services'.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Numbered list pages, category, tag and author lists (also as ?author=, ?s= addresses) and "
                      "the same page fetched twice are skipped. "
                      "Pages that are exact copies of each other are left to the exact-duplicate rule. A logo "
                      "written as an H1 on every page only counts when it is the page's only H1.")
def r_h1_dup(ctx):
    pages = [p for p in _own_pages(ctx) if not _listing_like(p["url"]) and _h1s(p)]
    seen, items = {}, []
    for p in pages:
        k = (_h1s(p), (p.get("lang") or "").lower()[:2])
        if k in seen:
            q = seen[k]
            if p.get("text_hash") and p.get("text_hash") == q.get("text_hash"):
                continue                                  # an exact copy: ct-duplicate-exact
            items.append(Item(p["url"], f"same H1 as {q['url']}: {' | '.join(k[0])[:70]}"))
        else:
            seen[k] = p
    return Outcome(len(pages), items, population=len(html_(ctx)))


_PAGINATOR21 = re.compile(r"/(page|pagina|seite|p)/\d+/?$|[?&](page|paged|pg)=\d+(&|$)", re.I)


def _check21_groups(ctx):
    """The page sets check 21 ships (audit-checks.py: indexable, self-canonical, 200+ words, same word count and
    H1 list, 3 or more pages): their pages are left to it when it measured."""
    sig = defaultdict(list)
    for p in ctx.pages:
        if p.get("status") != 200 or p.get("redirected") or _PAGINATOR21.search(p.get("url") or ""):
            continue
        if not p.get("indexable") or ctx.noindex(p):
            continue
        c = (p.get("canonical") or "").split("#")[0].rstrip("/")
        u = (p.get("url") or "").split("#")[0].rstrip("/")
        if c and re.sub(r"^https?://(www\.)?", "", c) != re.sub(r"^https?://(www\.)?", "", u):
            continue
        wc = p.get("word_count") or 0
        if wc < 200:
            continue
        sig[(wc, tuple((p.get("headings") or {}).get("h1") or []))].append(p["url"])
    return {u for v in sig.values() if len(v) >= 3 for u in v}


@rule(id="ct-duplicate-exact", category=CAT,
      name="Pages with exactly the same text as another page",
      checks="Indexable pages that name themselves as the main version and whose visible text is identical to "
             "another such page's (case and spacing ignored). The first page of each group is not listed.",
      why="Google keeps one copy and drops the others, and it may not keep the one you want.",
      fix="Keep one page: redirect the copies to it (301), or point their canonical tag at it, or rewrite them.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Numbered list pages and the same page fetched twice (x and x/, the www twin) are skipped. "
                      "Pages in a set of 3 or more that check 21 (identical-content page sets) ships are left to it "
                      "when it measured.")
def r_dup_exact(ctx):
    need4(ctx, "text_hash")
    pages = [p for p in _own_pages(ctx) if p.get("text_hash")]
    c21 = _check21_groups(ctx)
    seen, items = {}, []
    for p in pages:
        k = p["text_hash"]
        if k in seen:
            items.append(Item(p["url"], f"same text as {seen[k]} ({_words(p):,} words)",
                              covered_by="21" if p["url"] in c21 else None))
        else:
            seen[k] = p["url"]
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ct-title-equals-description", category=CAT,
      name="Meta description that only repeats the title",
      checks="Indexable pages whose meta description is the same text as the title (case and spacing ignored).",
      why="The description is the grey text under the headline in search; repeating the headline wastes it, and "
          "Google usually replaces it with text of its own choosing.",
      fix="Write a description that says what the visitor gets on the page, beyond the title.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Pages without a description are the missing-description rule's.")
def r_title_eq_desc(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and title_of(p) and (p.get("meta_description") or "").strip()]
    return Outcome(len(pages), [Item(p["url"], f"title and description: {title_of(p)[:70]}") for p in pages
                                if _norm(title_of(p)) == _norm(p.get("meta_description"))], population=len(html_(ctx)))


@rule(id="ct-mojibake", category=CAT,
      name="Garbled characters in the page text (â€™, Ã©)",
      checks="The text a visitor sees, searched for UTF-8 letters read in the wrong character set: â€™ for ’, "
             "â€œ for “, Ã© for é and their family.",
      why="Visitors see broken words, and Google indexes them that way.",
      fix="Save the text as UTF-8 and have the server send charset=utf-8; fix the database or import that "
          "stored it twice-encoded.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Only sequences that never occur in real text are counted (an Ã followed by a symbol from "
                      "the second half of Latin-1), so Portuguese words such as SÃO are not listed.")
def r_mojibake(ctx):
    need4(ctx, "text_markers")
    pages = [p for p in html_(ctx) if isinstance(p.get("text_markers"), dict)]
    return Outcome(len(pages), [Item(p["url"], f"'{p['text_markers']['mojibake'][0]}'") for p in pages
                                if p["text_markers"].get("mojibake")], population=len(html_(ctx)))


@rule(id="ct-markdown-visible", category=CAT,
      name="Markdown shown as text (**bold**, [link](address))",
      checks="The text a visitor sees, outside code and pre blocks, searched for Markdown that was never turned "
             "into formatting: **words** and [label](https://...).",
      why="Visitors see asterisks and brackets instead of bold text and links; the links do not work.",
      fix="Turn the field into HTML before publishing (the CMS's Markdown setting or the import script).",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A page that teaches Markdown outside a code block is listed too. A warning only.")
def r_markdown(ctx):
    need4(ctx, "text_markers")
    pages = [p for p in html_(ctx) if isinstance(p.get("text_markers"), dict)]
    return Outcome(len(pages), [Item(p["url"], f"'{p['text_markers']['markdown'][0]}'", "warn") for p in pages
                                if p["text_markers"].get("markdown")], population=len(html_(ctx)))


@rule(id="ct-template-code-visible", category=CAT,
      name="Template code or notes shown as text ({{ }}, TODO:)",
      checks="The text a visitor sees, outside code and pre blocks: template code that was never filled in "
             "({{ name }}, {% ... %}, <% ... %>, [object Object]) is a problem; a TODO: or FIXME: note is a warning.",
      why="Visitors see the raw template instead of the content, which looks broken and tells Google the page is "
          "unfinished.",
      fix="Fix the template or the field that is not being filled in; remove the notes.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Pages built by a JavaScript framework that fills {{ }} in the browser (Vue, Angular, "
                      "Alpine attributes on the page) are not judged here: the raw crawl sees them unfilled. "
                      "'Lorem ipsum' is the placeholder-text rule's (checks 5 and 11).")
def r_template(ctx):
    need4(ctx, "text_markers")
    pages = [p for p in html_(ctx) if isinstance(p.get("text_markers"), dict)]
    items, skipped = [], 0
    for p in pages:
        m = p["text_markers"]
        if m.get("template"):
            if p.get("client_template"):
                skipped += 1
                continue
            items.append(Item(p["url"], f"'{m['template'][0]}'"))
        elif m.get("todo"):
            items.append(Item(p["url"], f"'{m['todo'][0]}'", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)),
                   note=f"{skipped} page(s) built by a JavaScript framework not judged here" if skipped else "")


@rule(id="ct-head-tags-in-body", category=CAT,
      name="Head tags written in the page body",
      checks="<meta> tags (not microdata itemprop or RDFa property tags) and icon links placed in the body. A "
             "robots, googlebot, description, viewport, charset or http-equiv tag there is a problem; any other "
             "(Open Graph, keywords ...) a warning. Tags pushed out of the head by an element that ends it early, "
             "or by content before the head, are listed by those rules instead.",
      why="These tags work only in the head; in the body browsers and Google may ignore them, so the page loses "
          "its robots rule, its description or its phone layout.",
      fix="Move the tags into the head. In the body they usually come from a page builder block or a plugin "
          "that prints its tags late.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Canonical tags and titles in the body have rules of their own and are not counted here.")
def r_meta_body(ctx):
    need4(ctx, "body_head_tags")
    checked, items = 0, []
    important = {"robots", "googlebot", "description", "viewport", "charset", "content-type", "refresh",
                 "x-ua-compatible", "content-language"}
    for p in html_(ctx):
        tags = p.get("body_head_tags")
        if not isinstance(tags, list):
            continue
        checked += 1
        h = p.get("head_scan") or {}
        if h.get("before_head"):
            continue                                       # hv-document-structure
        mv = set(h.get("moved") or [])
        left = [t for t in tags if not (t.get("what") in mv or (t.get("what") == "googlebot" and "robots" in mv))]
        if not left:
            continue
        bad = [t["what"] for t in left if t.get("tag") == "meta" and t.get("what") in important]
        if bad:
            items.append(Item(p["url"], "in the body: " + ", ".join(sorted(set(bad)))))
        else:
            items.append(Item(p["url"], "in the body: " + ", ".join(sorted({t.get("what") or "" for t in left}))[:120], "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="ct-copyright-year-old", category=CAT,
      name="Footer copyright year behind the current year",
      checks="Years named with ©, (c) or 'copyright' in the page footer (<footer> or role=contentinfo); for a range "
             "the end year counts. A latest year before the year of the crawl is a warning, listed once per year "
             "found. No footer copyright passes.",
      why="An old year makes the site look unattended to visitors.",
      fix="Show the current year (most themes can fill it in automatically), or only the founding year without a "
          "range.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="Law treats the first-publication year as correct, so this is a look-and-feel warning only. "
                      "Early in January sites are often a few days behind.")
def r_copyright(ctx):
    need4(ctx, "copyright_years")
    year = _crawl_date(ctx).year
    checked, items, seen = 0, [], set()
    for p in html_(ctx):
        ys = p.get("copyright_years")
        if not ys:
            continue
        checked += 1
        y = max(ys)
        if y < year and y not in seen:
            seen.add(y)
            items.append(Item(p["url"], f"footer says {y} (crawl year {year})", "warn"))
    return Outcome(checked, items, population=1)


_URL_YEAR = re.compile(r"/((?:19|20)\d{2})/")


@rule(id="ct-date-disagree", category=CAT,
      name="Article dates that disagree",
      checks="The year of the article markup's datePublished, of the first <time datetime> inside the article (or "
             "main) element, and of a /2024/-style year in the address: when two or more are given and they name "
             "different years, a warning. dateModified is not compared.",
      why="Google picks one date to show; when the page gives several, it may show the wrong one.",
      fix="Make the published date the same in the markup, on the page and in the address.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A <time> of a comment or a related post inside the article element can differ on purpose: "
                      "a warning only.")
def r_dates(ctx):
    need4(ctx, "time_first", "jsonld_data")
    checked, items = 0, []
    for p in html_(ctx):
        src = {}
        art = [n for n in all_nodes(p.get("jsonld_data") or []) if types_of(n) & ARTICLE]
        dp = first(art[0].get("datePublished")) if art else None
        if isinstance(dp, str) and re.match(r"^\s*(19|20)\d{2}", dp):
            src["markup"] = dp.strip()[:4]
        tf = p.get("time_first")
        if isinstance(tf, str) and re.match(r"^\s*(19|20)\d{2}", tf):
            src["time"] = tf.strip()[:4]
        m = _URL_YEAR.search(urlsplit(p["url"]).path)
        if m:
            src["address"] = m.group(1)
        if len(src) < 2:
            continue
        checked += 1
        if len(set(src.values())) > 1:
            items.append(Item(p["url"], "; ".join(f"{k} {v}" for k, v in src.items()), "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


# ======================================================================================== operator
_OPS = "Operator only (no search engine publishes a length, count or ratio for this)."


@rule(id="ct-word-count", category=CAT,
      name="Pages with few words (operator note)",
      checks="Indexable pages with under 300 visible words (under 100 noted apart), category, tag and list pages "
             "left out. The 100 and 300 are conventions, not limits.",
      why="A lead for the content plan: a short page may still answer its question fully.",
      fix="Nothing for the client by itself. Look at whether each short page says enough for its topic.",
      needs="crawl", audience="operator", max_severity="low",
      overlaps="check 4 (thin site) and check 14 (thin URL prefixes)",
      false_positives=_OPS + " Crawls before extract schema 4 count words with script text included.")
def r_words(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not is_listing(p["url"])]
    items = []
    for p in pages:
        w = _words(p)
        if w < 100:
            items.append(Item(p["url"], f"{w} words (under 100)", "warn"))
        elif w < 300:
            items.append(Item(p["url"], f"{w} words", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ct-reading-level", category=CAT,
      name="Hard-to-read pages by the Flesch score (operator note)",
      checks="Flesch reading ease of each English page's main text (header, footer, nav and aside left out) with 100 "
             "words or more: under 60 is listed. Pages in other languages are not measured.",
      why="A lead for the copy: long sentences and long words are harder to read.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives=_OPS + " The formula and its syllable count are English; lists and headings without "
                      "full stops read as one long sentence.")
def r_reading(ctx):
    need4(ctx, "readability")
    rows = [(p, p.get("readability") or {}) for p in html_(ctx) if indexable(ctx, p)]
    rows = [(p, r) for p, r in rows if isinstance(r.get("flesch"), (int, float)) and int(r.get("words") or 0) >= 100]
    if not rows:
        raise NotMeasured("no English page with 100 words or more")
    return Outcome(len(rows), [Item(p["url"], f"Flesch {r['flesch']}", "warn") for p, r in rows if r["flesch"] < 60],
                   population=len(rows))


@rule(id="ct-keyword-repetition", category=CAT,
      name="One word used very often on a page (operator note)",
      checks="English pages with 200 words or more whose most used word (stop words left out) is 5% or more of the "
             "main text's words.",
      why="A lead: heavy repetition reads badly; it is also how keyword stuffing looks.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives=_OPS + " A brand or product name repeats naturally.")
def r_repetition(ctx):
    need4(ctx, "top_words", "readability")
    rows = [p for p in html_(ctx) if indexable(ctx, p) and p.get("top_words")
            and int((p.get("readability") or {}).get("words") or 0) >= 200]
    if not rows:
        raise NotMeasured("no English page with 200 words or more")
    items = []
    for p in rows:
        w, n = p["top_words"][0]
        tot = int(p["readability"]["words"])
        if n / tot >= 0.05:
            items.append(Item(p["url"], f"'{w}' {n} of {tot} words ({n / tot:.0%})", "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="ct-link-density", category=CAT,
      name="Articles with many links for their length (operator note)",
      checks="Article pages (Article, NewsArticle or BlogPosting markup): links in the page body (not header, "
             "footer or menu) per 100 visible words; 10 or more is listed.",
      why="A lead: a text that is mostly links reads like a link list.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives=_OPS + " Roundup and resource posts link a lot on purpose.")
def r_links(ctx):
    rows = []
    for p in html_(ctx):
        ts = {t.strip().lower() for x in (p.get("jsonld_types") or []) for t in str(x).split(",")}
        if ts & ARTICLE and indexable(ctx, p):
            rows.append(p)
    items = []
    for p in rows:
        n = sum(1 for l in (p.get("internal_links") or []) + (p.get("external_links") or [])
                if isinstance(l, dict) and l.get("pos", "body") == "body")
        w = max(1, _words(p))
        if n * 100 / w >= 10:
            items.append(Item(p["url"], f"{n} body links, {w} words", "warn"))
    return Outcome(len(rows), items, population=max(1, len(rows)))


@rule(id="ct-duplicate-ids", category=CAT,
      name="Pages that use one id twice (operator note)",
      checks="id attributes used by more than one element on a page. Other broken markup (wrong nesting, unclosed "
             "elements) is repaired by our parser and is not measured.",
      why="A duplicate id breaks in-page links, labels and scripts that look the element up; browsers and Google "
          "repair the page and read it.",
      fix="Nothing for the client by itself; fix with the developer when forms or anchors misbehave.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: themes often repeat ids in mobile and desktop menus with no effect on search.")
def r_ids(ctx):
    need4(ctx, "id_dupes")
    pages = [p for p in html_(ctx) if isinstance(p.get("id_dupes"), list)]
    return Outcome(len(pages), [Item(p["url"], ", ".join(f"#{i} x{n}" for i, n in p["id_dupes"][:3]), "warn")
                                for p in pages if p["id_dupes"]], population=len(html_(ctx)))


@rule(id="ct-heading-skip", category=CAT,
      name="Headings that skip a level (operator note)",
      checks="Pages whose headings go down more than one level at a time (an H2 followed by an H4).",
      why="Screen readers use heading levels to outline a page. Google has said heading order is not a ranking "
          "matter.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: themes use H4-H6 for widget titles on most sites.")
def r_heading_skip(ctx):
    need4(ctx, "heading_seq")
    pages = [p for p in html_(ctx) if isinstance(p.get("heading_seq"), list)]
    items = []
    for p in pages:
        s = p["heading_seq"]
        jump = next(((a, b) for a, b in zip(s, s[1:]) if b > a + 1), None)
        if jump:
            items.append(Item(p["url"], f"H{jump[0]} then H{jump[1]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ct-heading-short-or-long", category=CAT,
      name="Very short or very long headings (operator note)",
      checks="H1-H6 texts under 10 or over 70 characters (our own lines, no rule of any search engine); empty "
             "headings are not counted.",
      why="A lead for the copy only.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives=_OPS)
def r_heading_len(ctx):
    pages = [p for p in html_(ctx) if isinstance(p.get("headings"), dict)]
    items = []
    for p in pages:
        hs = [t for v in p["headings"].values() for t in (v or []) if (t or "").strip()]
        odd = [t for t in hs if len(t.strip()) < 10 or len(t.strip()) > 70]
        if odd:
            items.append(Item(p["url"], f"{len(odd)} of {len(hs)} headings, e.g. {odd[0][:50]!r}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ct-heading-repeated", category=CAT,
      name="The same heading twice on one page (operator note)",
      checks="Pages where two headings (any level) carry the same text, case ignored.",
      why="A lead: repeated headings can mean a block printed twice.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: mobile and desktop versions of one block repeat their headings on purpose.")
def r_heading_rep(ctx):
    pages = [p for p in html_(ctx) if isinstance(p.get("headings"), dict)]
    items = []
    for p in pages:
        seen, rep = set(), None
        for t in (t for v in p["headings"].values() for t in (v or [])):
            k = _norm(t)
            if k and k in seen:
                rep = t
                break
            seen.add(k)
        if rep:
            items.append(Item(p["url"], f"{rep[:60]!r} twice", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="ct-text-html-ratio", category=CAT,
      name="Little visible text for the size of the code (operator note)",
      checks="Visible text characters as a share of the page's HTML size; under 10% is listed.",
      why="A lead: heavy code around little text can mean inline scripts or builder markup worth trimming.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives=_OPS + " Modern themes and builders sit far under 10% with no effect on search.")
def r_ratio(ctx):
    need4(ctx, "visible_chars")
    pages = [p for p in html_(ctx) if isinstance(p.get("visible_chars"), int) and int(p.get("body_bytes") or 0) > 0]
    if not pages:
        raise NotMeasured("no page size recorded")
    items = [Item(p["url"], f"{p['visible_chars'] / p['body_bytes']:.1%} text", "warn") for p in pages
             if p["visible_chars"] / p["body_bytes"] < 0.10]
    return Outcome(len(pages), items, population=len(pages))


@rule(id="ct-title-equals-h1", category=CAT,
      name="Title and H1 with the same text (operator note)",
      checks="Pages whose title is the same text as their first H1 (case and spacing ignored).",
      why="Google has said the title and the H1 may be the same; listed only as a copy lead.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: not a problem in search.")
def r_title_h1(ctx):
    pages = [p for p in html_(ctx) if title_of(p) and ((p.get("headings") or {}).get("h1") or [])]
    return Outcome(len(pages), [Item(p["url"], f"{title_of(p)[:60]}", "warn") for p in pages
                                if _norm(title_of(p)) == _norm(p["headings"]["h1"][0])], population=len(html_(ctx)))


@rule(id="ct-duplicate-near", category=CAT,
      name="Pages with nearly the same text (operator note)",
      checks="Indexable pages that name themselves as the main version whose main-text fingerprints (64-bit "
             "simhash of 3-word runs, header and footer left out) differ in 3 bits or fewer, exact copies left out.",
      why="A lead: near copies (city pages with only the town name changed) compete with each other.",
      fix="Nothing for the client by itself; read the pairs before saying anything.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives=_OPS + " The 3-bit similarity cut is our own. Short pages look alike easily.")
def r_dup_near(ctx):
    need4(ctx, "text_simhash")
    pages = [p for p in _own_pages(ctx) if p.get("text_simhash")][:3000]
    hs = [(p, int(p["text_simhash"], 16)) for p in pages]
    items, done = [], set()
    for i, (p, a) in enumerate(hs):
        for q, b in hs[:i]:
            if p.get("text_hash") == q.get("text_hash") or q["url"] in done:
                continue
            if bin(a ^ b).count("1") <= 3:
                items.append(Item(p["url"], f"nearly the same text as {q['url']}", "warn"))
                done.add(p["url"])
                break
    return Outcome(len(pages), items, population=max(1, len(pages)))


@rule(id="ct-hidden-text", category=CAT,
      name="Text hidden with an inline style (operator note)",
      checks="Blocks of 80 characters or more hidden by an inline style (display:none, visibility:hidden, "
             "font-size:0, a large negative text-indent, opacity:0), not inside menus, dialogs or screen-reader text.",
      why="Tabs and hidden copy are allowed. Listed only so the operator can tell a tab "
          "from text hidden to deceive.",
      fix="Nothing for the client.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only, never a finding. Tabs, accordions and sliders hide text on purpose. Hiding by "
                      "a stylesheet class is not seen.")
def r_hidden(ctx):
    need4(ctx, "hidden_text")
    pages = [p for p in html_(ctx) if isinstance(p.get("hidden_text"), dict)]
    return Outcome(len(pages), [Item(p["url"], f"{p['hidden_text']['count']} block(s), e.g. {p['hidden_text']['samples'][0]['chars']} "
                                               f"characters ({p['hidden_text']['samples'][0]['how']})", "warn")
                                for p in pages if p["hidden_text"].get("count")], population=len(html_(ctx)))


def _kind(p):
    ts = {t.strip().lower() for x in (p.get("jsonld_types") or []) for t in str(x).split(",")}
    return "article" if ts & ARTICLE else "product" if ts & {"product", "productgroup"} else "other"


@rule(id="ct-thin-vs-site", category=CAT,
      name="Pages far shorter than the site's other pages of their kind (operator note)",
      checks="Indexable pages with under half the median word count of the crawled pages of the same kind "
             "(article, product or other markup); a kind with fewer than 4 pages is not compared.",
      why="A lead: a page much shorter than its siblings may be unfinished.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", max_severity="low",
      overlaps="check 14 (thin URL prefixes)",
      false_positives=_OPS + " Category and tag pages are left out.")
def r_thin_vs_site(ctx):
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not is_listing(p["url"])]
    if len(pages) < 4:
        raise NotMeasured("fewer than 4 indexable pages")
    by = defaultdict(list)
    for p in pages:
        by[_kind(p)].append(p)
    items, checked = [], 0
    for k, ps in by.items():
        if len(ps) < 4:
            continue
        checked += len(ps)
        med = statistics.median(_words(p) for p in ps)
        items += [Item(p["url"], f"{_words(p)} words; {k} median {med:,.0f}", "warn") for p in ps if _words(p) < med / 2]
    return Outcome(checked, items, population=max(1, len(pages)))


_SEP = re.compile(r"\s+[|\-–—:·•»]\s+")


@rule(id="ct-title-template", category=CAT,
      name="Titles that leave out the site's usual ending (operator note)",
      checks="The ending after the last | - – — : separator that 60% or more of the crawled titles share (4 "
             "titles or more); titles without it are listed. A title that is only the brand passes.",
      why="A lead: a page missing the brand ending was often written by hand or by another plugin.",
      fix="Nothing for the client by itself.",
      needs="crawl", audience="operator", scope="site", max_severity="low",
      false_positives=_OPS + " The 60% is a convention. Home pages often put the brand first.")
def r_title_template(ctx):
    pages = [p for p in html_(ctx) if title_of(p)]
    if len(pages) < 4:
        raise NotMeasured("fewer than 4 titles")
    ends = [(_SEP.split(title_of(p))[-1].strip().casefold() if _SEP.search(title_of(p)) else "") for p in pages]
    cnt = defaultdict(int)
    for e in ends:
        if e:
            cnt[e] += 1
    if not cnt:
        return Outcome(len(pages), [], population=1, note="no shared title ending")
    top, n = max(cnt.items(), key=lambda x: x[1])
    if n / len(pages) < 0.6:
        return Outcome(len(pages), [], population=1, note=f"most common ending '{top}' on {n} of {len(pages)} titles")
    items = [Item(p["url"], f"no '{top}' ending: {title_of(p)[:60]}", "warn") for p, e in zip(pages, ends)
             if e != top and _norm(title_of(p)) != top and not is_home_like(ctx, p)]
    return Outcome(len(pages), items, population=1, note=f"'{top}' on {n} of {len(pages)} titles")


def is_home_like(ctx, p):
    return ctx.home is not None and strip_slash_key(p["url"]) == strip_slash_key(ctx.home["url"])


CLIENT_TITLES = {
    "ct-description-duplicate": ("1 page repeats another page's meta description",
                                 "{n} pages repeat another page's meta description"),
    "ct-h1-duplicate": ("1 page repeats another page's main headline",
                        "{n} pages repeat another page's main headline"),
    "ct-duplicate-exact": ("1 page has exactly the same text as another page",
                           "{n} pages have exactly the same text as another page"),
    "ct-title-equals-description": ("1 page's meta description only repeats its title",
                                    "{n} pages have a meta description that only repeats the title"),
    "ct-mojibake": ("1 page shows garbled characters (â€™ and the like)",
                    "{n} pages show garbled characters (â€™ and the like)"),
    "ct-template-code-visible": ("1 page shows unfilled template code to visitors",
                                 "{n} pages show unfilled template code to visitors"),
    "ct-head-tags-in-body": ("1 page has head tags in its body, where they may be ignored",
                             "{n} pages have head tags in their body, where they may be ignored"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
