"""Structured Data rules: JSON-LD that parses, @type, the properties Google reads per type, breadcrumbs, FAQ, local
business, organization, product, video, the old search box, and @id identity across the crawl. Ids: sd-*.
Not judged (the kit's policy, report-rules.json): review markup and a site's own star rating. Broken JSON-LD is
reported as broken (sd-jsonld-broken), never as "no structured data": full-extract.py keeps every block's parse error
from extract schema 4 (jsonld_blocks).
Check 3 (structured data presence and coverage) and check 16 (the home page's business node) already ship
local-business presence and conflicts: sd-structured-data-missing and sd-local-business name them under `overlaps`
and add no finding.
"""
import re
from collections import defaultdict
from urllib.parse import urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import bare_host
from rules.crawl import need_full_crawl
from rules.core_rules import html_, indexable
import site_identity as _si

CAT = "Structured Data"
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$")
_ISO_DURATION = re.compile(r"^P(?!$)(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+(\.\d+)?S)?)?$")
ARTICLE = {"article", "newsarticle", "blogposting"}
# Google's documented REQUIRED properties for rich-result types without a rule of their own (search gallery,
# 2026). Product, VideoObject, Article, FAQPage, BreadcrumbList, LocalBusiness and Organization have rules below.
REQUIRED = {"event": ("name", "startDate", "location"),
            "jobposting": ("title", "description", "datePosted", "hiringOrganization"),
            "recipe": ("name", "image"),
            "course": ("name", "description"),
            "dataset": ("name", "description")}


