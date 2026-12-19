"""Images rules: alt text, broken images, <picture> without an <img>, and image hygiene and speed. Ids: im-*.
OPERATOR ONLY (no search engine publishes these limits): alt text length, file size, inline SVG size, background-image
counts, the 'first 3 images are above the fold' guess of the lazy-loading rule, the 300-pixel guess of the responsive
rule; renaming files (camera file names); and advice that is no fault on its own (width/height attributes, older
formats, figure captions).
Overlaps: images without alt text (build-crawl-report.js finding), check 25 (a site with no images at all).
"""
import re
from collections import defaultdict
from urllib.parse import urlsplit, unquote

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key
from rules.core_rules import html_
from rules.links import need5, on_site, sources, UNKNOWN_ST

CAT = "Images"
_IMG_EXT = re.compile(r"\.(jpe?g|png|gif|webp|avif|svg|bmp|ico|tiff?|jfif)$", re.I)


def tags(p):
    return [t for t in (p.get("img_tags") or []) if isinstance(t, dict)]


def img_pages(ctx):
    """HTML pages with at least one content image (schema 5 img_tags)."""
    need5(ctx, "img_tags")
    return [p for p in sources(ctx) if tags(p)]


def fname(src):
    return unquote(urlsplit(src or "").path.rsplit("/", 1)[-1])


def _cut(p):
    return f" (first 100 of {100 + p['img_tags_cut']} images read)" if p.get("img_tags_cut") else ""


def image_status(ctx):
    """url_key(image address) -> (status, bytes or None, how): from rows the crawl fetched (an image linked with
    <a href>) and from the capped image check (full-extract.py --check-images). Unknown answers are kept: the
    rules decide."""
    if hasattr(ctx, "_memo_img"):
        return ctx._memo_img
    out = {}
    for p in ctx.pages:
        ct = str(p.get("content_type") or "").lower()
        if ct.startswith("image/") or _IMG_EXT.search(urlsplit(p["url"]).path or ""):
            try:
                n = int(p.get("content_length") or "")
            except ValueError:
                n = None
            out[url_key(p["url"])] = (p.get("status"), n, "crawled")
    ic = ctx.crawl.get("image_checks")
    for c in (ic or {}).get("checked") or []:
        if isinstance(c, dict) and c.get("url"):
            out.setdefault(url_key(c["url"]), (c.get("status"), c.get("bytes"), "image check"))
    ctx._memo_img = out
    return out


# =================================================================================================== client
@rule(id="im-alt-missing", category=CAT,
      name="Images with no alt attribute",
      checks="Content images (tracking pixels and lazy-load stubs left out) with no alt attribute at all. alt=\"\" "
             "marks a decorative image and is correct.",
      why="Alt text is how Google and screen readers know what an image shows; image search depends on it.",
      fix="Add a short alt text that says what each image shows (alt=\"\" for decoration).",
      needs="crawl", audience="client", max_severity="low",
      overlaps="build-crawl-report.js finding 'images missing alt text' (same count per page)",
      false_positives="Images inserted by JavaScript are not counted.")
def r_alt_missing(ctx):
    pages = [p for p in html_(ctx) if "images_missing_alt" in p]
    if not pages:
        raise NotMeasured("this crawl did not count images")
    items = [Item(p["url"], f"{p['images_missing_alt']} of {p.get('images_total') or '?'} image(s) without alt")
             for p in pages if (p.get("images_missing_alt") or 0) > 0]
    return Outcome(len(pages), items, population=len(html_(ctx)))


_GENERIC_ALT = {"image", "img", "picture", "pic", "photo", "photograph", "graphic", "untitled", "placeholder",
                "screenshot", "screen shot", "undefined", "null", "none", "blank", "spacer", "alt", "alt text",
                "image description", "insert alt text", "default", "thumbnail", "featured image"}
_FILE_ALT = re.compile(r"\.(jpe?g|png|gif|webp|avif|svg|bmp|tiff?)$|^(img|dsc|dcim|pxl|mvimg|screenshot|screen shot|"
                       r"whatsapp image|photo)[ _-]?\d", re.I)


