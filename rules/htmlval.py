"""HTML Validation rules: DOCTYPE, character set, the head and its elements, the document's skeleton, size, placeholder
text, single title and description, <base>. Ids: hv-*. Most read head_scan (extract schema 4): full-extract.py reads
the served source as text, because a parser has already moved misplaced elements by the time the rules see the page.
hv-html-size judges Google's 2,000,000-byte cut, body plus response headers.
"""
import re
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.core_rules import html_, need3, on_site
from rules.schema import need4

CAT = "HTML Validation"
_UTF8 = {"utf-8", "utf8", "unicode-1-1-utf-8"}
_LATIN = {"iso-8859-1", "latin1", "latin-1", "windows-1252", "cp1252", "us-ascii", "ascii", "iso8859-1", "l1"}


def _cs(v):
    v = (v or "").strip().strip("\"'").lower()
    return "utf-8" if v in _UTF8 else "windows-1252" if v in _LATIN else v


def _header_charset(p):
    m = re.search(r"charset\s*=\s*[\"']?([\w:.-]+)", str(p.get("content_type") or ""), re.I)
    return _cs(m.group(1)) if m else ""


def _hs(p):
    h = p.get("head_scan")
    return h if isinstance(h, dict) else None


# =================================================================================================
@rule(id="hv-doctype-missing", category=CAT,
      name="Pages that do not start with <!DOCTYPE html>",
      checks="Whether the page's code starts with a DOCTYPE declaration (a byte-order mark, an XML declaration or "
             "comments before it are allowed; any DOCTYPE counts).",
      why="Without it browsers draw the page in their old 'quirks' mode, so the layout can differ from what the "
          "designer saw, on phones too.",
      fix="Nothing for the client by itself. Make <!DOCTYPE html> the first line of the templates when next edited.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: quirks mode changes the layout, not how Google indexes the page. "
                      "Something printed before the DOCTYPE (a PHP warning, a blank line from a plugin) also "
                      "counts as missing, which it is for the browser.")
def r_doctype(ctx):
    need4(ctx, "doctype")
    pages = [p for p in html_(ctx) if "doctype" in p]
    return Outcome(len(pages), [Item(p["url"], "no DOCTYPE at the start") for p in pages if not p.get("doctype")],
                   population=len(html_(ctx)))


@rule(id="hv-charset-late", category=CAT,
      name="Character set named too late or named twice differently",
      checks="Pages whose server header names no character set: a <meta charset> that starts after the first 1,024 "
             "bytes (the limit in the HTML standard) is a warning. Any page whose header and meta tag, or two meta "
             "tags, name different character sets is a warning. A page that names none anywhere is listed by the "
             "wrong-or-missing Content-Type rule instead.",
      why="Browsers look for the character set in the first 1,024 bytes; found later, they have already guessed "
          "and may redraw the page, and with two different answers letters such as é or ’ can come out garbled.",
      fix='Put <meta charset="utf-8"> as the first tag in the head, and send the same charset in the server\'s '
          'Content-Type header.',
      needs="crawl", audience="client", max_severity="low",
      false_positives="Offsets are counted on the page as our crawler decoded it (UTF-8), so a page in another "
                      "encoding can be off by a few bytes. windows-1252 and iso-8859-1 count as one (browsers treat "
                      "them so).")
