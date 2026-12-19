"""Mobile rules: the viewport tag, separate phone addresses, image maps (crawl), and the phone-width render of the pages
render-check.py renders (rules/renderdata.py: 412 px, phone width and touch, the first 10 pages, one render each).
Ids: mb-*.
Google indexes the phone version of a page (mobile-first indexing), so the phone render is compared with the desktop
render of the same page: title, canonical and structured data must match. Shares are of the rendered sample.
Both renders are read at 5 s of page time in a window as tall as the page (the parity rules judge only pages read that
way, R.timed_pairs); the phone's screen facts (sideways scroll, text size, covering boxes) are read after the window is
set back to the phone's screen, at 8 s of page time.
CLIENT: sideways scrolling on a phone, a fixed-width viewport, viewport tags that disagree, title / canonical /
structured data that differ on phones, and separate phone addresses that fail or do not point back.
OPERATOR ONLY (no search engine publishes these limits): text size (12 px is Lighthouse's retired audit line, not Google
Search's), screen-covering boxes (Google publishes no size), the word and link parity lines, the viewport settings
advice (initial-scale, minimum-scale) and image maps (advice, no fault on its own).
"""
import re
from urllib.parse import urljoin

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host
from rules.core_rules import html_
from rules import renderdata as R
from rules.security import real
from rules.render import need7, _abs, _short

CAT = "Mobile"
_SAMPLE_FP = ("A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole "
              "site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One "
              "render with a generic phone (412 px wide); other phones differ.")


def _vp(p):
    """The viewport tag a browser uses: the last one (schema 7 viewport_tags), else the first (viewport)."""
    tags = p.get("viewport_tags")
    if isinstance(tags, list):
        return tags[-1] if tags else ""
    return p.get("viewport") or ""


def _directives(content):
    out = {}
    for part in re.split(r"[,;]", content or ""):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip().lower()] = v.strip().lower()
        elif part.strip():
            out[part.strip().lower()] = ""
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _vp_pages(ctx):
    return [p for p in real(ctx) if (_vp(p) or "").strip()]


# =================================================================================================== crawl: viewport
@rule(id="mb-viewport-fixed-width", category=CAT,
      name="Pages whose viewport is set to a fixed width",
      checks="HTML pages whose viewport tag (the last one, as browsers read it) sets width to a number of pixels "
             "instead of device-width.",
      why="A fixed width makes phones lay the page out at desktop size and shrink it, so text is tiny and visitors "
          "must zoom; Google ranks by the phone version.",
      fix='Use <meta name="viewport" content="width=device-width, initial-scale=1"> and a layout that fits phones.',
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Pages with no viewport tag are co-viewport-missing's. A viewport changed later by a script is "
                      "not seen by the raw crawl.")
def r_viewport_fixed(ctx):
    pages = _vp_pages(ctx)
    items = []
    for p in pages:
        w = _directives(_vp(p)).get("width", "")
        if re.fullmatch(r"\d+(\.\d+)?(px)?", w):
            items.append(Item(p["url"], f"viewport width={w}"))
    return Outcome(len(pages), items, population=len(real(ctx)))


@rule(id="mb-viewport-several", category=CAT,
      name="Pages with viewport tags that disagree",
      checks="HTML pages with two or more <meta name=viewport> tags whose settings differ (browsers use the last "
             "one). Identical copies pass.",
      why="Two different viewport settings leave the phone layout to the order of the tags; a plugin or theme "
          "change can flip it.",
      fix="Keep one viewport tag (width=device-width, initial-scale=1) and remove the others.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Copies with the same settings in another order or spacing are the same tag and pass.")
def r_viewport_several(ctx):
    need7(ctx, "viewport_tags")
    pages = real(ctx)
    items = []
    for p in pages:
        tags = p.get("viewport_tags") or []
        if len(tags) >= 2 and len({tuple(sorted(_directives(t).items())) for t in tags}) > 1:
            items.append(Item(p["url"], f"{len(tags)} tags: " + " | ".join(_short(t, 50) for t in tags[:3])))
    return Outcome(len(pages), items, population=len(pages))


