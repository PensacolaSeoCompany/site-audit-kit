"""Social rules: the share preview tags (Open Graph, Twitter/X cards) and social links. Ids: so-*.

Policies that shape this module:
  * social profile links and share buttons are the site owner's choice: rules that judge them are OPERATOR ONLY
    (so-share-buttons, so-profile-links);
  * the Open Graph TYPE (og:type article) is never a factor or a finding: no rule reads og:type;
  * no invented limits: so-og-image-reachable judges only that the image loads and is an image, so-og-image-size only
    the declared numbers.
The share-preview finding of build-crawl-report.js ("N pages have no share image / title set for social media") already
ships missing og:title and og:image to the client: so-og-title and so-og-image overlap it and add no finding.
Inputs: open_graph and twitter (every crawl; property= and name= tags merged, the last value of a name winning) and,
from extract schema 8, social_meta (every og:, twitter:, article:, fb: tag as written, with its attribute).
"""
import re
from collections import defaultdict
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, strip_slash_key, bare_host
from rules.core_rules import html_
from rules.content import _own_pages, _listing_like, _norm
from rules.images import image_status
from rules.links import UNKNOWN_ST
from rules.sitepages import need8, pages, indexed, site_links, articles, need_jsonld, jsonld_nodes

CAT = "Social"

BUILDER_OG = "build-crawl-report.js finding 'N pages have no share image / title set for social media'"


def og(p):
    v = p.get("open_graph")
    return v if isinstance(v, dict) else {}


def tw(p):
    v = p.get("twitter")
    return v if isinstance(v, dict) else {}


def tags(p):
    """schema 8 social_meta rows, or None when the crawl did not record them."""
    v = p.get("social_meta")
    return [t for t in v if isinstance(t, dict)] if isinstance(v, list) else None


def name_only(p, key):
    """True when the page declares key only with name= (schema 8), False otherwise or unknown."""
    t = tags(p)
    if not t:
        return False
    attrs = {x.get("attr") for x in t if x.get("key") == key and (x.get("content") or "").strip()}
    return attrs == {"name"}


def _val(d, k):
    return str(d.get(k) or "").strip()


def share_pages(ctx):
    """Indexable judged pages (each address once, ?utm copies, bot-check pages and pages hidden on purpose left out)
    whose address is not a file (an image or PDF row is not a page anyone shares as a page)."""
    return [p for p in indexed(ctx) if "open_graph" in p]


def need_og(ctx):
    rows = share_pages(ctx)
    if not rows:
        raise NotMeasured("this crawl recorded no page's share tags")
    return rows


# ========================================================================================================= client
@rule(id="so-og-title", category=CAT,
      name="Pages without a share title (og:title)",
      checks="Indexable pages with no og:title tag, or an empty one; a tag written with name= instead of property= is "
             "a warning (platforms read it, the Open Graph markup does not define it).",
      why="When the page is shared on Facebook, LinkedIn or in a message, the preview headline comes from og:title; "
          "without it each platform guesses.",
      fix='Add <meta property="og:title" content="..."> to the page template, filled with the page\'s own title.',
      needs="crawl", audience="client", max_severity="low", overlaps=BUILDER_OG,
      false_positives="Facebook falls back to the <title>, so the preview is rarely empty. The name= warning needs "
                      "extract schema 8.")