def r_charset(ctx):
    need4(ctx, "charset_meta")
    checked, items = 0, []
    for p in html_(ctx):
        cm = p.get("charset_meta")
        if not isinstance(cm, list) or not cm:
            continue
        checked += 1
        hdr = _header_charset(p)
        metas = {_cs(x.get("charset")) for x in cm}
        if hdr and any(m != hdr for m in metas):
            items.append(Item(p["url"], f"header says {hdr}, the page says {', '.join(sorted(metas))}", "warn"))
        elif len(metas) > 1:
            items.append(Item(p["url"], "the page names " + " and ".join(sorted(metas)), "warn"))
        elif not hdr and int(cm[0].get("offset") or 0) > 1024:
            items.append(Item(p["url"], f"charset named at byte {int(cm[0]['offset']):,}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="hv-head-invalid-element", category=CAT,
      name="An element in the head that ends it early",
      checks="Elements that do not belong in the <head> (an <img>, <div>, <p>, <a>, <iframe>, stray text ...) "
             "written between <head> and </head>. A problem when the title, robots, description, viewport or "
             "language tags come after it; a warning when nothing important follows, or only the canonical (the "
             "canonical-in-body rule lists that one).",
      why="Browsers and Google stop reading the head at the first element that does not belong there: every tag "
          "after it is treated as part of the page body, where Google ignores it.",
      fix="Move the element named for each page into the body, or move the important tags above it. It is often "
          "a tracking pixel, a font or a widget pasted into the header settings.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Comments and the content of script, style, template and noscript are left out. A tag added "
                      "by JavaScript after load is not seen.")
def r_head_invalid(ctx):
    need4(ctx, "head_scan")
    checked, items = 0, []
    for p in html_(ctx):
        h = _hs(p)
        if not h or not h.get("explicit_head"):
            continue
        checked += 1
        bad = h.get("invalid_in_head") or []
        if not bad:
            continue
        mv = h.get("moved") or []
        what = ", ".join(f"<{b}>" if b != "#text" else "text" for b in bad[:3])
        if [m for m in mv if m != "canonical"]:
            items.append(Item(p["url"], f"{what} in the head; after it: {', '.join(mv)}"))
        else:
            items.append(Item(p["url"], f"{what} in the head" + ("; after it: canonical" if mv else ""), "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="hv-noscript-in-head", category=CAT,
      name="<noscript> in the head holding more than link, style or meta (operator note)",
      checks="<noscript> blocks inside the head that hold other elements (usually a tracking pixel <img> or an "
             "<iframe>).",
      why="With scripts off, such an element ends the head early. Google reads pages with scripts on, where the "
          "block is plain text, so the effect on search is uncertain.",
      fix="Nothing for the client by itself. Move the pixel's <noscript> to the start of the body when the "
          "template is next edited.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: very common (advertising pixels) and harmless for Google's rendered read.")
def r_noscript(ctx):
    need4(ctx, "head_scan")
    pages = [p for p in html_(ctx) if _hs(p)]
    return Outcome(len(pages), [Item(p["url"], "noscript holds " + ", ".join(_hs(p)["noscript_bad"]), "warn")
                                for p in pages if _hs(p).get("noscript_bad")], population=len(html_(ctx)))


@rule(id="hv-head-several", category=CAT,
      name="Pages with more than one <head>",
      checks="Pages whose code has two or more <head> start tags (comments and script content left out).",
      why="Only the first head counts. Tags in the second one are read as part of the body, where Google ignores "
          "titles, canonicals and robots tags.",
      fix="Remove the second <head>; it usually comes from a theme and a plugin (or a pasted page) each writing one.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="<header> elements are not counted.")
def r_heads(ctx):
    need4(ctx, "head_scan")
    pages = [p for p in html_(ctx) if _hs(p)]
    return Outcome(len(pages), [Item(p["url"], f"{_hs(p)['heads']} <head> tags") for p in pages
                                if int(_hs(p).get("heads") or 0) >= 2], population=len(html_(ctx)))


GOOGLE_CUT = 2_000_000          # Google keeps the first 2,000,000 bytes of an HTML response, headers included
READ_WHOLE = 1_500_000          # the largest page size known to be read to its end


def need9(ctx, *names):
    """Fields added by extract schema 9. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or ctx.pages
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 9)")


@rule(id="hv-html-size", category=CAT,
      name="Pages larger than the 2,000,000 bytes Google reads",
      checks="The size of each page's HTML as Google counts it: the body after decompression plus the response "
             "headers. A page over 2,000,000 bytes (decimal) is a problem when internal links, structured data "
             "(JSON-LD), head tags or visible text start after that point; a warning when only scripts or styles "
             "lie past it; nothing when only closing markup does. A page between 1,500,000 and 2,000,000 bytes is "
             "a warning when no page is over the limit with content past it (otherwise the note counts it). The "
             "note gives the bytes and what lies past the cut.",
      why="Google keeps only the first 2,000,000 bytes of a page's HTML, counted after decompression and including "
          "the response headers; a small compressed transfer does not help. Links, text and structured data after "
          "that point are never read, so pages linked only from the end of the page are not found through it.",
      fix="Make the page smaller: move images encoded inside the page, inline data and long embedded scripts into "
          "separate files, split very long lists across pages, and keep important content and structured data near "
          "the top.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="The limit is per file: images, scripts and stylesheets have their own budget and never add to "
                      "the HTML. Offsets are taken from the decoded text re-encoded as UTF-8; a page in another "
                      "character set can shift them slightly. A CDN can add bytes to what it serves; the crawl "
                      "measures what it received. When the headers were not recorded the body alone is counted (the "
                      "note says so). 1,500,000 bytes is a margin, not a limit: a page between it and 2,000,000 is "
                      "read whole as far as is known, so it is never listed beside pages that lose content. Not "
                      "measured on crawls made before extract schema 9.")
def r_size(ctx):
    need3(ctx, "body_bytes")
    need9(ctx, "header_bytes")
    pages = [p for p in html_(ctx) if isinstance(p.get("body_bytes"), int)]
    items, near = [], []
    for p in pages:
        raw, hb = p.get("body_bytes_raw"), p.get("header_bytes")
        body = raw if isinstance(raw, int) else p["body_bytes"]
        total = body + (hb if isinstance(hb, int) else 0)
        if total <= GOOGLE_CUT and p.get("body_cut") != "cap":
            if total > READ_WHOLE:               # the 1,500,000-2,000,000 warning band
                near.append(Item(p["url"], f"{total:,} bytes" + ("" if isinstance(hb, int) else
                                 " of body (headers not recorded)") + ": under the 2,000,000 bytes Google reads, "
                                 "but close to the limit (over 1,500,000)", "warn"))
            continue
        head = (f"{total:,} bytes (body {body:,} + headers {hb:,})" if isinstance(hb, int)
                else f"{body:,} bytes of body (headers not recorded)")
        if p.get("body_cut") == "cap":
            head = f"over {body:,} bytes (the crawl stopped reading at its own read cap)"
        pc = p.get("past_cut")
        if not isinstance(pc, dict):
            items.append(Item(p["url"], f"{head}; over the 2,000,000 bytes Google reads"))
            continue
        tags = {k: v for k, v in (pc.get("head_tags") or {}).items() if v}
        parts = []                                   # only what is there: never "0 links, 0 words"
        if pc.get("links_n"):
            parts.append(f"{pc['links_n']} internal link(s)"
                         + (f" ({pc['links_only_here_n']} to addresses not linked before the cut)"
                            if pc.get("links_only_here_n") else ""))
        if pc.get("jsonld_n"):
            parts.append(f"{pc['jsonld_n']} JSON-LD block(s)")
        if tags:
            parts.append(", ".join(f"{n} {k} tag(s)" for k, n in tags.items()))
        if pc.get("head_close"):
            parts.append("the end of the <head>")
        if pc.get("words"):
            parts.append(f"{pc['words']:,} words")
        level = "fail" if parts else "warn" if pc.get("scripts_n") else None
        if level is None:
            continue                                 # only closing markup lies past the cut: nothing lost
        if level == "warn":
            parts.append(f"{pc['scripts_n']} script or style element(s) only")
        note = f"{head}; after byte {int(pc.get('cut_at') or 0):,} of the body Google reads nothing: " + ", ".join(parts)
        items.append(Item(p["url"], note[:300], level))
    # A shipped finding lists every item, warnings included (checks-to-findings.py): a page Google still reads to its
    # end never sits beside pages that lose content. Then the band is counted in the note only.
    if any(i.level == "fail" for i in items):
        return Outcome(len(pages), items, population=len(html_(ctx)),
                       note=f"{len(near)} more page(s) between 1,500,000 and 2,000,000 bytes" if near else "")
    return Outcome(len(pages), items + near, population=len(html_(ctx)))


@rule(id="hv-lorem-ipsum", category=CAT,
      name="Placeholder 'lorem ipsum' text on live pages",
      checks="The text a visitor sees on each page (scripts and styles left out), searched for 'lorem ipsum'.",
      why="Placeholder text tells visitors and Google the page is unfinished.",
      fix="Replace the placeholder with real text, or unpublish the page.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="check 5 (placeholder and demo text in titles and headings) and check 11 (placeholder addresses "
               "and body text)",
      false_positives="A page that writes about lorem ipsum (a design blog) is listed too; open it to confirm.")
def r_lorem(ctx):
    need4(ctx, "text_markers")
    pages = [p for p in html_(ctx) if isinstance(p.get("text_markers"), dict)]
    return Outcome(len(pages), [Item(p["url"], f"'lorem ipsum' x{p['text_markers']['lorem']}") for p in pages
                                if int(p["text_markers"].get("lorem") or 0)], population=len(html_(ctx)))


def _norm(t):
    return re.sub(r"\s+", " ", t or "").strip().casefold()


@rule(id="hv-title-several", category=CAT,
      name="<title> elements per page (operator note)",
      checks="Counts the <title> elements on each page (titles inside inline SVG icons not counted) and lists the "
             "pages that have two or more, with their texts.",
      why="Allowed: a page with 2 or more titles is not a problem on any site, so this is a note for the auditor "
          "and never a client finding (report-rules.json two-titles).",
      fix="Nothing to change. Look only if the two titles disagree by mistake, for example a theme and an SEO "
          "plugin each writing a different one.",
      needs="crawl", audience="operator", max_severity="medium",
      false_positives="An inline SVG's own <title> (an icon label) is not counted.")
def r_titles(ctx):
    need4(ctx, "title_tags")
    pages = [p for p in html_(ctx) if isinstance(p.get("title_tags"), list)]
    items = []
    for p in pages:
        ts = p["title_tags"]
        if len(ts) < 2:
            continue
        txt = {_norm(t.get("text")) for t in ts}
        items.append(Item(p["url"], f"{len(ts)} titles: " + " | ".join((t.get("text") or "")[:50] for t in ts[:3]),
                          "fail" if len(txt) > 1 else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="hv-description-several", category=CAT,
      name="Meta description tags per page (operator note)",
      checks="Counts the <meta name=description> tags on each page and lists the pages that have two or more, with "
             "their texts.",
      why="Allowed: a page with 2 or more descriptions is not a problem on any site, so this is a note for the "
          "auditor and never a client finding (report-rules.json two-titles).",
      fix="Nothing to change. Look only if the two descriptions disagree by mistake, for example a theme and an SEO "
          "plugin each writing a different one.",
      needs="crawl", audience="operator", max_severity="medium",
      false_positives="Empty description tags count as tags.")
def r_descs(ctx):
    need4(ctx, "meta_descriptions")
    pages = [p for p in html_(ctx) if isinstance(p.get("meta_descriptions"), list)]
    items = []
    for p in pages:
        ds = p["meta_descriptions"]
        if len(ds) < 2:
            continue
        txt = {_norm(d.get("content")) for d in ds}
        items.append(Item(p["url"], f"{len(ds)} descriptions: " + " | ".join((d.get("content") or "")[:50] for d in ds[:3]),
                          "fail" if len(txt) > 1 else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="hv-title-outside-head", category=CAT,
      name="Page title placed outside the head",
      checks="<title> elements written in the page body (inline SVG titles not counted). A problem when the head has "
             "no title of its own, a warning when it has one too. A title pushed out of the head by an element "
             "that ends the head early is listed by that rule instead.",
      why="The title belongs in the head; search engines may ignore one in the body and write their own headline.",
      fix="Move the <title> into the <head>.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="We parse with lxml, close to how browsers place elements; a browser may differ on very "
                      "broken pages.")
def r_title_outside(ctx):
    need4(ctx, "title_tags")
    pages = [p for p in html_(ctx) if isinstance(p.get("title_tags"), list)]
    checked, items = 0, []
    for p in pages:
        ts = p["title_tags"]
        if not ts:
            continue
        checked += 1
        h = _hs(p) or {}
        if "title" in (h.get("moved") or []) or h.get("before_head"):
            continue                                   # hv-head-invalid-element / hv-document-structure
        out = [t for t in ts if not t.get("in_head")]
        if out:
            items.append(Item(p["url"], f"title in the body: {(out[0].get('text') or '')[:60]}",
                              "warn" if len(out) < len(ts) else "fail"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="hv-base-href", category=CAT,
      name="A <base> tag that sends relative links to the wrong place",
      checks="<base> elements: an empty or unreadable href, one that is not a web address (javascript:, data:), "
             "one that points at another website, or two <base> tags with different addresses, is a problem; the "
             "same <base> written twice is a warning. A <base> with only a target attribute is fine.",
      why="The <base> address is where every relative link and image on the page is resolved; a wrong one turns "
          "them all into broken or foreign addresses for visitors and Google.",
      fix="Remove the <base> tag, or give it the page's own site address.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Subdomains of the site count as the site.")
def r_base(ctx):
    need4(ctx, "base_tags")
    checked, items = 0, []
    for p in html_(ctx):
        bs = [b for b in p.get("base_tags") or [] if b.get("href") is not None]
        if not bs:
            continue
        checked += 1
        hrefs = [(b.get("href") or "").strip() for b in bs]
        if len(set(hrefs)) > 1:
            items.append(Item(p["url"], "different <base> addresses: " + " | ".join(h[:50] for h in hrefs[:3])))
            continue
        h = hrefs[0]
        sch = urlsplit(h).scheme.lower() if h else ""
        try:
            full = urljoin(p.get("final_url") or p["url"], h) if h else ""
        except ValueError:
            full = ""
        if not h:
            items.append(Item(p["url"], "<base href=\"\">"))
        elif sch and sch not in ("http", "https"):
            items.append(Item(p["url"], f"<base> is not a web address: {h[:60]}"))
        elif not full or re.search(r"\s", h) or not urlsplit(full).hostname:
            items.append(Item(p["url"], f"<base> address cannot be read: {h[:60]}"))
        elif not on_site(ctx, full):
            items.append(Item(p["url"], f"<base> points at another website: {h[:60]}"))
        elif len(hrefs) > 1:
            items.append(Item(p["url"], f"{len(hrefs)} identical <base> tags", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="hv-document-structure", category=CAT,
      name="Page content written before the <head>",
      checks="The served code: visible text or a body element (a <div>, an <img>, a PHP warning) before the <head> "
             "is a problem; a second <body> tag, or a <body> before <html>, is a warning.",
      why="Content before the head makes browsers and Google start the page body there; the head that follows, "
          "with the title, canonical and robots tags, is then read as body, where Google ignores those tags.",
      fix="Remove whatever is printed before the head: usually a PHP warning or notice, a plugin's output or a "
          "stray character in the theme's header file.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="A <meta>, <link>, <script> or <title> before <head> is harmless and not listed. Comments "
                      "and whitespace are ignored.")
def r_structure(ctx):
    need4(ctx, "head_scan")
    pages = [p for p in html_(ctx) if _hs(p)]
    items = []
    for p in pages:
        h = _hs(p)
        if h.get("before_head"):
            items.append(Item(p["url"], "before <head>: " + ", ".join(x if x == "#text" else f"<{x}>" for x in h["before_head"])
                              .replace("#text", "text")))
        elif int(h.get("bodies") or 0) >= 2:
            items.append(Item(p["url"], f"{h['bodies']} <body> tags", "warn"))
        elif h.get("body_before_html"):
            items.append(Item(p["url"], "<body> before <html>", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


CLIENT_TITLES = {
    "hv-head-invalid-element": ("1 page has an element in its head that hides the tags after it from Google",
                                "{n} pages have an element in their head that hides the tags after it from Google"),
    "hv-head-several": ("1 page has two <head> sections", "{n} pages have two <head> sections"),
    "hv-html-size": ("1 page is so large that Google stops reading it before links or content at its end",
                     "{n} pages are so large that Google stops reading them before links or content at their end"),
    "hv-lorem-ipsum": ("1 page shows placeholder 'lorem ipsum' text", "{n} pages show placeholder 'lorem ipsum' text"),
    "hv-title-outside-head": ("1 page has its title outside the head, where search engines may ignore it",
                              "{n} pages have their title outside the head, where search engines may ignore it"),
    "hv-base-href": ("1 page has a <base> tag that sends its links to the wrong place",
                     "{n} pages have a <base> tag that sends their links to the wrong place"),
    "hv-document-structure": ("1 page prints content before its head, so Google reads its title and tags as body",
                              "{n} pages print content before their head, so Google reads their title and tags as body"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