@rule(id="mb-viewport-settings", category=CAT,
      name="Viewport tags without the usual settings",
      checks="Pages whose viewport tag has no width, an initial-scale other than 1 (or none without "
             "width=device-width), or a minimum-scale above 1. Operator only: advice, no fault on its own.",
      why="width=device-width, initial-scale=1 is the setting Google's mobile guide shows; minimum-scale limits "
          "zooming out.",
      fix='Use <meta name="viewport" content="width=device-width, initial-scale=1">.',
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (no fault on its own). width=device-width without initial-scale passes (browsers "
                      "start at scale 1 then), and minimum-scale=1 limits nothing. Zoom blocking (user-scalable=no) "
                      "is ax-zoom-disabled's.")
def r_viewport_settings(ctx):
    pages = _vp_pages(ctx)
    items = []
    for p in pages:
        d = _directives(_vp(p))
        why = []
        if "width" not in d:
            why.append("no width")
        if "initial-scale" in d and _num(d["initial-scale"]) != 1:
            why.append("initial-scale=" + d["initial-scale"])
        elif "initial-scale" not in d and d.get("width") != "device-width":
            why.append("no initial-scale")
        if "minimum-scale" in d and (_num(d["minimum-scale"]) or 0) > 1:
            why.append("minimum-scale=" + d["minimum-scale"])
        if why:
            items.append(Item(p["url"], ", ".join(why), "warn"))
    return Outcome(len(pages), items, population=len(real(ctx)))


@rule(id="mb-image-map", category=CAT,
      name="Pages with image maps",
      checks="HTML pages with a <map> of clickable <area> regions. Operator only: advice, no fault on its own.",
      why="Image-map regions sit at fixed pixel positions and do not scale with the image, so they are hard to tap "
          "on a phone.",
      fix="Replace the image map with ordinary links or buttons over a responsive image.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only. A map scaled by a script (imageMapResize) works on phones and is still listed.")
def r_image_map(ctx):
    need7(ctx, "image_maps")
    pages = real(ctx)
    return Outcome(len(pages), [Item(p["url"], f"{p['image_maps'].get('n')} image map(s)", "warn")
                                for p in pages if (p.get("image_maps") or {}).get("n")], population=len(pages))


@rule(id="mb-mobile-alternate", category=CAT,
      name="Separate phone addresses that fail or do not point back",
      checks="Pages with <link rel=alternate media=...> naming a phone version: a phone address that answers an error "
             "is a problem; one whose canonical does not name this page is a warning. Only phone addresses the crawl "
             "read are judged.",
      why="Google pairs a desktop page with its phone page only when both tags agree; a broken phone address loses "
          "the phone version in search.",
      fix="Make each phone address load, and give it a canonical tag naming the desktop page.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Phone addresses the crawl did not read (most: the crawler follows links, not alternate tags) "
                      "are not judged; if none was read the rule is not measured. 401, 403 and 429 answers are "
                      "unknown.")
def r_mobile_alternate(ctx):
    need7(ctx, "media_alternates")
    pages = real(ctx)
    have = [p for p in pages if p.get("media_alternates")]
    items, judged, unread = [], 0, 0
    for p in have:
        for a in p["media_alternates"]:
            t = ctx.row(a.get("href") or "")
            if t is None or t.get("status") in R.UNKNOWN_ST or t.get("status") is None:
                unread += 1
                continue
            judged += 1
            if t.get("redirected") or t.get("status") != 200:
                tt = ctx.page(a["href"]) if t.get("redirected") else None
                if tt is None or tt.get("status") != 200:
                    items.append(Item(p["url"], f"phone address {_short(a['href'])} answers {t.get('status')}"))
                    break
                t = tt
            c = ctx.canonical_of(t)
            if not c or url_key(c) != url_key(p.get("final_url") or p["url"]):
                items.append(Item(p["url"], f"phone address {_short(a['href'])} has canonical "
                                            f"{_short(c) if c else 'none'}, not this page", "warn"))
                break
    if have and not judged:
        raise NotMeasured(f"{len(have)} page(s) name a separate phone address, but the crawl read none of them")
    return Outcome(len(have), items, population=len(pages),
                   note=f"{unread} phone address(es) not read by the crawl" if unread else "")


# =================================================================================================== phone render
@rule(id="mb-horizontal-scroll", category=CAT,
      name="Pages wider than a phone screen",
      checks="Rendered at phone width (412 px), content is wider than the screen: the page scrolls sideways, or the "
             "browser had to zoom out to fit it (its visible width grew past the screen's layout width).",
      why="Content wider than the screen was a failure of Google's mobile-friendly test; visitors pan sideways or "
          "read a shrunken page.",
      fix="Give the wide element (named in the note) max-width: 100%, wrap tables in a scrolling box, and use "
          "responsive embeds.",
      needs="mobile-render", audience="client", max_severity="medium",
      false_positives=_SAMPLE_FP + " A box the page deliberately scrolls sideways inside (a carousel, a table in a "
                      "scrolling box) and content the page clips (overflow hidden) do not count. A page with a "
                      "fixed-width viewport (mb-viewport-fixed-width) or none (co-viewport-missing) is laid out wider "
                      "on purpose and is not listed here.")
def r_horizontal_scroll(ctx):
    pages = R.phone(ctx)
    items = []
    for p in pages:
        ph = p.phone
        vw, iw = ph.get("viewport_width") or 0, ph.get("inner_width") or 0
        if (ph.get("scroll_x") or 0) > 0 or (vw and iw > vw + 1):
            w = (ph.get("wide") or [{}])[0]
            how = (f"scrolls {ph['scroll_x']} px sideways" if (ph.get("scroll_x") or 0) > 0
                   else f"shrunk to fit {iw} px")
            items.append(Item(p.url, f"{how}; content {ph.get('scroll_width')} px wide on a {vw} px screen"
                                     + (f", widest: {w.get('el')}" if w.get("el") else "")))
    return Outcome(len(pages), items, population=len(pages), note=R.sample_note(ctx, len(pages), "phone"))


@rule(id="mb-small-text", category=CAT,
      name="Pages with mostly small text on a phone",
      checks="Rendered at phone width, more than 40% of the visible text is smaller than 12 px (the line of "
             "Lighthouse's retired legible-font-size audit). Operator only: not a Google Search line.",
      why="Small text makes visitors zoom; Google retired its mobile-friendly test, so no published line remains.",
      fix="Use at least 16 px for body text.",
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives="Operator only (no search engine publishes a limit). " + _SAMPLE_FP + " Footer and legal "
                      "text are counted like the rest; text in images is not seen.")
def r_small_text(ctx):
    pages = [p for p in R.phone(ctx) if (p.phone.get("text_chars") or 0) > 0]
    if not pages:
        raise NotMeasured("the phone renders recorded no text sizes")
    items = []
    for p in pages:
        sh = p.phone.get("small_chars", 0) / p.phone["text_chars"]
        if sh > 0.4:
            items.append(Item(p.url, f"{sh:.0%} of the text under 12 px", "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.sample_note(ctx, len(pages), "phone"))


_EXEMPT = re.compile(r"cookie|consent|gdpr|privacy|datenschutz|age verif|are you (?:over|18|21)|log ?in|sign ?in", re.I)


@rule(id="mb-screen-cover", category=CAT,
      name="Pages with a box covering much of the phone screen",
      checks="Rendered at phone width, a fixed or sticky element covers 25% or more of the screen when the page "
             "opens (cookie, age and login boxes are left out). Operator only: Google publishes no size.",
      why="Google demotes pages whose pop-ups cover the content on phones (intrusive interstitials).",
      fix="Use a small banner instead of a pop-up, or open it only after the visitor acts.",
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives="Operator only (no search engine publishes a limit). " + _SAMPLE_FP + " A tall sticky header, "
                                                                                            "an open menu or a chat "
                                                                                            "button counts when it "
                                                                                            "covers 25%; the note "
                                                                                            "gives the element and "
                                                                                            "its words.")
def r_screen_cover(ctx):
    pages = R.phone(ctx)
    items = []
    for p in pages:
        ov = [o for o in p.phone.get("overlays") or [] if not _EXEMPT.search(o.get("label") or "")
              and not _EXEMPT.search(o.get("el") or "")]
        if ov:
            o = max(ov, key=lambda x: x.get("cover") or 0)
            items.append(Item(p.url, f"{o.get('el')} covers {o.get('cover', 0):.0%} of the screen: "
                                     f"{_short(o.get('label'), 60)}", "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.sample_note(ctx, len(pages), "phone"))


# the parity rules compare the two renders as Google's renderer reads them (5 s of page time, a window
# as tall as the page); a render record made before that read is not judged (R.timed_pairs).
_PARITY_FP = (" Both renders are read at 5 seconds of page time in a window as tall as the page; what a script adds "
              "later is not compared. A render record made before the 5-second read is not judged.")


def _parity_pages(ctx):
    return R.timed_pairs(ctx)


def _other_site(p):
    """The phone render landed on another host (a separate m. site): wording may differ there by design."""
    a = bare_host(p.desktop.get("final_url") or p.url)
    b = bare_host(p.phone.get("final_url") or p.url)
    return a != b


@rule(id="mb-parity-title", category=CAT,
      name="Pages with a different title or description on phones",
      checks="The title (a problem) and meta description (a warning) of the phone render compared with the desktop "
             "render of the same page (spaces ignored).",
      why="Google indexes the phone version: a different phone title is the one that shows in search.",
      fix="Serve the same title and description to phones and desktops.",
      needs="mobile-render", audience="client", max_severity="medium",
      false_positives=_SAMPLE_FP + " A page that sends phones to a separate address (an m. site) is not judged here "
                      "(mb-mobile-alternate). A title that changes on its own (a counter, a test) reads as different."
                      + _PARITY_FP)
def r_parity_title(ctx):
    pages = [p for p in _parity_pages(ctx) if not _other_site(p)]
    if not pages:
        raise NotMeasured("every phone render landed on a separate phone site")
    items = []
    for p in pages:
        if not R.same_text(p.desktop.get("title"), p.phone.get("title")):
            items.append(Item(p.url, f"desktop '{_short(p.desktop.get('title'), 50)}', phone "
                                     f"'{_short(p.phone.get('title'), 50)}'"))
        elif not R.same_text(p.desktop.get("description"), p.phone.get("description")):
            items.append(Item(p.url, "the meta description differs on phones", "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages), "phone"))


@rule(id="mb-parity-canonical", category=CAT,
      name="Pages with a different canonical on phones",
      checks="The canonical address of the phone render compared with the desktop render of the same page.",
      why="Google indexes the phone version; a different phone canonical sends Google to another address.",
      fix="Serve the same canonical tag to phones and desktops (a separate phone page names the desktop page).",
      needs="mobile-render", audience="client", max_severity="medium",
      false_positives=_SAMPLE_FP + " The same address written differently (a trailing slash) is the same canonical."
                      + _PARITY_FP)
def r_parity_canonical(ctx):
    pages = _parity_pages(ctx)
    items = []
    for p in pages:
        a = _abs(p.desktop.get("final_url") or p.url, p.desktop.get("canonical"))
        b = _abs(p.phone.get("final_url") or p.url, p.phone.get("canonical"))
        if (a or b) and not (a and b and url_key(a) == url_key(b)):
            items.append(Item(p.url, f"desktop {_short(a) or 'none'}, phone {_short(b) or 'none'}"))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages), "phone"))


@rule(id="mb-parity-schema", category=CAT,
      name="Pages that lose structured data on phones",
      checks="JSON-LD types of the desktop render that the phone render of the same page does not have.",
      why="Google indexes the phone version: structured data missing there cannot produce rich results.",
      fix="Serve the same JSON-LD to phones and desktops.",
      needs="mobile-render", audience="client", max_severity="medium",
      false_positives=_SAMPLE_FP + " Only types are compared, not every property." + _PARITY_FP)
def r_parity_schema(ctx):
    pages = _parity_pages(ctx)
    items = []
    for p in pages:
        gone = [t for t in p.desktop.get("jsonld_types") or [] if t not in (p.phone.get("jsonld_types") or [])]
        if gone:
            items.append(Item(p.url, "missing on phones: " + ", ".join(gone[:5])))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages), "phone"))


@rule(id="mb-parity-content", category=CAT,
      name="Pages with much less text on phones",
      checks="Words of the phone render against the desktop render: under 50% is a problem, under 80% a warning (our "
             "own lines). Operator only.",
      why="Google indexes the phone version; text left out there is not indexed.",
      fix="Serve the same content to phones; hide it in tabs or accordions if space is short (that is fine).",
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives="Operator only (no search engine publishes a limit). " + _SAMPLE_FP + " Words in tabs and "
                                                                                            "accordions count (they "
                                                                                            "are in the page), so "
                                                                                            "only text the phone page "
                                                                                            "does not have at all "
                                                                                            "lowers the share." + _PARITY_FP)
def r_parity_content(ctx):
    pages = [p for p in _parity_pages(ctx) if (p.desktop.get("words") or 0) >= 50]
    if not pages:
        raise NotMeasured("no rendered page has 50 words or more on the desktop")
    items = []
    for p in pages:
        r = (p.phone.get("words") or 0) / p.desktop["words"]
        if r < 0.8:
            items.append(Item(p.url, f"{p.phone.get('words')} words on phones, {p.desktop['words']} on the desktop",
                              "fail" if r < 0.5 else "warn"))
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages), "phone"))