@rule(id="im-alt-generic", category=CAT,
      name="Alt text that says nothing about the image",
      checks="Alt texts that are only a generic word ('image', 'photo', 'untitled', 'placeholder' ...) or a file "
             "name (IMG_1234, photo.jpg).",
      why="Such alt text tells Google and screen-reader users nothing.",
      fix="Describe what the image shows.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A warning. Length is not judged here; empty alt marks "
                      "decoration and is correct.")
def r_alt_generic(ctx):
    pages = img_pages(ctx)
    items = []
    for p in pages:
        bad = [t["alt"] for t in tags(p) if t.get("alt") and (re.sub(r"\s+", " ", t["alt"].casefold()).strip(" .-_")
                                                             in _GENERIC_ALT or _FILE_ALT.search(t["alt"].strip()))]
        if bad:
            items.append(Item(p["url"], f"{len(bad)} image(s), e.g. alt=\"{bad[0][:40]}\"", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-broken", category=CAT,
      name="Pages that show images that do not load",
      checks="Images on this site's pages whose address answered 404 or 410 (a problem) or 500 and above (a "
             "warning), from image addresses the crawl fetched and from the capped image check "
             "(full-extract.py --check-images, most used images first). 401, 403, 405, 429 and no answer are not "
             "counted: they are refusals, not missing images. The share is of the pages whose images were checked.",
      why="Visitors see a broken-image box, and Google drops the image from image search.",
      fix="Upload the missing image again or change the page to an image that exists.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Not measured when no image address was checked (the check is off unless CHECK_IMAGES=N). "
                      "Images on other hosts (a CDN) are not checked. A CDN that refuses HEAD answers 405: not "
                      "counted.")
def r_broken(ctx):
    st = image_status(ctx)
    known = {k: v for k, v in st.items() if v[0] is not None and v[0] not in UNKNOWN_ST}
    if not known:
        ic = ctx.crawl.get("image_checks")
        raise NotMeasured("no image address was checked on this run (an optional step of the crawl, "
                          "CHECK_IMAGES=N)" if not ic else "the image check got no usable answer (refusals or no "
                                                           "answer)")
    judged, items = 0, []
    for p in sources(ctx):
        srcs = [t["src"] for t in tags(p) if t.get("src")] or list((p.get("resources") or {}).get("img") or [])
        hits = [(s, known[url_key(s)]) for s in dict.fromkeys(srcs) if url_key(s) in known]
        if not hits:
            continue
        judged += 1
        gone = [f"{s[:90]} ({v[0]})" for s, v in hits if v[0] in (404, 410)]
        err = [f"{s[:90]} ({v[0]})" for s, v in hits if v[0] >= 500]
        if gone:
            items.append(Item(p["url"], f"{len(gone)} missing image(s): " + "; ".join(gone[:3])))
        elif err:
            items.append(Item(p["url"], f"{len(err)} image(s) with a server error: " + "; ".join(err[:3]), "warn"))
    ic = ctx.crawl.get("image_checks") or {}
    note = ""
    if ic:
        note = (f"image check: {len(ic.get('checked') or [])} of {ic.get('candidates', '?')} image address(es)"
                + (f", stopped at {ic['stopped']}" if ic.get("stopped") else ""))
    return Outcome(judged, items, population=max(1, judged), note=note)


HOTLINK_NOTE = ("refused to a request with no Referer; hotlink protection may refuse Google's image crawler the "
                "same way (it sends no Referer): check that the hotlink setting allows an empty Referer")


@rule(id="im-refused-without-referer", category=CAT,
      name="Pages whose own images were refused (401 or 403)",
      checks="Images on this site's own host whose address answered 401 or 403 to the image check or the crawl, "
             "which send no Referer header. Each page that shows such an image is a warning.",
      why="Hotlink protection that serves images only to requests from the site's own pages also refuses Google's "
          "image crawler, which sends no Referer, so the images cannot appear in image search.",
      fix="Set the hotlink protection to allow requests with no referrer (most hosts and CDNs have this option), or "
          "turn it off; then request one listed image with no Referer and confirm it answers 200.",
      needs="crawl", audience="operator", max_severity="high",
      false_positives="Operator only: the audit did not repeat the request with a Referer, so a firewall that "
                      "refuses the audit's address for every request looks the same. Not measured when no image "
                      "address was checked (the check is off unless CHECK_IMAGES=N).")
def r_refused_no_referer(ctx):
    st = image_status(ctx)
    answered = {k: v for k, v in st.items() if isinstance(v[0], int)}
    if not answered:
        ic = ctx.crawl.get("image_checks")
        raise NotMeasured("no image address was checked on this run (an optional step of the crawl, "
                          "CHECK_IMAGES=N)" if not ic else "the image check got no answer")
    judged, items = 0, []
    for p in sources(ctx):
        srcs = [t["src"] for t in tags(p) if t.get("src")] or list((p.get("resources") or {}).get("img") or [])
        hits = [(s, answered[url_key(s)]) for s in dict.fromkeys(srcs)
                if url_key(s) in answered and on_site(ctx, s)]
        if not hits:
            continue
        judged += 1
        ref = [f"{s[:90]} ({v[0]})" for s, v in hits if v[0] in (401, 403)]
        if ref:
            items.append(Item(p["url"], f"{len(ref)} image(s) " + HOTLINK_NOTE + ": " + "; ".join(ref[:3]), "warn"))
    if not judged:
        raise NotMeasured("no checked image address of this site is shown on a crawled page")
    return Outcome(judged, items, population=judged)


@rule(id="im-picture-no-img", category=CAT,
      name="<picture> elements with no <img> inside",
      checks="<picture> elements that hold <source> lines but no <img>.",
      why="Without the <img>, browsers show nothing at all and Google sees no image.",
      fix="Put an <img src alt> as the last element inside every <picture>.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A <picture> filled in by JavaScript later is not seen by Google either.")
def r_picture(ctx):
    need5(ctx, "picture_no_img")
    pages = sources(ctx)
    items = [Item(p["url"], f"{p['picture_no_img']} <picture> without <img>") for p in pages if p.get("picture_no_img")]
    return Outcome(len(pages), items, population=len(html_(ctx)))


# ================================================================================================= operator
@rule(id="im-no-dimensions", category=CAT,
      name="Images without width and height attributes",
      checks="Content images missing a width or a height attribute.",
      why="The browser cannot reserve space before the image loads, so the page may jump (layout shift).",
      fix="Add width and height (the image's own size) to each <img>.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: CSS (aspect-ratio, fixed boxes) prevents the shift without the attributes; "
                      "the measured layout shift belongs to the Performance rules.")
def r_dimensions(ctx):
    pages = img_pages(ctx)
    items = []
    for p in pages:
        bad = [t for t in tags(p) if not t.get("w") or not t.get("h")]
        if bad:
            items.append(Item(p["url"], f"{len(bad)} of {len(tags(p))} image(s){_cut(p)}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-lazy-below-fold", category=CAT,
      name="Images after the first three that load straight away",
      checks="Content images after the first three on the page with no loading=lazy (or lazy-load library "
             "attribute).",
      why="Loading every image at once slows the first view on phones.",
      fix="Add loading=\"lazy\" to images below the first screen (never to the first, main image).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: 'the first three are above the fold' is a guess.")
def r_lazy(ctx):
    pages = img_pages(ctx)
    items = []
    for p in pages:
        bad = [t for t in tags(p)[3:] if not t.get("lazy")]
        if bad:
            items.append(Item(p["url"], f"{len(bad)} image(s) after the first three load at once", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-legacy-format", category=CAT,
      name="Images in older formats (JPEG, PNG, GIF)",
      checks="Content images whose address ends in .jpg, .jpeg, .png, .gif or .bmp and that are not inside a "
             "<picture> (which may offer a WebP or AVIF version).",
      why="WebP and AVIF files are usually smaller for the same picture.",
      fix="Serve WebP or AVIF versions (most image plugins and CDNs do it automatically).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a format is no fault; many CDNs send WebP under a .jpg address. The real "
                      "saving is measured by Lighthouse (perf-audit.sh).")
def r_legacy(ctx):
    pages = img_pages(ctx)
    items = []
    for p in pages:
        old = [t for t in tags(p) if not t.get("pic") and re.search(r"\.(jpe?g|png|gif|bmp)$", urlsplit(t.get("src") or "").path, re.I)]
        if old:
            items.append(Item(p["url"], f"{len(old)} of {len(tags(p))} image(s), e.g. {fname(old[0]['src'])[:60]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-file-size", category=CAT,
      name="Image files over 200 KB",
      checks="Image files whose size is known (Content-Length of an image the crawl fetched or the image check "
             "read): over 200 KB is listed with the pages that show it.",
      why="Large image files slow pages down, most of all on phones.",
      fix="Resize and compress the image (or serve WebP/AVIF).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: 200 KB is a convention, not a limit. Not measured when no image size is known.")
def r_file_size(ctx):
    sizes = {k: v[1] for k, v in image_status(ctx).items() if isinstance(v[1], int) and v[0] == 200}
    if not sizes:
        raise NotMeasured("no image file size is known (the image check is an optional step of the crawl, "
                          "CHECK_IMAGES=N)")
    judged, items = 0, []
    for p in sources(ctx):
        srcs = [t["src"] for t in tags(p) if t.get("src")] or list((p.get("resources") or {}).get("img") or [])
        hit = [(s, sizes[url_key(s)]) for s in dict.fromkeys(srcs) if url_key(s) in sizes]
        if not hit:
            continue
        judged += 1
        big = [(s, n) for s, n in hit if n > 200 * 1024]
        if big:
            items.append(Item(p["url"], f"{len(big)} image(s) over 200 KB, e.g. {fname(big[0][0])[:50]} "
                              f"({big[0][1] // 1024} KB)", "warn"))
    return Outcome(judged, items, population=max(1, judged))


@rule(id="im-no-srcset", category=CAT,
      name="Large images with one size for every screen",
      checks="Content images with no srcset, not inside a <picture>, whose width or height attribute is 300 or more "
             "(or not set).",
      why="Phones download the full desktop image.",
      fix="Offer several sizes with srcset and sizes (most CMSs do it for uploaded images).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 300-pixel line is a guess; SVG and small icons need no srcset.")
def r_srcset(ctx):
    pages = img_pages(ctx)
    items = []

    def big(t):
        try:
            return max(int(re.sub(r"\D", "", t.get("w") or "0") or 0), int(re.sub(r"\D", "", t.get("h") or "0") or 0)) >= 300 \
                or not (t.get("w") or t.get("h"))
        except ValueError:
            return True
    for p in pages:
        bad = [t for t in tags(p) if not t.get("srcset") and not t.get("pic") and big(t)
               and not urlsplit(t.get("src") or "").path.lower().endswith(".svg")]
        if bad:
            items.append(Item(p["url"], f"{len(bad)} image(s), e.g. {fname(bad[0].get('src'))[:60]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-figure-no-caption", category=CAT,
      name="<figure> elements without a caption",
      checks="<figure> elements with no <figcaption>.",
      why="A caption is text Google reads next to the image.",
      fix="Add a <figcaption> where a caption helps the reader.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: many themes wrap every image (and quotes) in <figure>; a caption is optional.")
def r_figure(ctx):
    need5(ctx, "figures")
    pages = [p for p in sources(ctx) if (p.get("figures") or {}).get("n")]
    items = [Item(p["url"], f"{p['figures']['no_caption']} of {p['figures']['n']} <figure> without caption", "warn")
             for p in pages if p["figures"].get("no_caption")]
    return Outcome(len(pages), items, population=len(html_(ctx)))


_CAMERA = [re.compile(x, re.I) for x in (r"^(img|dsc|dscn|dcim|pxl|mvimg|gopr|dji)[_-]?\d+", r"^image\d*\.\w+$",
                                         r"^photo\d*\.\w+$", r"^screen ?shot", r"^untitled", r"^unnamed",
                                         r"^\d+\.\w+$", r"^[a-f0-9]{32}\.\w+$", r"^[a-f0-9-]{36}\.\w+$",
                                         r"^whatsapp image")]


@rule(id="im-filename-generic", category=CAT,
      name="Image files with camera or random names",
      checks="Content image file names such as IMG_1234.jpg, DSC0001.jpg, image.png, screenshot..., a number or a "
             "hash.",
      why="A descriptive file name is one more hint for image search.",
      fix="Name new image files after what they show (red-metal-roof.jpg).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the fix means renaming files that already work; CDNs and CMSs often rename "
                      "files to hashes on purpose.")
def r_filename(ctx):
    pages = img_pages(ctx)
    items = []
    for p in pages:
        bad = [fname(t["src"]) for t in tags(p) if t.get("src") and any(rx.search(fname(t["src"])) for rx in _CAMERA)]
        if bad:
            items.append(Item(p["url"], f"{len(bad)} image(s), e.g. {bad[0][:60]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-inline-svg-large", category=CAT,
      name="Inline SVG drawings over 5 KB",
      checks="<svg> drawings written into the page's code that are over 5 KB of markup.",
      why="Inline drawings are downloaded again with every page instead of once.",
      fix="Move large drawings into .svg files.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 5 KB line is a convention, not a limit.")
def r_svg(ctx):
    need5(ctx, "inline_svg")
    pages = [p for p in sources(ctx) if (p.get("inline_svg") or {}).get("n")]
    items = []
    for p in pages:
        big = [b for b in p["inline_svg"].get("bytes") or [] if b > 5 * 1024]
        if big:
            items.append(Item(p["url"], f"{len(big)} inline SVG(s) over 5 KB, largest {big[0] // 1024} KB", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-alt-long", category=CAT,
      name="Alt texts over 125 characters",
      checks="Alt texts over 125 characters (a warning) or over 250 (a problem in the operator file).",
      why="Screen readers read long alt text in full; a sentence is usually enough.",
      fix="Shorten the alt text to what the image shows.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: no search engine publishes an alt-text length.")
def r_alt_long(ctx):
    pages = img_pages(ctx)
    items = []
    for p in pages:
        n = [len(t["alt"]) for t in tags(p) if t.get("alt") and len(t["alt"]) > 125]
        if n:
            items.append(Item(p["url"], f"{len(n)} alt text(s), longest {max(n)} characters",
                              "fail" if max(n) > 250 else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="im-css-background-images", category=CAT,
      name="Images set as inline CSS backgrounds",
      checks="Elements whose inline style sets a background image: 2 to 5 on a page is a warning, more than 5 a "
             "problem in the operator file. Backgrounds set in stylesheets are not seen.",
      why="Google does not index CSS background images as images.",
      fix="Use <img> with alt text for images that carry content.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the counts are conventions; decorative backgrounds are fine as CSS.")
def r_bg(ctx):
    need5(ctx, "bg_images")
    pages = sources(ctx)
    items = []
    for p in pages:
        n = (p.get("bg_images") or {}).get("n") or 0
        if n >= 2:
            items.append(Item(p["url"], f"{n} inline background image(s), e.g. {(p['bg_images'].get('samples') or ['?'])[0][:60]}",
                              "fail" if n > 5 else "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


CLIENT_TITLES = {
    "im-alt-missing": ("1 page has images with no alt text", "{n} pages have images with no alt text"),
    "im-broken": ("1 page shows an image that does not load", "{n} pages show images that do not load"),
    "im-picture-no-img": ("1 page has an image block that shows nothing", "{n} pages have image blocks that show "
                                                                          "nothing"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