def r_og_title(ctx):
    rows = need_og(ctx)
    items = []
    for p in rows:
        if not _val(og(p), "og:title"):
            items.append(Item(p["url"], "no og:title"))
        elif name_only(p, "og:title"):
            items.append(Item(p["url"], 'og:title written with name= instead of property=', "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="so-og-description", category=CAT,
      name="Pages without a share description (og:description)",
      checks="Indexable pages with no og:description tag, or an empty one, or one written with name= instead of "
             "property=. All warnings.",
      why="The line of text under the share preview comes from og:description; without it platforms use the meta "
          "description or the first text they find.",
      fix='Add <meta property="og:description" content="..."> to the page template, filled with the page\'s description.',
      needs="crawl", audience="client", max_severity="low",
      false_positives="Warnings only: Facebook and LinkedIn fall back to the meta description. The name= case needs "
                      "extract schema 8.")
def r_og_description(ctx):
    rows = need_og(ctx)
    items = []
    for p in rows:
        if not _val(og(p), "og:description"):
            items.append(Item(p["url"], "no og:description" + ("" if (p.get("meta_description") or "").strip()
                                                               else " and no meta description"), "warn"))
        elif name_only(p, "og:description"):
            items.append(Item(p["url"], 'og:description written with name= instead of property=', "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="so-og-image", category=CAT,
      name="Pages without a share image (og:image)",
      checks="Indexable pages with no og:image tag (or an empty one); a page that has only twitter:image, or an "
             "og:image written with name=, is a warning.",
      why="Without og:image the share preview on Facebook, LinkedIn and in messages shows no picture, or a random one "
          "from the page.",
      fix='Add <meta property="og:image" content="https://.../share.jpg"> to the page template (one picture for the page).',
      needs="crawl", audience="client", max_severity="low", overlaps=BUILDER_OG,
      false_positives="X reads twitter:image, so a page with only that shows a picture there (a warning). The name= "
                      "warning needs extract schema 8.")
def r_og_image(ctx):
    rows = need_og(ctx)
    items = []
    for p in rows:
        if not _val(og(p), "og:image"):
            if _val(tw(p), "twitter:image"):
                items.append(Item(p["url"], "only twitter:image (Facebook and LinkedIn do not read it)", "warn"))
            else:
                items.append(Item(p["url"], "no og:image"))
        elif name_only(p, "og:image"):
            items.append(Item(p["url"], 'og:image written with name= instead of property=', "warn"))
    return Outcome(len(rows), items, population=len(rows))


def _abs_kind(v):
    v = (v or "").strip()
    if not v:
        return None
    lo = v.lower()
    if lo.startswith(("http://", "https://")):
        return "ok"
    if lo.startswith("//"):
        return "scheme-relative"
    return "relative"


@rule(id="so-share-image-relative", category=CAT,
      name="Share images written as relative addresses",
      checks="og:image and twitter:image values that are not a full address: a relative one (/images/share.jpg) is a "
             "problem; one without its scheme (//cdn.example.com/x.jpg) is a warning.",
      why="Platforms fetch the share image from the value as written; most cannot load a relative address, so the "
          "preview shows no picture.",
      fix="Write the full address, https:// included, in og:image and twitter:image.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Values filled in by JavaScript are not seen by the platforms either.")
def r_share_image_relative(ctx):
    rows = need_og(ctx)
    items = []
    for p in rows:
        bad, warn = [], []
        for k, d in (("og:image", og(p)), ("twitter:image", tw(p))):
            kind = _abs_kind(_val(d, k))
            if kind == "relative":
                bad.append(f"{k}={_val(d, k)[:70]}")
            elif kind == "scheme-relative":
                warn.append(f"{k}={_val(d, k)[:70]}")
        if bad:
            items.append(Item(p["url"], "; ".join(bad + warn)))
        elif warn:
            items.append(Item(p["url"], "; ".join(warn) + " (no https:)", "warn"))
    return Outcome(len(rows), items, population=len(rows))


def _share_images(p):
    base = p.get("final_url") or p["url"]
    out = []
    for k, d in (("og:image", og(p)), ("twitter:image", tw(p))):
        v = _val(d, k)
        if v:
            try:
                u = urljoin(base, v).split("#")[0]
            except ValueError:
                continue
            if u.startswith(("http://", "https://")) and u not in out:
                out.append(u)
    return out


@rule(id="so-og-image-reachable", category=CAT,
      name="Share images that do not load",
      checks="og:image and twitter:image addresses whose answer the crawl already has (an image row, or the optional "
             "capped image check, CHECK_IMAGES=N): 404, 410 or a server error, or an answer that is not an image.",
      why="Platforms show the preview without a picture when the image does not load.",
      fix="Upload the share image again, or point the tag at an image that exists.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="No extra request is made: a share image the crawl and the image check did not fetch is not "
                      "judged (none = not measured). Answers 401, 403, 405, 429 are unknown. Pixel size and file size "
                      "are not judged.")
def r_og_image_reachable(ctx):
    rows = need_og(ctx)
    st = image_status(ctx)
    cts = {}
    for p in ctx.pages:
        if p.get("content_type"):
            cts[url_key(p["url"])] = str(p.get("content_type")).lower()
    for c in (ctx.crawl.get("image_checks") or {}).get("checked") or []:
        if isinstance(c, dict) and c.get("url"):
            cts.setdefault(url_key(c["url"]), str(c.get("content_type") or "").lower())
    judged, items = 0, []
    for p in rows:
        hits, seen = [], False
        for u in _share_images(p):
            k = url_key(u)
            r = ctx.row(u)
            s = st.get(k, (r.get("status"), None, "crawled") if r else (None, None, None))[0]
            if s is None or s in UNKNOWN_ST:
                continue
            seen = True
            ct = cts.get(k, "")
            if s in (404, 410) or s >= 500:
                hits.append(f"{u[:90]} ({s})")
            elif s in (200, 206) and ct and not ct.startswith("image/") and "octet-stream" not in ct:
                hits.append(f"{u[:90]} answers {ct.split(';')[0]}, not an image")
        if seen:
            judged += 1
        if hits:
            items.append(Item(p["url"], "; ".join(hits[:2])))
    if not judged:
        raise NotMeasured("no share image was fetched on this run (the crawl reads pages; the optional image check, "
                          "CHECK_IMAGES=N, reads content images only)")
    return Outcome(judged, items, population=judged)


def _cmp_key(u):
    """Host lower case, trailing slash dropped; scheme and www. kept."""
    try:
        s = urlsplit(u)
    except ValueError:
        return u
    return f"{s.scheme.lower()}://{(s.netloc or '').lower()}{(s.path or '/').rstrip('/') or '/'}" + (f"?{s.query}" if s.query else "")


@rule(id="so-og-url-canonical", category=CAT,
      name="Share address (og:url) that names another page",
      checks="Indexable pages whose og:url names a different page than their canonical (or than their own address when "
             "they declare no canonical). A difference only in http/https, www. or the trailing slash is a warning.",
      why="Platforms file shares and likes under og:url: shares of this page are counted for, and preview, the other "
          "page.",
      fix="Set og:url to the page's canonical address, written exactly the same way.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Pages without og:url are not judged here (so-og-url, operator). Numbered list pages (page 2, "
                      "3 ...) are left out: themes often point them at page 1.")
def r_og_url_canonical(ctx):
    rows = [p for p in need_og(ctx) if _val(og(p), "og:url") and not ctx.is_paginated(p)]
    items = []
    for p in rows:
        base = p.get("final_url") or p["url"]
        try:
            ou = urljoin(base, _val(og(p), "og:url")).split("#")[0]
        except ValueError:
            items.append(Item(p["url"], f"og:url={_val(og(p), 'og:url')[:70]} is not an address"))
            continue
        target = ctx.canonical_of(p) or base
        if _cmp_key(ou) == _cmp_key(target):
            continue
        what = "canonical" if ctx.canonical_of(p) else "address"
        if strip_slash_key(ou) == strip_slash_key(target):
            items.append(Item(p["url"], f"og:url {ou[:80]} differs from the {what} {target[:80]} only in "
                                        "http/https or www.", "warn"))
        else:
            items.append(Item(p["url"], f"og:url {ou[:80]}, {what} {target[:80]}"))
    return Outcome(len(rows), items, population=len(need_og(ctx)))


@rule(id="so-og-shared-text", category=CAT,
      name="Pages that share their share title or description",
      checks="Indexable pages that name themselves as the main version and whose og:title or og:description is the "
             "same as another such page's (case and extra spaces ignored), per language. The first page of each group "
             "is not listed. Warnings.",
      why="Every share of these pages shows the same headline or text, so people cannot tell them apart in a feed.",
      fix="Fill og:title and og:description from each page's own title and description in the template.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Warnings only. Numbered list pages, category, tag and author lists (also as ?author=, ?s= "
                      "addresses) are skipped.")
def r_og_shared(ctx):
    rows = [p for p in _own_pages(ctx) if not _listing_like(p["url"]) and "open_graph" in p
            and not ctx.hidden_on_purpose(p["url"])]
    seen, items = {}, []
    for p in rows:
        lang = (p.get("lang") or "").lower()[:2]
        for k in ("og:title", "og:description"):
            v = _norm(_val(og(p), k))
            if not v:
                continue
            if (k, v, lang) in seen:
                items.append(Item(p["url"], f"same {k} as {seen[(k, v, lang)]}: {_val(og(p), k)[:60]}", "warn"))
                break
            seen[(k, v, lang)] = p["url"]
    return Outcome(len(rows), items, population=len(rows) or 1)


# ======================================================================================================= operator
@rule(id="so-og-image-size", category=CAT,
      name="Declared share image sizes that are not pixel counts",
      checks="og:image:width and og:image:height values that are not whole numbers. Whether they match the real image "
             "is not measured: the crawl does not read image pixel sizes.",
      why="Platforms use the declared size to lay out the preview before the image loads.",
      fix="Write the image's real width and height in pixels: 1200 and 630.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice). Only the declared numbers are judged; a declared size that differs "
                      "from the real image is not seen.")
def r_og_image_size(ctx):
    rows = [p for p in need_og(ctx) if _val(og(p), "og:image:width") or _val(og(p), "og:image:height")]
    items = []
    for p in rows:
        bad = [f"{k}={_val(og(p), k)[:20]}" for k in ("og:image:width", "og:image:height")
               if _val(og(p), k) and not re.fullmatch(r"\d{1,5}", _val(og(p), k))]
        if bad:
            items.append(Item(p["url"], "; ".join(bad), "warn"))
    return Outcome(len(rows), items, population=max(1, len(rows)),
                   note="whether the declared size matches the real image is not measured (no pixel sizes are read)")


_ARRAY_KEYS = re.compile(r"^(og:image|og:video|og:audio|og:locale:alternate|article:tag|article:author|"
                         r"article:section|book:author|book:tag|music:|video:actor|video:director|video:writer|video:tag)")


@rule(id="so-meta-repeated", category=CAT,
      name="Share tags declared twice with different values",
      checks="og:, twitter:, article: and fb: tags written more than once on a page with different values (the "
             "Open Graph array tags, og:image and its sizes, og:video, og:audio, og:locale:alternate, article:tag and "
             "article:author, are allowed to repeat).",
      why="Each platform picks a different one of the two (Facebook the first, others the last).",
      fix="Remove the extra tag; usually two plugins (theme and SEO plugin) both write it.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (the preview still works).")
def r_meta_repeated(ctx):
    need8(ctx, "social_meta")
    rows = [p for p in need_og(ctx) if tags(p) is not None]
    items = []
    for p in rows:
        vals = defaultdict(set)
        for t in tags(p):
            k = (t.get("key") or "").lower()
            if k and not _ARRAY_KEYS.match(k):
                vals[k].add((t.get("content") or "").strip())
        rep = sorted(k for k, v in vals.items() if len(v) > 1)
        if rep:
            items.append(Item(p["url"], "declared twice with different values: " + ", ".join(rep[:4]), "warn"))
    return Outcome(len(rows), items, population=len(rows) or 1)


@rule(id="so-twitter-property-attr", category=CAT,
      name="Twitter/X card tags written with property= instead of name=",
      checks="twitter: tags declared with the property attribute.",
      why="X reads them, but its card markup is name=; other tools may not.",
      fix='Write <meta name="twitter:card" ...>.',
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: X accepts property= (no visible fault).")
def r_twitter_attr(ctx):
    need8(ctx, "social_meta")
    rows = [p for p in need_og(ctx) if tags(p) is not None]
    items = []
    for p in rows:
        ks = sorted({t.get("key") for t in tags(p) if str(t.get("key") or "").startswith("twitter:")
                     and t.get("attr") == "property"})
        if ks:
            items.append(Item(p["url"], "property= on " + ", ".join(ks[:4]), "warn"))
    return Outcome(len(rows), items, population=len(rows) or 1)


@rule(id="so-og-url", category=CAT,
      name="Pages without a share address (og:url), or with one written wrong",
      checks="Indexable pages with no og:url, an og:url that is not a full http(s) address, or one written with name=.",
      why="og:url is the address platforms file the share under; without it they use the shared address as is.",
      fix='Add <meta property="og:url" content="https://..."> with the page\'s canonical address.',
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: without og:url platforms use the shared address, which works. An og:url that "
                      "names another page is so-og-url-canonical (client).")
def r_og_url(ctx):
    rows = need_og(ctx)
    items = []
    for p in rows:
        v = _val(og(p), "og:url")
        if not v:
            items.append(Item(p["url"], "no og:url", "warn"))
        elif _abs_kind(v) != "ok":
            items.append(Item(p["url"], f"og:url={v[:70]} is not a full address", "warn"))
        elif name_only(p, "og:url"):
            items.append(Item(p["url"], "og:url written with name= instead of property=", "warn"))
    return Outcome(len(rows), items, population=len(rows))


_CARDS = {"summary", "summary_large_image", "app", "player"}


@rule(id="so-twitter-card", category=CAT,
      name="Pages without a Twitter/X card type, or an unknown one",
      checks="Indexable pages with no twitter:card tag (or an empty one), or a value other than summary, "
             "summary_large_image, app or player.",
      why="twitter:card tells X which preview to draw; an unknown value is ignored.",
      fix='Add <meta name="twitter:card" content="summary_large_image">.',
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: X draws a small preview from the Open Graph tags without twitter:card.")
def r_twitter_card(ctx):
    rows = need_og(ctx)
    items = []
    for p in rows:
        v = _val(tw(p), "twitter:card").lower()
        if not v:
            items.append(Item(p["url"], "no twitter:card", "warn"))
        elif v not in _CARDS:
            items.append(Item(p["url"], f"twitter:card={v[:40]} is not a card type", "warn"))
    return Outcome(len(rows), items, population=len(rows))


PLATFORMS = ("facebook.com", "instagram.com", "x.com", "twitter.com", "linkedin.com", "youtube.com", "tiktok.com",
             "pinterest.com", "threads.net", "threads.com", "bsky.app", "nextdoor.com", "reddit.com", "tumblr.com")
_SHARE = re.compile(r"(facebook\.com/(sharer|share\.php|dialog/(share|feed))|(twitter|x)\.com/(intent/|share)|"
                    r"linkedin\.com/(sharing/|sharearticle|cws/share)|pinterest\.[a-z.]+/pin/create|reddit\.com/submit|"
                    r"(api|web)\.whatsapp\.com/send|wa\.me/\?|t\.me/share|telegram\.me/share|tumblr\.com/(share|widgets/share)|"
                    r"bsky\.app/intent/compose|threads\.(net|com)/intent/post)", re.I)


def platform(u):
    h = bare_host(u)
    return next((x for x in PLATFORMS if h == x or h.endswith("." + x)), None)


@rule(id="so-share-buttons", category=CAT,
      name="Articles without share links",
      checks="Indexable pages marked as articles (Article, BlogPosting or NewsArticle JSON-LD) with no link to a "
             "platform's share address (facebook.com/sharer, x.com/intent, linkedin.com/sharing ...).",
      why="Readers share what is one tap away.",
      fix="Add share links for the platforms the readers use.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (social links are never a finding). Share buttons drawn by a script "
                      "(AddToAny, ShareThis) are not seen in the page code.")
def r_share_buttons(ctx):
    need_jsonld(ctx)
    arts = articles(ctx)
    items = []
    for p, _ in arts:
        hrefs = [str((l or {}).get("href") or "") for l in (p.get("external_links") or []) if isinstance(l, dict)]
        if not any(_SHARE.search(h) for h in hrefs):
            items.append(Item(p["url"], "no share link", "warn"))
    return Outcome(len(arts), items, population=max(1, len(arts)))


@rule(id="so-profile-links", category=CAT,
      name="No link to the business's social profiles",
      checks="Site level: no crawled page links to a profile on a social platform (an address with a path, not a share "
             "link) and no JSON-LD sameAs names one. Links to a platform's home page are counted apart.",
      why="Profiles linked from the site and in sameAs help Google tie the business to its accounts.",
      fix="Link the real profiles in the footer and list them in the Organization sameAs.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only (social links are never a finding; some sites link a platform's home page in the "
                      "footer without having an account there). Links drawn by a script are not seen.")
def r_profiles(ctx):
    rows = pages(ctx)
    if not rows:
        raise NotMeasured("no page was read")
    prof, homes = set(), set()
    for p, l in site_links(ctx):
        h = l.get("href") or ""
        pl = platform(h)
        if not pl or _SHARE.search(h):
            continue
        path = (urlsplit(h).path or "/").strip("/")
        (prof if path else homes).add(h[:100])
    same = set()
    for p in rows:
        for n in jsonld_nodes(p):
            sa = n.get("sameAs")
            for v in (sa if isinstance(sa, list) else [sa]):
                if isinstance(v, str) and platform(v):
                    same.add(v[:100])
    note = f"{len(prof)} profile link(s), {len(same)} sameAs profile(s), {len(homes)} link(s) to a platform home page"
    items = [] if (prof or same) else [Item(ctx.seed or rows[0]["url"], note, "warn")]
    return Outcome(len(rows), items, note=note)


CLIENT_TITLES = {
    "so-og-title": ("1 page has no share title", "{n} pages have no share title"),
    "so-og-image": ("1 page has no share image", "{n} pages have no share image"),
    "so-share-image-relative": ("1 page writes its share image as a relative address",
                                "{n} pages write their share image as a relative address"),
    "so-og-image-reachable": ("1 page has a share image that does not load", "{n} pages have a share image that does "
                                                                             "not load"),
    "so-og-url-canonical": ("1 page gives social platforms another address than its canonical",
                            "{n} pages give social platforms another address than their canonical"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