@rule(id="mb-parity-links", category=CAT,
      name="Pages with far fewer links on phones",
      checks="Links of the phone render against the desktop render: fewer than half is a warning (a convention). Operator only.",
      why="Links missing on the phone version are links Google's phone crawler does not see.",
      fix="Keep the same menu and links on phones (a collapsed menu is fine).",
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives="Operator only (no search engine publishes a limit). " + _SAMPLE_FP + " A menu built only "
                      "when tapped has no links until then." + _PARITY_FP)
def r_parity_links(ctx):
    pages = [p for p in _parity_pages(ctx) if (p.desktop.get("links") or 0) >= 1]
    if not pages:
        raise NotMeasured("no rendered page has links on the desktop")
    items = [Item(p.url, f"{p.phone.get('links') or 0} links on phones, {p.desktop['links']} on the desktop", "warn")
             for p in pages if (p.phone.get("links") or 0) * 2 < p.desktop["links"]]
    return Outcome(len(pages), items, population=len(pages), note=R.untimed_note(ctx, len(pages), "phone"))


CLIENT_TITLES = {
    "mb-viewport-fixed-width": ("1 page is set to a fixed desktop width on phones",
                                "{n} pages are set to a fixed desktop width on phones"),
    "mb-viewport-several": ("1 page has viewport tags that disagree", "{n} pages have viewport tags that disagree"),
    "mb-mobile-alternate": ("1 page names a phone version that fails or does not point back",
                            "{n} pages name a phone version that fails or does not point back"),
    "mb-horizontal-scroll": ("1 page is wider than a phone screen", "{n} pages are wider than a phone screen"),
    "mb-parity-title": ("1 page shows a different title or description on phones",
                        "{n} pages show a different title or description on phones"),
    "mb-parity-canonical": ("1 page has a different canonical on phones", "{n} pages have a different canonical on "
                                                                          "phones"),
    "mb-parity-schema": ("1 page loses its structured data on phones", "{n} pages lose their structured data on phones"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