# ---- shared -----------------------------------------------------------------------------------------
def need4(ctx, *names):
    """Fields added by extract schema 4. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or ctx.pages
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 4)")


def tname(t):
    t = str(t or "").strip()
    return t.rsplit("/", 1)[-1].split(":")[-1].lower()


def types_of(n):
    t = n.get("@type") if isinstance(n, dict) else None
    return {tname(x) for x in (t if isinstance(t, list) else [t]) if x}


def top_nodes(vals):
    """Graph-level nodes: each top-level object, or the members of its @graph."""
    out = []
    for v in vals or []:
        for d in (v if isinstance(v, list) else [v]):
            if isinstance(d, dict) and isinstance(d.get("@graph"), list):
                out += [x for x in d["@graph"] if isinstance(x, dict)]
            elif isinstance(d, dict):
                out.append(d)
    return out


def all_nodes(vals, depth=0):
    """Every object at any depth (nested authors, offers, list items)."""
    out = []
    if depth > 10:
        return out
    for v in (vals if isinstance(vals, list) else [vals]):
        if isinstance(v, dict):
            out.append(v)
            for x in v.values():
                if isinstance(x, (dict, list)):
                    out += all_nodes(x, depth + 1)
        elif isinstance(v, list):
            out += all_nodes(v, depth + 1)
    return out


def empty(v):
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def first(v):
    return v[0] if isinstance(v, list) and v else v


def sd_pages(ctx):
    """-> (pages whose JSON-LD the crawl kept, pages with a block left out over the crawl's 20 KB cap). Pages with
    a block left out are still judged on the blocks that were kept (a rule may miss a fault in the left-out block,
    never invent one); the note says how many. Indexable pages only, pages hidden on purpose (login, cart, search)
    left out: markup there never shows in search."""
    need4(ctx, "jsonld_blocks")
    keep, cut = [], 0
    for p in html_(ctx):
        if not indexable(ctx, p) or ctx.hidden_on_purpose(p["url"]):
            continue
        if p.get("jsonld_data_cut"):
            cut += 1
        keep.append(p)
    return keep, cut


def _cut_note(cut):
    return f"{cut} page(s) had JSON-LD over the crawl's 20 KB cap; the blocks over it were not read" if cut else ""


def _typed(ctx, wanted, nested=True):
    """-> (checked pages, [(page, node)]) for nodes whose @type is in `wanted` (lower case names)."""
    pages, cut = sd_pages(ctx)
    hits, checked = [], 0
    for p in pages:
        ns = (all_nodes if nested else top_nodes)(p.get("jsonld_data") or [])
        mine = [n for n in ns if types_of(n) & wanted]
        if mine:
            checked += 1
            hits += [(p, n) for n in mine]
    return checked, hits, cut


def _short(v, n=60):
    s = v if isinstance(v, str) else str(v)
    return s[:n]


# =================================================================================================
@rule(id="sd-structured-data-missing", category=CAT,
      name="Pages without any structured data",
      checks="Indexable pages that carry no JSON-LD block, no microdata (itemtype) and no RDFa (typeof). Pages "
             "whose JSON-LD is only broken are not listed here: the broken-markup rule lists them. A warning per "
             "page; a problem when no indexable page of the site has any.",
      why="Structured data tells Google in a fixed format what a page is (a business, a product, an article). "
          "A page without it is still indexed; Google just has less to show and to understand.",
      fix="Add JSON-LD for what each page is, starting with the site's own business or organization.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="check 3 (structured data presence and coverage across the site)",
      false_positives="Contact, legal and thank-you pages often need none. Microdata and RDFa count as "
                      "structured data. Open Graph tags do not.")
def r_present(ctx):
    need4(ctx, "jsonld_blocks", "microdata_types")
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not ctx.hidden_on_purpose(p["url"])]
    none = [p for p in pages if not p.get("jsonld_blocks") and not p.get("microdata_types") and not p.get("rdfa_types")]
    lvl = "fail" if pages and len(none) == len(pages) else "warn"
    return Outcome(len(pages), [Item(p["url"], "no JSON-LD, microdata or RDFa", lvl) for p in none],
                   population=len(html_(ctx)))


@rule(id="sd-jsonld-broken", category=CAT,
      name="Structured data (JSON-LD) that cannot be read",
      checks="Every <script type=\"application/ld+json\"> block of every indexable page, read as JSON. A block that "
             "does not parse is a problem; an empty block is a warning. A block wrapped in an HTML comment or "
             "CDATA, or with line breaks inside a text value, is read the lenient way search engines read it.",
      why="Google drops a block it cannot read, with everything in it: the business details, the product, the "
          "breadcrumbs. The page then has that markup in its code but none of it counts.",
      fix="Fix the syntax error named for each page (often a trailing comma, a missing comma, or an unescaped "
          "quote in a text value), then check the page in Google's Rich Results Test.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="The parse error is Python's JSON reader's; Google's reader is about as strict. A block "
                      "added by JavaScript after load is not seen by the raw crawl.")
def r_broken(ctx):
    need4(ctx, "jsonld_blocks")
    pages = [p for p in html_(ctx) if indexable(ctx, p) and not ctx.hidden_on_purpose(p["url"])]
    checked, items = 0, []
    for p in pages:
        bl = p.get("jsonld_blocks") or []
        if not bl:
            continue
        checked += 1
        bad = [b for b in bl if not b.get("ok") and b.get("error") != "empty"]
        emp = [b for b in bl if not b.get("ok") and b.get("error") == "empty"]
        if bad:
            items.append(Item(p["url"], f"{len(bad)} of {len(bl)} JSON-LD block(s) do not parse: {bad[0].get('error')}"[:200]))
        elif emp:
            items.append(Item(p["url"], f"{len(emp)} empty JSON-LD block(s)", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="sd-type-missing", category=CAT,
      name="Structured data objects that do not say what they are",
      checks="Top-level JSON-LD objects (and @graph members) that carry properties but no @type. A problem when "
             "no object on the page names a type, a warning when some do.",
      why="Without @type Google cannot tell whether the object is a business, a product or an article, and "
          "ignores it.",
      fix="Give every JSON-LD object an @type from schema.org (LocalBusiness, Product, Article ...).",
      needs="crawl", audience="client", max_severity="low",
      false_positives="An object that holds only an @id is a reference to another object and needs no @type: "
                      "skipped. Nested values (an address, an offer) are not judged here.")
def r_type(ctx):
    pages, cut = sd_pages(ctx)
    checked, items = 0, []
    for p in pages:
        tops = [n for n in top_nodes(p.get("jsonld_data") or []) if set(n) - {"@context", "@id", "@graph"}]
        if not tops:
            continue
        checked += 1
        untyped = [n for n in tops if not types_of(n)]
        if untyped:
            items.append(Item(p["url"], f"{len(untyped)} of {len(tops)} object(s) without @type",
                              "fail" if len(untyped) == len(tops) else "warn"))
    return Outcome(checked, items, population=len(html_(ctx)), note=_cut_note(cut))


@rule(id="sd-required-fields", category=CAT,
      name="Rich-result markup missing a property Google requires",
      checks="Event (name, startDate, location), JobPosting (title, description, datePosted, hiringOrganization), "
             "Recipe (name, image), Course (name, description) and Dataset (name, description) objects at any depth "
             "of the JSON-LD: a required property that is missing or empty is a problem. Product, video, article, "
             "FAQ and breadcrumb markup have rules of their own.",
      why="Google shows these rich results (event dates, job listings, recipe cards) only when the required "
          "properties are there; without them the markup does nothing.",
      fix="Fill in the missing properties named for each page, in the plugin or template that writes the markup.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="The required lists are Google's search-gallery documentation as of 2026; Google changes "
                      "them now and then. A value given only through an @id reference to another object is "
                      "counted as present.")
def r_required(ctx):
    checked, hits, cut = _typed(ctx, set(REQUIRED))
    items = []
    for p, n in hits:
        t = sorted(types_of(n) & set(REQUIRED))[0]
        miss = [k for k in REQUIRED[t] if empty(n.get(k))]
        if miss:
            items.append(Item(p["url"], f"{t}: no " + ", ".join(miss)))
    return Outcome(checked, items, population=len(html_(ctx)), note=_cut_note(cut))


@rule(id="sd-article", category=CAT,
      name="Article markup that Google cannot fully read",
      checks="Article, NewsArticle and BlogPosting objects: a datePublished or dateModified that is not an ISO 8601 "
             "date is a problem; a missing headline, author, datePublished or image, or an author written as plain "
             "text instead of a Person or Organization, is a warning.",
      why="Google uses these properties for the article's date, byline and image in search. A date it cannot "
          "read is dropped.",
      fix="Write dates as 2026-03-01 or 2026-03-01T09:30:00+00:00; give the author as an object with a name.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Google lists no strictly required Article property, so missing ones are warnings only.")
def r_article(ctx):
    checked, hits, cut = _typed(ctx, ARTICLE)
    items = []
    for p, n in hits:
        bad = [f"{k} {_short(first(n.get(k)), 30)!r}" for k in ("datePublished", "dateModified")
               if isinstance(first(n.get(k)), str) and first(n.get(k)).strip() and not _ISO_DATE.match(first(n.get(k)).strip())]
        if bad:
            items.append(Item(p["url"], "date not in ISO 8601: " + "; ".join(bad)))
            continue
        miss = [k for k in ("headline", "author", "datePublished", "image") if empty(n.get(k))]
        a = first(n.get("author"))
        if isinstance(a, str) and a.strip():
            miss.append("author as plain text")
        if miss:
            items.append(Item(p["url"], "missing: " + ", ".join(miss), "warn"))
    return Outcome(checked, items, population=len(html_(ctx)), note=_cut_note(cut))


@rule(id="sd-breadcrumb", category=CAT,
      name="Breadcrumb markup that is broken",
      checks="BreadcrumbList markup (JSON-LD, microdata or RDFa): no list items, or a JSON-LD list item without a "
             "position or a name, or without its address when it is not the last item, is a problem; a list with one "
             "item is a warning. Inner pages with no breadcrumb markup at all are counted in the note, not judged.",
      why="Google shows the breadcrumb trail in place of the address in search results only when the list is "
          "complete.",
      fix="Give every item a position (1, 2, 3 ...), a name and the address of that level; the last item may "
          "leave out the address.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A site without breadcrumbs is not wrong: no breadcrumb markup is never a problem here.")
def r_breadcrumb(ctx):
    pages, cut = sd_pages(ctx)
    need4(ctx, "markup_breadcrumb_items")
    checked, items, none = 0, [], 0
    for p in pages:
        lists = [n for n in all_nodes(p.get("jsonld_data") or []) if "breadcrumblist" in types_of(n)]
        mi = p.get("markup_breadcrumb_items")
        if not lists and mi is None:
            if p is not ctx.home:
                none += 1
            continue
        checked += 1
        probs, warn = [], False
        if mi is not None and mi == 0:
            probs.append("microdata/RDFa breadcrumb with no items")
        for bl in lists:
            el = bl.get("itemListElement")
            el = el if isinstance(el, list) else [el] if isinstance(el, dict) else []
            el = [x for x in el if isinstance(x, dict)]
            if not el:
                probs.append("BreadcrumbList with no items")
                continue
            for i, x in enumerate(el):
                it = x.get("item")
                name = x.get("name") or (it.get("name") if isinstance(it, dict) else None)
                url = it if isinstance(it, str) else (it.get("@id") or it.get("url")) if isinstance(it, dict) else None
                if empty(x.get("position")):
                    probs.append(f"item {i + 1} has no position")
                if empty(name):
                    probs.append(f"item {i + 1} has no name")
                if empty(url) and i < len(el) - 1:
                    probs.append(f"item {i + 1} has no address")
            if len(el) == 1 and p is not ctx.home:
                warn = True                            # the home page's trail is one item by nature
        if probs:
            items.append(Item(p["url"], "; ".join(probs[:3])))
        elif warn:
            items.append(Item(p["url"], "breadcrumb with one item", "warn"))
    note = f"{none} inner page(s) carry no breadcrumb markup (not a problem in itself)"
    return Outcome(checked, items, population=len(html_(ctx)), note=note + ("; " + _cut_note(cut) if cut else ""))


@rule(id="sd-faq", category=CAT,
      name="FAQ markup with missing questions or answers",
      checks="FAQPage objects: no mainEntity, or a Question without its text (name) or without an acceptedAnswer "
             "that has text.",
      why="Google reads the questions and answers only when each pair is complete. (Since 2023 Google shows the FAQ "
          "result itself mainly for government and health sites; complete markup still describes the page.)",
      fix="Give each Question a name and an acceptedAnswer with text, or remove the FAQPage markup.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="An answer given only as an @id reference counts as present.")
def r_faq(ctx):
    checked, hits, cut = _typed(ctx, {"faqpage"})
    items = []
    for p, n in hits:
        qs = n.get("mainEntity")
        qs = qs if isinstance(qs, list) else [qs] if isinstance(qs, dict) else []
        qs = [q for q in qs if isinstance(q, dict)]
        if not qs:
            items.append(Item(p["url"], "FAQPage with no questions"))
            continue
        bad = 0
        for q in qs:
            ans = first(q.get("acceptedAnswer"))
            if q.get("@id") and len(q) <= 2 and not q.get("name"):
                continue                               # a reference to a Question declared elsewhere
            if empty(q.get("name")) or not isinstance(ans, dict) or (empty(ans.get("text")) and not ans.get("@id")):
                bad += 1
        if bad:
            items.append(Item(p["url"], f"{bad} of {len(qs)} question(s) without a question text or an answer text"))
    return Outcome(checked, items, population=len(html_(ctx)), note=_cut_note(cut))


def _is_local(n):
    return bool(types_of(n) & _si.LOCAL_SUBTYPES)


@rule(id="sd-local-business", category=CAT,
      name="Local business markup without its name or address",
      checks="LocalBusiness objects (and every subtype: Plumber, Dentist, Restaurant ...) on any page: no name, or "
             "no address given as a PostalAddress object, is a problem; no telephone or no geo coordinates is a "
             "warning. Each business object is judged once, on the first page that carries it.",
      why="The name and address are what Google matches to the business in Maps and local results.",
      fix="Fill in name, address (street, city, region, postal code, country), telephone and geo in the plugin "
          "or template that writes the markup.",
      needs="crawl", audience="client", scope="site", max_severity="medium",
      overlaps="check 3 (a local business without a LocalBusiness node) and check 16 (the home page's business "
               "node: missing phone or address, conflicting copies)",
      false_positives="A service-area business may leave the street out on purpose; Google still wants the "
                      "address object with the city and region.")
def r_local(ctx):
    checked, hits, cut = _typed(ctx, _si.LOCAL_SUBTYPES, nested=False)
    items, seen = [], set()
    for p, n in hits:
        k = n.get("@id") or (str(n.get("name") or ""), str(n.get("telephone") or ""))
        if str(k) in seen:
            continue
        seen.add(str(k))
        probs, warns = [], []
        if empty(n.get("name")):
            probs.append("no name")
        a = first(n.get("address"))
        if empty(a):
            probs.append("no address")
        elif isinstance(a, str):
            probs.append("address is plain text, not a PostalAddress")
        if empty(n.get("telephone")):
            warns.append("no telephone")
        if empty(n.get("geo")):
            warns.append("no geo")
        if probs:
            items.append(Item(p["url"], "; ".join(probs + warns)))
        elif warns:
            items.append(Item(p["url"], "; ".join(warns), "warn"))
    return Outcome(checked, items, population=1, note=_cut_note(cut))


@rule(id="sd-organization", category=CAT,
      name="Organization markup without a name, logo or address of the site",
      checks="Organization objects at the top of the JSON-LD (not nested authors or publishers), each judged once: "
             "no name, no logo, no url or no sameAs (links to the organization's other profiles) is a warning.",
      why="Google can use the name and logo for the site's knowledge panel and its logo in results.",
      fix="Add name, logo (an image address), url and sameAs to the Organization markup.",
      needs="crawl", audience="client", scope="site", max_severity="low",
      false_positives="Google lists no required Organization property, so this rule only warns.")
def r_org(ctx):
    checked, hits, cut = _typed(ctx, {"organization", "corporation", "ngo"}, nested=False)
    items, seen = [], set()
    for p, n in hits:
        if _is_local(n):
            continue                                  # the local-business rule judges those
        k = str(n.get("@id") or n.get("name") or p["url"])
        if k in seen:
            continue
        seen.add(k)
        miss = [x for x in ("name", "logo", "url", "sameAs") if empty(n.get(x))]
        if miss:
            items.append(Item(p["url"], f"{_short(n.get('name') or n.get('@id') or 'Organization', 40)}: no " + ", ".join(miss), "warn"))
    return Outcome(checked, items, population=1, note=_cut_note(cut))


def _offers(n):
    o = n.get("offers")
    return [x for x in (o if isinstance(o, list) else [o]) if isinstance(x, dict)]


@rule(id="sd-product", category=CAT,
      name="Product markup without a name or a complete price",
      checks="Product and ProductGroup objects at any depth: no name, or an offer without a price or without a "
             "currency, is a problem; an offer without availability, or a product with no offer at all, is a "
             "warning.",
      why="Google shows the price and stock in search results and in Shopping only from a complete offer.",
      fix="Give each product a name and an offer with price, priceCurrency (USD ...) and availability.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A price inside priceSpecification, and lowPrice on an AggregateOffer, count as a price. "
                      "Products shown without a price on purpose (quote-only) get only the warning.")
def r_product(ctx):
    checked, hits, cut = _typed(ctx, {"product", "productgroup"})
    items = []
    for p, n in hits:
        if "productgroup" not in types_of(n) and n.get("@id") and set(n) <= {"@id", "@type"}:
            continue                                   # a reference
        probs, warns = [], []
        if empty(n.get("name")):
            probs.append("no name")
        offs = _offers(n)
        if not offs and "productgroup" not in types_of(n):
            if empty(n.get("review")) and empty(n.get("aggregateRating")):
                warns.append("no offer (no price given)")
        for o in offs[:5]:
            ps = first(o.get("priceSpecification"))
            price = o.get("price") if not empty(o.get("price")) else o.get("lowPrice") if not empty(o.get("lowPrice")) \
                else ps.get("price") if isinstance(ps, dict) else None
            cur = o.get("priceCurrency") if not empty(o.get("priceCurrency")) else ps.get("priceCurrency") if isinstance(ps, dict) else None
            if empty(price):
                probs.append("offer without a price")
            if empty(cur):
                probs.append("offer without priceCurrency")
            if empty(o.get("availability")) and "aggregateoffer" not in types_of(o):
                warns.append("offer without availability")
        if probs:
            items.append(Item(p["url"], "; ".join(sorted(set(probs)))))
        elif warns:
            items.append(Item(p["url"], "; ".join(sorted(set(warns))), "warn"))
    return Outcome(checked, items, population=len(html_(ctx)), note=_cut_note(cut))


@rule(id="sd-video", category=CAT,
      name="Video markup missing a property Google requires",
      checks="VideoObject objects at any depth: no name, thumbnailUrl or uploadDate is a problem; a duration that is "
             "not written the ISO 8601 way (PT1M30S) is a warning.",
      why="Google shows a video in search (thumbnail, length, date) only when these properties are there.",
      fix="Add name, thumbnailUrl and uploadDate (2026-03-01) to each video's markup; write duration as PT#M#S.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A VideoObject that is only an @id reference is skipped.")
def r_video(ctx):
    checked, hits, cut = _typed(ctx, {"videoobject"})
    items = []
    for p, n in hits:
        if n.get("@id") and set(n) <= {"@id", "@type"}:
            continue
        miss = [k for k in ("name", "thumbnailUrl", "uploadDate") if empty(n.get(k))]
        d = first(n.get("duration"))
        if miss:
            items.append(Item(p["url"], "no " + ", ".join(miss)))
        elif isinstance(d, str) and d.strip() and not _ISO_DURATION.match(d.strip()):
            items.append(Item(p["url"], f"duration {d[:30]!r} is not ISO 8601", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)), note=_cut_note(cut))


@rule(id="sd-search-box-action", category=CAT,
      name="WebSite search action written wrongly (operator note)",
      checks="WebSite objects with a SearchAction: a target without {search_term_string}, or no query-input, is "
             "listed. A site without a SearchAction is not judged.",
      why="Google stopped showing the sitelinks search box in November 2024, so this has no effect in Google "
          "search; other tools may still read it.",
      fix="Nothing for the client. Fix the target when the template is next edited, or drop the SearchAction.",
      needs="crawl", audience="operator", scope="site", max_severity="low",
      false_positives="Operator only: the result it fed is gone from Google.")
def r_search_box(ctx):
    checked, hits, cut = _typed(ctx, {"website"}, nested=False)
    items, seen = [], set()
    for p, n in hits:
        acts = n.get("potentialAction")
        acts = [a for a in (acts if isinstance(acts, list) else [acts]) if isinstance(a, dict) and "searchaction" in types_of(a)]
        for a in acts:
            tg = a.get("target")
            tg = tg.get("urlTemplate") if isinstance(tg, dict) else first(tg)
            k = str(tg)
            if k in seen:
                continue
            seen.add(k)
            if not isinstance(tg, str) or "{search_term_string}" not in tg:
                items.append(Item(p["url"], f"target without {{search_term_string}}: {_short(tg, 80)}", "warn"))
            elif empty(a.get("query-input")) and empty(a.get("query")):
                items.append(Item(p["url"], "SearchAction without query-input", "warn"))
    return Outcome(checked, items, population=1, note=_cut_note(cut))


ENTITY = {"organization", "corporation", "ngo", "website", "person"} | _si.LOCAL_SUBTYPES


def _abs_id(v):
    return isinstance(v, str) and v.strip().lower().startswith(("http://", "https://"))


def _idkey(v):
    """One form for an absolute @id: scheme and www dropped, trailing slash before # dropped."""
    v = v.strip()
    v = re.sub(r"^https?://(www\.)?", "", v, flags=re.I)
    return re.sub(r"/(#|$)", r"\1", v)


@rule(id="sd-entity-id", category=CAT,
      name="Business, site and person objects without a full @id (operator note)",
      checks="Organization, LocalBusiness, WebSite and Person objects at the top of the JSON-LD whose @id is "
             "missing or not a full address (https://.../#organization), each object once.",
      why="A full @id lets other pages and other objects point at the same entity. Google reads each page on its "
          "own, so this is housekeeping, not a search problem.",
      fix="Nothing for the client. When the markup is next edited, give each entity a full @id.",
      needs="crawl", audience="operator", scope="site", max_severity="low",
      false_positives="Operator only. SEO plugins that write a full @id pass.")
def r_entity_id(ctx):
    checked, hits, cut = _typed(ctx, ENTITY, nested=False)
    items, seen = [], set()
    for p, n in hits:
        i = n.get("@id")
        k = str(i or (tuple(sorted(types_of(n))), n.get("name")))
        if k in seen:
            continue
        seen.add(k)
        if not _abs_id(i):
            items.append(Item(p["url"], f"{'/'.join(sorted(types_of(n)))} {_short(n.get('name') or '', 40)!r}: "
                                        + (f"relative @id {_short(i, 40)}" if i else "no @id"), "warn"))
    return Outcome(checked, items, population=1, note=_cut_note(cut))


def _id_nodes(ctx, declared=False):
    """-> {idkey: [(page, node)]} for every object at any depth with an absolute @id and an @type or another
    property; declared=True: only objects with a property beyond @id and @type (a typed reference is not a
    declaration)."""
    pages, cut = sd_pages(ctx)
    out = defaultdict(list)
    bare = {"@id", "@type"} if declared else {"@id"}
    for p in pages:
        for n in all_nodes(p.get("jsonld_data") or []):
            i = n.get("@id")
            if _abs_id(i) and set(n) - bare:
                out[_idkey(i)].append((p, n))
    return out, pages, cut


def _digits(v):
    return re.sub(r"\D", "", str(first(v) or ""))[-10:]


def _logo(v):
    v = first(v)
    if isinstance(v, dict):
        v = v.get("url") or v.get("contentUrl") or v.get("@id")
    v = str(v or "").strip()
    return re.sub(r"^https?://(www\.)?", "", v.split("?")[0]).lower() if v else ""


@rule(id="sd-entity-conflict", category=CAT,
      name="One business identity with two different phone numbers or logos",
      checks="Objects that share one full @id across the crawl: two different phone numbers (digits compared, "
             "formatting ignored) is a problem; two different logo addresses is a warning.",
      why="The @id says these are one and the same business, yet the details differ, so Google has to pick one "
          "of them.",
      fix="Use one phone number and one logo for the entity everywhere; give branches their own @id.",
      needs="crawl", audience="client", scope="site", max_severity="medium",
      false_positives="Pages the crawl did not reach can hold more values. The same logo at two sizes counts as "
                      "two logos, so logos are only a warning.")
def r_entity_conflict(ctx):
    ids, pages, cut = _id_nodes(ctx)
    items = []
    for k, rows in ids.items():
        for prop, lvl, norm in (("telephone", "fail", _digits), ("logo", "warn", _logo)):
            vals = {}
            for p, n in rows:
                v = norm(n.get(prop))
                if v:
                    vals.setdefault(v, p["url"])
            if len(vals) > 1:
                (v1, u1), (v2, u2) = list(vals.items())[:2]
                items.append(Item(u2, f"@id {k[:70]}: {prop} {v1[:40]} (on {u1}) vs {v2[:40]}", lvl))
                break
    return Outcome(len(ids), items, population=1, note=_cut_note(cut))


_REF_PROPS = {"publisher", "author", "ispartof", "about", "brand", "mainentityofpage", "worksfor", "parentorganization",
              "memberof", "founder", "provider", "creator", "subjectof", "breadcrumb", "primaryimageofpage", "image",
              "logo", "mainentity", "itemreviewed", "location", "organizer", "seller", "manufacturer"}


@rule(id="sd-entity-dangling", category=CAT,
      name="References to an @id that no page declares (operator note)",
      checks="Properties such as publisher, author, isPartOf, about and brand that point at a full @id on this "
             "site that no object in the crawl declares.",
      why="The reference leads nowhere, so whatever reads the markup across pages loses that link. Google reads "
          "each page on its own, so this is not a search problem.",
      fix="Nothing for the client. Declare the entity once (usually on the home page) or remove the reference.",
      needs="crawl", audience="operator", scope="site", max_severity="low",
      false_positives="Not measured on a capped crawl (the declaring page may be one we did not reach), nor when "
                      "a page's JSON-LD was over the crawl's 20 KB cap. @ids on other websites are not judged.")
def r_entity_dangling(ctx):
    need_full_crawl(ctx)
    ids, pages, cut = _id_nodes(ctx, declared=True)
    if cut:
        raise NotMeasured(_cut_note(cut) + ", so a declaration may sit in a block that was not read")
    items, seen = [], set()
    for p in pages:
        for n in all_nodes(p.get("jsonld_data") or []):
            for prop, v in n.items():
                if str(prop).lower() not in _REF_PROPS:
                    continue
                for r in (v if isinstance(v, list) else [v]):
                    i = r.get("@id") if isinstance(r, dict) and set(r) <= {"@id", "@type"} else None
                    if not _abs_id(i) or bare_host(i) != ctx.site and not bare_host(i).endswith("." + ctx.site):
                        continue
                    k = _idkey(i)
                    if k in ids or k in seen:
                        continue
                    seen.add(k)
                    items.append(Item(p["url"], f"{prop} -> {i[:90]} (declared nowhere in the crawl)", "warn"))
    return Outcome(len(pages), items, population=1, note=_cut_note(cut))


@rule(id="sd-entity-type-drift", category=CAT,
      name="One @id given different types on different pages (operator note)",
      checks="Full @ids that are declared with one @type on one page and another @type on another page.",
      why="Readers that join pages by @id get two different things under one name. Google reads each page on its "
          "own, so this is housekeeping.",
      fix="Nothing for the client. Use one @type per @id across the site.",
      needs="crawl", audience="operator", scope="site", max_severity="low",
      false_positives="Operator only. Objects with no @type (references) are not compared.")
def r_entity_drift(ctx):
    ids, pages, cut = _id_nodes(ctx)
    items = []
    for k, rows in ids.items():
        ts = {}
        for p, n in rows:
            t = tuple(sorted(types_of(n)))
            if t:
                ts.setdefault(t, p["url"])
        if len(ts) > 1:
            (t1, u1), (t2, u2) = list(ts.items())[:2]
            items.append(Item(u2, f"@id {k[:70]}: {'/'.join(t1)} (on {u1}) vs {'/'.join(t2)}", "warn"))
    return Outcome(len(ids), items, population=1, note=_cut_note(cut))


@rule(id="sd-entity-split", category=CAT,
      name="One organization or person name under two @ids (operator note)",
      checks="Organization, LocalBusiness and Person objects with the same name (case and spacing ignored) but two "
             "or more different full @ids across the crawl.",
      why="Readers that join pages by @id see two entities where there is one. Google reads each page on its own.",
      fix="Nothing for the client. Give the entity one @id everywhere.",
      needs="crawl", audience="operator", scope="site", max_severity="low",
      false_positives="Two different people or branches can share a name. Relative @ids are not compared. Needs "
                      "two pages or more.")
def r_entity_split(ctx):
    ids, pages, cut = _id_nodes(ctx)
    if len(pages) < 2:
        raise NotMeasured("fewer than two pages with structured data")
    names = defaultdict(dict)
    for k, rows in ids.items():
        for p, n in rows:
            if types_of(n) & ({"organization", "corporation", "ngo", "person"} | _si.LOCAL_SUBTYPES):
                nm = re.sub(r"\s+", " ", str(first(n.get("name")) or "")).strip().casefold()
                if nm:
                    names[nm].setdefault(k, p["url"])
    items = []
    for nm, ks in names.items():
        if len(ks) > 1:
            (k1, u1), (k2, u2) = list(ks.items())[:2]
            items.append(Item(u2, f"{nm[:50]!r}: @id {k1[:60]} (on {u1}) and {k2[:60]}", "warn"))
    return Outcome(len(names), items, population=1, note=_cut_note(cut))


CLIENT_TITLES = {
    "sd-jsonld-broken": ("1 page has structured data Google cannot read",
                         "{n} pages have structured data Google cannot read"),
    "sd-type-missing": ("1 page has structured data that does not say what it describes",
                        "{n} pages have structured data that does not say what it describes"),
    "sd-required-fields": ("1 page has rich-result markup missing a property Google requires",
                           "{n} pages have rich-result markup missing a property Google requires"),
    "sd-article": ("1 article page writes its date in a form Google cannot read",
                   "{n} article pages write their date in a form Google cannot read"),
    "sd-breadcrumb": ("1 page has broken breadcrumb markup", "{n} pages have broken breadcrumb markup"),
    "sd-faq": ("1 page has FAQ markup with missing questions or answers",
               "{n} pages have FAQ markup with missing questions or answers"),
    "sd-product": ("1 page has product markup without a complete price",
                   "{n} pages have product markup without a complete price"),
    "sd-video": ("1 page has video markup missing a property Google requires",
                 "{n} pages have video markup missing a property Google requires"),
    "sd-entity-conflict": ("Your business markup gives one business two different phone numbers",
                           "Your business markup gives {n} businesses two different phone numbers"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
